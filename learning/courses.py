"""The course platform API: teachers create courses and review drafts before publishing.

Teacher routes need `Authorization: Bearer <CLIPCADEMY_TEACHER_TOKEN>`. Everything lives in one
SQLite file and one folder per course under the data directory (a mounted disk in production).
"""
import hmac
import copy
import hashlib
import importlib.util
import json
import logging
import re
import secrets
import shutil
import sqlite3
import threading
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from pathlib import Path
from urllib.parse import unquote

import grading

HERE = Path(__file__).resolve().parent
MAX_UPLOAD = 18 * 1024 * 1024
MAX_TOTAL_UPLOAD = 24 * 1024 * 1024
MAX_UPLOAD_COUNT = 2
MAX_PDF_PAGES = 100
MAX_PROVIDER_REQUEST_BYTES = 18 * 1024 * 1024
MAX_JSON = 64 * 1024
SUPPORTED = {'.pdf': 'application/pdf', '.txt': 'text/plain', '.md': 'text/markdown'}
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
COURSE_ID = re.compile(r'^[a-z][a-z0-9_]{1,39}$')
MEDIA_NAME = re.compile(r'^[a-z0-9_.-]+\.(mp4|vtt)$')
MEDIA_VERSION_ID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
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


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


class HttpError(Exception):
    def __init__(self, status, field, message, code=None, details=None):
        super().__init__(message)
        self.status, self.field, self.message, self.code, self.details = status, field, message, code, details or {}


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


MAX_REVIEW_SECONDS = 7 * 24 * 3600


def _review_seconds(value):
    """B3: time on the review page as the browser measured it; anything implausible is dropped."""
    return value if type(value) is int and 0 <= value <= MAX_REVIEW_SECONDS else None


def _review_text(value, field, limit=2000):
    if value is None:
        return ''
    if not isinstance(value, str) or len(value) > limit:
        raise HttpError(400, field, f'must be text of at most {limit} characters')
    return value.strip()


def handles(path):
    return path.startswith(('/teacher/', '/courses/', '/course-media/')) or path == '/teacher'


def variant_order(variant_id):
    m = re.search(r'(\d+)$', variant_id)
    return (0 if variant_id.startswith('intro') else 1, int(m.group(1)) if m else 0, variant_id)


