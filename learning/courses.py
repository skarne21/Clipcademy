"""The course platform API: teachers create courses and review drafts before publishing.

Teacher routes need `Authorization: Bearer <CLIPCADEMY_TEACHER_TOKEN>`. Everything lives in one
SQLite file and one folder per course under the data directory (a mounted disk in production).
"""
import copy
import hashlib
import hmac
import importlib.util
import json
import logging
import re
import secrets
import sqlite3
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from http import HTTPStatus
from pathlib import Path
from urllib.parse import unquote

import grading

HERE = Path(__file__).resolve().parent
MAX_UPLOAD = 18 * 1024 * 1024
MAX_TOTAL_UPLOAD = 14 * 1024 * 1024  # Base64 encoding leaves room below Gemini's request limit.
MAX_JSON = 64 * 1024
SUPPORTED = {'.pdf': 'application/pdf', '.txt': 'text/plain', '.md': 'text/markdown'}
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
COURSE_ID = re.compile(r'^[a-z][a-z0-9_]{1,39}$')
MEDIA_NAME = re.compile(r'^[a-z0-9_.-]+\.(mp4|vtt)$')
# ponytail: clips/questions keep their old status, note and preview_key columns so existing course databases still
# open; every new row is 'live'. Drop the columns with a migration if the schema ever needs another change.
LIVE = 'live'
LOG = logging.getLogger(__name__)


def _media_module():
    spec = importlib.util.spec_from_file_location('clipcademy_media', HERE.parent / 'video' / 'media.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


media = _media_module()


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


class HttpError(Exception):
    def __init__(self, status, field, message, code=None):
        super().__init__(message)
        self.status, self.field, self.message, self.code = status, field, message, code


MAX_REVIEW_SECONDS = 7 * 24 * 3600
DECISIONS = ('approved', 'rejected')


def _review_seconds(value):
    """Time the teacher spent on the review page, as the browser measured it; anything implausible is dropped."""
    return value if type(value) is int and 0 <= value <= MAX_REVIEW_SECONDS else None


def _seconds_between(start, end):
    try:
        fmt = '%Y-%m-%dT%H:%M:%SZ'
        return int((datetime.strptime(end, fmt) - datetime.strptime(start, fmt)).total_seconds())
    except (TypeError, ValueError):
        return None


class AttemptCache(OrderedDict):
    """Bound course attempt idempotency data to a recent-use window."""

    def __init__(self, max_size=10_000):
        super().__init__()
        self.max_size = max_size

    def __getitem__(self, key):
        value = super().__getitem__(key)
        self.move_to_end(key)
        return value

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self.move_to_end(key)
        if len(self) > self.max_size:
            self.popitem(last=False)


def handles(path):
    return path.startswith(('/teacher/', '/courses/', '/course-media/')) or path == '/teacher'


def variant_order(variant_id):
    m = re.search(r'(\d+)$', variant_id)
    return (0 if variant_id.startswith('intro') else 1, int(m.group(1)) if m else 0, variant_id)


class CourseStore:
    """SQLite storage shared by the API and the worker thread (one connection, one lock)."""

    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock, self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS courses (course_id TEXT PRIMARY KEY, title TEXT NOT NULL,
                    join_code TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS materials (course_id TEXT NOT NULL, name TEXT NOT NULL, size INTEGER,
                    uploaded_at TEXT, PRIMARY KEY (course_id, name));
                CREATE TABLE IF NOT EXISTS jobs (job_id TEXT PRIMARY KEY, course_id TEXT NOT NULL, status TEXT NOT NULL,
                    stage TEXT, message TEXT, report TEXT, created_at TEXT NOT NULL, finished_at TEXT);
                CREATE TABLE IF NOT EXISTS clips (clip_id TEXT PRIMARY KEY, course_id TEXT NOT NULL, topic_id TEXT,
                    objective_id TEXT, objective_label TEXT, variant_id TEXT, script TEXT, record TEXT,
                    status TEXT NOT NULL, note TEXT, preview_key TEXT UNIQUE, created_at TEXT, reviewed_at TEXT);
                CREATE TABLE IF NOT EXISTS questions (question_id TEXT PRIMARY KEY, course_id TEXT NOT NULL,
                    objective_id TEXT, objective_label TEXT, data TEXT NOT NULL, status TEXT NOT NULL, note TEXT,
                    created_at TEXT, reviewed_at TEXT);
                CREATE TABLE IF NOT EXISTS drafts (course_id TEXT PRIMARY KEY, content TEXT NOT NULL,
                    preview_key TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS course_versions (course_id TEXT PRIMARY KEY, version INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS course_reviews (course_id TEXT NOT NULL, version INTEGER NOT NULL,
                    reviewer TEXT NOT NULL, checks TEXT NOT NULL, reviewed_at TEXT NOT NULL,
                    PRIMARY KEY (course_id, version));
                CREATE TABLE IF NOT EXISTS course_progress (course_id TEXT NOT NULL, version INTEGER NOT NULL,
                    session_id TEXT NOT NULL, objective_id TEXT NOT NULL, state TEXT NOT NULL,
                    updated_at TEXT NOT NULL, PRIMARY KEY (course_id, version, session_id, objective_id));
                CREATE TABLE IF NOT EXISTS review_events (review_id TEXT PRIMARY KEY, course_id TEXT NOT NULL,
                    draft_hash TEXT NOT NULL, decision TEXT NOT NULL, reviewer TEXT NOT NULL, checks TEXT NOT NULL,
                    corrections TEXT NOT NULL, reason TEXT NOT NULL, review_seconds INTEGER,
                    upload_to_decision_seconds INTEGER, version INTEGER, decided_at TEXT NOT NULL);
            """)

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def x(self, sql, args=()):
        with self.lock, self.db:
            return self.db.execute(sql, args)

    # courses
    def create_course(self, title):
        slug = re.sub(r'[^a-z0-9]+', '_', title.lower()).strip('_')[:28] or 'course'
        if not slug[0].isalpha():
            slug = 'c_' + slug
        with self.lock:
            for _ in range(20):
                course_id = f'{slug}_{secrets.token_hex(2)}'
                code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(6))
                try:
                    self.x('INSERT INTO courses VALUES (?, ?, ?, ?)', (course_id, title, code, now()))
                    return self.course(course_id)
                except sqlite3.IntegrityError:
                    continue
        raise HttpError(500, 'course', 'could not create a unique course')

    def course(self, course_id):
        rows = self.q('SELECT * FROM courses WHERE course_id = ?', (course_id,))
        return rows[0] if rows else None

    def course_by_code(self, code):
        rows = self.q('SELECT * FROM courses WHERE join_code = ?', (code.upper(),))
        return rows[0] if rows else None

    def courses(self):
        return self.q('SELECT * FROM courses ORDER BY created_at DESC, course_id')

    def add_material(self, course_id, name, size):
        self.x('INSERT OR REPLACE INTO materials VALUES (?, ?, ?, ?)', (course_id, name, size, now()))

    def materials(self, course_id):
        return self.q('SELECT name, size, uploaded_at FROM materials WHERE course_id = ? ORDER BY name', (course_id,))

    # jobs
    def create_job(self, course_id):
        with self.lock:
            busy = self.q("SELECT 1 FROM jobs WHERE course_id = ? AND status IN ('queued', 'running')", (course_id,))
            if busy:
                raise HttpError(409, 'job', 'clips are already being made for this course')
            job_id = secrets.token_hex(8)
            self.x('INSERT INTO jobs (job_id, course_id, status, stage, created_at) VALUES (?, ?, ?, ?, ?)',
                   (job_id, course_id, 'queued', 'Waiting to start', now()))
            return self.job(job_id)

    def job(self, job_id):
        rows = self.q('SELECT * FROM jobs WHERE job_id = ?', (job_id,))
        return rows[0] if rows else None

    def latest_job(self, course_id):
        rows = self.q('SELECT * FROM jobs WHERE course_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1', (course_id,))
        return rows[0] if rows else None

    def next_queued(self):
        rows = self.q("SELECT * FROM jobs WHERE status = 'queued' ORDER BY created_at, rowid LIMIT 1")
        return rows[0] if rows else None

    def update_job(self, job_id, **fields):
        if 'report' in fields and not isinstance(fields['report'], str):
            fields['report'] = json.dumps(fields['report'], ensure_ascii=False)
        sets = ', '.join(f'{k} = ?' for k in fields)
        self.x(f'UPDATE jobs SET {sets} WHERE job_id = ?', (*fields.values(), job_id))

    def fail_interrupted(self):
        self.x("UPDATE jobs SET status = 'failed', message = ?, finished_at = ? WHERE status = 'running'",
               ('The server restarted during this job. Press Generate again.', now()))

    # clips and questions
    def replace_all(self, course_id):
        self.x('DELETE FROM clips WHERE course_id = ?', (course_id,))
        self.x('DELETE FROM questions WHERE course_id = ?', (course_id,))

    def replace_content(self, course_id, questions, clips, clear_draft=False, reviewer=None, checks=None):
        """Publish a rendered set in one SQLite transaction; readers see old or new content."""
        with self.lock, self.db:
            self.db.execute('DELETE FROM clips WHERE course_id = ?', (course_id,))
            self.db.execute('DELETE FROM questions WHERE course_id = ?', (course_id,))
            for q in questions:
                qid = q['question_id']
                if self.db.execute('SELECT 1 FROM questions WHERE question_id = ?', (qid,)).fetchone():
                    qid = f'{qid}-{secrets.token_hex(3)}'
                data = {**q, 'question_id': qid}
                self.db.execute('INSERT INTO questions (question_id, course_id, objective_id, objective_label, '
                                'data, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                                (qid, course_id, q['objective_id'], q.get('objective_label', ''),
                                 json.dumps(data, ensure_ascii=False), LIVE, now()))
            for script, record, label in clips:
                self.db.execute('INSERT INTO clips (clip_id, course_id, topic_id, objective_id, objective_label, '
                                'variant_id, script, record, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                                (secrets.token_hex(8), course_id, script['topic_id'], script['objective_id'], label,
                                 script['variant_id'], json.dumps(script, ensure_ascii=False),
                                 json.dumps(record, ensure_ascii=False), LIVE, now()))
            if clear_draft:
                self.db.execute('DELETE FROM drafts WHERE course_id = ?', (course_id,))
                self.db.execute('INSERT INTO course_versions VALUES (?, 1) '
                                'ON CONFLICT(course_id) DO UPDATE SET version = version + 1', (course_id,))
                version = self.db.execute('SELECT version FROM course_versions WHERE course_id = ?', (course_id,)).fetchone()[0]
                self.db.execute('INSERT INTO course_reviews VALUES (?, ?, ?, ?, ?)',
                                (course_id, version, reviewer, json.dumps(checks), now()))
                self.db.execute('DELETE FROM course_progress WHERE course_id = ?', (course_id,))

    def course_version(self, course_id):
        rows = self.q('SELECT version FROM course_versions WHERE course_id = ?', (course_id,))
        return rows[0]['version'] if rows else 0

    def review(self, course_id):
        rows = self.q('SELECT reviewer, checks, reviewed_at, version FROM course_reviews '
                      'WHERE course_id = ? ORDER BY version DESC LIMIT 1', (course_id,))
        return {**rows[0], 'checks': json.loads(rows[0]['checks'])} if rows else None

    def progress(self, course_id, version, session_id, objective_id):
        rows = self.q('SELECT state FROM course_progress WHERE course_id = ? AND version = ? '
                      'AND session_id = ? AND objective_id = ?',
                      (course_id, version, session_id, objective_id))
        return json.loads(rows[0]['state']) if rows else {}

    def save_progress(self, course_id, version, session_id, objective_id, state):
        self.x('INSERT OR REPLACE INTO course_progress VALUES (?, ?, ?, ?, ?, ?)',
               (course_id, version, session_id, objective_id, json.dumps(state), now()))

    def set_draft(self, course_id, questions, clips):
        content = json.dumps({'questions': questions, 'clips': clips}, ensure_ascii=False)
        self.x('INSERT OR REPLACE INTO drafts VALUES (?, ?, ?, ?)',
               (course_id, content, secrets.token_urlsafe(24), now()))

    def draft(self, course_id):
        rows = self.q('SELECT content, preview_key, created_at FROM drafts WHERE course_id = ?', (course_id,))
        if not rows:
            return None
        # B3: the hash names exactly the content the teacher reviewed; approve/reject must quote it.
        draft_hash = hashlib.sha256(f"{rows[0]['created_at']}\n{rows[0]['content']}".encode()).hexdigest()
        return {**json.loads(rows[0]['content']), 'preview_key': rows[0]['preview_key'],
                'created_at': rows[0]['created_at'], 'hash': draft_hash}

    def _current_draft(self, course_id, draft_hash):
        draft = self.draft(course_id)
        if not draft:
            raise HttpError(409, 'draft', 'there is no draft to review', code='NO_DRAFT')
        if not isinstance(draft_hash, str) or not hmac.compare_digest(draft_hash, draft['hash']):
            raise HttpError(409, 'draft_hash', 'this draft changed after you opened it; reload and review the new draft',
                            code='REVIEW_STALE')
        return draft

    def _record_review(self, course_id, draft_hash, decision, reviewer, checks, corrections, reason, review_seconds,
                       version):
        first_upload = self.q('SELECT MIN(uploaded_at) AS at FROM materials WHERE course_id = ?', (course_id,))
        decided = now()
        self.db.execute('INSERT INTO review_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                        (secrets.token_hex(8), course_id, draft_hash, decision, reviewer, json.dumps(checks),
                         corrections, reason, _review_seconds(review_seconds),
                         _seconds_between(first_upload[0]['at'] if first_upload else None, decided), version, decided))

    @staticmethod
    def _reviewer(reviewer):
        if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 120:
            raise HttpError(400, 'reviewer', 'enter the name of the person who reviewed this class')
        return reviewer.strip()

    @staticmethod
    def _text(value, field, limit=2000):
        if value is None:
            return ''
        if not isinstance(value, str) or len(value) > limit:
            raise HttpError(400, field, f'must be text of at most {limit} characters')
        return value.strip()

    def publish_draft(self, course_id, reviewer, checks, draft_hash=None, corrections=None, review_seconds=None):
        reviewer = self._reviewer(reviewer)
        if not isinstance(checks, dict) or any(checks.get(item) is not True for item in ('clips', 'questions', 'sources')):
            raise HttpError(400, 'checks', 'review every clip, question, and source quote before publishing')
        corrections = self._text(corrections, 'corrections')
        with self.lock:
            draft = self._current_draft(course_id, draft_hash)
            if not draft['clips'] or not draft['questions']:
                raise HttpError(409, 'draft', 'there is no complete draft to publish')
            self.replace_content(course_id, draft['questions'], draft['clips'], clear_draft=True,
                                 reviewer=reviewer, checks=checks)
            with self.db:
                self._record_review(course_id, draft['hash'], 'approved', reviewer, checks, corrections, '',
                                    review_seconds, self.course_version(course_id))

    def reject_draft(self, course_id, reviewer, reason, draft_hash=None, corrections=None, review_seconds=None):
        """B3: discard a draft the teacher will not publish. The published class, if any, stays live."""
        reviewer = self._reviewer(reviewer)
        reason = self._text(reason, 'reason')
        if not reason:
            raise HttpError(400, 'reason', 'say why this draft is rejected, so the next draft can fix it')
        corrections = self._text(corrections, 'corrections')
        with self.lock:
            draft = self._current_draft(course_id, draft_hash)
            with self.db:
                self.db.execute('DELETE FROM drafts WHERE course_id = ?', (course_id,))
                self._record_review(course_id, draft['hash'], 'rejected', reviewer, {}, corrections, reason,
                                    review_seconds, None)

    def review_events(self, course_id, limit=10):
        rows = self.q('SELECT decision, reviewer, checks, corrections, reason, review_seconds, '
                      'upload_to_decision_seconds, version, decided_at FROM review_events WHERE course_id = ? '
                      'ORDER BY decided_at DESC, rowid DESC LIMIT ?', (course_id, limit))
        return [{**r, 'checks': json.loads(r['checks'])} for r in rows]

    def all_progress(self, course_id, version, session_id):
        rows = self.q('SELECT objective_id, state FROM course_progress WHERE course_id = ? AND version = ? '
                      'AND session_id = ?', (course_id, version, session_id))
        return {r['objective_id']: json.loads(r['state']) for r in rows}

    def clear_progress(self, course_id, version, session_id, objective_id):
        self.x('DELETE FROM course_progress WHERE course_id = ? AND version = ? AND session_id = ? AND objective_id = ?',
               (course_id, version, session_id, objective_id))

    def add_clip(self, course_id, script, record, label):
        clip_id = secrets.token_hex(8)
        self.x('INSERT INTO clips (clip_id, course_id, topic_id, objective_id, objective_label, variant_id, script, '
               'record, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
               (clip_id, course_id, script['topic_id'], script['objective_id'], label, script['variant_id'],
                json.dumps(script, ensure_ascii=False), json.dumps(record, ensure_ascii=False), LIVE, now()))
        return clip_id

    def add_question(self, course_id, q):
        qid = q['question_id']
        if self.q('SELECT 1 FROM questions WHERE question_id = ?', (qid,)):
            qid = f'{qid}-{secrets.token_hex(3)}'
        self.x('INSERT INTO questions (question_id, course_id, objective_id, objective_label, data, status, created_at) '
               'VALUES (?, ?, ?, ?, ?, ?, ?)', (qid, course_id, q['objective_id'], q.get('objective_label', ''),
                                                json.dumps({**q, 'question_id': qid}, ensure_ascii=False), LIVE, now()))

    def clips(self, course_id):
        return self.q('SELECT * FROM clips WHERE course_id = ? ORDER BY created_at, rowid', (course_id,))

    def questions(self, course_id):
        return self.q('SELECT * FROM questions WHERE course_id = ? ORDER BY created_at, rowid', (course_id,))

    def delete(self, kind, item_id, course_id):
        table, key = ('clips', 'clip_id') if kind == 'clips' else ('questions', 'question_id')
        if not self.x(f'DELETE FROM {table} WHERE {key} = ? AND course_id = ?', (item_id, course_id)).rowcount:
            raise HttpError(404, key, 'no such item')

    def clip_file(self, course_id, name, preview_key=None):
        for c in self.clips(course_id):
            record = json.loads(c['record'])
            if name in (record.get('video_file'), record.get('captions_file')):
                return True
        draft = self.draft(course_id)
        if draft and preview_key and hmac.compare_digest(preview_key, draft['preview_key']):
            return any(name in (record.get('video_file'), record.get('captions_file'))
                       for _, record, _ in draft['clips'])
        return False


def clip_view(row, teacher=True, preview_key=None):
    script, record = json.loads(row['script']), json.loads(row['record'])
    scene = script['scenes'][0]
    base = f"/course-media/{row['course_id']}/"
    out = {'clip_id': row['clip_id'], 'topic_id': row['topic_id'], 'objective_id': row['objective_id'],
           'variant_id': row['variant_id'], 'title': scene['title'], 'duration_seconds': record.get('duration_seconds'),
           'video_url': base + record['video_file'] + (f'?preview={preview_key}' if preview_key else ''),
           'captions_url': base + record['captions_file'] + (f'?preview={preview_key}' if preview_key else ''),
           'transcript': record.get('transcript', scene['narration'])}
    if teacher:
        out.update(template=scene['template'], kind=script.get('kind'), teaching_goal=script.get('teaching_goal'),
                   source_refs=script.get('source_refs', []))
    return out


def question_view(row, teacher=True):
    data = json.loads(row['data'])
    out = {'question_id': row['question_id'], 'objective_id': row['objective_id'], 'prompt': data['prompt'],
           'choices': data['choices']}
    if teacher:
        out.update(correct_choice_id=data['correct_choice_id'], feedback=data['feedback'],
                   source_refs=data.get('source_refs', []), objective_label=row['objective_label'] or '')
    return out


def _question_data(row):
    """A stored question with the US-41 fields; courses made before then have plain required questions."""
    data = json.loads(row['data'])
    data.setdefault('role', 'required')
    data.setdefault('counts_for', row['question_id'])
    data.setdefault('misconceptions', {})
    return data


def lesson(store, course_id, objective_id):
    """(packet, answer key, questions) in learning/grading.py's shapes, so a course is graded by the MVP's rules.

    Follow-up variants are named <misconception>_followup and _followup_2 (US-40). A wrong choice with no misconception
    (an older course) maps to an empty one, which grading turns into needs_review instead of a loop."""
    clips = [r for r in store.clips(course_id) if r['objective_id'] == objective_id]
    rows = [r for r in store.questions(course_id) if r['objective_id'] == objective_id]
    data = {r['question_id']: _question_data(r) for r in rows}
    required = [q for q, d in data.items() if d['role'] == 'required']
    if not clips or not required:
        return None
    misconceptions = {None: {'variant_ids': [], 'retry_question_ids': []}}
    for d in data.values():
        for m in filter(None, d['misconceptions'].values()):
            misconceptions[m] = {'variant_ids': [f'{m}_followup', f'{m}_followup_2'],
                                 'retry_question_ids': [q for q, r in data.items()
                                                        if r['role'] == 'retry' and r.get('misconception_id') == m]}
    scripts = {r['variant_id']: json.loads(r['script']) for r in clips}
    variants = {v: {'teaching_goal': '', 'source_refs': []} for m in misconceptions.values() for v in m['variant_ids']}
    variants.update({v: {'teaching_goal': s.get('teaching_goal', ''), 'source_refs': s.get('source_refs', [])}
                     for v, s in scripts.items()})
    intros = sorted((v for v in scripts if v.startswith('intro')), key=variant_order)
    packet = {'topic_id': clips[0]['topic_id'], 'objective_id': objective_id, 'required_question_ids': required,
              'misconceptions': misconceptions, 'variants': variants,
              'review_points': [scripts[v]['teaching_goal'] for v in intros if scripts[v].get('teaching_goal')]}
    key = {q: {'correct_choice_id': d['correct_choice_id'], 'counts_for': d['counts_for'] if d['counts_for'] in data else q,
               'source_refs': d.get('source_refs', []),
               'choices': {c['choice_id']: {'feedback': d['feedback'].get(c['choice_id'], ''),
                                            'misconception_id': None if c['choice_id'] == d['correct_choice_id']
                                            else d['misconceptions'].get(c['choice_id'])}
                           for c in d['choices']}}
           for q, d in data.items()}
    return packet, key, {q: {'objective_id': objective_id} for q in data}


def completeness(questions, clips):
    """B3: what a draft has per topic, and what is missing, so the teacher sees gaps before approving."""
    out = {}
    for script, record, label in clips:
        o = out.setdefault(script['objective_id'], {'objective_id': script['objective_id'], 'label': label or '',
                                                    'intro_clips': 0, 'followup_clips': [], 'required_questions': 0,
                                                    'retry_questions': 0, 'misconceptions': set(), 'problems': []})
        o['label'] = o['label'] or label or ''
        if script['variant_id'].startswith('intro'):
            o['intro_clips'] += 1
        else:
            o['followup_clips'].append(script['variant_id'])
        if not record.get('captions_file'):
            o['problems'].append(f"{script['variant_id']} has no captions")
        if not (record.get('transcript') or script['scenes'][0].get('narration')):
            o['problems'].append(f"{script['variant_id']} has no transcript")
    for q in questions:
        o = out.setdefault(q['objective_id'], {'objective_id': q['objective_id'], 'label': q.get('objective_label', ''),
                                               'intro_clips': 0, 'followup_clips': [], 'required_questions': 0,
                                               'retry_questions': 0, 'misconceptions': set(), 'problems': []})
        if q.get('role', 'required') == 'retry':
            o['retry_questions'] += 1
        else:
            o['required_questions'] += 1
        o['misconceptions'].update(m for m in (q.get('misconceptions') or {}).values() if m)
        if not q.get('source_refs'):
            o['problems'].append(f"question “{q.get('prompt', '')[:60]}” has no source reference")
    for o in out.values():
        if not o['intro_clips']:
            o['problems'].append('no intro clip')
        if not o['required_questions']:
            o['problems'].append('no required question')
        for m in sorted(o['misconceptions']):
            missing = [v for v in (f'{m}_followup', f'{m}_followup_2') if v not in o['followup_clips']]
            if missing:
                o['problems'].append(f"mistake “{m}” is missing {', '.join(missing)} (students get text feedback instead)")
        o['misconceptions'] = len(o['misconceptions'])
        o['followup_clips'] = len(o['followup_clips'])
    return list(out.values())


def topics_view(path):
    """US-47: how the notes were split into topics, from breakdown.json ([] until Gemini has returned it)."""
    try:
        breakdown = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [{'objective_id': o.get('objective_id'), 'label': o.get('label', ''),
             'excerpts_verified': bool(o.get('excerpts_verified')),
             'excerpts': [{'ref': e.get('ref'), 'text': e.get('text')} for e in o.get('source_excerpts') or []],
             'clips': [{'variant_id': c.get('variant_id'), 'teaching_goal': c.get('teaching_goal')} for c in o.get('clips') or []],
             'misconceptions': [{'misconception_id': m.get('misconception_id'), 'label': m.get('label')}
                                for m in o.get('misconceptions') or []]}
            for o in breakdown.get('objectives') or [] if isinstance(o, dict)]


BIOLOGY_CODE = 'BIO101'
VIDEO = HERE.parent / 'video'


def biology_class():
    """US-49: the MVP biology lessons as a class, from the same packets, questions and rendered clips as the study app.

    Only the topics the study app marks available. No review gate here (the study app keeps its own)."""
    topics = json.loads((HERE / 'data' / 'topics.json').read_text(encoding='utf-8'))['topics']

    def clip(topic_id, variant_id):
        # ponytail: one rendered record per clip in video/media, found by name; matching by fingerprint would break on
        # Windows checkouts (path sort order). Switch to jobs.VideoService.asset if several renders ever coexist.
        records = sorted((VIDEO / 'media').glob(f'{topic_id}.{variant_id}.*.json'))
        if not records:
            return None
        record = json.loads(records[-1].read_text(encoding='utf-8'))
        script = json.loads((VIDEO / 'scripts' / f'{topic_id}.{variant_id}.json').read_text(encoding='utf-8'))
        return {'clip_id': f'{topic_id}.{variant_id}', 'topic_id': topic_id, 'variant_id': variant_id,
                'title': script['scenes'][0].get('title', ''), 'duration_seconds': record.get('duration_seconds'),
                'video_url': '/media/' + record['video_file'], 'captions_url': '/media/' + record['captions_file'],
                'transcript': record.get('transcript', '')}

    def question(qid):
        q = grading.QUESTIONS[qid]
        return {k: q[k] for k in ('question_id', 'objective_id', 'prompt', 'choices')}

    objectives = []
    for topic in (t for t in topics if t.get('availability') == 'available'):
        for o in topic['objectives']:
            packet = grading.PACKETS[o['objective_id']]
            intros = grading.intro_variant_ids(packet)
            followups = {v: clip(topic['topic_id'], v) for v in packet['variants'] if v not in intros}
            objectives.append({'objective_id': o['objective_id'], 'topic_id': topic['topic_id'], 'label': topic['label'],
                               'clips': [c for c in (clip(topic['topic_id'], v) for v in intros) if c],
                               'followups': {v: c for v, c in followups.items() if c},
                               'questions': [question(q) for q in packet['required_question_ids']],
                               'retries': {r: question(r) for m in packet['misconceptions'].values()
                                           for r in m['retry_question_ids']}})
    return {'title': 'Biology: DNA replication and repair', 'join_code': BIOLOGY_CODE, 'objectives': objectives}


def make_courses_app(store, data_dir, teacher_token, worker=None):
    data_dir = Path(data_dir)
    courses_root = data_dir / 'courses'
    # ponytail: attempt results kept in memory only to answer a re-sent attempt the same way; lost on restart, which
    # just means a re-send after a restart is graded again. Persist them if that ever matters.
    attempts = AttemptCache()
    course_attempts = AttemptCache()
    course_attempt_lock = threading.RLock()
    failed_auth, auth_lock = {}, threading.Lock()

    def read_json(environ):
        try:
            length = int(environ.get('CONTENT_LENGTH') or 0)
        except ValueError:
            length = 0
        if length > MAX_JSON:
            raise HttpError(413, 'body', f'must be at most {MAX_JSON} bytes')
        try:
            body = json.loads(environ['wsgi.input'].read(length) or b'{}')
        except ValueError:
            raise HttpError(400, 'body', 'must be valid JSON')
        if not isinstance(body, dict):
            raise HttpError(400, 'body', 'must be a JSON object')
        return body

    def require_teacher(environ):
        if not teacher_token:
            raise HttpError(401, 'Authorization', 'teacher pages are off: set CLIPCADEMY_TEACHER_TOKEN on the server')
        given = environ.get('HTTP_AUTHORIZATION', '')
        address = environ.get('REMOTE_ADDR') or 'unknown'
        with auth_lock:
            recent = [at for at in failed_auth.get(address, []) if time.monotonic() - at < 60]
            if hmac.compare_digest(given.encode(), f'Bearer {teacher_token}'.encode()):
                failed_auth.pop(address, None)
                return
            failed_auth[address] = recent
            if len(recent) >= 5:
                raise HttpError(429, 'Authorization', 'too many sign-in attempts; try again in a minute')
            recent.append(time.monotonic())
        raise HttpError(401, 'Authorization', 'wrong or missing teacher password')

    def course_or_404(course_id):
        course = store.course(course_id) if COURSE_ID.match(course_id or '') else None
        if not course:
            raise HttpError(404, 'course_id', 'no such course')
        return course

    def upload(environ, course_id, raw_name):
        course = course_or_404(course_id)
        name = Path(unquote(raw_name).replace('\\', '/')).name
        stem, suffix = Path(name).stem, Path(name).suffix.lower()
        if suffix not in SUPPORTED:
            raise HttpError(400, 'file', 'only PDF, .txt and .md files are supported (export slides as PDF)')
        try:
            length = int(environ.get('CONTENT_LENGTH') or 0)
        except ValueError:
            length = 0
        if length > MAX_UPLOAD:
            raise HttpError(413, 'file', f'files must be at most {MAX_UPLOAD // (1024 * 1024)} MB')
        if length <= 0:
            raise HttpError(400, 'file', 'the file is empty')
        safe = (re.sub(r'[^a-z0-9_-]+', '_', stem.lower()).strip('_') or 'material')[:60] + suffix
        folder = courses_root / course['course_id'] / 'uploads'
        folder.mkdir(parents=True, exist_ok=True)
        data = environ['wsgi.input'].read(length)
        (folder / safe).write_bytes(data)
        store.add_material(course['course_id'], safe, len(data))
        return 201, {'name': safe, 'size': len(data)}

    def generate(course_id):
        course = course_or_404(course_id)
        materials = store.materials(course['course_id'])
        if not materials:
            raise HttpError(400, 'materials', 'upload at least one file first')
        if sum(item['size'] or 0 for item in materials) > MAX_TOTAL_UPLOAD:
            raise HttpError(413, 'materials', 'the combined uploads are too large; use under 14 MB total')
        job = store.create_job(course['course_id'])
        if worker is not None:
            worker.submit(job['job_id'])
        return 202, job_view(job)

    def job_view(job):
        if not job:
            return None
        out = {k: job[k] for k in ('job_id', 'status', 'stage', 'message', 'created_at', 'finished_at')}
        out['report'] = json.loads(job['report']) if job.get('report') else None
        return out

    def teacher_course(course_id):
        course = course_or_404(course_id)
        cid = course['course_id']
        draft = store.draft(cid)
        draft_out = None
        if draft:
            preview_key = draft['preview_key']
            draft_out = {'created_at': draft['created_at'], 'hash': draft['hash'],
                         'completeness': completeness(draft['questions'], draft['clips']),
                         'clips': [clip_view({'clip_id': f'draft-{i}', 'course_id': cid, 'topic_id': script['topic_id'],
                                              'objective_id': script['objective_id'], 'objective_label': label,
                                              'variant_id': script['variant_id'], 'script': json.dumps(script),
                                              'record': json.dumps(record)}, preview_key=preview_key)
                                   for i, (script, record, label) in enumerate(draft['clips'])],
                         'questions': [question_view({'question_id': q['question_id'], 'objective_id': q['objective_id'],
                                                       'objective_label': q.get('objective_label', ''),
                                                       'data': json.dumps(q)}) for q in draft['questions']]}
        return 200, {'course': course, 'share_path': f"/class.html#{course['join_code']}",
                     'draft': draft_out, 'review': store.review(cid), 'review_events': store.review_events(cid),
                     'materials': store.materials(cid), 'job': job_view(store.latest_job(cid)),
                     'topics': topics_view(courses_root / cid / 'breakdown.json'),
                     'clips': [clip_view(r) for r in store.clips(cid)],
                     'questions': [question_view(r) for r in store.questions(cid)]}

    def student_course(code):
        if (code or '').upper() == BIOLOGY_CODE:
            return 200, biology_class()
        course = store.course_by_code(code or '')
        if not course:
            raise HttpError(404, 'code', 'no class with that code')
        cid = course['course_id']
        if not store.clips(cid):
            raise HttpError(409, 'course', 'this class is not ready yet; ask your teacher to publish it')
        objectives = {}
        for row in store.clips(cid):
            obj = objectives.setdefault(row['objective_id'], {'objective_id': row['objective_id'], 'topic_id': row['topic_id'],
                                                              'label': row['objective_label'] or row['objective_id'],
                                                              'clips': [], 'followups': {}, 'questions': [], 'retries': {}})
            view = clip_view(row, teacher=False)
            if row['variant_id'].startswith('intro'):
                obj['clips'].append(view)
            else:
                obj['followups'][row['variant_id']] = view
        for row in store.questions(cid):
            if row['objective_id'] in objectives:
                obj = objectives[row['objective_id']]
                if _question_data(row)['role'] == 'retry':
                    obj['retries'][row['question_id']] = question_view(row, teacher=False)
                else:
                    obj['questions'].append(question_view(row, teacher=False))
        for obj in objectives.values():
            obj['clips'].sort(key=lambda c: variant_order(c['variant_id']))
        return 200, {'title': course['title'], 'join_code': course['join_code'],
                     'version': store.course_version(cid), 'objectives': list(objectives.values())}

    def attempt(environ, code):
        """US-42: POST /attempts as in the MVP (Member2_SPEC), for a course's objective."""
        if (code or '').upper() == BIOLOGY_CODE:  # US-49: the biology answer key and packets, grading's defaults
            try:
                return 200, grading.grade(read_json(environ), attempts)
            except grading.GradingError as e:
                raise HttpError(e.status, e.field, e.message)
        course = store.course_by_code(code or '')
        if not course:
            raise HttpError(404, 'code', 'no class with that code')
        if not store.clips(course['course_id']):
            raise HttpError(409, 'course', 'this class is not ready yet; ask your teacher to publish it')
        body = read_json(environ)
        if body.get('version') != store.course_version(course['course_id']):
            raise HttpError(409, 'course_version', 'this class was updated; reload it to start the new version')
        if not isinstance(body.get('confidence'), str) or body['confidence'] not in {'sure', 'unsure', 'guessed'}:
            raise HttpError(400, 'confidence', 'must be sure, unsure, or guessed')
        session_id = body.get('session_id')
        if not grading.is_uuid(session_id):
            raise HttpError(400, 'session_id', 'must be a UUID for this browser session')
        found = lesson(store, course['course_id'], str(body.get('objective_id') or ''))
        if not found:
            raise HttpError(400, 'objective_id', 'unknown objective in this class')
        packet, key, questions = found
        with course_attempt_lock:
            attempt_id = body.get('attempt_id')
            if grading.is_uuid(attempt_id) and attempt_id in course_attempts:
                seen_body, result = course_attempts[attempt_id]
                if seen_body != body:
                    raise HttpError(409, 'attempt_id', 'already used for a different submission')
                return 200, copy.deepcopy(result)
            state = store.progress(course['course_id'], body['version'], session_id, packet['objective_id'])
            try:
                result = grading.grade({**body, 'remediation_state': state}, {},
                                       {packet['objective_id']: packet}, key, questions)
            except grading.GradingError as e:
                raise HttpError(e.status, e.field, e.message)
            store.save_progress(course['course_id'], body['version'], session_id, packet['objective_id'],
                                result['remediation_state'])
            course_attempts[attempt_id] = (copy.deepcopy(body), copy.deepcopy(result))
        return 200, result

    def student_session(environ, code):
        """The published course and this browser's session, for the progress snapshot and restart routes."""
        course = store.course_by_code(code or '')
        if not course:
            raise HttpError(404, 'code', 'no class with that code')
        body = read_json(environ)
        if body.get('version') != store.course_version(course['course_id']):
            raise HttpError(409, 'course_version', 'this class was updated; reload it to start the new version')
        if not grading.is_uuid(body.get('session_id')):
            raise HttpError(400, 'session_id', 'must be a UUID for this browser session')
        return course, body

    def progress_snapshot(environ, code):
        """B1: the server's grading state for each topic, so a refresh or a second tab resumes where grading is."""
        course, body = student_session(environ, code)
        return 200, {'version': body['version'],
                     'objectives': store.all_progress(course['course_id'], body['version'], body['session_id'])}

    def restart(environ, code):
        """B1: start one topic again for this session (after Complete or Needs review), on the server too."""
        course, body = student_session(environ, code)
        objective_id = str(body.get('objective_id') or '')
        if not lesson(store, course['course_id'], objective_id):
            raise HttpError(400, 'objective_id', 'unknown objective in this class')
        store.clear_progress(course['course_id'], body['version'], body['session_id'], objective_id)
        return 200, {'objective_id': objective_id, 'remediation_state': {}}

    def serve_media(environ, start_response, path):
        parts = path.split('/')
        if len(parts) == 4 and COURSE_ID.match(parts[2]) and MEDIA_NAME.match(parts[3]) \
                 and store.clip_file(parts[2], parts[3],
                                     environ.get('HTTP_X_PREVIEW') or
                                     next((v.split('=', 1)[1] for v in environ.get('QUERY_STRING', '').split('&')
                                           if v.startswith('preview=')), None)):
            return media.serve({**environ, 'PATH_INFO': '/media/' + parts[3]}, start_response,
                               courses_root / parts[2] / 'media')
        start_response('404 Not Found', [('Content-Type', 'text/plain')])
        return [b'not found']

    def route(method, path, environ):
        parts = [p for p in path.split('/') if p]
        if parts[:1] == ['teacher']:
            require_teacher(environ)
            rest = parts[1:]
            if rest == ['courses'] and method == 'GET':
                return 200, {'courses': store.courses()}
            if rest == ['courses'] and method == 'POST':
                title = str(read_json(environ).get('title') or '').strip()
                if not title:
                    raise HttpError(400, 'title', 'give the course a title')
                return 201, store.create_course(title[:120])
            if len(rest) == 2 and rest[0] == 'courses' and method == 'GET':
                return teacher_course(rest[1])
            if len(rest) == 4 and rest[0] == 'courses' and rest[2] == 'materials' and method == 'PUT':
                return upload(environ, rest[1], rest[3])
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'generate' and method == 'POST':
                return generate(rest[1])
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'publish' and method == 'POST':
                course_or_404(rest[1])
                body = read_json(environ)
                store.publish_draft(rest[1], body.get('reviewer'), body.get('checks'), body.get('draft_hash'),
                                    body.get('corrections'), body.get('review_seconds'))
                return teacher_course(rest[1])
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'reject' and method == 'POST':
                course_or_404(rest[1])
                body = read_json(environ)
                store.reject_draft(rest[1], body.get('reviewer'), body.get('reason'), body.get('draft_hash'),
                                   body.get('corrections'), body.get('review_seconds'))
                return teacher_course(rest[1])
            if len(rest) == 4 and rest[0] == 'courses' and rest[2] in ('clips', 'questions') and method == 'DELETE':
                course_or_404(rest[1])
                store.delete(rest[2], rest[3], rest[1])
                return 200, {'deleted': rest[3]}
        elif parts[:1] == ['courses']:
            if len(parts) == 2 and method == 'GET':
                return student_course(parts[1])
            if len(parts) == 3 and parts[2] == 'attempts' and method == 'POST':
                return attempt(environ, parts[1])
            if len(parts) == 3 and parts[2] == 'progress' and method == 'POST':
                return progress_snapshot(environ, parts[1])
            if len(parts) == 3 and parts[2] == 'restart' and method == 'POST':
                return restart(environ, parts[1])
        raise HttpError(404, 'path', f'no endpoint at {method} {path}')

    def application(environ, start_response):
        method, path = environ['REQUEST_METHOD'], environ.get('PATH_INFO', '/')
        if path.startswith('/course-media/'):
            if method not in ('GET', 'HEAD') or '..' in path:
                start_response('404 Not Found', [('Content-Type', 'text/plain')])
                return [b'not found']
            return serve_media(environ, start_response, path)
        try:
            status, body = route(method, path, environ)
        except HttpError as e:
            status, body = e.status, {'error': {'field': e.field, 'message': e.message,
                                                **({'code': e.code} if e.code else {})}}
        except Exception:
            LOG.exception('course_request_failed method=%s path=%s', method, path)
            status, body = 500, {'error': {'field': 'server', 'message': 'the server could not finish this request'}}
        payload = json.dumps(body, ensure_ascii=False).encode()
        start_response(f'{status} {HTTPStatus(status).phrase}',
                       [('Content-Type', 'application/json; charset=utf-8'), ('Content-Length', str(len(payload))),
                        ('Cache-Control', 'no-store')])
        return [payload]

    return application