class CourseStore:
    """SQLite storage shared by the API and the worker thread (one connection, one lock)."""

    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.data_dir = Path(path).parent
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
                    stage TEXT, message TEXT, report TEXT, created_at TEXT NOT NULL, finished_at TEXT, error_code TEXT,
                    version INTEGER NOT NULL DEFAULT 0, version_id TEXT, metadata_json TEXT);
                CREATE TABLE IF NOT EXISTS clips (clip_id TEXT PRIMARY KEY, course_id TEXT NOT NULL, topic_id TEXT,
                    objective_id TEXT, objective_label TEXT, variant_id TEXT, script TEXT, record TEXT,
                    status TEXT NOT NULL, note TEXT, preview_key TEXT UNIQUE, created_at TEXT, reviewed_at TEXT,
                    version INTEGER NOT NULL DEFAULT 0, version_id TEXT);
                CREATE TABLE IF NOT EXISTS questions (question_id TEXT PRIMARY KEY, course_id TEXT NOT NULL,
                    objective_id TEXT, objective_label TEXT, data TEXT NOT NULL, status TEXT NOT NULL, note TEXT,
                    created_at TEXT, reviewed_at TEXT, version INTEGER NOT NULL DEFAULT 0, version_id TEXT);
                CREATE TABLE IF NOT EXISTS drafts (course_id TEXT PRIMARY KEY, content TEXT NOT NULL,
                    preview_key TEXT NOT NULL, created_at TEXT NOT NULL, manifest_hash TEXT,
                    version INTEGER NOT NULL DEFAULT 0, version_id TEXT, metadata_json TEXT);
                CREATE TABLE IF NOT EXISTS course_versions (course_id TEXT PRIMARY KEY, version INTEGER NOT NULL,
                    version_id TEXT);
                CREATE TABLE IF NOT EXISTS course_reviews (course_id TEXT NOT NULL, version INTEGER NOT NULL,
                    reviewer TEXT NOT NULL, checks TEXT NOT NULL, reviewed_at TEXT NOT NULL,
                    version_id TEXT, decision TEXT NOT NULL DEFAULT 'approved', reason TEXT, manifest_hash TEXT,
                    PRIMARY KEY (course_id, version));
                CREATE TABLE IF NOT EXISTS course_progress (course_id TEXT NOT NULL, version INTEGER NOT NULL,
                    session_id TEXT NOT NULL, objective_id TEXT NOT NULL, state TEXT NOT NULL,
                    updated_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
                    version_id TEXT,
                    PRIMARY KEY (course_id, version, session_id, objective_id));
                CREATE TABLE IF NOT EXISTS course_attempts (attempt_id TEXT PRIMARY KEY, course_id TEXT NOT NULL,
                    version INTEGER NOT NULL, session_id TEXT NOT NULL, objective_id TEXT NOT NULL,
                    request TEXT NOT NULL, result TEXT NOT NULL, created_at TEXT NOT NULL, version_id TEXT);
                CREATE TABLE IF NOT EXISTS course_sessions (session_id TEXT PRIMARY KEY, course_id TEXT NOT NULL,
                    version INTEGER NOT NULL, token_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL, expires_at TEXT NOT NULL, version_id TEXT);
                CREATE TABLE IF NOT EXISTS course_version_records (version_id TEXT PRIMARY KEY, course_id TEXT NOT NULL,
                    version INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN
                    ('draft','generating','ready_for_review','approved','rejected','failed','superseded')),
                    manifest_hash TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata_json TEXT);
                CREATE TABLE IF NOT EXISTS eval_runs (eval_run_id TEXT PRIMARY KEY, model_id TEXT NOT NULL,
                    prompt_version TEXT NOT NULL, eval_set_version TEXT NOT NULL, seeded_error_catch_rate REAL NOT NULL,
                    golden_pass_rate REAL NOT NULL, result_json TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS release_records (release_id TEXT PRIMARY KEY, commit_sha TEXT, build_id TEXT,
                    migration_version TEXT, model_id TEXT, prompt_version TEXT, eval_result_json TEXT,
                    test_manifest_json TEXT, deployed_at TEXT, smoke_result_json TEXT);
                CREATE TABLE IF NOT EXISTS course_join_events (event_id INTEGER PRIMARY KEY, client_key TEXT NOT NULL,
                    course_id TEXT, event_type TEXT NOT NULL, occurred_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS teacher_sessions (token_hash TEXT PRIMARY KEY, csrf_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL, expires_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS course_join_events_client_time
                    ON course_join_events(client_key, event_type, occurred_at);
                CREATE INDEX IF NOT EXISTS course_join_events_course_time
                    ON course_join_events(course_id, event_type, occurred_at);
            """)
            progress_columns = {row['name'] for row in self.db.execute('PRAGMA table_info(course_progress)')}
            if 'revision' not in progress_columns:
                self.db.execute('ALTER TABLE course_progress ADD COLUMN revision INTEGER NOT NULL DEFAULT 0')
            for table in ('clips', 'questions'):
                columns = {row['name'] for row in self.db.execute(f'PRAGMA table_info({table})')}
                if 'version' not in columns:
                    self.db.execute(f'ALTER TABLE {table} ADD COLUMN version INTEGER NOT NULL DEFAULT 0')
            draft_columns = {row['name'] for row in self.db.execute('PRAGMA table_info(drafts)')}
            if 'manifest_hash' not in draft_columns:
                self.db.execute('ALTER TABLE drafts ADD COLUMN manifest_hash TEXT')
            for table, column in (('jobs', 'version INTEGER NOT NULL DEFAULT 0'), ('jobs', 'version_id TEXT'),
                                  ('jobs', 'error_code TEXT'),
                                  ('jobs', 'metadata_json TEXT'),
                                  ('clips', 'version INTEGER NOT NULL DEFAULT 0'), ('clips', 'version_id TEXT'),
                                  ('questions', 'version INTEGER NOT NULL DEFAULT 0'), ('questions', 'version_id TEXT'),
                                  ('drafts', 'manifest_hash TEXT'), ('drafts', 'version INTEGER NOT NULL DEFAULT 0'),
                                  ('drafts', 'version_id TEXT'), ('drafts', 'metadata_json TEXT'),
                                  ('course_versions', 'version_id TEXT'),
                                  ('course_version_records', 'metadata_json TEXT'),
                                  ('course_reviews', 'version_id TEXT'), ('course_reviews', "decision TEXT NOT NULL DEFAULT 'approved'"),
                                  ('course_reviews', 'reason TEXT'), ('course_reviews', 'manifest_hash TEXT'),
                                  ('course_reviews', 'corrections TEXT'), ('course_reviews', 'review_seconds INTEGER'),
                                  ('course_reviews', 'upload_to_decision_seconds INTEGER'),
                                  ('course_progress', 'version_id TEXT'),
                                  ('course_attempts', 'version_id TEXT'), ('course_sessions', 'version_id TEXT')):
                table_name = table
                columns = {row['name'] for row in self.db.execute(f'PRAGMA table_info({table_name})')}
                name = column.split()[0]
                if name not in columns:
                    self.db.execute(f'ALTER TABLE {table_name} ADD COLUMN {column}')

            # Beta content predates publication/version IDs. Preserve it as an explicit,
            # inactive draft so no pre-review material can become student-visible.
            legacy_courses = self.db.execute(
                'SELECT DISTINCT course_id FROM clips WHERE version_id IS NULL AND version = 0 '
                'UNION SELECT DISTINCT course_id FROM questions WHERE version_id IS NULL AND version = 0'
            ).fetchall()
            for (course_id,) in legacy_courses:
                version_id = str(uuid.uuid4())
                stamp = now()
                self.db.execute('INSERT OR IGNORE INTO course_version_records '
                                '(version_id, course_id, version, state, created_at, updated_at) '
                                'VALUES (?, ?, 0, ?, ?, ?)',
                                (version_id, course_id, 'draft', stamp, stamp))
                self.db.execute('UPDATE clips SET version_id = ? WHERE course_id = ? AND version = 0 '
                                'AND version_id IS NULL', (version_id, course_id))
                self.db.execute('UPDATE questions SET version_id = ? WHERE course_id = ? AND version = 0 '
                                'AND version_id IS NULL', (version_id, course_id))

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
    def create_job(self, course_id, metadata=None):
        with self.lock:
            busy = self.q("SELECT 1 FROM jobs WHERE course_id = ? AND status IN ('queued', 'running')", (course_id,))
            if busy:
                raise HttpError(409, 'job', 'clips are already being made for this course')
            job_id = secrets.token_hex(8)
            previous = self.db.execute('SELECT COALESCE(MAX(version), 0) FROM course_version_records '
                                       'WHERE course_id = ?', (course_id,)).fetchone()[0]
            version = max(self.course_version(course_id), previous) + 1
            version_id = str(uuid.uuid4())
            created = now()
            with self.db:
                self.db.execute('INSERT INTO course_version_records '
                                '(version_id, course_id, version, state, created_at, updated_at, metadata_json) '
                                'VALUES (?, ?, ?, ?, ?, ?, ?)',
                                (version_id, course_id, version, 'generating', created, created,
                                 json.dumps(metadata or {}, ensure_ascii=False)))
                self.db.execute('INSERT INTO jobs '
                                '(job_id, course_id, status, stage, created_at, version, version_id, metadata_json) '
                                'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                                (job_id, course_id, 'queued', 'Waiting to start', created, version, version_id,
                                 json.dumps(metadata or {}, ensure_ascii=False)))
            return self.job(job_id)

    def version_record(self, version_id):
        rows = self.q('SELECT * FROM course_version_records WHERE version_id = ?', (version_id,))
        return rows[0] if rows else None

    def transition_version(self, version_id, state, manifest_hash=None):
        allowed = {'draft': {'generating', 'failed'}, 'generating': {'ready_for_review', 'failed'},
                   'ready_for_review': {'approved', 'rejected', 'failed'}, 'approved': {'superseded'},
                   'rejected': set(), 'failed': set(), 'superseded': set()}
        with self.lock, self.db:
            row = self.db.execute('SELECT state FROM course_version_records WHERE version_id = ?',
                                  (version_id,)).fetchone()
            if not row or state not in allowed.get(row['state'], set()):
                raise HttpError(409, 'version_state', 'course version state transition is not allowed',
                                code='VERSION_STATE_CONFLICT')
            self.db.execute('UPDATE course_version_records SET state = ?, manifest_hash = COALESCE(?, manifest_hash), '
                            'updated_at = ? WHERE version_id = ?', (state, manifest_hash, now(), version_id))

    def cleanup_superseded_versions(self, at=None):
        """Delete superseded versions after 30 days, retaining anything a live session pins."""
        current = at or datetime.now(timezone.utc)
        cutoff = (current - timedelta(days=30)).strftime('%Y-%m-%dT%H:%M:%SZ')
        current_text = current.strftime('%Y-%m-%dT%H:%M:%SZ')
        removed = []
        with self.lock:
            candidates = self.db.execute(
                "SELECT version_id, course_id FROM course_version_records r "
                "WHERE state = 'superseded' AND updated_at <= ? "
                "AND NOT EXISTS (SELECT 1 FROM course_sessions s WHERE s.version_id = r.version_id "
                "AND s.expires_at > ?)", (cutoff, current_text)).fetchall()
            for candidate in candidates:
                version_id, course_id = candidate['version_id'], candidate['course_id']
                self.db.execute('BEGIN IMMEDIATE')
                try:
                    live = self.db.execute('SELECT 1 FROM course_sessions WHERE version_id = ? '
                                            'AND expires_at > ? LIMIT 1', (version_id, current_text)).fetchone()
                    if live:
                        self.db.rollback()
                        LOG.info('version_cleanup_skipped course=%s version=%s reason=live_session', course_id, version_id)
                        continue
                    for table in ('course_attempts', 'course_progress', 'course_reviews', 'jobs', 'clips', 'questions'):
                        self.db.execute(f'DELETE FROM {table} WHERE version_id = ?', (version_id,))
                    self.db.execute('DELETE FROM course_sessions WHERE version_id = ?', (version_id,))
                    self.db.execute('DELETE FROM course_version_records WHERE version_id = ? AND state = ?',
                                    (version_id, 'superseded'))
                    self.db.commit()
                except Exception:
                    self.db.rollback()
                    raise
                media_dir = self.data_dir / 'courses' / course_id / 'media' / version_id
                media_root = (self.data_dir / 'courses' / course_id / 'media').resolve()
                resolved = media_dir.resolve()
                if resolved.parent == media_root and resolved.exists():
                    shutil.rmtree(resolved)
                versions_root = (self.data_dir / 'courses' / course_id / 'versions').resolve()
                version_dir = (versions_root / version_id).resolve()
                if version_dir.parent == versions_root and version_dir.exists():
                    shutil.rmtree(version_dir)
                LOG.info('version_cleanup_deleted course=%s version=%s', course_id, version_id)
                removed.append(version_id)
        return removed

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
        interrupted = self.q("SELECT version_id FROM jobs WHERE status = 'running' AND version_id IS NOT NULL")
        self.x("UPDATE jobs SET status = 'failed', message = ?, finished_at = ? WHERE status = 'running'",
               ('The server restarted during this job. Press Generate again.', now()))
        for job in interrupted:
            self.transition_version(job['version_id'], 'failed')

    # clips and questions
    def replace_all(self, course_id):
        self.x('DELETE FROM clips WHERE course_id = ?', (course_id,))
        self.x('DELETE FROM questions WHERE course_id = ?', (course_id,))

    def replace_content(self, course_id, questions, clips, clear_draft=False, reviewer=None, checks=None,
                        version=None, version_id=None, manifest_hash=None, corrections='', review_seconds=None):
        """Publish a rendered set into its own version in one SQLite transaction."""
        with self.lock, self.db:
            current = self.db.execute('SELECT version, version_id FROM course_versions WHERE course_id = ?',
                                       (course_id,)).fetchone()
            version = version if version is not None else (current[0] if current else 0) + (1 if clear_draft else 0)
            version_id = version_id or f'{course_id}:v{version}'
            for q in questions:
                qid = q['question_id']
                if self.db.execute('SELECT 1 FROM questions WHERE question_id = ?', (qid,)).fetchone():
                    qid = f'{qid}-{secrets.token_hex(3)}'
                data = {**q, 'question_id': qid}
                self.db.execute('INSERT INTO questions (question_id, course_id, objective_id, objective_label, '
                                'data, status, created_at, version, version_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                                (qid, course_id, q['objective_id'], q.get('objective_label', ''),
                                 json.dumps(data, ensure_ascii=False), LIVE, now(), version, version_id))
            for script, record, label in clips:
                self.db.execute('INSERT INTO clips (clip_id, course_id, topic_id, objective_id, objective_label, '
                                'variant_id, script, record, status, created_at, version, version_id) '
                                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                                (secrets.token_hex(8), course_id, script['topic_id'], script['objective_id'], label,
                                 script['variant_id'], json.dumps(script, ensure_ascii=False),
                                 json.dumps(record, ensure_ascii=False), LIVE, now(), version, version_id))
            if clear_draft:
                self.db.execute('DELETE FROM drafts WHERE course_id = ?', (course_id,))
                previous_id = current['version_id'] if current and current['version_id'] else None
                if previous_id:
                    old = self.db.execute('SELECT state FROM course_version_records WHERE version_id = ?',
                                          (previous_id,)).fetchone()
                    if old and old['state'] == 'approved':
                        self.db.execute('UPDATE course_version_records SET state = ?, updated_at = ? '
                                        'WHERE version_id = ?', ('superseded', now(), previous_id))
                new = self.db.execute('SELECT state FROM course_version_records WHERE version_id = ?',
                                      (version_id,)).fetchone()
                if not new or new['state'] != 'ready_for_review':
                    raise HttpError(409, 'version_state', 'only a complete version ready for review can be approved',
                                    code='VERSION_STATE_CONFLICT')
                self.db.execute('UPDATE course_version_records SET state = ?, manifest_hash = ?, updated_at = ? '
                                'WHERE version_id = ?', ('approved', manifest_hash, now(), version_id))
                self.db.execute('INSERT INTO course_versions (course_id, version, version_id) VALUES (?, ?, ?) '
                                'ON CONFLICT(course_id) DO UPDATE SET version = excluded.version, '
                                'version_id = excluded.version_id', (course_id, version, version_id))
                decided = now()
                self.db.execute('INSERT INTO course_reviews (course_id, version, reviewer, checks, reviewed_at, '
                                'version_id, decision, manifest_hash, corrections, review_seconds, '
                                'upload_to_decision_seconds) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                                (course_id, version, reviewer, json.dumps(checks), decided, version_id, 'approved',
                                 manifest_hash, corrections, _review_seconds(review_seconds),
                                 self._upload_to_decision(course_id, decided)))

    def course_version(self, course_id):
        rows = self.q('SELECT version FROM course_versions WHERE course_id = ?', (course_id,))
        return rows[0]['version'] if rows else 0

    def active_version_id(self, course_id):
        rows = self.q('SELECT version_id FROM course_versions WHERE course_id = ?', (course_id,))
        return rows[0]['version_id'] if rows else None

    def review(self, course_id):
        rows = self.q('SELECT reviewer, checks, reviewed_at, version, version_id, decision, reason, manifest_hash '
                      'FROM course_reviews '
                      'WHERE course_id = ? ORDER BY version DESC LIMIT 1', (course_id,))
        return {**rows[0], 'checks': json.loads(rows[0]['checks'])} if rows else None

    def _upload_to_decision(self, course_id, decided):
        """B3: seconds from the course's first upload to this review decision (None if unknown)."""
        row = self.db.execute('SELECT MIN(uploaded_at) FROM materials WHERE course_id = ?', (course_id,)).fetchone()
        try:
            fmt = '%Y-%m-%dT%H:%M:%SZ'
            return int((datetime.strptime(decided, fmt) - datetime.strptime(row[0], fmt)).total_seconds())
        except (TypeError, ValueError):
            return None

    def review_events(self, course_id, limit=10):
        """B3: every approve/reject decision for the course, newest first, with the review effort recorded."""
        rows = self.q('SELECT decision, reviewer, checks, corrections, reason, review_seconds, '
                      'upload_to_decision_seconds, version, version_id, reviewed_at AS decided_at FROM course_reviews '
                      'WHERE course_id = ? ORDER BY reviewed_at DESC, rowid DESC LIMIT ?', (course_id, limit))
        return [{**r, 'checks': json.loads(r['checks'] or '{}'), 'corrections': r['corrections'] or '',
                 'reason': r['reason'] or ''} for r in rows]

    def reject_draft(self, course_id, reviewer, reason, if_match, corrections=None, review_seconds=None):
        if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 120:
            raise HttpError(400, 'reviewer', 'enter the name of the person who reviewed this class')
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 1000:
            raise HttpError(400, 'reason', 'give a rejection reason of at most 1000 characters')
        corrections = _review_text(corrections, 'corrections')
        with self.lock, self.db:
            draft = self.draft(course_id)
            if not draft:
                raise HttpError(409, 'draft', 'there is no draft to reject')
            content = json.dumps({'questions': draft['questions'], 'clips': draft['clips']}, ensure_ascii=False)
            manifest_hash = hashlib.sha256(json.dumps({'content': json.loads(content), 'metadata': draft['metadata']},
                                                       ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
            if not isinstance(if_match, str) or not hmac.compare_digest(if_match.strip('"'), manifest_hash) \
                    or not hmac.compare_digest(draft['manifest_hash'] or '', manifest_hash):
                raise HttpError(409, 'review', 'the draft changed after this review page opened; review it again',
                                code='REVIEW_STALE')
            version = self.db.execute('SELECT state FROM course_version_records WHERE version_id = ?',
                                      (draft['version_id'],)).fetchone()
            if not version or version['state'] != 'ready_for_review':
                raise HttpError(409, 'version_state', 'only a draft ready for review can be rejected',
                                code='VERSION_STATE_CONFLICT')
            self.db.execute('UPDATE course_version_records SET state = ?, updated_at = ? WHERE version_id = ?',
                            ('rejected', now(), draft['version_id']))
            decided = now()
            self.db.execute('INSERT INTO course_reviews (course_id, version, reviewer, checks, reviewed_at, version_id, '
                            'decision, reason, manifest_hash, corrections, review_seconds, upload_to_decision_seconds) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                            (course_id, draft['version'], reviewer.strip(), json.dumps({}), decided, draft['version_id'],
                             'rejected', reason.strip(), draft['manifest_hash'], corrections,
                             _review_seconds(review_seconds), self._upload_to_decision(course_id, decided)))
            self.db.execute('DELETE FROM drafts WHERE course_id = ? AND version_id = ?',
                            (course_id, draft['version_id']))

    def progress(self, course_id, version, session_id, objective_id):
        rows = self.q('SELECT state FROM course_progress WHERE course_id = ? AND version = ? '
                      'AND session_id = ? AND objective_id = ?',
                      (course_id, version, session_id, objective_id))
        return json.loads(rows[0]['state']) if rows else {}

    def progress_snapshot(self, course_id, version, session_id, objective_id):
        rows = self.q('SELECT state, revision, version_id FROM course_progress WHERE course_id = ? AND version = ? '
                      'AND session_id = ? AND objective_id = ?',
                      (course_id, version, session_id, objective_id))
        if not rows:
            return {'revision': 0, 'remediation_state': {}}
        return {'revision': rows[0]['revision'], 'remediation_state': json.loads(rows[0]['state']),
                'version_id': rows[0]['version_id']}

    def session_progress(self, course_id, version, session_id):
        """B1: every topic's server-held grading state and revision for one session."""
        rows = self.q('SELECT objective_id, state, revision FROM course_progress WHERE course_id = ? AND version = ? '
                      'AND session_id = ?', (course_id, version, session_id))
        return {r['objective_id']: {'revision': r['revision'], 'remediation_state': json.loads(r['state'])}
                for r in rows}

    def restart_progress(self, course_id, version, version_id, session_id, objective_id):
        """B1: start one topic again. The revision moves on, so another tab's stale answer gets a conflict."""
        with self.lock, self.db:
            row = self.db.execute('SELECT revision FROM course_progress WHERE course_id = ? AND version = ? '
                                  'AND session_id = ? AND objective_id = ?',
                                  (course_id, version, session_id, objective_id)).fetchone()
            revision = (row[0] if row else 0) + 1
            self.db.execute('INSERT INTO course_progress '
                            '(course_id, version, session_id, objective_id, state, updated_at, revision, version_id) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(course_id, version, session_id, objective_id) '
                            'DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at, '
                            'revision = excluded.revision', (course_id, version, session_id, objective_id, '{}', now(),
                                                             revision, version_id))
        return revision

    def save_progress(self, course_id, version, session_id, objective_id, state):
        self.x('INSERT INTO course_progress '
               '(course_id, version, session_id, objective_id, state, updated_at, revision) '
               'VALUES (?, ?, ?, ?, ?, ?, 0) ON CONFLICT(course_id, version, session_id, objective_id) '
               'DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at',
               (course_id, version, session_id, objective_id, json.dumps(state), now()))

    def course_attempt(self, attempt_id):
        rows = self.q('SELECT request, result FROM course_attempts WHERE attempt_id = ?', (attempt_id,))
        if not rows:
            return None
        return json.loads(rows[0]['request']), json.loads(rows[0]['result'])

    def record_course_join_attempt(self, client_key):
        occurred = time.time()
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                self.db.execute('DELETE FROM course_join_events WHERE occurred_at < ?', (occurred - 86400,))
                count = self.db.execute('SELECT COUNT(*) FROM course_join_events WHERE client_key = ? '
                                         'AND event_type = ? AND occurred_at >= ?',
                                         (client_key, 'attempt', occurred - 600)).fetchone()[0]
                if count >= 20:
                    raise HttpError(429, 'join_limit', 'too many class join attempts; wait before trying again',
                                    code='JOIN_RATE_LIMIT')
                self.db.execute('INSERT INTO course_join_events (client_key, event_type, occurred_at) '
                                'VALUES (?, ?, ?)', (client_key, 'attempt', occurred))
                self.db.commit()
            except Exception:
                self.db.rollback()
                raise

    def record_edge_event(self, client_key, event_type, limit, window_seconds, code):
        """Persist a per-client edge limit across courses and app restarts."""
        occurred = time.time()
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                self.db.execute('DELETE FROM course_join_events WHERE occurred_at < ?', (occurred - 86400,))
                count = self.db.execute('SELECT COUNT(*) FROM course_join_events WHERE client_key = ? '
                                        'AND event_type = ? AND occurred_at >= ?',
                                        (client_key, event_type, occurred - window_seconds)).fetchone()[0]
                if count >= limit:
                    raise HttpError(429, event_type, 'too many requests; wait before trying again', code=code,
                                    details={'retry_after_seconds': window_seconds})
                self.db.execute('INSERT INTO course_join_events (client_key, event_type, occurred_at) '
                                'VALUES (?, ?, ?)', (client_key, event_type, occurred))
                self.db.commit()
            except Exception:
                self.db.rollback()
                raise

    def record_eval_run(self, eval_run_id, model_id, prompt_version, eval_set_version, result):
        self.x('INSERT INTO eval_runs (eval_run_id, model_id, prompt_version, eval_set_version, '
               'seeded_error_catch_rate, golden_pass_rate, result_json, created_at) '
               'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
               (eval_run_id, model_id, prompt_version, eval_set_version,
                result['seeded_error_catch_rate'], result['golden_pass_rate'],
                json.dumps(result, sort_keys=True), now()))

    def eval_run(self, eval_run_id):
        rows = self.q('SELECT * FROM eval_runs WHERE eval_run_id = ?', (eval_run_id,))
        return dict(rows[0]) if rows else None

    def latest_eval_run(self):
        rows = self.q('SELECT * FROM eval_runs ORDER BY created_at DESC, rowid DESC LIMIT 1')
        return dict(rows[0]) if rows else None

    def has_passing_eval(self, model_id, prompt_version):
        rows = self.q('SELECT result_json FROM eval_runs WHERE model_id = ? AND prompt_version = ? '
                      'ORDER BY created_at DESC, rowid DESC LIMIT 1', (model_id, prompt_version))
        if not rows:
            return False
        return bool(json.loads(rows[0]['result_json']).get('release_gate_pass'))

    def record_release_eval(self, release_id, model_id, prompt_version, eval_run_id, result,
                            commit_sha=None, build_id=None):
        self.x('INSERT INTO release_records (release_id, commit_sha, build_id, model_id, prompt_version, '
               'eval_result_json) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(release_id) DO UPDATE SET '
               'commit_sha = COALESCE(excluded.commit_sha, release_records.commit_sha), '
               'build_id = COALESCE(excluded.build_id, release_records.build_id), '
               'model_id = excluded.model_id, prompt_version = excluded.prompt_version, '
               'eval_result_json = excluded.eval_result_json',
               (release_id, commit_sha, build_id, model_id, prompt_version,
                json.dumps({'eval_run_id': eval_run_id, **result}, sort_keys=True)))

    def create_course_session(self, course_id, token, client_key):
        created = datetime.now(timezone.utc)
        session_id = str(uuid.uuid4())
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        expires = created + timedelta(days=30)
        created_text = created.strftime('%Y-%m-%dT%H:%M:%SZ')
        expires_text = expires.strftime('%Y-%m-%dT%H:%M:%SZ')
        occurred = time.time()
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                self.db.execute('DELETE FROM course_join_events WHERE occurred_at < ?', (occurred - 86400,))
                by_client = self.db.execute('SELECT COUNT(*) FROM course_join_events WHERE client_key = ? '
                                            'AND event_type = ? AND occurred_at >= ?',
                                            (client_key, 'session', occurred - 3600)).fetchone()[0]
                if by_client >= 10:
                    raise HttpError(429, 'session_limit', 'too many new class sessions; wait before rejoining',
                                    code='SESSION_RATE_LIMIT')
                by_course = self.db.execute('SELECT COUNT(*) FROM course_join_events WHERE course_id = ? '
                                            'AND event_type = ? AND occurred_at >= ?',
                                            (course_id, 'session', occurred - 86400)).fetchone()[0]
                if by_course >= 200:
                    raise HttpError(429, 'session_limit', 'this class has reached its daily join limit',
                                    code='CLASS_JOIN_LIMIT')
                row = self.db.execute('SELECT version, version_id FROM course_versions WHERE course_id = ?',
                                      (course_id,)).fetchone()
                version = row[0] if row else 0
                version_id = row['version_id'] if row else None
                self.db.execute('INSERT INTO course_sessions '
                                '(session_id, course_id, version, token_hash, created_at, last_seen_at, expires_at, version_id) '
                                'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                                (session_id, course_id, version, token_hash, created_text, created_text, expires_text,
                                 version_id))
                self.db.execute('INSERT INTO course_join_events (client_key, course_id, event_type, occurred_at) '
                                'VALUES (?, ?, ?, ?)', (client_key, course_id, 'session', occurred))
                self.db.commit()
            except Exception:
                self.db.rollback()
                raise
        return {'session_id': session_id, 'version': version, 'version_id': version_id}

    def create_teacher_session(self, token, csrf_token):
        created = datetime.now(timezone.utc)
        expires = created + timedelta(hours=8)
        self.x('INSERT INTO teacher_sessions (token_hash, csrf_hash, created_at, expires_at) VALUES (?, ?, ?, ?)',
               (hashlib.sha256(token.encode()).hexdigest(), hashlib.sha256(csrf_token.encode()).hexdigest(),
                created.strftime('%Y-%m-%dT%H:%M:%SZ'), expires.strftime('%Y-%m-%dT%H:%M:%SZ')))
        return expires

    def teacher_session(self, token):
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        rows = self.q('SELECT * FROM teacher_sessions WHERE token_hash = ?', (token_hash,))
        if not rows:
            return None
        row = rows[0]
        if datetime.strptime(row['expires_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
            self.x('DELETE FROM teacher_sessions WHERE token_hash = ?', (token_hash,))
            return None
        return row

    def revoke_teacher_session(self, token):
        self.x('DELETE FROM teacher_sessions WHERE token_hash = ?', (hashlib.sha256(token.encode()).hexdigest(),))

    def course_session(self, session_id):
        rows = self.q('SELECT * FROM course_sessions WHERE session_id = ?', (session_id,))
        return rows[0] if rows else None

    def course_session_for_token(self, token):
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        rows = self.q('SELECT * FROM course_sessions WHERE token_hash = ?', (token_hash,))
        return rows[0] if rows else None

    def commit_course_attempt(self, attempt_id, course_id, version, session_id, objective_id,
                              request, result, state, created_at, version_id):
        """Persist the idempotency result and resulting progress in one transaction."""
        with self.lock, self.db:
            self.db.execute('INSERT INTO course_attempts '
                            '(attempt_id, course_id, version, session_id, objective_id, request, result, created_at, version_id) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                            (attempt_id, course_id, version, session_id, objective_id,
                             json.dumps(request, ensure_ascii=False), json.dumps(result, ensure_ascii=False), now(),
                             version_id))
            self.db.execute('INSERT INTO course_progress '
                            '(course_id, version, session_id, objective_id, state, updated_at, revision, version_id) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(course_id, version, session_id, objective_id) '
                            'DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at, '
                            'revision = excluded.revision, version_id = excluded.version_id',
                            (course_id, version, session_id, objective_id, json.dumps(state, ensure_ascii=False),
                             now(), result['revision'], version_id))
            now_dt = datetime.now(timezone.utc)
            created_dt = datetime.strptime(created_at, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
            expires_dt = min(now_dt + timedelta(days=30), created_dt + timedelta(days=60))
            self.db.execute('UPDATE course_sessions SET last_seen_at = ?, expires_at = ? WHERE session_id = ?',
                            (now_dt.strftime('%Y-%m-%dT%H:%M:%SZ'),
                             expires_dt.strftime('%Y-%m-%dT%H:%M:%SZ'), session_id))

    def set_draft(self, course_id, questions, clips, version=None, version_id=None, metadata=None):
        content = json.dumps({'questions': questions, 'clips': clips}, ensure_ascii=False)
        previous = self.draft(course_id)
        version = version if version is not None else (previous or {}).get('version', self.course_version(course_id) + 1)
        version_id = version_id or (previous or {}).get('version_id') or str(uuid.uuid4())
        created = now()
        with self.lock, self.db:
            row = self.db.execute('SELECT metadata_json FROM course_version_records WHERE version_id = ?',
                                  (version_id,)).fetchone()
            if metadata is None:
                metadata = json.loads(row['metadata_json'] or '{}') if row and row['metadata_json'] else {}
            metadata_json = json.dumps(metadata, ensure_ascii=False, sort_keys=True)
            manifest_hash = hashlib.sha256(json.dumps({'content': json.loads(content), 'metadata': metadata},
                                                       ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
            self.db.execute('INSERT OR REPLACE INTO drafts '
                            '(course_id, content, preview_key, created_at, manifest_hash, version, version_id, metadata_json) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                            (course_id, content, secrets.token_urlsafe(24), created, manifest_hash, version, version_id,
                             metadata_json))
            record = self.db.execute('SELECT state FROM course_version_records WHERE version_id = ?',
                                     (version_id,)).fetchone()
            if not record:
                self.db.execute('INSERT INTO course_version_records '
                                '(version_id, course_id, version, state, manifest_hash, created_at, updated_at) '
                                'VALUES (?, ?, ?, ?, ?, ?, ?)',
                                (version_id, course_id, version, 'draft', manifest_hash, created, created))
                self.db.execute('UPDATE course_version_records SET state = ?, updated_at = ? WHERE version_id = ?',
                                ('generating', created, version_id))
                record = {'state': 'generating'}
            if record['state'] == 'generating':
                self.db.execute('UPDATE course_version_records SET state = ?, manifest_hash = ?, updated_at = ?, '
                                'metadata_json = ? WHERE version_id = ?',
                                ('ready_for_review', manifest_hash, created, metadata_json, version_id))
            elif record['state'] == 'ready_for_review':
                self.db.execute('UPDATE course_version_records SET manifest_hash = ?, updated_at = ?, metadata_json = ? '
                                'WHERE version_id = ?', (manifest_hash, created, metadata_json, version_id))

    def draft(self, course_id):
        rows = self.q('SELECT content, preview_key, created_at, manifest_hash, version, version_id, metadata_json '
                      'FROM drafts WHERE course_id = ?',
                      (course_id,))
        if not rows:
            return None
        return {**json.loads(rows[0]['content']), 'preview_key': rows[0]['preview_key'],
                'created_at': rows[0]['created_at'], 'manifest_hash': rows[0]['manifest_hash'],
                'version': rows[0]['version'], 'version_id': rows[0]['version_id'],
                'metadata': json.loads(rows[0]['metadata_json'] or '{}')}

    def publish_draft(self, course_id, reviewer, checks, if_match, corrections=None, review_seconds=None):
        if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 120:
            raise HttpError(400, 'reviewer', 'enter the name of the person who reviewed this class')
        if not isinstance(checks, dict) or any(checks.get(item) is not True for item in ('clips', 'questions', 'sources')):
            raise HttpError(400, 'checks', 'review every clip, question, and source quote before publishing')
        corrections = _review_text(corrections, 'corrections')
        with self.lock:
            draft = self.draft(course_id)
            if not draft or not draft['clips'] or not draft['questions']:
                raise HttpError(409, 'draft', 'there is no complete draft to publish')
            content = json.dumps({'questions': draft['questions'], 'clips': draft['clips']}, ensure_ascii=False)
            manifest_hash = hashlib.sha256(json.dumps({'content': json.loads(content), 'metadata': draft['metadata']},
                                                       ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
            if not isinstance(if_match, str) or not hmac.compare_digest(if_match.strip('"'), manifest_hash) \
                    or not hmac.compare_digest(draft['manifest_hash'] or '', manifest_hash):
                raise HttpError(409, 'review', 'the draft changed after this review page opened; review it again',
                                code='REVIEW_STALE')
            media_dir = self.data_dir / 'courses' / course_id / 'media'
            for _, record, _ in draft['clips']:
                hashes = record.get('media_hashes')
                media_subdir = record.get('media_dir')
                if not isinstance(media_subdir, str) or Path(media_subdir).name != media_subdir \
                        or media_subdir != draft['version_id']:
                    raise HttpError(409, 'manifest', 'draft media is not scoped to its course version')
                if not isinstance(hashes, dict) or not all(record.get(key) in hashes
                                                           for key in ('video_file', 'captions_file')):
                    raise HttpError(409, 'manifest', 'draft media manifest is incomplete')
                for name in (record['video_file'], record['captions_file']):
                    if not isinstance(name, str) or Path(name).name != name:
                        raise HttpError(409, 'manifest', 'draft media manifest has an unsafe path')
                    path = media_dir / media_subdir / name
                    if not path.is_file() or not hmac.compare_digest(file_sha256(path), hashes[name]):
                        raise HttpError(409, 'manifest', 'draft media failed its integrity check')
            self.replace_content(course_id, draft['questions'], draft['clips'], clear_draft=True,
                                 reviewer=reviewer.strip(), checks=checks, version=draft['version'],
                                 version_id=draft['version_id'], manifest_hash=draft['manifest_hash'],
                                 corrections=corrections, review_seconds=review_seconds)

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

    def clips(self, course_id, version=None):
        version = self.course_version(course_id) if version is None else version
        if version <= 0:
            return []
        return self.q('SELECT * FROM clips WHERE course_id = ? AND version = ? ORDER BY created_at, rowid',
                      (course_id, version))

    def questions(self, course_id, version=None):
        version = self.course_version(course_id) if version is None else version
        if version <= 0:
            return []
        return self.q('SELECT * FROM questions WHERE course_id = ? AND version = ? ORDER BY created_at, rowid',
                      (course_id, version))

    def delete(self, kind, item_id, course_id):
        table, key = ('clips', 'clip_id') if kind == 'clips' else ('questions', 'question_id')
        if not self.x(f'DELETE FROM {table} WHERE {key} = ? AND course_id = ?', (item_id, course_id)).rowcount:
            raise HttpError(404, key, 'no such item')

    def clip_file(self, course_id, name, preview_key=None, version_id=None):
        if version_id and MEDIA_VERSION_ID.fullmatch(version_id):
            permitted = version_id == self.active_version_id(course_id) or self.q(
                'SELECT 1 FROM course_sessions WHERE course_id = ? AND version_id = ? AND expires_at > ? LIMIT 1',
                (course_id, version_id, now()))
            draft = self.draft(course_id)
            if draft and preview_key and draft['version_id'] == version_id \
                    and hmac.compare_digest(preview_key, draft['preview_key']):
                permitted = True
            if permitted:
                rows = self.q('SELECT record FROM clips WHERE course_id = ? AND version_id = ?',
                              (course_id, version_id))
                for row in rows:
                    record = json.loads(row['record'])
                    if record.get('media_dir') == version_id \
                            and name in (record.get('video_file'), record.get('captions_file')):
                        return True
                if draft and draft['version_id'] == version_id and preview_key \
                        and hmac.compare_digest(preview_key, draft['preview_key']):
                    return any(name in (record.get('video_file'), record.get('captions_file'))
                               for _, record, _ in draft['clips'])
            return False
        draft = self.draft(course_id)
        if draft and preview_key and hmac.compare_digest(preview_key, draft['preview_key']):
            return any(name in (record.get('video_file'), record.get('captions_file'))
                       for _, record, _ in draft['clips'])
        return False


def clip_view(row, teacher=True, preview_key=None):
    script, record = json.loads(row['script']), json.loads(row['record'])
    scene = script['scenes'][0]
    version_id = row.get('version_id') or record.get('version_id') or record.get('media_dir')
    base = f"/course-media/{row['course_id']}/{version_id}/" if version_id else f"/course-media/{row['course_id']}/"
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


def lesson(store, course_id, objective_id, version=None):
    """(packet, answer key, questions) in learning/grading.py's shapes, so a course is graded by the MVP's rules.

    Follow-up variants are named <misconception>_followup and _followup_2 (US-40). A wrong choice with no misconception
    (an older course) maps to an empty one, which grading turns into needs_review instead of a loop."""
    clips = [r for r in store.clips(course_id, version=version) if r['objective_id'] == objective_id]
    rows = [r for r in store.questions(course_id, version=version) if r['objective_id'] == objective_id]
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
    """B3: what a draft has per topic and what is missing, so the teacher sees gaps before approving."""
    out = {}

    def topic(objective_id, label):
        return out.setdefault(objective_id, {'objective_id': objective_id, 'label': label or '', 'intro_clips': 0,
                                             'followup_clips': [], 'required_questions': 0, 'retry_questions': 0,
                                             'misconceptions': set(), 'problems': []})
    for script, record, label in clips:
        o = topic(script['objective_id'], label)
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
        o = topic(q['objective_id'], q.get('objective_label', ''))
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


def make_courses_app(store, data_dir, teacher_token, worker=None, allow_legacy_bearer=False, allowed_origins=None):
    data_dir = Path(data_dir)
    courses_root = data_dir / 'courses'
    # BIO101 retains its legacy attempt cache; course attempts use the durable SQLite table below.
    attempts = AttemptCache()
    course_attempt_lock = threading.RLock()
    failed_auth, auth_lock = {}, threading.Lock()
    allowed_origins = set(allowed_origins or [])
    response_headers = threading.local()

    def edge_client_key(environ):
        address = (environ.get('REMOTE_ADDR') or 'unknown').encode('utf-8')
        return hmac.new((teacher_token or 'clipcademy-edge').encode('utf-8'), address, hashlib.sha256).hexdigest()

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

    def teacher_session_token(environ):
        for part in environ.get('HTTP_COOKIE', '').split(';'):
            key, sep, value = part.strip().partition('=')
            if sep and key == 'clipcademy_teacher':
                return value
        return ''

    def require_teacher(environ, mutation=False):
        if not teacher_token:
            raise HttpError(401, 'Authorization', 'teacher pages are off: set CLIPCADEMY_TEACHER_TOKEN on the server')
        token = teacher_session_token(environ)
        session = store.teacher_session(token) if token else None
        if session:
            if mutation:
                csrf = environ.get('HTTP_X_CSRF_TOKEN', '')
                if not csrf or not hmac.compare_digest(session['csrf_hash'], hashlib.sha256(csrf.encode()).hexdigest()):
                    raise HttpError(403, 'csrf_token', 'refresh the teacher page before making this change',
                                    code='CSRF_INVALID')
            return token
        if allow_legacy_bearer:
            given = environ.get('HTTP_AUTHORIZATION', '')
            if hmac.compare_digest(given.encode(), f'Bearer {teacher_token}'.encode()):
                return None
        address = environ.get('REMOTE_ADDR') or 'unknown'
        address_key = hmac.new(teacher_token.encode(), address.encode(), hashlib.sha256).hexdigest()
        with auth_lock:
            recent = [at for at in failed_auth.get(address_key, []) if time.monotonic() - at < 900]
            failed_auth[address_key] = recent
            if len(recent) >= 5:
                raise HttpError(429, 'Authorization', 'too many sign-in attempts; try again in 15 minutes',
                                code='SIGNIN_RATE_LIMIT', details={'retry_after_seconds': 900})
            recent.append(time.monotonic())
        raise HttpError(401, 'Authorization', 'teacher session expired or missing')

    def sign_in(environ):
        if not teacher_token:
            raise HttpError(401, 'Authorization', 'teacher pages are off: set CLIPCADEMY_TEACHER_TOKEN on the server')
        origin = environ.get('HTTP_ORIGIN')
        if origin and origin not in allowed_origins:
            raise HttpError(403, 'origin', 'this site is not allowed to sign in')
        password = read_json(environ).get('password')
        address = environ.get('REMOTE_ADDR') or 'unknown'
        address_key = hmac.new(teacher_token.encode(), address.encode(), hashlib.sha256).hexdigest()
        with auth_lock:
            recent = [at for at in failed_auth.get(address_key, []) if time.monotonic() - at < 900]
            if len(recent) >= 5:
                raise HttpError(429, 'Authorization', 'too many sign-in attempts; try again in 15 minutes',
                                code='SIGNIN_RATE_LIMIT', details={'retry_after_seconds': 900})
            if not isinstance(password, str) or not hmac.compare_digest(password.encode(), teacher_token.encode()):
                recent.append(time.monotonic())
                failed_auth[address_key] = recent
                raise HttpError(401, 'Authorization', 'wrong teacher password')
            failed_auth.pop(address_key, None)
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        expires = store.create_teacher_session(token, csrf)
        response_headers.items.append(('Set-Cookie', f'clipcademy_teacher={token}; Path=/; Max-Age=28800; HttpOnly; Secure; SameSite=Lax'))
        return 200, {'csrf_token': csrf, 'expires_at': expires.strftime('%Y-%m-%dT%H:%M:%SZ')}

    def course_or_404(course_id):
        course = store.course(course_id) if COURSE_ID.match(course_id or '') else None
        if not course:
            raise HttpError(404, 'course_id', 'no such course')
        return course

    def upload(environ, course_id, raw_name):
        course = course_or_404(course_id)
        store.record_edge_event(edge_client_key(environ), 'teacher_upload', 10, 900, 'UPLOAD_RATE_LIMIT')
        decoded_name = unquote(raw_name)
        if '/' in decoded_name or '\\' in decoded_name or '..' in decoded_name:
            raise HttpError(400, 'file', 'use a simple file name without paths', code='UNSAFE_FILENAME')
        suffix = Path(decoded_name).suffix.lower()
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
        materials = store.materials(course['course_id'])
        if len(materials) >= MAX_UPLOAD_COUNT:
            raise HttpError(413, 'file', 'a draft can contain at most two source files',
                            code='UPLOAD_COUNT_LIMIT')
        if sum(item['size'] or 0 for item in materials) + length > MAX_TOTAL_UPLOAD:
            raise HttpError(413, 'file', 'the combined uploads are too large; use under 24 MiB total',
                            code='UPLOAD_TOTAL_LIMIT')
        data = environ['wsgi.input'].read(length)
        if len(data) != length:
            raise HttpError(400, 'file', 'the upload ended before its declared size', code='UPLOAD_TRUNCATED')
        if suffix == '.pdf':
            if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-1024:]:
                raise HttpError(422, 'file', 'the PDF file is malformed or incomplete', code='INVALID_PDF')
            if re.search(rb'/Encrypt\b', data):
                raise HttpError(422, 'file', 'encrypted PDFs are not supported', code='ENCRYPTED_PDF')
            pages = len(re.findall(rb'/Type\s*/Page\b', data))
            if pages < 1:
                raise HttpError(422, 'file', 'the PDF contains no readable pages', code='INVALID_PDF')
            if pages > MAX_PDF_PAGES:
                raise HttpError(413, 'file', 'PDF files may contain at most 100 pages', code='PDF_PAGE_LIMIT')
        else:
            try:
                text = data.decode('utf-8', errors='strict')
            except UnicodeDecodeError:
                raise HttpError(422, 'file', 'text files must use UTF-8 encoding', code='INVALID_TEXT_ENCODING')
            if not text.strip() or '\x00' in text:
                raise HttpError(422, 'file', 'text files must contain readable text', code='INVALID_TEXT')
        safe = f'source_{secrets.token_hex(16)}{suffix}'
        folder = courses_root / course['course_id'] / 'uploads'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / safe).write_bytes(data)
        store.add_material(course['course_id'], safe, len(data))
        return 201, {'name': safe, 'size': len(data)}

    def generate(environ, course_id):
        course = course_or_404(course_id)
        store.record_edge_event(edge_client_key(environ), 'teacher_generate', 3, 3600, 'GENERATION_RATE_LIMIT')
        materials = store.materials(course['course_id'])
        if not materials:
            raise HttpError(400, 'materials', 'upload at least one file first')
        if sum(item['size'] or 0 for item in materials) > MAX_TOTAL_UPLOAD:
            raise HttpError(413, 'materials', 'the combined uploads are too large; use under 24 MiB total')
        encoded_size = 1024 * len(materials)
        for item in materials:
            path = courses_root / course['course_id'] / 'uploads' / item['name']
            size = path.stat().st_size
            encoded_size += ((size + 2) // 3) * 4 if path.suffix.lower() == '.pdf' else size * 6
        if encoded_size > MAX_PROVIDER_REQUEST_BYTES:
            raise HttpError(413, 'materials', 'encoded provider input exceeds the 18 MiB request limit',
                            code='PROVIDER_PAYLOAD_LIMIT')
        metadata = {}
        if worker is not None and hasattr(worker.pipeline, 'preflight'):
            material_paths = [courses_root / course['course_id'] / 'uploads' / item['name'] for item in materials]
            try:
                metadata = worker.pipeline.preflight(course, material_paths, courses_root, store)
            except Exception as err:
                LOG.error('generation_preflight_failed course=%s error_type=%s', course['course_id'],
                          type(err).__name__)
                raise HttpError(503, 'generation', 'generation checks failed; review the server setup and try again',
                                code='PREFLIGHT_FAILED')
        job = store.create_job(course['course_id'], metadata=metadata)
        if worker is not None:
            worker.submit(job['job_id'])
        return 202, job_view(job)

    def job_view(job):
        if not job:
            return None
        out = {k: job[k] for k in ('job_id', 'status', 'stage', 'message', 'created_at', 'finished_at', 'error_code')}
        out['report'] = json.loads(job['report']) if job.get('report') else None
        out['preflight'] = json.loads(job['metadata_json']) if job.get('metadata_json') else {}
        return out

    def teacher_course(course_id):
        course = course_or_404(course_id)
        cid = course['course_id']
        draft = store.draft(cid)
        breakdown_path = courses_root / cid / 'breakdown.json'
        version_id = (draft or {}).get('version_id') or store.active_version_id(cid)
        if version_id:
            version_breakdown = courses_root / cid / 'versions' / version_id / 'breakdown.json'
            if version_breakdown.is_file():
                breakdown_path = version_breakdown
        draft_out = None
        if draft:
            preview_key = draft['preview_key']
            draft_out = {'created_at': draft['created_at'], 'manifest_hash': draft['manifest_hash'],
                         'version_id': draft['version_id'],
                         'completeness': completeness(draft['questions'], draft['clips']),
                         'metadata': draft.get('metadata') or {},
                         'clips': [clip_view({'clip_id': f'draft-{i}', 'course_id': cid,
                                              'version_id': draft['version_id'], 'topic_id': script['topic_id'],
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
                     'topics': topics_view(breakdown_path),
                     'clips': [clip_view(r) for r in store.clips(cid)],
                     'questions': [question_view(r) for r in store.questions(cid)]}

    def class_progress(course_id):
        """US-61: how the active published version is going, for its teacher. Students are anonymous: they appear as
        "Student N" in join order, and no session token, token hash, session ID or IP digest leaves this function."""
        course = course_or_404(course_id)
        cid = course['course_id']
        version, version_id = store.course_version(cid), store.active_version_id(cid)
        older = store.q('SELECT COUNT(*) AS n FROM course_sessions WHERE course_id = ? AND version < ?',
                        (cid, version))[0]['n']
        empty = {'version': version, 'version_id': version_id, 'students_joined': 0, 'students_answered': 0,
                 'students_on_older_versions': older, 'objectives': [], 'students': []}
        if version <= 0:
            return 200, empty
        breakdown_path = courses_root / cid / 'versions' / str(version_id) / 'breakdown.json'
        if not breakdown_path.is_file():
            breakdown_path = courses_root / cid / 'breakdown.json'
        planned = {t['objective_id']: t for t in topics_view(breakdown_path)}
        objectives = []
        for row in store.clips(cid, version=version) + store.questions(cid, version=version):
            if row['objective_id'] not in [o['objective_id'] for o in objectives]:
                objectives.append({'objective_id': row['objective_id'],
                                   'label': (planned.get(row['objective_id']) or {}).get('label')
                                   or row['objective_label'] or row['objective_id']})
        keys = {o['objective_id']: (lesson(store, cid, o['objective_id'], version=version) or (None, {}, None))[1]
                for o in objectives}
        sessions = store.q('SELECT session_id, created_at FROM course_sessions WHERE course_id = ? AND version = ? '
                           'ORDER BY created_at, rowid', (cid, version))
        states = {(r['session_id'], r['objective_id']): json.loads(r['state'] or '{}')
                  for r in store.q('SELECT session_id, objective_id, state FROM course_progress '
                                   'WHERE course_id = ? AND version = ?', (cid, version))}
        attempts = store.q('SELECT session_id, objective_id, request, result, created_at FROM course_attempts '
                           'WHERE course_id = ? AND version = ? ORDER BY created_at, rowid', (cid, version))

        def status(session_id, objective_id):
            state = states.get((session_id, objective_id)) or {}
            return state.get('objective_status', 'not_started') if state else 'not_started'

        topics = {o['objective_id']: {**o, 'not_started': 0, 'in_progress': 0, 'complete': 0, 'needs_review': 0,
                                      'answers': 0, 'first_try_correct_rate': None, 'mistakes': [],
                                      'confidence': {c: {'right': 0, 'wrong': 0} for c in ('sure', 'unsure', 'guessed')}}
                  for o in objectives}
        per_student = {s['session_id']: {'answers': 0, 'last_answer_at': None} for s in sessions}
        first_tries, mistakes = {}, {}
        for a in attempts:
            topic = topics.get(a['objective_id'])
            if not topic or a['session_id'] not in per_student:
                continue
            request, result = json.loads(a['request']), json.loads(a['result'])
            correct = bool(result.get('correct'))
            topic['answers'] += 1
            per_student[a['session_id']]['answers'] += 1
            per_student[a['session_id']]['last_answer_at'] = a['created_at']
            first_tries.setdefault((a['session_id'], a['objective_id']), correct)
            if request.get('confidence') in topic['confidence']:
                topic['confidence'][request['confidence']]['right' if correct else 'wrong'] += 1
            if not correct:
                # From the answer key, so a miss that ends in needs_review still counts against its mistake.
                choice = ((keys.get(a['objective_id']) or {}).get(request.get('question_id')) or {}) \
                    .get('choices', {}).get(request.get('selected_choice_id')) or {}
                if choice.get('misconception_id'):
                    counts = mistakes.setdefault(a['objective_id'], {})
                    counts[choice['misconception_id']] = counts.get(choice['misconception_id'], 0) + 1
        for oid, topic in topics.items():
            for s in sessions:
                topic[status(s['session_id'], oid)] += 1
            tries = [ok for (_, o), ok in first_tries.items() if o == oid]
            topic['first_try_correct_rate'] = sum(tries) / len(tries) if tries else None
            labels = {m['misconception_id']: m['label'] for m in (planned.get(oid) or {}).get('misconceptions', [])}
            topic['mistakes'] = [{'misconception_id': m, 'label': labels.get(m) or m.replace('_', ' '), 'count': n}
                                 for m, n in sorted(mistakes.get(oid, {}).items(), key=lambda kv: (-kv[1], kv[0]))]
        students = [{'label': f'Student {i}', 'joined_at': s['created_at'], **per_student[s['session_id']],
                     'topics': {o['objective_id']: status(s['session_id'], o['objective_id']) for o in objectives}}
                    for i, s in enumerate(sessions, 1)]
        return 200, {**empty, 'students_joined': len(sessions),
                     'students_answered': sum(1 for v in per_student.values() if v['answers']),
                     'objectives': list(topics.values()), 'students': students}

    def student_course(code, environ):
        if (code or '').upper() == BIOLOGY_CODE:
            return 200, biology_class()
        course = store.course_by_code(code or '')
        if not course:
            raise HttpError(404, 'code', 'no class with that code')
        cid = course['course_id']
        token = environ.get('HTTP_X_SESSION_TOKEN', '')
        session = store.course_session_for_token(token) if token else None
        if token and (not session or session['course_id'] != cid):
            raise HttpError(401, 'session_token', 'this student session is invalid; rejoin the class')
        if session and datetime.strptime(session['expires_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc) \
                <= datetime.now(timezone.utc):
            raise HttpError(401, 'session_token', 'this student session expired; rejoin the class')
        version = session['version'] if session else store.course_version(cid)
        if not store.clips(cid, version=version):
            raise HttpError(409, 'course', 'this class is not ready yet; ask your teacher to publish it')
        objectives = {}
        for row in store.clips(cid, version=version):
            obj = objectives.setdefault(row['objective_id'], {'objective_id': row['objective_id'], 'topic_id': row['topic_id'],
                                                              'label': row['objective_label'] or row['objective_id'],
                                                              'clips': [], 'followups': {}, 'questions': [], 'retries': {}})
            view = clip_view(row, teacher=False)
            if row['variant_id'].startswith('intro'):
                obj['clips'].append(view)
            else:
                obj['followups'][row['variant_id']] = view
        for row in store.questions(cid, version=version):
            if row['objective_id'] in objectives:
                obj = objectives[row['objective_id']]
                if _question_data(row)['role'] == 'retry':
                    obj['retries'][row['question_id']] = question_view(row, teacher=False)
                else:
                    obj['questions'].append(question_view(row, teacher=False))
        for obj in objectives.values():
            obj['clips'].sort(key=lambda c: variant_order(c['variant_id']))
        version_id = session['version_id'] if session else store.active_version_id(cid)
        return 200, {'title': course['title'], 'join_code': course['join_code'],
                     'version': version, 'version_id': version_id, 'objectives': list(objectives.values())}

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
        session_id = body.get('session_id')
        session = store.course_session(session_id) if grading.is_uuid(session_id) else None
        token = environ.get('HTTP_X_SESSION_TOKEN', '')
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest() if token else ''
        if not session or session['course_id'] != course['course_id'] \
                or not hmac.compare_digest(session['token_hash'], token_hash):
            raise HttpError(401, 'session_token', 'this student session is invalid; rejoin the class')
        if datetime.strptime(session['expires_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc) \
                <= datetime.now(timezone.utc):
            raise HttpError(401, 'session_token', 'this student session expired; rejoin the class')
        if body.get('version') != session['version'] or body.get('version_id') != session['version_id']:
            raise HttpError(409, 'course_version', 'this session is pinned to another course version')
        if not isinstance(body.get('confidence'), str) or body['confidence'] not in {'sure', 'unsure', 'guessed'}:
            raise HttpError(400, 'confidence', 'must be sure, unsure, or guessed')
        found = lesson(store, course['course_id'], str(body.get('objective_id') or ''), version=session['version'])
        if not found:
            raise HttpError(400, 'objective_id', 'unknown objective in this class')
        packet, key, questions = found
        with course_attempt_lock:
            attempt_id = body.get('attempt_id')
            if grading.is_uuid(attempt_id):
                saved = store.course_attempt(attempt_id)
            else:
                saved = None
            if saved:
                seen_body, result = saved
                if seen_body != body:
                    raise HttpError(409, 'attempt_id', 'already used for a different submission',
                                    code='ATTEMPT_ID_REUSED')
                return 200, copy.deepcopy(result)
            progress = store.progress_snapshot(course['course_id'], body['version'], session_id,
                                                packet['objective_id'])
            revision = body.get('expected_revision')
            if isinstance(revision, bool) or not isinstance(revision, int):
                raise HttpError(400, 'expected_revision', 'must be the current integer revision')
            snapshot = {**progress, 'session_id': session_id, 'version': session['version'],
                        'version_id': session['version_id'], 'objective_id': packet['objective_id']}
            if revision != progress['revision']:
                raise HttpError(409, 'expected_revision', 'progress changed; resume from the latest snapshot',
                                code='STATE_CONFLICT', details={'snapshot': snapshot})
            state = progress['remediation_state']
            try:
                result = grading.grade({**body, 'remediation_state': state}, {},
                                       {packet['objective_id']: packet}, key, questions)
            except grading.GradingError as e:
                if e.status == 409:
                    raise HttpError(e.status, e.field, e.message, code='STATE_CONFLICT',
                                    details={'snapshot': snapshot})
                raise HttpError(e.status, e.field, e.message)
            result['revision'] = progress['revision'] + 1
            result['version_id'] = session['version_id']
            store.commit_course_attempt(attempt_id, course['course_id'], body['version'], session_id,
                                        packet['objective_id'], body, result, result['remediation_state'],
                                        session['created_at'], session['version_id'])
        return 200, result

    def token_session(environ, code):
        """B1: the student's own session, from the X-Session-Token header only (never the body or URL)."""
        course = store.course_by_code(code or '')
        if not course:
            raise HttpError(404, 'code', 'no class with that code')
        token = environ.get('HTTP_X_SESSION_TOKEN', '')
        session = store.course_session_for_token(token) if token else None
        if not session or session['course_id'] != course['course_id']:
            raise HttpError(401, 'session_token', 'this student session is invalid; rejoin the class')
        if datetime.strptime(session['expires_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc) \
                <= datetime.now(timezone.utc):
            raise HttpError(401, 'session_token', 'this student session expired; rejoin the class')
        return course, session

    def progress_route(environ, code):
        """B1: every topic's grading state for this session, so a refresh or second tab resumes where grading is."""
        course, session = token_session(environ, code)
        return 200, {'session_id': session['session_id'], 'version': session['version'],
                     'version_id': session['version_id'],
                     'objectives': store.session_progress(course['course_id'], session['version'],
                                                          session['session_id'])}

    def restart_route(environ, code):
        """B1: start one topic again for this session (after Complete or Needs review)."""
        course, session = token_session(environ, code)
        objective_id = str(read_json(environ).get('objective_id') or '')
        if not lesson(store, course['course_id'], objective_id, version=session['version']):
            raise HttpError(400, 'objective_id', 'unknown objective in this class')
        revision = store.restart_progress(course['course_id'], session['version'], session['version_id'],
                                          session['session_id'], objective_id)
        return 200, {'objective_id': objective_id, 'revision': revision, 'remediation_state': {}}

    def create_student_session(code, environ):
        address = environ.get('REMOTE_ADDR') or 'unknown'
        client_key = hashlib.sha256(address.encode('utf-8')).hexdigest()
        store.record_course_join_attempt(client_key)
        course = store.course_by_code(code or '')
        if not course:
            raise HttpError(404, 'code', 'no class with that code')
        if not store.clips(course['course_id']):
            raise HttpError(409, 'course', 'this class is not ready yet; ask your teacher to publish it')
        token = secrets.token_hex(16)
        session = store.create_course_session(course['course_id'], token, client_key)
        return 201, {**session, 'session_token': token}

    def serve_media(environ, start_response, path):
        parts = path.split('/')
        preview_key = environ.get('HTTP_X_PREVIEW') or next(
            (v.split('=', 1)[1] for v in environ.get('QUERY_STRING', '').split('&')
             if v.startswith('preview=')), None)
        if len(parts) == 5 and COURSE_ID.match(parts[2]) and MEDIA_VERSION_ID.fullmatch(parts[3]) \
                and MEDIA_NAME.fullmatch(parts[4]) \
                and store.clip_file(parts[2], parts[4], preview_key, version_id=parts[3]):
            return media.serve({**environ, 'PATH_INFO': '/media/' + parts[4]}, start_response,
                               courses_root / parts[2] / 'media' / parts[3])
        if len(parts) == 4 and COURSE_ID.match(parts[2]) and MEDIA_NAME.fullmatch(parts[3]) \
                and store.clip_file(parts[2], parts[3], preview_key):
            return media.serve({**environ, 'PATH_INFO': '/media/' + parts[3]}, start_response,
                               courses_root / parts[2] / 'media')
        start_response('404 Not Found', [('Content-Type', 'text/plain')])
        return [b'not found']

    def route(method, path, environ):
        parts = [p for p in path.split('/') if p]
        if parts == ['teacher', 'session'] and method == 'POST':
            return sign_in(environ)
        if parts == ['teacher', 'session'] and method == 'DELETE':
            token = require_teacher(environ, mutation=True)
            if token:
                store.revoke_teacher_session(token)
            response_headers.items.append(('Set-Cookie', 'clipcademy_teacher=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax'))
            return 200, {'signed_out': True}
        if parts[:1] == ['teacher']:
            require_teacher(environ, mutation=method in ('POST', 'PUT', 'PATCH', 'DELETE'))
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
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'progress' and method == 'GET':
                return class_progress(rest[1])
            if len(rest) == 4 and rest[0] == 'courses' and rest[2] == 'materials' and method == 'PUT':
                return upload(environ, rest[1], rest[3])
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'generate' and method == 'POST':
                return generate(environ, rest[1])
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'publish' and method == 'POST':
                course_or_404(rest[1])
                body = read_json(environ)
                store.publish_draft(rest[1], body.get('reviewer'), body.get('checks'), environ.get('HTTP_IF_MATCH'),
                                    body.get('corrections'), body.get('review_seconds'))
                return teacher_course(rest[1])
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'reject' and method == 'POST':
                course_or_404(rest[1])
                body = read_json(environ)
                store.reject_draft(rest[1], body.get('reviewer'), body.get('reason'), environ.get('HTTP_IF_MATCH'),
                                   body.get('corrections'), body.get('review_seconds'))
                return teacher_course(rest[1])
            if len(rest) == 4 and rest[0] == 'courses' and rest[2] in ('clips', 'questions') and method == 'DELETE':
                course_or_404(rest[1])
                store.delete(rest[2], rest[3], rest[1])
                return 200, {'deleted': rest[3]}
        elif parts[:1] == ['courses']:
            if len(parts) == 2 and method == 'GET':
                return student_course(parts[1], environ)
            if len(parts) == 3 and parts[2] == 'sessions' and method == 'POST':
                return create_student_session(parts[1], environ)
            if len(parts) == 3 and parts[2] == 'attempts' and method == 'POST':
                return attempt(environ, parts[1])
            if len(parts) == 3 and parts[2] == 'progress' and method == 'POST':
                return progress_route(environ, parts[1])
            if len(parts) == 3 and parts[2] == 'restart' and method == 'POST':
                return restart_route(environ, parts[1])
        raise HttpError(404, 'path', f'no endpoint at {method} {path}')

    def application(environ, start_response):
        method, path = environ['REQUEST_METHOD'], environ.get('PATH_INFO', '/')
        response_headers.items = []
        origin = environ.get('HTTP_ORIGIN')
        cors_headers = []
        if origin and origin in allowed_origins:
            cors_headers += [('Access-Control-Allow-Origin', origin), ('Access-Control-Allow-Credentials', 'true'),
                             ('Vary', 'Origin')]
        elif origin and path.startswith('/teacher/'):
            start_response('403 Forbidden', [('Content-Type', 'application/json; charset=utf-8'),
                                             ('Cache-Control', 'no-store')])
            return [b'{"error":{"field":"origin","message":"this origin is not allowed"}}']
        if method == 'OPTIONS':
            if not origin or origin not in allowed_origins:
                start_response('403 Forbidden', cors_headers)
                return [b'']
            cors_headers += [('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS'),
                             ('Access-Control-Allow-Headers', 'Content-Type, X-CSRF-Token, If-Match'),
                             ('Access-Control-Max-Age', '600')]
            start_response('204 No Content', cors_headers)
            return [b'']
        if path.startswith('/course-media/'):
            if method not in ('GET', 'HEAD') or '..' in path:
                start_response('404 Not Found', [('Content-Type', 'text/plain')])
                return [b'not found']
            return serve_media(environ, start_response, path)
        try:
            status, body = route(method, path, environ)
        except HttpError as e:
            error = {'field': e.field, 'message': e.message}
            if e.code:
                error['code'] = e.code
            error.update(e.details)
            status, body = e.status, {'error': error}
        except Exception as err:
            LOG.error('course_request_failed method=%s path=%s error_type=%s', method, path, type(err).__name__)
            status, body = 500, {'error': {'field': 'server', 'message': 'the server could not finish this request'}}
        payload = json.dumps(body, ensure_ascii=False).encode()
        start_response(f'{status} {HTTPStatus(status).phrase}',
                       cors_headers + response_headers.items + [('Content-Type', 'application/json; charset=utf-8'),
                        ('Content-Length', str(len(payload))), ('Cache-Control', 'no-store')])
        return [payload]

    return application
