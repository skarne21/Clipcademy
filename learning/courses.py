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
import os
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
from urllib.parse import unquote, parse_qs

import grading
import accounts

HERE = Path(__file__).resolve().parent
BACKGROUNDS = json.loads((HERE.parent / 'video' / 'course' / 'backgrounds.json').read_text(encoding='utf-8'))
MEDIA = json.loads((HERE.parent / 'video' / 'course' / 'media_catalog.json').read_text(encoding='utf-8'))
MAX_UPLOAD = 18 * 1024 * 1024
MAX_TOTAL_UPLOAD = 24 * 1024 * 1024
MAX_UPLOAD_COUNT = 2
MAX_PDF_PAGES = 100
MAX_PROVIDER_REQUEST_BYTES = 18 * 1024 * 1024
MAX_JSON = 64 * 1024
SUPPORTED = {'.pdf': 'application/pdf', '.txt': 'text/plain', '.md': 'text/markdown'}
STUDENT_ANALYTICS_EVENTS = frozenset({
    'sample_opened', 'sample_completed',
    'study_set_create_started', 'study_set_created', 'material_upload_completed', 'outline_ready',
    'outline_accepted', 'generation_started', 'generation_ready', 'generation_failed',
    'first_question_answered', 'topic_completed', 'study_set_completed', 'return_session_started',
    'content_issue_reported', 'study_set_deleted',
})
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
    return path.startswith(('/teacher/', '/courses/', '/course-media/', '/classes/', '/accounts', '/feedback',
                            '/waitlist', '/testimonials', '/plans/')) or path in ('/teacher', '/classes', '/plans')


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
                CREATE TABLE IF NOT EXISTS classes (class_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
                    name TEXT NOT NULL, join_code TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS student_study_sets (
                    study_set_id TEXT PRIMARY KEY, owner_user_id TEXT NOT NULL, title TEXT NOT NULL,
                    subject TEXT, exam_date TEXT, visibility TEXT NOT NULL DEFAULT 'private',
                    status TEXT NOT NULL DEFAULT 'draft', course_id TEXT UNIQUE,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS student_study_materials (
                    material_id TEXT PRIMARY KEY, study_set_id TEXT NOT NULL,
                    stored_name TEXT NOT NULL, filename TEXT NOT NULL, media_type TEXT NOT NULL,
                    byte_size INTEGER NOT NULL, content_hash TEXT NOT NULL, uploaded_at TEXT NOT NULL,
                    UNIQUE(study_set_id, stored_name)
                );
                CREATE TABLE IF NOT EXISTS student_generation_requests (
                    study_set_id TEXT NOT NULL, idempotency_key TEXT NOT NULL, job_id TEXT NOT NULL,
                    created_at TEXT NOT NULL, PRIMARY KEY(study_set_id,idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS student_upload_requests (
                    study_set_id TEXT NOT NULL, idempotency_key TEXT NOT NULL, material_id TEXT NOT NULL,
                    created_at TEXT NOT NULL, PRIMARY KEY(study_set_id,idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS student_outline_requests (
                    study_set_id TEXT NOT NULL, idempotency_key TEXT NOT NULL, job_id TEXT NOT NULL,
                    created_at TEXT NOT NULL, PRIMARY KEY(study_set_id,idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS student_content_reports (
                    report_id TEXT PRIMARY KEY, study_set_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
                    category TEXT NOT NULL, content_id TEXT, description TEXT, state TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS student_analytics_events (
                    event_id TEXT PRIMARY KEY, owner_user_id TEXT NOT NULL, event_name TEXT NOT NULL,
                    study_set_id TEXT, occurred_at TEXT NOT NULL, days_since_prior INTEGER
                );
                CREATE INDEX IF NOT EXISTS student_study_sets_owner
                    ON student_study_sets(owner_user_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS generation_outlines (
                    course_id TEXT PRIMARY KEY, outline_id TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS course_clip_views (
                    session_id TEXT NOT NULL, objective_id TEXT NOT NULL, variant_id TEXT NOT NULL,
                    PRIMARY KEY(session_id,objective_id,variant_id)
                );
                CREATE TABLE IF NOT EXISTS class_memberships (class_id TEXT NOT NULL, user_id TEXT NOT NULL,
                    joined_at TEXT NOT NULL, PRIMARY KEY(class_id,user_id));
                CREATE TABLE IF NOT EXISTS feedback (
                    feedback_id INTEGER PRIMARY KEY, rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                    text TEXT NOT NULL, email TEXT, user_id TEXT, submitted_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS waitlist (
                    waitlist_id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, role TEXT NOT NULL,
                    school TEXT, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS testimonials (
                    testimonial_id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
                    quote TEXT NOT NULL, permission_date TEXT, published INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS class_memberships_user ON class_memberships(user_id,joined_at);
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
            course_columns = {row['name'] for row in self.db.execute('PRAGMA table_info(courses)')}
            for column, declaration in (('owner_id', 'TEXT'), ('class_id', 'TEXT'), ('unit_order', 'INTEGER NOT NULL DEFAULT 0'),
                                        ('archived_at', 'TEXT')):
                if column not in course_columns:
                    self.db.execute(f'ALTER TABLE courses ADD COLUMN {column} {declaration}')
            study_set_columns = {row['name'] for row in self.db.execute('PRAGMA table_info(student_study_sets)')}
            if 'course_id' not in study_set_columns:
                self.db.execute('ALTER TABLE student_study_sets ADD COLUMN course_id TEXT')
            self.db.execute('CREATE UNIQUE INDEX IF NOT EXISTS student_study_sets_course '
                            'ON student_study_sets(course_id) WHERE course_id IS NOT NULL')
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
                                  ('course_attempts', 'version_id TEXT'), ('course_attempts', 'stable_question_id TEXT'),
                                  ('course_sessions', 'version_id TEXT'),
                                  ('course_sessions', 'user_id TEXT'), ('course_sessions', 'version_update TEXT')):
                table_name = table
                columns = {row['name'] for row in self.db.execute(f'PRAGMA table_info({table_name})')}
                name = column.split()[0]
                if name not in columns:
                    self.db.execute(f'ALTER TABLE {table_name} ADD COLUMN {column}')
            self.db.execute('CREATE UNIQUE INDEX IF NOT EXISTS course_sessions_account '
                            'ON course_sessions(course_id,user_id) WHERE user_id IS NOT NULL')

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
    def create_course(self, title, owner_id=None, class_id=None):
        slug = re.sub(r'[^a-z0-9]+', '_', title.lower()).strip('_')[:28] or 'course'
        if not slug[0].isalpha():
            slug = 'c_' + slug
        with self.lock:
            for _ in range(20):
                course_id = f'{slug}_{secrets.token_hex(2)}'
                code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(6))
                try:
                    self.x('INSERT INTO courses (course_id,title,join_code,created_at,owner_id,class_id) '
                           'VALUES (?, ?, ?, ?, ?, ?)', (course_id, title, code, now(), owner_id, class_id))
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

    def courses(self, owner_id=None):
        if owner_id:
            return self.q('SELECT * FROM courses WHERE owner_id=? ORDER BY created_at DESC, course_id', (owner_id,))
        return self.q('SELECT * FROM courses WHERE owner_id IS NULL ORDER BY created_at DESC, course_id')

    def create_class(self, owner_id, name):
        with self.lock:
            for _ in range(20):
                class_id = str(uuid.uuid4())
                code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(6))
                try:
                    self.x('INSERT INTO classes VALUES (?,?,?,?,?)', (class_id, owner_id, name, code, now()))
                    return self.class_record(class_id)
                except sqlite3.IntegrityError:
                    continue
        raise HttpError(500, 'class', 'could not create a unique class code')

    def class_record(self, class_id):
        rows = self.q('SELECT * FROM classes WHERE class_id=?', (class_id,))
        return rows[0] if rows else None

    def class_by_code(self, code):
        rows = self.q('SELECT * FROM classes WHERE join_code=?', (str(code or '').upper(),))
        return rows[0] if rows else None

    def classes_for_owner(self, owner_id):
        return self.q('SELECT * FROM classes WHERE owner_id=? ORDER BY created_at,class_id', (owner_id,))

    def classes_for_student(self, user_id):
        return self.q('SELECT c.class_id,c.owner_id,c.name,c.join_code,c.created_at,m.joined_at '
                       'FROM class_memberships m JOIN classes c USING(class_id) WHERE m.user_id=? '
                       'ORDER BY m.joined_at,c.class_id', (user_id,))

    # Student-owned sets have their own records and authorization boundary. They are
    # deliberately not teacher courses, which carry class codes and publication state.
    def create_student_study_set(self, owner_user_id, title, subject=None, exam_date=None):
        study_set_id = str(uuid.uuid4())
        course_id = f'student_{secrets.token_hex(12)}'
        join_code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        stamp = now()
        with self.lock, self.db:
            self.db.execute('INSERT INTO courses (course_id,title,join_code,created_at,owner_id,class_id) '
                            'VALUES (?,?,?,?,?,NULL)', (course_id, title, join_code, stamp, owner_user_id))
            self.db.execute('INSERT INTO student_study_sets '
                            '(study_set_id,owner_user_id,title,subject,exam_date,visibility,status,course_id,created_at,updated_at) '
                            'VALUES (?,?,?,?,?,\'private\',\'draft\',?,?,?)',
                            (study_set_id, owner_user_id, title, subject, exam_date, course_id, stamp, stamp))
        return self.student_study_set(study_set_id, owner_user_id)

    def student_study_set(self, study_set_id, owner_user_id):
        rows = self.q('SELECT study_set_id,title,subject,exam_date,visibility,status,created_at,updated_at '
                      'FROM student_study_sets WHERE study_set_id=? AND owner_user_id=?',
                      (study_set_id, owner_user_id))
        return rows[0] if rows else None

    def student_study_course(self, study_set_id, owner_user_id):
        rows = self.q('SELECT c.* FROM student_study_sets s JOIN courses c ON c.course_id=s.course_id '
                      'WHERE s.study_set_id=? AND s.owner_user_id=?', (study_set_id, owner_user_id))
        return rows[0] if rows else None

    def student_study_materials(self, study_set_id, owner_user_id):
        return self.q('SELECT m.material_id,m.filename,m.media_type,m.byte_size,m.uploaded_at '
                      'FROM student_study_materials m JOIN student_study_sets s USING(study_set_id) '
                      'WHERE m.study_set_id=? AND s.owner_user_id=? ORDER BY m.uploaded_at,m.material_id',
                      (study_set_id, owner_user_id))

    def student_study_outline(self, study_set_id, owner_user_id):
        rows = self.q('SELECT g.outline_id,g.payload FROM student_study_sets s JOIN generation_outlines g '
                      'ON g.course_id=s.course_id WHERE s.study_set_id=? AND s.owner_user_id=?',
                      (study_set_id, owner_user_id))
        if not rows:
            return None
        payload = json.loads(rows[0]['payload'])
        return {'outline_id': rows[0]['outline_id'],
                'topics': [{'topic_id': item['objective_id'], 'title': item['label'],
                            'rationale': item.get('rationale', ''), 'source_refs': item.get('source_refs', [])}
                           for item in payload['breakdown'].get('objectives', [])],
                'reason': payload.get('reason', ''), 'estimate': payload.get('estimate')}

    def add_student_study_material(self, study_set_id, stored_name, filename, media_type, byte_size, content_hash):
        material_id = str(uuid.uuid4())
        with self.lock, self.db:
            self.db.execute('INSERT INTO student_study_materials '
                            '(material_id,study_set_id,stored_name,filename,media_type,byte_size,content_hash,uploaded_at) '
                            'VALUES (?,?,?,?,?,?,?,?)',
                            (material_id, study_set_id, stored_name, filename, media_type,
                             byte_size, content_hash, now()))
        return material_id

    def student_materials_for_course(self, course_id):
        return self.q('SELECT m.* FROM student_study_materials m JOIN student_study_sets s USING(study_set_id) '
                      'WHERE s.course_id=? ORDER BY m.uploaded_at,m.material_id', (course_id,))

    def remember_student_generation(self, study_set_id, idempotency_key, job_id):
        self.x('INSERT INTO student_generation_requests VALUES (?,?,?,?)',
               (study_set_id, idempotency_key, job_id, now()))

    def create_student_outline_job(self, course_id, metadata):
        job_id, created = secrets.token_hex(8), now()
        self.x('INSERT INTO jobs (job_id,course_id,status,stage,created_at,metadata_json) '
               'VALUES (?,?,\'queued\',?,?,?)',
               (job_id, course_id, 'Extracting an outline', created, json.dumps(metadata, ensure_ascii=False)))
        return self.job(job_id)

    def remember_student_outline(self, study_set_id, idempotency_key, job_id):
        self.x('INSERT INTO student_outline_requests VALUES (?,?,?,?)',
               (study_set_id, idempotency_key, job_id, now()))

    def student_outline_request(self, study_set_id, idempotency_key):
        rows = self.q('SELECT job_id FROM student_outline_requests WHERE study_set_id=? AND idempotency_key=?',
                      (study_set_id, idempotency_key))
        return rows[0]['job_id'] if rows else None

    def student_generation_request(self, study_set_id, idempotency_key):
        rows = self.q('SELECT job_id FROM student_generation_requests WHERE study_set_id=? AND idempotency_key=?',
                      (study_set_id, idempotency_key))
        return rows[0]['job_id'] if rows else None

    def set_student_study_status(self, course_id, status):
        self.x('UPDATE student_study_sets SET status=?,updated_at=? WHERE course_id=?', (status, now(), course_id))

    def report_student_content(self, study_set_id, owner_user_id, category, content_id, description):
        report_id, stamp = str(uuid.uuid4()), now()
        with self.lock, self.db:
            self.db.execute('INSERT INTO student_content_reports '
                            '(report_id,study_set_id,owner_user_id,category,content_id,description,state,created_at,updated_at) '
                            'VALUES (?,?,?,?,?,?,\'pending\',?,?)',
                            (report_id, study_set_id, owner_user_id, category, content_id, description, stamp, stamp))
            self.db.execute("UPDATE student_study_sets SET status='review_pending',updated_at=? "
                            'WHERE study_set_id=? AND owner_user_id=?', (stamp, study_set_id, owner_user_id))
        return report_id

    def student_content_reports(self, state='pending'):
        return self.q('SELECT report_id,study_set_id,owner_user_id,category,content_id,description,state,created_at '
                      'FROM student_content_reports WHERE state=? ORDER BY created_at,report_id', (state,))

    def resolve_student_content_report(self, report_id, action):
        rows = self.q('SELECT study_set_id,owner_user_id FROM student_content_reports WHERE report_id=?', (report_id,))
        if not rows:
            return None
        item = rows[0]
        if action == 'remove':
            self.x("UPDATE student_content_reports SET state='removed',updated_at=? WHERE report_id=?",
                   (now(), report_id))
            self.delete_student_study_set(item['study_set_id'], item['owner_user_id'])
            return 'removed'
        if action == 'dismiss':
            self.x("UPDATE student_content_reports SET state='dismissed',updated_at=? WHERE report_id=?",
                   (now(), report_id))
            pending = self.q("SELECT 1 FROM student_content_reports WHERE study_set_id=? AND state='pending' LIMIT 1",
                             (item['study_set_id'],))
            if not pending:
                self.x("UPDATE student_study_sets SET status='ready',updated_at=? WHERE study_set_id=? "
                       "AND owner_user_id=? AND status='review_pending'",
                       (now(), item['study_set_id'], item['owner_user_id']))
            return 'dismissed'
        raise ValueError('action must be remove or dismiss')

    def student_upload_request(self, study_set_id, idempotency_key):
        rows = self.q('SELECT m.material_id,m.stored_name AS name,m.filename,m.media_type,m.byte_size,m.content_hash,m.uploaded_at '
                      'FROM student_upload_requests u JOIN student_study_materials m USING(material_id) '
                      'WHERE u.study_set_id=? AND u.idempotency_key=?', (study_set_id, idempotency_key))
        return rows[0] if rows else None

    def remember_student_upload(self, study_set_id, idempotency_key, material_id):
        self.x('INSERT INTO student_upload_requests VALUES (?,?,?,?)',
               (study_set_id, idempotency_key, material_id, now()))

    def student_study_set_by_course(self, course_id, owner_user_id):
        rows = self.q('SELECT study_set_id FROM student_study_sets WHERE course_id=? AND owner_user_id=?',
                      (course_id, owner_user_id))
        return rows[0]['study_set_id'] if rows else None

    def student_study_sets(self, owner_user_id):
        return self.q('SELECT study_set_id,title,subject,exam_date,visibility,status,created_at,updated_at '
                      'FROM student_study_sets WHERE owner_user_id=? ORDER BY updated_at DESC,study_set_id',
                      (owner_user_id,))

    def update_student_study_set(self, study_set_id, owner_user_id, fields):
        if not fields:
            return self.student_study_set(study_set_id, owner_user_id)
        assignments = ','.join(f'{key}=?' for key in fields)
        with self.lock, self.db:
            if 'title' in fields:
                self.db.execute('UPDATE courses SET title=? WHERE course_id IN '
                                '(SELECT course_id FROM student_study_sets WHERE study_set_id=? AND owner_user_id=?)',
                                (fields['title'], study_set_id, owner_user_id))
            cursor = self.db.execute(f'UPDATE student_study_sets SET {assignments},updated_at=? '
                                     'WHERE study_set_id=? AND owner_user_id=?',
                                     (*fields.values(), now(), study_set_id, owner_user_id))
            if not cursor.rowcount:
                return None
        return self.student_study_set(study_set_id, owner_user_id)

    def delete_student_study_set(self, study_set_id, owner_user_id):
        with self.lock:
            item = self.student_study_course(study_set_id, owner_user_id)
            if not item:
                return False
            active = self.db.execute("SELECT 1 FROM jobs WHERE course_id=? AND status IN ('queued','running') LIMIT 1",
                                     (item['course_id'],)).fetchone()
            if active:
                raise HttpError(409, 'study_set_id', 'wait for generation to finish before deleting this study set',
                                code='STUDY_SET_BUSY')
            with self.db:
                self.db.execute('DELETE FROM student_upload_requests WHERE study_set_id=?', (study_set_id,))
                self.db.execute('DELETE FROM student_outline_requests WHERE study_set_id=?', (study_set_id,))
                self.db.execute('DELETE FROM student_study_materials WHERE study_set_id=?', (study_set_id,))
                self.db.execute('DELETE FROM student_generation_requests WHERE study_set_id=?', (study_set_id,))
                self.db.execute('DELETE FROM student_content_reports WHERE study_set_id=?', (study_set_id,))
                self.db.execute('DELETE FROM course_clip_views WHERE session_id IN '
                                '(SELECT session_id FROM course_sessions WHERE course_id=?)', (item['course_id'],))
                self.db.execute('DELETE FROM student_study_sets WHERE study_set_id=? AND owner_user_id=?',
                                (study_set_id, owner_user_id))
                tables = [row['name'] for row in self.db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
                for table in tables:
                    columns = {row['name'] for row in self.db.execute(f'PRAGMA table_info("{table}")').fetchall()}
                    if 'course_id' in columns and table != 'courses':
                        self.db.execute(f'DELETE FROM "{table}" WHERE course_id=?', (item['course_id'],))
                self.db.execute('DELETE FROM courses WHERE course_id=?', (item['course_id'],))
            course_id = item['course_id']
        self.cleanup_owned_course_files([course_id])
        return True

    def rotate_class_code(self, class_id, owner_id):
        with self.lock:
            if not self.q('SELECT 1 FROM classes WHERE class_id=? AND owner_id=?', (class_id, owner_id)):
                return None
            for _ in range(20):
                code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(6))
                try:
                    self.x('UPDATE classes SET join_code=? WHERE class_id=?', (code, class_id))
                    return self.class_record(class_id)
                except sqlite3.IntegrityError:
                    continue
        raise HttpError(500, 'class', 'could not rotate the class code')

    def join_class(self, class_id, user_id):
        with self.lock:
            if not self.class_record(class_id):
                return False
            self.x('INSERT OR IGNORE INTO class_memberships VALUES (?,?,?)', (class_id, user_id, now()))
            return True

    def remove_class_member(self, class_id, owner_id, user_id):
        with self.lock, self.db:
            owner = self.db.execute('SELECT 1 FROM classes WHERE class_id=? AND owner_id=?',
                                    (class_id, owner_id)).fetchone()
            if not owner:
                return None
            return self.db.execute('DELETE FROM class_memberships WHERE class_id=? AND user_id=?',
                                   (class_id, user_id)).rowcount == 1

    def class_members(self, class_id, owner_id):
        with self.lock:
            owner = self.db.execute('SELECT 1 FROM classes WHERE class_id=? AND owner_id=?',
                                    (class_id, owner_id)).fetchone()
            if not owner:
                return None
            return self.q('SELECT user_id,joined_at FROM class_memberships WHERE class_id=? '
                          'ORDER BY joined_at,user_id', (class_id,))

    def create_unit(self, class_id, owner_id, title):
        cls = self.class_record(class_id)
        if not cls or cls['owner_id'] != owner_id:
            return None
        course = self.create_course(title, owner_id=owner_id, class_id=class_id)
        with self.lock, self.db:
            order = self.db.execute('SELECT COALESCE(MAX(unit_order),-1)+1 FROM courses '
                                    'WHERE class_id=? AND archived_at IS NULL', (class_id,)).fetchone()[0]
            self.db.execute('UPDATE courses SET unit_order=? WHERE course_id=?', (order, course['course_id']))
        return self.unit_record(course['course_id'])

    def unit_record(self, course_id):
        rows = self.q('SELECT * FROM courses WHERE course_id=? AND class_id IS NOT NULL', (course_id,))
        return rows[0] if rows else None

    def units_for_class(self, class_id, owner_id=None, student_visible=False):
        cls = self.class_record(class_id)
        if not cls or (owner_id and cls['owner_id'] != owner_id):
            return None
        rows = self.q('SELECT c.course_id,c.class_id,c.title,c.join_code,c.created_at,c.unit_order,c.archived_at,'
                      'CASE WHEN r.decision=\'approved\' THEN 1 ELSE 0 END AS approved '
                      'FROM courses c LEFT JOIN course_versions v USING(course_id) '
                      'LEFT JOIN course_reviews r ON r.course_id=c.course_id AND r.version=COALESCE(v.version,0) '
                      'WHERE c.class_id=? AND (?=0 OR (c.archived_at IS NULL AND r.decision=\'approved\')) '
                      'ORDER BY c.unit_order,c.created_at,c.course_id', (class_id, int(student_visible)))
        return rows

    def unit_progress(self, course_id, user_id):
        session = self.account_course_session(course_id, user_id)
        if not session:
            return {'started': False, 'answers': 0, 'objectives_complete': 0, 'objectives_need_review': 0,
                    'objectives_total': len({clip['objective_id'] for clip in self.clips(course_id)}),
                    'clips_viewed': 0, 'clips_total': len(self.clips(course_id))}
        sid, version = session['session_id'], session['version']
        states = self.session_progress(course_id, version, sid)
        statuses = [progress['remediation_state'].get('objective_status') for progress in states.values()]
        count = len(self.current_account_answers(course_id, session))
        clips = {(clip['objective_id'], clip['variant_id']) for clip in self.clips(course_id, version)}
        objective_total = len({objective_id for objective_id, _ in clips})
        viewed = {(row['objective_id'], row['variant_id']) for row in
                  self.q('SELECT objective_id,variant_id FROM course_clip_views WHERE session_id=?', (sid,))}
        return {'started': True, 'answers': count, 'objectives_complete': statuses.count('complete'),
                'objectives_need_review': statuses.count('needs_review'),
                'objectives_total': objective_total, 'clips_viewed': len(clips & viewed), 'clips_total': len(clips)}

    def rename_unit(self, class_id, owner_id, course_id, title):
        with self.lock, self.db:
            cursor = self.db.execute('UPDATE courses SET title=? WHERE class_id=? AND course_id=? '
                                     'AND EXISTS (SELECT 1 FROM classes WHERE class_id=? AND owner_id=?) '
                                     'AND archived_at IS NULL', (title, class_id, course_id, class_id, owner_id))
            return bool(cursor.rowcount)

    def reorder_units(self, class_id, owner_id, unit_ids):
        with self.lock:
            units = self.units_for_class(class_id, owner_id=owner_id)
            if units is None:
                return None
            current = {unit['course_id'] for unit in units if not unit['archived_at']}
            if not isinstance(unit_ids, list) or len(unit_ids) != len(current) or set(unit_ids) != current:
                return False
            with self.db:
                for order, course_id in enumerate(unit_ids):
                    self.db.execute('UPDATE courses SET unit_order=? WHERE class_id=? AND course_id=?',
                                    (order, class_id, course_id))
            return True

    def archive_unit(self, class_id, owner_id, course_id):
        with self.lock, self.db:
            cursor = self.db.execute('UPDATE courses SET archived_at=? WHERE class_id=? AND course_id=? '
                                     'AND EXISTS (SELECT 1 FROM classes WHERE class_id=? AND owner_id=?) '
                                     'AND archived_at IS NULL', (now(), class_id, course_id, class_id, owner_id))
            return bool(cursor.rowcount)

    def delete_owned_data(self, owner_id, *, commit=False):
        """Delete owned database rows, joining the account transaction when connections are shared."""
        if commit:
            with self.lock, self.db:
                return self._delete_owned_data_rows(owner_id)
        with self.lock:
            return self._delete_owned_data_rows(owner_id)

    def _delete_owned_data_rows(self, owner_id):
        self.db.execute('DELETE FROM student_analytics_events WHERE owner_user_id=?', (owner_id,))
        self.db.execute('DELETE FROM student_content_reports WHERE owner_user_id=?', (owner_id,))
        self.db.execute('DELETE FROM student_outline_requests WHERE study_set_id IN '
                        '(SELECT study_set_id FROM student_study_sets WHERE owner_user_id=?)', (owner_id,))
        self.db.execute('DELETE FROM student_upload_requests WHERE study_set_id IN '
                        '(SELECT study_set_id FROM student_study_sets WHERE owner_user_id=?)', (owner_id,))
        self.db.execute('DELETE FROM student_generation_requests WHERE study_set_id IN '
                        '(SELECT study_set_id FROM student_study_sets WHERE owner_user_id=?)', (owner_id,))
        self.db.execute('DELETE FROM student_study_materials WHERE study_set_id IN '
                        '(SELECT study_set_id FROM student_study_sets WHERE owner_user_id=?)', (owner_id,))
        self.db.execute('DELETE FROM student_study_sets WHERE owner_user_id=?', (owner_id,))
        class_ids = [row['class_id'] for row in self.db.execute(
            'SELECT class_id FROM classes WHERE owner_id=?', (owner_id,)).fetchall()]
        if class_ids:
            class_placeholders = ','.join('?' for _ in class_ids)
            course_rows = self.db.execute(
                f'SELECT course_id FROM courses WHERE owner_id=? OR class_id IN ({class_placeholders})',
                (owner_id, *class_ids)).fetchall()
        else:
            course_rows = self.db.execute('SELECT course_id FROM courses WHERE owner_id=?', (owner_id,)).fetchall()
        course_ids = [row['course_id'] for row in course_rows]
        if not course_ids and not class_ids:
            return []

        placeholders = ','.join('?' for _ in course_ids)
        if course_ids:
            active = self.db.execute(
                f"SELECT 1 FROM jobs WHERE course_id IN ({placeholders}) "
                "AND status IN ('queued','running') LIMIT 1", course_ids).fetchone()
            if active:
                raise HttpError(409, 'account', 'wait for course generation to finish before deleting this account',
                                code='ACCOUNT_DATA_BUSY')

        if class_ids:
            class_placeholders = ','.join('?' for _ in class_ids)
            self.db.execute(f'DELETE FROM class_memberships WHERE class_id IN ({class_placeholders})', class_ids)

        if course_ids:
            # Remove session-linked views first, then every table carrying a course_id.
            self.db.execute(f'DELETE FROM course_clip_views WHERE session_id IN '
                            f'(SELECT session_id FROM course_sessions WHERE course_id IN ({placeholders}))',
                            course_ids)
            tables = [row['name'] for row in self.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
            for table in tables:
                columns = {row['name'] for row in self.db.execute(f'PRAGMA table_info("{table}")').fetchall()}
                if 'course_id' in columns and table != 'courses':
                    self.db.execute(f'DELETE FROM "{table}" WHERE course_id IN ({placeholders})', course_ids)
            self.db.execute(f'DELETE FROM courses WHERE course_id IN ({placeholders})', course_ids)

        if class_ids:
            class_placeholders = ','.join('?' for _ in class_ids)
            self.db.execute(f'DELETE FROM classes WHERE class_id IN ({class_placeholders})', class_ids)
        return course_ids

    def cleanup_owned_course_files(self, course_ids):
        root = (self.data_dir / 'courses').resolve()
        for course_id in course_ids:
            if not isinstance(course_id, str) or not COURSE_ID.fullmatch(course_id):
                continue
            candidate = root / course_id
            if candidate.is_symlink():
                LOG.error('account_delete_path_rejected course=%s', course_id)
                continue
            target = candidate.resolve()
            if target.parent != root:
                LOG.error('account_delete_path_rejected course=%s', course_id)
                continue
            try:
                if target.is_dir():
                    shutil.rmtree(target)
                elif target.exists():
                    target.unlink()
            except OSError as error:
                LOG.error('account_delete_media_cleanup_failed course=%s type=%s',
                          course_id, type(error).__name__)

    def record_student_analytics_event(self, event_id, owner_user_id, event_name, study_set_id=None,
                                      days_since_prior=None):
        with self.lock, self.db:
            if event_name == 'return_session_started':
                last_study = self.db.execute(
                    "SELECT MAX(occurred_at) FROM student_analytics_events WHERE owner_user_id=? "
                    "AND event_name IN ('first_question_answered','topic_completed','study_set_completed')",
                    (owner_user_id,)).fetchone()[0]
                if last_study:
                    prior = datetime.strptime(last_study, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
                    days_since_prior = max(0, (datetime.now(timezone.utc) - prior).days)
            cursor = self.db.execute('INSERT OR IGNORE INTO student_analytics_events '
                                     '(event_id,owner_user_id,event_name,study_set_id,occurred_at,days_since_prior) '
                                     'VALUES (?,?,?,?,?,?)',
                                     (event_id, owner_user_id, event_name, study_set_id, now(), days_since_prior))
            return bool(cursor.rowcount)

    def student_analytics_summary(self):
        return self.q('SELECT event_name,COUNT(*) AS count,COUNT(DISTINCT owner_user_id) AS users,'
                      'MIN(occurred_at) AS first_seen,MAX(occurred_at) AS last_seen '
                      'FROM student_analytics_events GROUP BY event_name ORDER BY event_name')

    def student_analytics_retention(self):
        rows = self.q("SELECT COUNT(DISTINCT CASE WHEN event_name='first_question_answered' "
                       "THEN owner_user_id END) AS activated_users, "
                       "COUNT(DISTINCT CASE WHEN event_name='return_session_started' "
                       "AND days_since_prior BETWEEN 1 AND 7 THEN owner_user_id END) AS retained_7_day_users, "
                       "COUNT(DISTINCT CASE WHEN event_name='return_session_started' "
                       "AND days_since_prior BETWEEN 1 AND 30 THEN owner_user_id END) AS retained_30_day_users "
                       'FROM student_analytics_events')
        result = rows[0]
        activated = result['activated_users']
        result['retained_7_day_rate'] = round(result['retained_7_day_users'] / activated, 4) if activated else None
        result['retained_30_day_rate'] = round(result['retained_30_day_users'] / activated, 4) if activated else None
        return result

    def student_generation_cost_summary(self):
        rows = self.q('SELECT j.job_id,j.status,j.report FROM jobs j JOIN student_study_sets s ON s.course_id=j.course_id')
        result = {'jobs': len(rows), 'ready_jobs': 0, 'failed_jobs': 0, 'estimated_provider_cost_usd': 0.0,
                  'gemini_estimated_cost_usd': 0.0, 'tts_estimated_cost_usd': 0.0,
                  'tts_provider_calls': 0, 'tts_provider_characters': 0, 'render_seconds': 0.0,
                  'jobs_with_cost_estimate': 0}
        for row in rows:
            result['ready_jobs'] += row['status'] == 'done'
            result['failed_jobs'] += row['status'] == 'failed'
            try:
                report = json.loads(row['report'] or '{}')
            except (TypeError, ValueError):
                report = {}
            if not isinstance(report, dict):
                report = {}
            usage = report.get('provider_usage')
            if not isinstance(usage, dict):
                usage = {}
            if isinstance(usage.get('estimated_provider_cost_usd'), (int, float)):
                result['estimated_provider_cost_usd'] += usage['estimated_provider_cost_usd']
                result['jobs_with_cost_estimate'] += 1
            for key in ('gemini_estimated_cost_usd', 'tts_estimated_cost_usd'):
                if isinstance(usage.get(key), (int, float)):
                    result[key] += usage[key]
            for key in ('tts_provider_calls', 'tts_provider_characters'):
                if isinstance(usage.get(key), int):
                    result[key] += usage[key]
            if isinstance(report.get('render_seconds'), (int, float)):
                result['render_seconds'] += report['render_seconds']
        for key in ('estimated_provider_cost_usd', 'gemini_estimated_cost_usd',
                    'tts_estimated_cost_usd', 'render_seconds'):
            result[key] = round(result[key], 5 if key != 'render_seconds' else 3)
        return result

    def add_feedback(self, rating, text, email=None, user_id=None):
        with self.lock, self.db:
            cursor = self.db.execute('INSERT INTO feedback(rating,text,email,user_id,submitted_at) VALUES (?,?,?,?,?)',
                                     (rating, text, email, user_id, now()))
            return cursor.lastrowid

    def feedback_items(self, rating=None, date_from=None, date_to=None):
        clauses, values = [], []
        if rating is not None:
            clauses.append('rating=?'); values.append(rating)
        if date_from:
            clauses.append('date(submitted_at)>=?'); values.append(date_from)
        if date_to:
            clauses.append('date(submitted_at)<=?'); values.append(date_to)
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        return self.q('SELECT feedback_id,rating,text,email,submitted_at FROM feedback' + where +
                      ' ORDER BY submitted_at DESC,feedback_id DESC', values)

    def add_waitlist(self, email, role, school):
        with self.lock, self.db:
            self.db.execute('INSERT OR IGNORE INTO waitlist(email,role,school,created_at) VALUES (?,?,?,?)',
                            (email, role, school, now()))

    def waitlist_entries(self):
        return self.q('SELECT email,role,school,created_at FROM waitlist ORDER BY created_at DESC,waitlist_id DESC')

    def add_testimonial(self, name, role, quote, permission_date):
        with self.lock, self.db:
            cursor = self.db.execute('INSERT INTO testimonials(name,role,quote,permission_date,published,created_at) '
                                     'VALUES (?,?,?,?,0,?)', (name, role, quote, permission_date, now()))
            return cursor.lastrowid

    def update_testimonial(self, testimonial_id, published):
        with self.lock, self.db:
            row = self.db.execute('SELECT permission_date FROM testimonials WHERE testimonial_id=?',
                                  (testimonial_id,)).fetchone()
            if not row:
                return None
            if published and not row['permission_date']:
                return False
            self.db.execute('UPDATE testimonials SET published=? WHERE testimonial_id=?',
                            (int(published), testimonial_id))
            return True

    def published_testimonials(self):
        return self.q('SELECT testimonial_id,name,role,quote,permission_date FROM testimonials '
                      'WHERE published=1 AND permission_date IS NOT NULL ORDER BY testimonial_id')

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
                "AND (s.user_id IS NOT NULL OR s.expires_at > ?))", (cutoff, current_text)).fetchall()
            for candidate in candidates:
                version_id, course_id = candidate['version_id'], candidate['course_id']
                self.db.execute('BEGIN IMMEDIATE')
                try:
                    live = self.db.execute('SELECT 1 FROM course_sessions WHERE version_id = ? '
                                            'AND (user_id IS NOT NULL OR expires_at > ?) LIMIT 1',
                                            (version_id, current_text)).fetchone()
                    if live:
                        self.db.rollback()
                        LOG.info('version_cleanup_skipped course=%s version=%s reason=live_session', course_id, version_id)
                        continue
                    self.db.execute('DELETE FROM course_attempts WHERE version_id=? AND NOT EXISTS ('
                                    'SELECT 1 FROM course_sessions s WHERE s.session_id=course_attempts.session_id '
                                    'AND s.user_id IS NOT NULL)', (version_id,))
                    for table in ('course_progress', 'course_reviews', 'jobs', 'clips', 'questions'):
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
                data = {**q, 'question_id': qid, 'stable_question_id': q['question_id']}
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

    def account_course_session(self, course_id, user_id):
        rows = self.q('SELECT * FROM course_sessions WHERE course_id=? AND user_id=?', (course_id, user_id))
        return rows[0] if rows else None

    def refresh_account_course_session(self, course_id, user_id):
        with self.lock, self.db:
            session = self.account_course_session(course_id, user_id)
            version = self.course_version(course_id)
            if not session or session['version'] >= version:
                return session
            old_version = session['version']
            version_id = self.active_version_id(course_id)
            old_questions = self.questions(course_id, old_version)
            questions = self.questions(course_id, version)

            def stable(row):
                return row['objective_id'], json.loads(row['data']).get('stable_question_id', row['question_id'])

            old_by_stable = {stable(row): row for row in old_questions}
            new_by_stable = {stable(row): row for row in questions}
            replacements = {row['question_id']: new_by_stable[key]['question_id']
                            for key, row in old_by_stable.items() if key in new_by_stable}
            old_clips = {(clip['objective_id'], clip['variant_id']) for clip in self.clips(course_id, old_version)}
            new_clips = {(clip['objective_id'], clip['variant_id']) for clip in self.clips(course_id, version)}
            def question_content(row):
                data = json.loads(row['data'])
                return tuple(data.get(field) for field in ('prompt', 'choices', 'correct_choice_id', 'feedback'))

            notice = {'previous_version': old_version, 'new_clips': len(new_clips - old_clips),
                      'new_questions': len(new_by_stable.keys() - old_by_stable.keys()),
                      'removed_questions': len(old_by_stable.keys() - new_by_stable.keys()),
                      'changed_questions': sum(
                          question_content(new_by_stable[key]) != question_content(old_by_stable[key])
                          for key in new_by_stable.keys() & old_by_stable.keys())}
            sid = session['session_id']
            old_ids = {row['question_id']: key[1] for key, row in old_by_stable.items()}
            for attempt in self.q('SELECT attempt_id,request FROM course_attempts '
                                  'WHERE session_id=? AND version=? AND stable_question_id IS NULL',
                                  (sid, old_version)):
                stable_id = old_ids.get(json.loads(attempt['request']).get('question_id'))
                if stable_id:
                    self.db.execute('UPDATE course_attempts SET stable_question_id=? WHERE attempt_id=?',
                                    (stable_id, attempt['attempt_id']))
            states = self.session_progress(course_id, old_version, sid)
            for objective_id, progress in states.items():
                next_questions = [row for row in questions if row['objective_id'] == objective_id]
                required = [row['question_id'] for row in next_questions
                            if _question_data(row)['role'] == 'required']
                if not required:
                    continue
                state = progress['remediation_state']
                satisfied = [replacements[q] for q in state.get('satisfied_question_ids', []) if q in replacements]
                remaining = [qid for qid in required if qid not in satisfied]
                updated = {'satisfied_question_ids': satisfied, 'asked_retry_ids': [], 'remediation_count': 0,
                           'expected_question_id': remaining[0] if remaining else None,
                           'objective_status': 'in_progress' if remaining else 'complete'}
                self.db.execute('INSERT INTO course_progress (course_id,version,session_id,objective_id,state,'
                                'updated_at,revision,version_id) VALUES (?,?,?,?,?,?,?,?)',
                                (course_id, version, sid, objective_id, json.dumps(updated), now(),
                                 progress['revision'] + 1, version_id))
            self.db.execute('UPDATE course_sessions SET version=?,version_id=?,version_update=? WHERE session_id=?',
                            (version, version_id, json.dumps(notice), sid))
            return self.account_course_session(course_id, user_id)

    def current_account_answers(self, course_id, session):
        questions = {(row['objective_id'], json.loads(row['data']).get('stable_question_id', row['question_id'])):
                     row['question_id'] for row in self.questions(course_id, session['version'])}
        attempts = self.q('SELECT objective_id,stable_question_id,request,result FROM course_attempts '
                          'WHERE session_id=? AND stable_question_id IS NOT NULL ORDER BY created_at,rowid',
                          (session['session_id'],))
        latest = {}
        for attempt in attempts:
            key = (attempt['objective_id'], attempt['stable_question_id'])
            if key in questions:
                latest[key] = {'question_id': questions[key], 'objective_id': key[0],
                               'selected_choice_id': json.loads(attempt['request']).get('selected_choice_id'),
                               'correct': json.loads(attempt['result']).get('correct')}
        return list(latest.values())

    def create_course_session(self, course_id, token, client_key, user_id=None):
        created = datetime.now(timezone.utc)
        session_id = str(uuid.uuid4())
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        expires = created + timedelta(days=30)
        created_text = created.strftime('%Y-%m-%dT%H:%M:%SZ')
        expires_text = expires.strftime('%Y-%m-%dT%H:%M:%SZ')
        occurred = time.time()
        with self.lock:
            if user_id:
                existing = self.account_course_session(course_id, user_id)
                if existing:
                    return {key: existing[key] for key in ('session_id', 'version', 'version_id')}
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
                                '(session_id,course_id,version,token_hash,created_at,last_seen_at,expires_at,version_id,user_id) '
                                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                                (session_id, course_id, version, token_hash, created_text, created_text, expires_text,
                                 version_id, user_id))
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
            session = self.course_session(session_id)
            stable_id = None
            if session and session.get('user_id'):
                qid = request.get('question_id')
                row = self.db.execute('SELECT data FROM questions WHERE course_id=? AND version=? AND question_id=?',
                                      (course_id, version, qid)).fetchone()
                stable_id = json.loads(row['data']).get('stable_question_id', qid) if row else None
            self.db.execute('INSERT INTO course_attempts '
                            '(attempt_id,course_id,version,session_id,objective_id,request,result,created_at,version_id,'
                            'stable_question_id) VALUES (?,?,?,?,?,?,?,?,?,?)',
                            (attempt_id, course_id, version, session_id, objective_id,
                             json.dumps(request, ensure_ascii=False), json.dumps(result, ensure_ascii=False), now(),
                             version_id, stable_id))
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
                'SELECT 1 FROM course_sessions WHERE course_id = ? AND version_id = ? '
                'AND (user_id IS NOT NULL OR expires_at > ?) LIMIT 1',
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


def clip_view(row, teacher=True, preview_key=None, include_sources=False):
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
    elif include_sources:
        out['source_refs'] = script.get('source_refs', [])
    return out


def question_view(row, teacher=True, include_sources=False):
    data = json.loads(row['data'])
    out = {'question_id': row['question_id'], 'objective_id': row['objective_id'], 'prompt': data['prompt'],
           'choices': data['choices']}
    if teacher:
        out.update(correct_choice_id=data['correct_choice_id'], feedback=data['feedback'],
                   source_refs=data.get('source_refs', []), objective_label=row['objective_label'] or '')
    elif include_sources:
        out['source_refs'] = data.get('source_refs', [])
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


def make_courses_app(store, data_dir, teacher_token, worker=None, allow_legacy_bearer=False, allowed_origins=None,
                     account_store=None, admin_token=None):
    data_dir = Path(data_dir)
    courses_root = data_dir / 'courses'
    # BIO101 retains its legacy attempt cache; course attempts use the durable SQLite table below.
    attempts = AttemptCache()
    course_attempt_lock = threading.RLock()
    failed_auth, auth_lock = {}, threading.Lock()
    account_store = account_store or accounts.AccountStore(
        data_dir / 'courses.db', data_dir / 'emails', connection=store.db, lock=store.lock)
    account_store.owned_data_deleter = lambda user_id: store.delete_owned_data(
        user_id, commit=account_store.db is not store.db)
    account_store.owned_data_cleanup = store.cleanup_owned_course_files
    admin_token = admin_token if admin_token is not None else os.environ.get('CLIPCADEMY_ADMIN_TOKEN')
    allowed_origins = set(allowed_origins or [])
    response_headers = threading.local()

    def student_generation_notice():
        return os.environ.get('CLIPCADEMY_STUDENT_DATA_NOTICE', '').strip()[:1500]

    def student_generation_enabled():
        enabled = os.environ.get('CLIPCADEMY_STUDENT_GENERATION_ENABLED', '').strip().lower() in ('1', 'true', 'yes')
        paid_service_confirmed = os.environ.get('CLIPCADEMY_STUDENT_GEMINI_PAID_SERVICE_CONFIRMED', '') \
            .strip().lower() in ('1', 'true', 'yes')
        return enabled and paid_service_confirmed and bool(student_generation_notice())

    def student_daily_job_limit():
        try:
            return max(1, min(5, int(os.environ.get('CLIPCADEMY_STUDENT_DAILY_JOBS', '1'))))
        except ValueError:
            return 1

    def student_daily_quota(user_id):
        today = datetime.now(timezone.utc).strftime('%Y-%m-%dT00:00:00Z')
        rows = store.q('SELECT COUNT(*) AS count FROM student_generation_requests r '
                       'JOIN student_study_sets s USING(study_set_id) WHERE s.owner_user_id=? AND r.created_at>=?',
                       (user_id, today))
        count = rows[0]['count']
        return max(0, student_daily_job_limit() - count)

    def same_origin(environ, origin):
        host = environ.get('HTTP_HOST')
        scheme = environ.get('wsgi.url_scheme')
        return bool(host and scheme in ('http', 'https') and origin == f'{scheme}://{host}')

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

    def require_admin(environ):
        supplied = environ.get('HTTP_X_ADMIN_TOKEN', '')
        auth = environ.get('HTTP_AUTHORIZATION', '')
        if auth.startswith('Bearer '):
            supplied = auth[7:]
        if not admin_token or not hmac.compare_digest(str(supplied).encode(), str(admin_token).encode()):
            raise HttpError(401, 'admin', 'admin authorization required')

    def public_email(value, required=False):
        if value is None and not required:
            return None
        if not isinstance(value, str) or len(value) > 254:
            raise HttpError(400, 'email', 'email must be a valid address of at most 254 characters')
        value = value.strip().casefold()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise HttpError(400, 'email', 'email must be a valid address')
        return value

    def teacher_session_token(environ):
        for part in environ.get('HTTP_COOKIE', '').split(';'):
            key, sep, value = part.strip().partition('=')
            if sep and key == 'clipcademy_teacher':
                return value
        return ''

    def require_teacher(environ, mutation=False):
        account_token = account_cookie_token(environ)
        account = account_store.session(account_token) if account_token else None
        if account and account['role'] == 'teacher':
            if not account_profile_complete(account):
                raise HttpError(403, 'profile', 'finish your profile before using ClipCademy',
                                code='PROFILE_INCOMPLETE')
            if mutation:
                csrf = environ.get('HTTP_X_CSRF_TOKEN', '')
                digest = hashlib.sha256(csrf.encode()).hexdigest() if csrf else ''
                if not digest or not hmac.compare_digest(account['csrf_hash'], digest):
                    raise HttpError(403, 'csrf_token', 'refresh the page before making this change',
                                    code='CSRF_INVALID')
            return account_token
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
            raise HttpError(401, 'Authorization', 'shared teacher login is disabled',
                            code='LEGACY_LOGIN_DISABLED')
        origin = environ.get('HTTP_ORIGIN')
        if origin and origin not in allowed_origins and not same_origin(environ, origin):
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

    def account_cookie_token(environ):
        for part in environ.get('HTTP_COOKIE', '').split(';'):
            key, sep, value = part.strip().partition('=')
            if sep and key == 'clipcademy_session':
                return value
        return ''

    def account_profile_complete(user):
        return bool(user and user['email'] and user['display_name'].strip() and user['age_confirmed_at'])

    def account_session(environ, mutation=False, allow_incomplete=False):
        token = account_cookie_token(environ)
        session = account_store.session(token) if token else None
        if not session:
            raise HttpError(401, 'session', 'sign in to continue', code='SESSION_REQUIRED')
        if not allow_incomplete and not account_profile_complete(session):
            raise HttpError(403, 'profile', 'finish your profile before using ClipCademy',
                            code='PROFILE_INCOMPLETE')
        if mutation:
            csrf = environ.get('HTTP_X_CSRF_TOKEN', '')
            digest = hashlib.sha256(csrf.encode()).hexdigest() if csrf else ''
            if not digest or not hmac.compare_digest(session['csrf_hash'], digest):
                raise HttpError(403, 'csrf_token', 'refresh the page before making this change', code='CSRF_INVALID')
        return token, session

    def account_sign_in(environ):
        body = read_json(environ)
        email, password = body.get('email'), body.get('password')
        address = environ.get('REMOTE_ADDR') or 'unknown'
        if account_store.signin_limited(email, address):
            raise HttpError(429, 'credentials', 'too many sign-in attempts; try again in 15 minutes',
                            code='SIGNIN_RATE_LIMIT', details={'retry_after_seconds': 900})
        user = account_store.authenticate(email, password)
        if not user:
            account_store.record_signin_failure(email, address)
            raise HttpError(401, 'credentials', 'email or password is incorrect', code='SIGNIN_FAILED')
        account_store.clear_signin_failures(email, address)
        device = next((value.partition('=')[2] for value in environ.get('HTTP_COOKIE', '').split(';')
                       if value.strip().startswith('clipcademy_device=')), '')
        trusted_user_id = account_store.trusted_device_user(email, device)
        if trusted_user_id != user['user_id']:
            account_store.begin_signin(user['user_id'], user['email'])
            return 202, {'verification_required': True, 'delivery': 'email'}
        return account_session_response(user)

    def account_session_response(user, remember=False):
        created = account_store.create_session(user['user_id'])
        response_headers.items.append(('Set-Cookie',
            f"clipcademy_session={created['session_token']}; Path=/; Max-Age=28800; HttpOnly; Secure; SameSite=Lax"))
        if remember:
            device = secrets.token_urlsafe(32)
            account_store.remember_device(user['user_id'], device)
            response_headers.items.append(('Set-Cookie',
                f"clipcademy_device={device}; Path=/; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax"))
        return 200, account_view(user, created['csrf_token'], created['expires_at'])

    def account_view(user, csrf, expires_at):
        return {'csrf_token': csrf, 'expires_at': expires_at,
                'user': {**{key: user[key] for key in ('user_id', 'email', 'display_name', 'role')},
                         'profile_complete': account_profile_complete(user),
                         'needs_age_confirmation': not bool(user['age_confirmed_at'])}, 'signed_in': True}

    def account_sign_out(environ):
        token, _ = account_session(environ, mutation=True, allow_incomplete=True)
        account_store.revoke_session(token)
        response_headers.items.append(('Set-Cookie',
            'clipcademy_session=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax'))
        return 200, {'signed_out': True}

    def course_or_404(course_id, environ=None, owner_role='teacher'):
        course = store.course(course_id) if COURSE_ID.match(course_id or '') else None
        if not course:
            raise HttpError(404, 'course_id', 'no such course')
        if environ:
            account_token = account_cookie_token(environ)
            user = account_store.session(account_token) if account_token else None
            if course.get('owner_id') != (user['user_id'] if user and user['role'] == owner_role else None):
                raise HttpError(404, 'course_id', 'no such course')
        return course

    def upload(environ, course_id, raw_name, owner_role='teacher', study_set_id=None):
        course = course_or_404(course_id, environ, owner_role=owner_role)
        student_upload = owner_role == 'student'
        idempotency_key = environ.get('HTTP_IDEMPOTENCY_KEY', '')
        if student_upload and not student_generation_enabled():
            raise HttpError(503, 'generation', 'student note processing is not enabled',
                            code='STUDENT_GENERATION_DISABLED')
        if student_upload and environ.get('HTTP_X_NOTES_RIGHTS_CONFIRMED') != 'true':
            raise HttpError(400, 'notes_rights', 'confirm that you own these notes or have permission to process them',
                            code='NOTES_RIGHTS_REQUIRED')
        if student_upload and not re.fullmatch(r'[A-Za-z0-9._:-]{8,100}', idempotency_key):
            raise HttpError(400, 'idempotency_key', 'include a valid Idempotency-Key header',
                            code='IDEMPOTENCY_KEY_REQUIRED')
        store.record_edge_event(edge_client_key(environ), 'student_upload' if student_upload else 'teacher_upload',
                                10, 900, 'UPLOAD_RATE_LIMIT')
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
        digest = hashlib.sha256(data).hexdigest()
        if student_upload:
            previous = store.student_upload_request(study_set_id, idempotency_key)
            if previous:
                if not hmac.compare_digest(previous['content_hash'], digest):
                    raise HttpError(409, 'idempotency_key', 'this upload key was already used for different notes',
                                    code='IDEMPOTENCY_CONFLICT')
                return 201, {'name': previous['name'], 'size': previous['byte_size'],
                             'filename': previous['filename']}
        materials = store.materials(course['course_id'])
        if len(materials) >= MAX_UPLOAD_COUNT:
            raise HttpError(413, 'file', 'a draft can contain at most two source files',
                            code='UPLOAD_COUNT_LIMIT')
        if sum(item['size'] or 0 for item in materials) + length > MAX_TOTAL_UPLOAD:
            raise HttpError(413, 'file', 'the combined uploads are too large; use under 24 MiB total',
                            code='UPLOAD_TOTAL_LIMIT')
        safe = f'source_{secrets.token_hex(16)}{suffix}'
        folder = courses_root / course['course_id'] / 'uploads'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / safe).write_bytes(data)
        store.add_material(course['course_id'], safe, len(data))
        if student_upload:
            filename = re.sub(r'[\x00-\x1f\x7f]', '', decoded_name)[:150]
            media_type = SUPPORTED[suffix]
            material_id = store.add_student_study_material(study_set_id, safe, filename, media_type, len(data), digest)
            store.remember_student_upload(study_set_id, idempotency_key, material_id)
            store.x('UPDATE student_study_sets SET status=\'draft\',updated_at=? WHERE study_set_id=?',
                    (now(), study_set_id))
        return 201, {'name': safe, 'size': len(data)}

    def outline_settings(request):
        topic_cap = request.get('topic_cap', 4)
        if type(topic_cap) is not int or not 1 <= topic_cap <= 10:
            raise HttpError(400, 'topic_cap', 'topic cap must be a whole number from 1 to 10', code='INVALID_TOPIC_CAP')
        splitting = request.get('splitting_instructions', '')
        if splitting is None:
            splitting = ''
        if not isinstance(splitting, str) or len(splitting) > 1000:
            raise HttpError(400, 'splitting_instructions', 'splitting instructions must be text up to 1000 characters',
                            code='INVALID_SPLITTING_INSTRUCTIONS')
        return topic_cap, splitting.strip()

    def generation_materials(course_id):
        materials = store.materials(course_id)
        if not materials:
            raise HttpError(400, 'materials', 'upload at least one file first')
        if sum(item['size'] or 0 for item in materials) > MAX_TOTAL_UPLOAD:
            raise HttpError(413, 'materials', 'the combined uploads are too large; use under 24 MiB total')
        encoded_size = 1024 * len(materials)
        for item in materials:
            path = courses_root / course_id / 'uploads' / item['name']
            size = path.stat().st_size
            encoded_size += ((size + 2) // 3) * 4 if path.suffix.lower() == '.pdf' else size * 6
        if encoded_size > MAX_PROVIDER_REQUEST_BYTES:
            raise HttpError(413, 'materials', 'encoded provider input exceeds the 18 MiB request limit',
                            code='PROVIDER_PAYLOAD_LIMIT')
        return [courses_root / course_id / 'uploads' / item['name'] for item in materials]

    def source_hashes(paths):
        return {path.name: file_sha256(path) for path in paths}

    def outline(environ, course_id, method, owner_role='teacher', request_body=None):
        course = course_or_404(course_id, environ, owner_role=owner_role)
        if owner_role == 'student' and not student_generation_enabled():
            raise HttpError(503, 'generation', 'student note processing is not enabled',
                            code='STUDENT_GENERATION_DISABLED')
        if not course.get('owner_id'):
            raise HttpError(404, 'course_id', 'account-owned unit required')
        if method == 'DELETE':
            store.x('DELETE FROM generation_outlines WHERE course_id=?', (course_id,))
            return 200, {'cancelled': True}
        topic_cap, splitting = outline_settings(request_body if request_body is not None else read_json(environ))
        paths = generation_materials(course_id)
        signatures = source_hashes(paths)
        store.record_edge_event(edge_client_key(environ), 'student_outline' if owner_role == 'student' else 'teacher_outline',
                                15 if owner_role == 'teacher' else 2, 3600, 'OUTLINE_RATE_LIMIT')
        if worker is None or not hasattr(worker.pipeline, 'propose_outline'):
            raise HttpError(503, 'outline', 'outline provider is unavailable', code='OUTLINE_UNAVAILABLE')
        try:
            breakdown = worker.pipeline.propose_outline(course, paths, topic_cap, splitting)
            objectives = breakdown.get('objectives')
            if not isinstance(objectives, list) or not 1 <= len(objectives) <= topic_cap:
                raise ValueError('invalid objective count')
            topics = []
            for objective in objectives:
                for field in ('background', 'visual_style', 'character'):
                    objective.pop(field, None)
                label, rationale = objective['label'].strip(), objective['rationale'].strip()
                if not 1 <= len(label) <= 120 or not 1 <= len(rationale) <= 300 or '\n' in rationale:
                    raise ValueError('invalid outline topic')
                topics.append({'title': label, 'rationale': rationale})
        except Exception as error:
            LOG.warning('outline_failed course=%s error_type=%s', course_id, type(error).__name__)
            raise HttpError(502, 'outline', 'could not prepare a valid outline', code='OUTLINE_FAILED') from error
        reason = breakdown.get('reason')
        reason = reason.strip()[:500] if isinstance(reason, str) else ''
        if len(topics) < topic_cap and not reason:
            reason = f'The notes supported {len(topics)} topics out of the requested maximum of {topic_cap}.'
        if hasattr(worker.pipeline, 'estimate_outline'):
            try:
                estimate = worker.pipeline.estimate_outline(paths, len(topics))
            except (RuntimeError, ValueError) as error:
                raise HttpError(503, 'estimate', 'generation estimate is unavailable',
                                code='ESTIMATE_UNAVAILABLE') from error
        else:
            estimate = {'max_clips': len(topics) * 9, 'approx_seconds': len(topics) * 90,
                        'approx_usd': round(len(topics) * 0.40, 2)}
        outline_id = uuid.uuid4().hex
        payload = {'topic_cap': topic_cap, 'splitting_instructions': splitting, 'sources': signatures,
                   'breakdown': breakdown}
        store.x('INSERT INTO generation_outlines VALUES (?,?,?) ON CONFLICT(course_id) DO UPDATE SET '
                'outline_id=excluded.outline_id,payload=excluded.payload', (course_id, outline_id, json.dumps(payload)))
        return 200, {'outline_id': outline_id, 'topics': topics, 'reason': reason,
                     'estimate': estimate}

    def generate(environ, course_id):
        course = course_or_404(course_id, environ)
        request = read_json(environ)
        if course.get('owner_id'):
            with store.lock:
                return queue_generation(environ, course, request)
        return queue_generation(environ, course, request)

    def queue_generation(environ, course, request):
        course_id = course['course_id']
        approved = None
        if course.get('owner_id'):
            rows = store.q('SELECT payload FROM generation_outlines WHERE course_id=? AND outline_id=?',
                           (course_id, request.get('outline_id') if isinstance(request.get('outline_id'), str) else ''))
            if not rows:
                raise HttpError(409, 'outline_id', 'review and accept the current outline', code='OUTLINE_REQUIRED')
            approved = json.loads(rows[0]['payload'])
        topic_cap, splitting = outline_settings(approved or request)
        material_paths = generation_materials(course_id)
        if approved and approved['sources'] != source_hashes(material_paths):
            raise HttpError(409, 'outline_id', 'uploads changed, prepare a new outline', code='OUTLINE_STALE')
        metadata = {'topic_cap': topic_cap, 'splitting_instructions': splitting}
        if approved:
            breakdown = approved['breakdown']
            objectives = breakdown['objectives']
            premium = account_store.has_pilot_premium(course['owner_id'])
            for field, catalog_name, default in (('visual_style', 'styles', 'stick_figure'),
                                                  ('character', 'characters', None)):
                catalog = MEDIA[catalog_name]
                singular = 'style' if field == 'visual_style' else field
                unit_key, topic_key = f'unit_{singular}', f'topic_{singular}s'
                unit_default = request.get(unit_key, default)
                selections = request.get(topic_key, [None] * len(objectives))
                if not isinstance(selections, list) or len(selections) != len(objectives):
                    raise HttpError(400, topic_key, 'send one selection per topic')
                values = [value if value is not None else unit_default for value in selections]
                for value in ([unit_default] if unit_default is not None else []) + values:
                    if value is None and field == 'character':
                        continue
                    if not isinstance(value, str) or value not in catalog:
                        raise HttpError(400, topic_key, 'use a catalog ID')
                    if catalog[value]['tier'] == 'premium' and not premium:
                        raise HttpError(403, topic_key, 'this choice requires pilot Premium access',
                                        code='PREMIUM_REQUIRED')
                for objective, value in zip(objectives, values):
                    if value is not None:
                        objective[field] = value
            if 'topic_backgrounds' in request:
                backgrounds = request['topic_backgrounds']
                if not isinstance(backgrounds, list) or len(backgrounds) != len(objectives) or any(
                        not isinstance(background, str) or background not in BACKGROUNDS for background in backgrounds):
                    raise HttpError(400, 'topic_backgrounds', 'send one background catalog ID per topic')
                for objective, background in zip(objectives, backgrounds):
                    objective['background'] = background
            if 'topic_titles' in request:
                titles = request['topic_titles']
                if not isinstance(titles, list) or len(titles) != len(objectives) or any(
                        not isinstance(title, str) or not 1 <= len(title.strip()) <= 120 for title in titles):
                    raise HttpError(400, 'topic_titles', 'send one title of up to 120 characters per topic')
                for objective, title in zip(objectives, titles):
                    objective['label'] = title.strip()
            topic_cap = metadata['topic_cap'] = len(objectives)
            metadata.update(approved_breakdown=breakdown, approved_sources=approved['sources'])
        # The hourly limit counts only attempts that pass the checks below (they make no provider calls), so a
        # server that isn't set up yet doesn't use up the teacher's allowance.
        if worker is not None and hasattr(worker.pipeline, 'preflight'):
            try:
                metadata.update(worker.pipeline.preflight({**course, 'topic_cap': topic_cap},
                                                          material_paths, courses_root, store))
            except Exception as err:
                LOG.error('generation_preflight_failed course=%s error_type=%s', course['course_id'],
                          type(err).__name__)
                raise HttpError(503, 'generation', 'generation checks failed; review the server setup and try again',
                                code='PREFLIGHT_FAILED')
        store.record_edge_event(edge_client_key(environ), 'teacher_generate', 3, 600, 'GENERATION_RATE_LIMIT')
        job = store.create_job(course['course_id'], metadata=metadata)
        if approved and not store.student_study_set_by_course(course_id, course.get('owner_id')):
            store.x('DELETE FROM generation_outlines WHERE course_id=?', (course_id,))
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

    def student_job_view(job):
        out = job_view(job)
        if not out:
            return None
        metadata = json.loads(job.get('metadata_json') or '{}')
        if metadata.get('task') == 'student_outline':
            out['status'] = 'outline_ready' if job['status'] == 'done' else (
                'extracting' if job['status'] == 'running' else job['status'])
        else:
            out['status'] = 'ready' if job['status'] == 'done' else (
                'generating' if job['status'] == 'running' else job['status'])
        out['preflight'] = {}
        return out

    def teacher_course(course_id, environ=None):
        course = course_or_404(course_id, environ)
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

    def class_progress(course_id, environ=None):
        """US-61: how the active published version is going, for its teacher. Students are anonymous: they appear as
        "Student N" in join order, and no session token, token hash, session ID or IP digest leaves this function."""
        course = course_or_404(course_id, environ)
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

    def require_unit_member(course, environ, mutation=False):
        if not course.get('class_id'):
            if course.get('owner_id') and store.student_study_set_by_course(course['course_id'], course['owner_id']):
                token = account_cookie_token(environ)
                user = account_store.session(token) if token else None
                if not user or user['role'] != 'student' or user['user_id'] != course['owner_id']:
                    raise HttpError(404, 'course_id', 'no such active unit')
                study_set_id = store.student_study_set_by_course(course['course_id'], user['user_id'])
                set_state = store.student_study_set(study_set_id, user['user_id'])
                if not set_state or set_state['status'] != 'ready':
                    raise HttpError(404, 'course_id', 'no such active unit')
                if mutation:
                    _, user = account_session(environ, mutation=True)
                return user
            return
        _, user = account_session(environ, mutation=mutation)
        member = store.q('SELECT 1 FROM class_memberships WHERE class_id=? AND user_id=?',
                         (course['class_id'], user['user_id']))
        if course.get('archived_at') or user['role'] != 'student' or not member:
            raise HttpError(404, 'course_id', 'no such active unit')
        return user

    def student_course(code, environ):
        if (code or '').upper() == BIOLOGY_CODE:
            return 200, biology_class()
        course = store.course_by_code(code or '')
        if not course:
            raise HttpError(404, 'code', 'no class with that code')
        user = require_unit_member(course, environ)
        private_study_set = bool(store.student_study_set_by_course(course['course_id'], course.get('owner_id')))
        cid = course['course_id']
        token = environ.get('HTTP_X_SESSION_TOKEN', '')
        session = (store.refresh_account_course_session(cid, user['user_id']) if user else
                   store.course_session_for_token(token) if token else None)
        if not user and token and (not session or session['course_id'] != cid or session.get('user_id')):
            raise HttpError(401, 'session_token', 'this student session is invalid; rejoin the class')
        if session and not user and datetime.strptime(session['expires_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc) \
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
            view = clip_view(row, teacher=False, include_sources=private_study_set)
            if row['variant_id'].startswith('intro'):
                obj['clips'].append(view)
            else:
                obj['followups'][row['variant_id']] = view
        for row in store.questions(cid, version=version):
            if row['objective_id'] in objectives:
                obj = objectives[row['objective_id']]
                if _question_data(row)['role'] == 'retry':
                    obj['retries'][row['question_id']] = question_view(row, teacher=False,
                                                                         include_sources=private_study_set)
                else:
                    obj['questions'].append(question_view(row, teacher=False, include_sources=private_study_set))
        for obj in objectives.values():
            obj['clips'].sort(key=lambda c: variant_order(c['variant_id']))
        version_id = session['version_id'] if session else store.active_version_id(cid)
        output = {'title': course['title'], 'join_code': course['join_code'],
                     'version': version, 'version_id': version_id, 'objectives': list(objectives.values()),
                     **({'version_update': json.loads(session['version_update'])}
                        if user and session and session.get('version_update') else {})}
        if store.student_study_set_by_course(cid, course.get('owner_id')):
            output.pop('join_code', None)
        return 200, output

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
        user = require_unit_member(course, environ, mutation=True)
        if not store.clips(course['course_id']):
            raise HttpError(409, 'course', 'this class is not ready yet; ask your teacher to publish it')
        body = read_json(environ)
        session_id = body.get('session_id')
        session = store.course_session(session_id) if grading.is_uuid(session_id) else None
        token = environ.get('HTTP_X_SESSION_TOKEN', '')
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest() if token else ''
        owns_session = session and (session.get('user_id') == user['user_id'] if user else
                                    not session.get('user_id') and hmac.compare_digest(session['token_hash'], token_hash))
        if not owns_session or session['course_id'] != course['course_id']:
            raise HttpError(401, 'session_token', 'this student session is invalid; rejoin the class')
        if user:
            session = store.refresh_account_course_session(course['course_id'], user['user_id'])
        if not user and datetime.strptime(session['expires_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc) \
                <= datetime.now(timezone.utc):
            raise HttpError(401, 'session_token', 'this student session expired; rejoin the class')
        if body.get('version') != session['version'] or body.get('version_id') != session['version_id']:
            if user:
                objective_id = str(body.get('objective_id') or '')
                snapshot = store.progress_snapshot(course['course_id'], session['version'], session_id, objective_id)
                raise HttpError(409, 'course_version', 'this unit was updated', code='STATE_CONFLICT',
                                details={'snapshot': {**snapshot, 'session_id': session_id,
                                                      'objective_id': objective_id, 'version': session['version'],
                                                      'version_id': session['version_id']}})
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
        user = require_unit_member(course, environ, mutation=True)
        token = environ.get('HTTP_X_SESSION_TOKEN', '')
        session = (store.refresh_account_course_session(course['course_id'], user['user_id']) if user else
                   store.course_session_for_token(token) if token else None)
        if not session or session['course_id'] != course['course_id'] or (not user and session.get('user_id')):
            raise HttpError(401, 'session_token', 'this student session is invalid; rejoin the class')
        if not user and datetime.strptime(session['expires_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc) \
                <= datetime.now(timezone.utc):
            raise HttpError(401, 'session_token', 'this student session expired; rejoin the class')
        return course, session

    def progress_route(environ, code):
        """B1: every topic's grading state for this session, so a refresh or second tab resumes where grading is."""
        course, session = token_session(environ, code)
        return 200, {'session_id': session['session_id'], 'version': session['version'],
                     'version_id': session['version_id'],
                     **({'answers': store.current_account_answers(course['course_id'], session)}
                        if session.get('user_id') else {}),
                     **({'version_update': json.loads(session['version_update'])}
                        if session.get('version_update') else {}),
                     'objectives': store.session_progress(course['course_id'], session['version'],
                                                          session['session_id'])}

    def unit_view_route(environ, code):
        course, session = token_session(environ, code)
        if not session.get('user_id'):
            raise HttpError(404, 'course', 'account-backed unit required')
        body = read_json(environ)
        if body.get('version_id') != session['version_id']:
            raise HttpError(409, 'course_version', 'this unit was updated', code='STATE_CONFLICT',
                            details={'version_id': session['version_id']})
        clip_id = body.get('clip_id')
        clip = next((clip for clip in store.clips(course['course_id'], session['version'])
                     if clip['clip_id'] == clip_id), None)
        if not clip:
            raise HttpError(404, 'clip_id', 'clip not found in the active unit')
        store.x('INSERT OR IGNORE INTO course_clip_views VALUES (?,?,?)',
                (session['session_id'], clip['objective_id'], clip['variant_id']))
        return 200, {'viewed': True}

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
        course = store.course_by_code(code or '')
        if not course:
            store.record_course_join_attempt(client_key)
            raise HttpError(404, 'code', 'no class with that code')
        user = require_unit_member(course, environ, mutation=True)
        if not user:
            store.record_course_join_attempt(client_key)
        if not store.clips(course['course_id']):
            raise HttpError(409, 'course', 'this class is not ready yet; ask your teacher to publish it')
        token = secrets.token_hex(16)
        if user:
            store.refresh_account_course_session(course['course_id'], user['user_id'])
        session = store.create_course_session(course['course_id'], token, client_key, user_id=user['user_id'] if user else None)
        if user:
            return 200, session
        return 201, {**session, 'session_token': token}

    def serve_media(environ, start_response, path):
        parts = path.split('/')
        preview_key = environ.get('HTTP_X_PREVIEW') or next(
            (v.split('=', 1)[1] for v in environ.get('QUERY_STRING', '').split('&')
             if v.startswith('preview=')), None)
        course = store.course(parts[2]) if len(parts) >= 3 else None
        if course and course.get('class_id'):
            try:
                token = account_cookie_token(environ)
                user = account_store.session(token) if token else None
                owner = user and user['role'] == 'teacher' and user['user_id'] == course['owner_id']
                if preview_key and not owner:
                    raise HttpError(404, 'course_id', 'no such course')
                if not owner:
                    require_unit_member(course, environ)
            except HttpError:
                start_response('404 Not Found', [('Content-Type', 'text/plain'), ('Cache-Control', 'no-store')])
                return [b'not found']
            respond = start_response

            def start_response(status, headers, exc_info=None):
                return respond(status, headers + [('Cache-Control', 'private, no-store')], exc_info)
        elif course and course.get('owner_id') and store.student_study_set_by_course(
                course['course_id'], course['owner_id']):
            token = account_cookie_token(environ)
            user = account_store.session(token) if token else None
            if not user or user['role'] != 'student' or user['user_id'] != course['owner_id']:
                start_response('404 Not Found', [('Content-Type', 'text/plain'), ('Cache-Control', 'no-store')])
                return [b'not found']
            set_id = store.student_study_set_by_course(course['course_id'], user['user_id'])
            study_set = store.student_study_set(set_id, user['user_id']) if set_id else None
            if not study_set or study_set['status'] != 'ready':
                start_response('404 Not Found', [('Content-Type', 'text/plain'), ('Cache-Control', 'no-store')])
                return [b'not found']
            respond = start_response

            def start_response(status, headers, exc_info=None):
                return respond(status, headers + [('Cache-Control', 'private, no-store')], exc_info)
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
        if parts == ['admin', 'student-content-reports'] and method == 'GET':
            require_admin(environ)
            return 200, {'reports': store.student_content_reports()}
        if parts == ['admin', 'student-analytics'] and method == 'GET':
            require_admin(environ)
            return 200, {'events': store.student_analytics_summary(),
                         'retention': store.student_analytics_retention(),
                         'generation_costs': store.student_generation_cost_summary()}
        if len(parts) == 3 and parts[:2] == ['admin', 'student-content-reports'] and method == 'PATCH':
            require_admin(environ)
            action = read_json(environ).get('action')
            if action not in ('dismiss', 'remove'):
                raise HttpError(400, 'action', 'action must be dismiss or remove')
            result = store.resolve_student_content_report(parts[2], action)
            if result is None:
                raise HttpError(404, 'report_id', 'no such report')
            return 200, {'state': result}
        if parts == ['plans'] and method == 'GET':
            return 200, {'plans': [
                {'id': 'free', 'price_label': 'Free', 'estimated_units_per_month': 3,
                 'estimated_characters': 3, 'estimated_styles': 1},
                {'id': 'premium', 'price_label': 'Coming soon', 'estimated_units_per_month': 20,
                 'estimated_characters': 9, 'estimated_styles': 3, 'waitlist_path': '/waitlist'},
            ], 'limits_are_estimates': True,
                'backgrounds': [{'id': key, 'label': label} for key, label in BACKGROUNDS.items()],
                **{kind: [{'id': key, 'label': item['label'], 'tier': item['tier']}
                          for key, item in MEDIA[kind].items()] for kind in ('styles', 'characters')}}
        if parts == ['plans', 'me'] and method == 'GET':
            _, user = account_session(environ)
            return 200, {'tier': 'premium' if account_store.has_pilot_premium(user['user_id']) else 'free'}
        if len(parts) == 3 and parts[:2] == ['plans', 'pilot'] and method == 'PATCH':
            require_admin(environ)
            enabled = read_json(environ).get('premium')
            if type(enabled) is not bool:
                raise HttpError(400, 'premium', 'premium must be true or false')
            if not account_store.set_pilot_premium(parts[2], enabled):
                raise HttpError(404, 'user_id', 'verified teacher not found')
            return 200, {'tier': 'premium' if enabled else 'free'}
        if parts == ['feedback'] and method == 'POST':
            body = read_json(environ)
            rating, text = body.get('rating'), body.get('text')
            email = public_email(body.get('email')) if body.get('email') is not None else None
            if type(rating) is not int or not 1 <= rating <= 5:
                raise HttpError(400, 'rating', 'rating must be a whole number from 1 to 5')
            if not isinstance(text, str) or not text.strip() or len(text) > 2000:
                raise HttpError(400, 'text', 'feedback text is required and must be at most 2000 characters')
            token = account_cookie_token(environ)
            signed_in = account_store.session(token) if token else None
            if signed_in and email is None:
                email = signed_in['email']
            store.record_edge_event(edge_client_key(environ), 'feedback', 5, 3600, 'FEEDBACK_RATE_LIMIT')
            feedback_id = store.add_feedback(rating, text.strip(), email, signed_in['user_id'] if signed_in else None)
            return 201, {'accepted': True, 'feedback_id': feedback_id}
        if parts == ['feedback', 'admin'] and method == 'GET':
            require_admin(environ)
            params = parse_qs(environ.get('QUERY_STRING', ''))
            rating = None
            if params.get('rating'):
                try:
                    rating = int(params['rating'][0])
                except ValueError:
                    raise HttpError(400, 'rating', 'rating filter must be an integer from 1 to 5')
                if not 1 <= rating <= 5:
                    raise HttpError(400, 'rating', 'rating filter must be an integer from 1 to 5')
            date_from, date_to = (params.get('date_from') or [None])[0], (params.get('date_to') or [None])[0]
            for key, value in (('date_from', date_from), ('date_to', date_to)):
                if value:
                    try:
                        datetime.strptime(value, '%Y-%m-%d')
                    except ValueError:
                        raise HttpError(400, key, 'date filter must use YYYY-MM-DD')
            if date_from and date_to and date_from > date_to:
                raise HttpError(400, 'date_from', 'date_from must not be after date_to')
            return 200, {'feedback': store.feedback_items(rating, date_from, date_to)}
        if parts == ['waitlist'] and method == 'POST':
            body = read_json(environ)
            email = public_email(body.get('email'), required=True)
            role = body.get('role')
            if role not in ('teacher', 'student'):
                raise HttpError(400, 'role', 'role must be teacher or student')
            school = body.get('school')
            if school is not None and (not isinstance(school, str) or len(school) > 150):
                raise HttpError(400, 'school', 'school must be text of at most 150 characters')
            store.record_edge_event(edge_client_key(environ), 'waitlist', 5, 3600, 'WAITLIST_RATE_LIMIT')
            store.add_waitlist(email, role, school.strip() if school else None)
            return 201, {'accepted': True}
        if parts == ['waitlist', 'admin'] and method == 'GET':
            require_admin(environ)
            return 200, {'waitlist': store.waitlist_entries()}
        if parts == ['testimonials'] and method == 'GET':
            return 200, {'testimonials': store.published_testimonials()}
        if parts == ['testimonials', 'admin'] and method == 'POST':
            require_admin(environ)
            body = read_json(environ)
            name, role, quote, permission = (body.get('name'), body.get('role'), body.get('quote'),
                                             body.get('permission_date'))
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
                raise HttpError(400, 'name', 'name is required and must be at most 100 characters')
            if not isinstance(role, str) or not role.strip() or len(role.strip()) > 80:
                raise HttpError(400, 'role', 'role is required and must be at most 80 characters')
            if not isinstance(quote, str) or not quote.strip() or len(quote.strip()) > 2000:
                raise HttpError(400, 'quote', 'quote is required and must be at most 2000 characters')
            try:
                permission_date = datetime.strptime(permission, '%Y-%m-%d').date() if isinstance(permission, str) else None
            except ValueError:
                permission_date = None
            if not permission_date or permission_date > datetime.now(timezone.utc).date():
                raise HttpError(400, 'permission_date', 'a valid permission date is required')
            testimonial_id = store.add_testimonial(name.strip(), role.strip(), quote.strip(), permission)
            return 201, {'testimonial_id': testimonial_id, 'published': False}
        if len(parts) == 3 and parts[:2] == ['testimonials', 'admin'] and method == 'PATCH':
            require_admin(environ)
            published = read_json(environ).get('published')
            if type(published) is not bool:
                raise HttpError(400, 'published', 'published must be true or false')
            try:
                testimonial_id = int(parts[2])
            except ValueError:
                testimonial_id = -1
            updated = store.update_testimonial(testimonial_id, published)
            if updated is None:
                raise HttpError(404, 'testimonial_id', 'no such testimonial')
            if not updated:
                raise HttpError(409, 'permission_date', 'permission must be recorded before publication')
            return 200, {'published': published}
        if parts == ['accounts'] and method == 'POST':
            body = read_json(environ)
            try:
                result = account_store.sign_up(body.get('email'), body.get('password'),
                                               body.get('display_name'), body.get('role'), body.get('age'))
            except ValueError as error:
                message = str(error)
                field = next((name for name, label in (('email', 'email'), ('password', 'password'),
                                                        ('display_name', 'display name'), ('age', 'age'),
                                                        ('role', 'role')) if label in message.lower()), 'account')
                raise HttpError(400, field, message, code='INVALID_ACCOUNT')
            return 202, result
        if parts == ['accounts', 'verify'] and method == 'POST':
            token = read_json(environ).get('token')
            if not account_store.verify_email(token):
                raise HttpError(400, 'token', 'verification link is invalid or expired', code='TOKEN_INVALID')
            return 200, {'verified': True}
        if parts == ['accounts', 'verify', 'resend'] and method == 'POST':
            return 202, account_store.resend_verification(read_json(environ).get('email'))
        if parts == ['accounts', 'password-reset'] and method == 'POST':
            account_store.request_password_reset(read_json(environ).get('email'))
            return 202, {'accepted': True}
        if parts == ['accounts', 'password-reset', 'confirm'] and method == 'POST':
            body = read_json(environ)
            if not account_store.reset_password(body.get('token'), body.get('password')):
                raise HttpError(400, 'token', 'reset link is invalid or expired, or password is too short',
                                code='RESET_INVALID')
            return 200, {'password_reset': True}
        if parts == ['accounts', 'me'] and method == 'GET':
            token, session = account_session(environ, allow_incomplete=True)
            return 200, account_view(session, account_store.restore_csrf(token, session), session['expires_at'])
        if parts == ['accounts', 'profile'] and method == 'PUT':
            token, session = account_session(environ, mutation=True, allow_incomplete=True)
            body = read_json(environ)
            try:
                account_store.complete_profile(session['user_id'], body.get('display_name'), body.get('age'))
            except ValueError as error:
                message = str(error)
                field = 'age' if 'age' in message.lower() else 'display_name'
                raise HttpError(400, field, message, code='INVALID_PROFILE')
            updated = account_store.session(token)
            return 200, account_view(updated, account_store.restore_csrf(token, updated), updated['expires_at'])
        if parts == ['accounts', 'me'] and method == 'DELETE':
            _, session = account_session(environ, mutation=True, allow_incomplete=True)
            deleted = account_store.delete_account(session['user_id'])
            if not deleted:
                raise HttpError(404, 'account', 'account no longer exists')
            response_headers.items.append(('Set-Cookie',
                'clipcademy_session=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax'))
            response_headers.items.append(('Set-Cookie',
                'clipcademy_device=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax'))
            return 200, {'deleted': True}
        if parts == ['accounts', 'session'] and method == 'POST':
            return account_sign_in(environ)
        if parts == ['accounts', 'session', 'verify'] and method == 'POST':
            body = read_json(environ)
            user_id = account_store.verify_signin_code(body.get('email'), body.get('code'))
            if not user_id:
                raise HttpError(401, 'code', 'code is invalid, expired, or already used', code='SIGNIN_CODE_INVALID')
            user = account_store.user_by_id(user_id)
            return account_session_response(user, remember=body.get('remember_device') is True)
        if parts == ['accounts', 'session'] and method == 'DELETE':
            return account_sign_out(environ)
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
            if rest == ['classes'] and method in ('GET', 'POST'):
                _, user = account_session(environ, mutation=method == 'POST')
                if user['role'] != 'teacher':
                    raise HttpError(403, 'role', 'teacher account required')
                if method == 'GET':
                    return 200, {'classes': store.classes_for_owner(user['user_id'])}
                name = str(read_json(environ).get('name') or '').strip()
                if not name or len(name) > 120:
                    raise HttpError(400, 'name', 'class name must contain 1 to 120 characters')
                created = store.create_class(user['user_id'], name)
                return 201, {**created, 'share_link': f"/classes/join/{created['join_code']}"}
            if len(rest) == 3 and rest[0] == 'classes' and rest[2] == 'units' and method in ('GET', 'POST'):
                _, user = account_session(environ, mutation=method == 'POST')
                if user['role'] != 'teacher':
                    raise HttpError(403, 'role', 'teacher account required')
                if method == 'GET':
                    units = store.units_for_class(rest[1], owner_id=user['user_id'])
                    if units is None:
                        raise HttpError(404, 'class_id', 'no such class')
                    return 200, {'units': units}
                title = str(read_json(environ).get('title') or '').strip()
                if not title or len(title) > 120:
                    raise HttpError(400, 'title', 'unit title must contain 1 to 120 characters')
                unit = store.create_unit(rest[1], user['user_id'], title)
                if not unit:
                    raise HttpError(404, 'class_id', 'no such class')
                return 201, unit
            if len(rest) == 4 and rest[0] == 'classes' and rest[2] == 'units' and rest[3] == 'reorder' \
                    and method == 'POST':
                _, user = account_session(environ, mutation=True)
                unit_ids = read_json(environ).get('unit_ids')
                reordered = store.reorder_units(rest[1], user['user_id'], unit_ids)
                if reordered is None:
                    raise HttpError(404, 'class_id', 'no such class')
                if not reordered:
                    raise HttpError(400, 'unit_ids', 'send every active unit ID exactly once')
                return 200, {'units': store.units_for_class(rest[1], owner_id=user['user_id'])}
            if len(rest) == 4 and rest[0] == 'classes' and rest[2] == 'units' and method in ('PATCH', 'DELETE'):
                _, user = account_session(environ, mutation=True)
                if user['role'] != 'teacher':
                    raise HttpError(403, 'role', 'teacher account required')
                if method == 'PATCH':
                    title = str(read_json(environ).get('title') or '').strip()
                    if not title or len(title) > 120:
                        raise HttpError(400, 'title', 'unit title must contain 1 to 120 characters')
                    changed = store.rename_unit(rest[1], user['user_id'], rest[3], title)
                    if changed:
                        return 200, store.unit_record(rest[3])
                else:
                    changed = store.archive_unit(rest[1], user['user_id'], rest[3])
                    if changed:
                        return 200, {'archived': True}
                raise HttpError(404, 'course_id', 'no such active unit')
            if len(rest) == 3 and rest[0] == 'classes' and rest[2] == 'members' and method == 'GET':
                _, user = account_session(environ)
                if user['role'] != 'teacher':
                    raise HttpError(403, 'role', 'teacher account required')
                members = store.class_members(rest[1], user['user_id'])
                if members is None:
                    raise HttpError(404, 'class_id', 'no such class')
                visible = []
                for member in members:
                    student = account_store.user_by_id(member['user_id'])
                    if student:
                        visible.append({'user_id': student['user_id'], 'display_name': student['display_name'],
                                        'joined_at': member['joined_at']})
                return 200, {'members': visible}
            if len(rest) == 3 and rest[0] == 'classes' and rest[2] == 'progress' and method == 'GET':
                _, teacher = account_session(environ)
                members = store.class_members(rest[1], teacher['user_id']) if teacher['role'] == 'teacher' else None
                if members is None:
                    raise HttpError(404, 'class_id', 'no such class')
                units = store.units_for_class(rest[1], student_visible=True)
                students = []
                for member in members:
                    student = account_store.user_by_id(member['user_id'])
                    if student:
                        students.append({'user_id': student['user_id'], 'display_name': student['display_name'],
                                         'units': {unit['course_id']: store.unit_progress(unit['course_id'],
                                                                                        student['user_id'])
                                                   for unit in units}})
                totals = []
                for unit in units:
                    cid = unit['course_id']
                    results = [student['units'][cid] for student in students]
                    totals.append({'course_id': cid, 'title': unit['title'],
                                   'students_started': sum(progress['started'] for progress in results),
                                   'answers': sum(progress['answers'] for progress in results)})
                return 200, {'students': students, 'units': totals}
            if len(rest) == 3 and rest[0] == 'classes' and rest[2] == 'join-code' and method == 'POST':
                _, user = account_session(environ, mutation=True)
                if user['role'] != 'teacher':
                    raise HttpError(403, 'role', 'teacher account required')
                rotated = store.rotate_class_code(rest[1], user['user_id'])
                if not rotated:
                    raise HttpError(404, 'class_id', 'no such class')
                return 200, {**rotated, 'share_link': f"/classes/join/{rotated['join_code']}"}
            if len(rest) == 4 and rest[0] == 'classes' and rest[2] == 'members' and method == 'DELETE':
                _, user = account_session(environ, mutation=True)
                if user['role'] != 'teacher':
                    raise HttpError(403, 'role', 'teacher account required')
                removed = store.remove_class_member(rest[1], user['user_id'], rest[3])
                if removed is None:
                    raise HttpError(404, 'class_id', 'no such class')
                return 200, {'removed': removed}
            if rest == ['courses'] and method == 'GET':
                token = account_cookie_token(environ)
                user = account_store.session(token) if token else None
                rows = store.courses(owner_id=user['user_id']) if user else store.courses()
                return 200, {'courses': rows}
            if rest == ['courses'] and method == 'POST':
                title = str(read_json(environ).get('title') or '').strip()
                if not title:
                    raise HttpError(400, 'title', 'give the course a title')
                token = account_cookie_token(environ)
                user = account_store.session(token) if token else None
                if user and user['role'] != 'teacher':
                    raise HttpError(403, 'role', 'teacher account required')
                return 201, store.create_course(title[:120], owner_id=user['user_id'] if user else None)
            if len(rest) == 2 and rest[0] == 'courses' and method == 'GET':
                return teacher_course(rest[1], environ)
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'progress' and method == 'GET':
                return class_progress(rest[1], environ)
            if len(rest) == 4 and rest[0] == 'courses' and rest[2] == 'materials' and method == 'PUT':
                return upload(environ, rest[1], rest[3])
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'generate' and method == 'POST':
                return generate(environ, rest[1])
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'outline' and method in ('POST', 'DELETE'):
                return outline(environ, rest[1], method)
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'publish' and method == 'POST':
                course_or_404(rest[1], environ)
                body = read_json(environ)
                store.publish_draft(rest[1], body.get('reviewer'), body.get('checks'), environ.get('HTTP_IF_MATCH'),
                                    body.get('corrections'), body.get('review_seconds'))
                return teacher_course(rest[1], environ)
            if len(rest) == 3 and rest[0] == 'courses' and rest[2] == 'reject' and method == 'POST':
                course_or_404(rest[1], environ)
                body = read_json(environ)
                store.reject_draft(rest[1], body.get('reviewer'), body.get('reason'), environ.get('HTTP_IF_MATCH'),
                                   body.get('corrections'), body.get('review_seconds'))
                return teacher_course(rest[1], environ)
            if len(rest) == 4 and rest[0] == 'courses' and rest[2] in ('clips', 'questions') and method == 'DELETE':
                course_or_404(rest[1], environ)
                store.delete(rest[2], rest[3], rest[1])
                return 200, {'deleted': rest[3]}
        elif parts[:1] == ['student']:
            _, user = account_session(environ, mutation=method in ('POST', 'PUT', 'PATCH', 'DELETE'))
            if user['role'] != 'student':
                raise HttpError(403, 'role', 'student account required')
            if parts == ['student', 'analytics'] and method == 'POST':
                body = read_json(environ)
                event_id = body.get('event_id')
                event_name = body.get('event_name')
                if not isinstance(event_id, str) or not re.fullmatch(
                        r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}', event_id):
                    raise HttpError(400, 'event_id', 'event ID must be a UUID', code='INVALID_ANALYTICS_EVENT')
                if not isinstance(event_name, str) or event_name not in STUDENT_ANALYTICS_EVENTS:
                    raise HttpError(400, 'event_name', 'event name is not allowed', code='INVALID_ANALYTICS_EVENT')
                study_set_id = body.get('study_set_id')
                if study_set_id is not None:
                    if not isinstance(study_set_id, str) or not store.student_study_set(study_set_id, user['user_id']):
                        raise HttpError(404, 'study_set_id', 'no such study set')
                created = store.record_student_analytics_event(event_id, user['user_id'], event_name,
                                                               study_set_id)
                return (201 if created else 200), {'event_id': event_id, 'duplicate': not created}
            if parts == ['student', 'study-sets'] and method == 'GET':
                sets = store.student_study_sets(user['user_id'])
                for item in sets:
                    course = store.student_study_course(item['study_set_id'], user['user_id'])
                    item['progress'] = store.unit_progress(course['course_id'], user['user_id']) \
                        if course and item['status'] == 'ready' else None
                return 200, {'study_sets': sets,
                             'generation_enabled': student_generation_enabled(),
                             'privacy_notice': student_generation_notice(),
                             'daily_job_limit': student_daily_job_limit()}
            if parts == ['student', 'study-sets'] and method == 'POST':
                body = read_json(environ)
                title = body.get('title')
                if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
                    raise HttpError(400, 'title', 'title is required and must be at most 120 characters')
                subject = body.get('subject')
                if subject is not None and (not isinstance(subject, str) or len(subject.strip()) > 80):
                    raise HttpError(400, 'subject', 'subject must be text of at most 80 characters')
                exam_date = body.get('exam_date')
                if exam_date is not None:
                    try:
                        datetime.strptime(exam_date, '%Y-%m-%d')
                    except (ValueError, TypeError):
                        raise HttpError(400, 'exam_date', 'exam date must use YYYY-MM-DD')
                study_set = store.create_student_study_set(user['user_id'], title.strip(),
                                                           subject.strip() or None if subject is not None else None,
                                                           exam_date)
                return 201, study_set
            if len(parts) == 3 and parts[:2] == ['student', 'study-sets']:
                study_set_id = parts[2]
                study_set = store.student_study_set(study_set_id, user['user_id'])
                if not study_set:
                    raise HttpError(404, 'study_set_id', 'no such study set')
                if method == 'GET':
                    course = store.student_study_course(study_set_id, user['user_id'])
                    return 200, {**study_set, 'materials': store.student_study_materials(study_set_id, user['user_id']),
                                 'outline': store.student_study_outline(study_set_id, user['user_id']),
                                 'generation_enabled': student_generation_enabled(),
                                 'privacy_notice': student_generation_notice(),
                                 'quota_remaining': student_daily_quota(user['user_id']),
                                 'progress': store.unit_progress(course['course_id'], user['user_id'])
                                 if course and study_set['status'] == 'ready' else None,
                                 'job': student_job_view(store.latest_job(course['course_id'])) if course else None}
                if method == 'PATCH':
                    body = read_json(environ)
                    fields = {}
                    if 'title' in body:
                        title = body['title']
                        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
                            raise HttpError(400, 'title', 'title is required and must be at most 120 characters')
                        fields['title'] = title.strip()
                    if 'subject' in body:
                        subject = body['subject']
                        if subject is not None and (not isinstance(subject, str) or len(subject.strip()) > 80):
                            raise HttpError(400, 'subject', 'subject must be text of at most 80 characters')
                        fields['subject'] = subject.strip() or None if subject is not None else None
                    if 'exam_date' in body:
                        exam_date = body['exam_date']
                        if exam_date is not None:
                            try:
                                datetime.strptime(exam_date, '%Y-%m-%d')
                            except (ValueError, TypeError):
                                raise HttpError(400, 'exam_date', 'exam date must use YYYY-MM-DD')
                        fields['exam_date'] = exam_date
                    if 'archived' in body:
                        if type(body['archived']) is not bool:
                            raise HttpError(400, 'archived', 'archived must be true or false')
                        fields['status'] = 'archived' if body['archived'] else 'draft'
                    updated = store.update_student_study_set(study_set_id, user['user_id'], fields)
                    return 200, updated
                if method == 'DELETE':
                    store.delete_student_study_set(study_set_id, user['user_id'])
                    return 200, {'deleted': True}
            if len(parts) == 4 and parts[:2] == ['student', 'study-sets']:
                study_set_id, action = parts[2], parts[3]
                study_set = store.student_study_set(study_set_id, user['user_id'])
                course = store.student_study_course(study_set_id, user['user_id'])
                if not study_set or not course:
                    raise HttpError(404, 'study_set_id', 'no such study set')
                if action == 'materials' and method == 'GET':
                    return 200, {'materials': store.student_study_materials(study_set_id, user['user_id']),
                                 'generation_enabled': student_generation_enabled(),
                                 'privacy_notice': student_generation_notice(),
                                 'quota_remaining': student_daily_quota(user['user_id'])}
                if action == 'reports' and method == 'POST':
                    if study_set['status'] != 'ready':
                        raise HttpError(409, 'study_set_id', 'only ready study sets can be reported',
                                        code='REPORT_NOT_AVAILABLE')
                    request = read_json(environ)
                    category = request.get('category')
                    if category not in ('incorrect', 'unsafe', 'source_mismatch', 'other'):
                        raise HttpError(400, 'category', 'choose an available report category')
                    content_id = request.get('content_id')
                    if content_id is not None and (not isinstance(content_id, str) or len(content_id) > 120):
                        raise HttpError(400, 'content_id', 'content ID must be at most 120 characters')
                    description = request.get('description')
                    if description is not None and (not isinstance(description, str) or len(description.strip()) > 500):
                        raise HttpError(400, 'description', 'description must be text of at most 500 characters')
                    report_id = store.report_student_content(study_set_id, user['user_id'], category, content_id,
                                                             description.strip() if description else None)
                    return 201, {'report_id': report_id, 'state': 'pending'}
                if action == 'outline' and method == 'POST':
                    if not student_generation_enabled():
                        raise HttpError(503, 'generation', 'student note processing is not enabled',
                                        code='STUDENT_GENERATION_DISABLED')
                    request = read_json(environ)
                    cap = request.get('topic_cap', 4)
                    if type(cap) is not int or not 1 <= cap <= 4:
                        raise HttpError(400, 'topic_cap', 'choose from 1 to 4 topics', code='INVALID_TOPIC_CAP')
                    key = environ.get('HTTP_IDEMPOTENCY_KEY', '')
                    if not re.fullmatch(r'[A-Za-z0-9._:-]{8,100}', key):
                        raise HttpError(400, 'idempotency_key', 'include a valid Idempotency-Key header',
                                        code='IDEMPOTENCY_KEY_REQUIRED')
                    with store.lock:
                        existing = store.student_outline_request(study_set_id, key)
                        if existing and store.job(existing):
                            return 202, student_job_view(store.job(existing))
                        active = store.q("SELECT 1 FROM jobs WHERE course_id=? AND status IN ('queued','running') LIMIT 1",
                                         (course['course_id'],))
                        if active:
                            raise HttpError(409, 'job', 'this study set already has an active job', code='GENERATION_BUSY')
                        paths = generation_materials(course['course_id'])
                        signatures = source_hashes(paths)
                        if worker is None or not hasattr(worker.pipeline, 'propose_outline'):
                            raise HttpError(503, 'outline', 'outline provider is unavailable', code='OUTLINE_UNAVAILABLE')
                        topic_cap, splitting = outline_settings(request)
                        store.record_edge_event(edge_client_key(environ), 'student_outline', 2, 3600,
                                                'OUTLINE_RATE_LIMIT')
                        metadata = {'task': 'student_outline', 'study_set_id': study_set_id,
                                    'topic_cap': topic_cap, 'splitting_instructions': splitting,
                                    'sources': signatures, 'deadline_seconds': 90}
                        job = store.create_student_outline_job(course['course_id'], metadata)
                        store.remember_student_outline(study_set_id, key, job['job_id'])
                        store.set_student_study_status(course['course_id'], 'processing')
                        worker.submit(job['job_id'])
                        return 202, student_job_view(job)
                if action == 'outline' and method == 'PATCH':
                    if not student_generation_enabled():
                        raise HttpError(503, 'generation', 'student note processing is not enabled',
                                        code='STUDENT_GENERATION_DISABLED')
                    request = read_json(environ)
                    if not isinstance(request.get('topics'), list) or not 1 <= len(request['topics']) <= 4:
                        raise HttpError(400, 'topics', 'keep between 1 and 4 topics')
                    rows = store.q('SELECT payload FROM generation_outlines WHERE course_id=? AND outline_id=?',
                                   (course['course_id'], request.get('outline_id')))
                    if not rows:
                        raise HttpError(409, 'outline_id', 'review a current outline before generation',
                                        code='OUTLINE_REQUIRED')
                    payload = json.loads(rows[0]['payload'])
                    objectives = payload['breakdown'].get('objectives', [])
                    by_id = {item.get('objective_id'): item for item in objectives}
                    selected, seen = [], set()
                    for topic in request['topics']:
                        topic_id, title = topic.get('topic_id'), topic.get('title')
                        if topic_id not in by_id or topic_id in seen or not isinstance(title, str) or \
                                not title.strip() or len(title.strip()) > 120:
                            raise HttpError(400, 'topics', 'topics must use current outline IDs and titles up to 120 characters')
                        seen.add(topic_id)
                        selected.append({**by_id[topic_id], 'label': title.strip()})
                    payload['breakdown']['objectives'] = selected
                    store.x('UPDATE generation_outlines SET payload=? WHERE course_id=? AND outline_id=?',
                            (json.dumps(payload, ensure_ascii=False), course['course_id'], request['outline_id']))
                    return 200, {'outline_id': request['outline_id'],
                                 'topics': [{'topic_id': item['objective_id'], 'title': item['label'],
                                             'rationale': item.get('rationale', '')} for item in selected]}
                if action == 'generate' and method == 'POST':
                    if not student_generation_enabled():
                        raise HttpError(503, 'generation', 'student generation is not enabled',
                                        code='STUDENT_GENERATION_DISABLED')
                    key = environ.get('HTTP_IDEMPOTENCY_KEY', '')
                    if not re.fullmatch(r'[A-Za-z0-9._:-]{8,100}', key):
                        raise HttpError(400, 'idempotency_key', 'include a valid Idempotency-Key header',
                                        code='IDEMPOTENCY_KEY_REQUIRED')
                    with store.lock:
                        existing = store.student_generation_request(study_set_id, key)
                        if existing:
                            job = store.job(existing)
                            if job:
                                return 202, student_job_view(job)
                        active = store.q("SELECT 1 FROM jobs j JOIN courses c USING(course_id) "
                                         "WHERE c.owner_id=? AND j.status IN ('queued','running') LIMIT 1",
                                         (user['user_id'],))
                        if active:
                            raise HttpError(409, 'job', 'a study set is already generating', code='GENERATION_BUSY')
                        if student_daily_quota(user['user_id']) <= 0:
                            raise HttpError(429, 'quota', 'daily study-set generation limit reached',
                                            code='GENERATION_QUOTA')
                        request = read_json(environ)
                        status, result = queue_generation(environ, course, request)
                        store.remember_student_generation(study_set_id, key, result['job_id'])
                        store.x("UPDATE student_study_sets SET status='processing',updated_at=? WHERE study_set_id=?",
                                (now(), study_set_id))
                        return status, result
            if len(parts) == 3 and parts[:2] == ['student', 'study-jobs'] and method == 'GET':
                job = store.job(parts[2])
                if not job or not store.student_study_set_by_course(job['course_id'], user['user_id']):
                    raise HttpError(404, 'job_id', 'no such study job')
                return 200, student_job_view(job)
            if len(parts) == 4 and parts[:2] == ['student', 'study-jobs'] and parts[3] == 'retry' \
                    and method == 'POST':
                if not student_generation_enabled():
                    raise HttpError(503, 'generation', 'student generation is not enabled',
                                    code='STUDENT_GENERATION_DISABLED')
                failed = store.job(parts[2])
                if not failed or not store.student_study_set_by_course(failed['course_id'], user['user_id']):
                    raise HttpError(404, 'job_id', 'no such study job')
                if failed['status'] != 'failed':
                    raise HttpError(409, 'job_id', 'only a failed study job can be retried', code='RETRY_NOT_ALLOWED')
                study_set_id = store.student_study_set_by_course(failed['course_id'], user['user_id'])
                course = store.student_study_course(study_set_id, user['user_id'])
                key = environ.get('HTTP_IDEMPOTENCY_KEY', '')
                if not re.fullmatch(r'[A-Za-z0-9._:-]{8,100}', key):
                    raise HttpError(400, 'idempotency_key', 'include a valid Idempotency-Key header',
                                    code='IDEMPOTENCY_KEY_REQUIRED')
                with store.lock:
                    existing = store.student_generation_request(study_set_id, key)
                    if existing and store.job(existing):
                        return 202, student_job_view(store.job(existing))
                    if store.q("SELECT 1 FROM jobs WHERE course_id=? AND status IN ('queued','running') LIMIT 1",
                                (failed['course_id'],)):
                        raise HttpError(409, 'job', 'this study set already has an active job', code='GENERATION_BUSY')
                    if student_daily_quota(user['user_id']) <= 0:
                        raise HttpError(429, 'quota', 'daily study-set generation limit reached',
                                        code='GENERATION_QUOTA')
                    saved_outline = store.student_study_outline(study_set_id, user['user_id'])
                    if not saved_outline:
                        raise HttpError(409, 'outline_id', 'prepare a new outline before retrying',
                                        code='OUTLINE_REQUIRED')
                    status, result = queue_generation(environ, course, {'outline_id': saved_outline['outline_id']})
                    store.remember_student_generation(study_set_id, key, result['job_id'])
                    store.set_student_study_status(failed['course_id'], 'processing')
                    return status, student_job_view(store.job(result['job_id']))
            if len(parts) == 5 and parts[:2] == ['student', 'study-sets'] and parts[3] == 'materials' \
                    and method == 'PUT':
                study_set_id, filename = parts[2], parts[4]
                study_set = store.student_study_set(study_set_id, user['user_id'])
                course = store.student_study_course(study_set_id, user['user_id'])
                if not study_set or not course:
                    raise HttpError(404, 'study_set_id', 'no such study set')
                with store.lock:
                    status, result = upload(environ, course['course_id'], filename, owner_role='student',
                                            study_set_id=study_set_id)
                return status, {**result, 'filename': unquote(filename)}
            if len(parts) == 4 and parts[:2] == ['student', 'study-sets'] and parts[3] == 'course' \
                    and method == 'GET':
                course = store.student_study_course(parts[2], user['user_id'])
                if not course:
                    raise HttpError(404, 'study_set_id', 'no such study set')
                return student_course(course['join_code'], environ)
            if len(parts) == 5 and parts[:2] == ['student', 'study-sets'] and parts[3] == 'course':
                course = store.student_study_course(parts[2], user['user_id'])
                if not course:
                    raise HttpError(404, 'study_set_id', 'no such study set')
                code, action = course['join_code'], parts[4]
                if action == 'sessions' and method == 'POST':
                    return create_student_session(code, environ)
                if action == 'attempts' and method == 'POST':
                    with course_attempt_lock, store.lock:
                        return attempt(environ, code)
                if action == 'progress' and method == 'POST':
                    return progress_route(environ, code)
                if action == 'views' and method == 'POST':
                    with store.lock:
                        return unit_view_route(environ, code)
                if action == 'restart' and method == 'POST':
                    with course_attempt_lock, store.lock:
                        return restart_route(environ, code)
            raise HttpError(404, 'path', f'no endpoint at {method} {path}')
        elif parts[:2] == ['classes', 'join'] and (
                (len(parts) == 2 and method == 'POST') or (len(parts) == 3 and method in ('GET', 'POST'))):
            _, user = account_session(environ, mutation=method == 'POST')
            if user['role'] != 'student':
                raise HttpError(403, 'role', 'student account required')
            join_code = parts[2] if len(parts) == 3 else read_json(environ).get('join_code')
            store.record_edge_event(edge_client_key(environ), 'class_invite', 60, 3600, 'CLASS_INVITE_RATE_LIMIT')
            with store.lock:
                cls = store.class_by_code(join_code)
                if not cls:
                    raise HttpError(404, 'join_code', 'no class uses that code')
                if method == 'POST':
                    store.join_class(cls['class_id'], user['user_id'])
            return 200, {'class_id': cls['class_id'], 'name': cls['name'], 'joined': method == 'POST'}
        elif parts == ['classes'] and method == 'GET':
            _, user = account_session(environ)
            if user['role'] != 'student':
                raise HttpError(403, 'role', 'student account required')
            classes = store.classes_for_student(user['user_id'])
            return 200, {'classes': [{key: cls[key] for key in ('class_id', 'name', 'created_at', 'joined_at')}
                                     for cls in classes]}
        elif len(parts) == 2 and parts[0] == 'classes' and method == 'GET':
            _, user = account_session(environ)
            if user['role'] != 'student':
                raise HttpError(403, 'role', 'student account required')
            membership = store.q('SELECT 1 FROM class_memberships WHERE class_id=? AND user_id=?',
                                 (parts[1], user['user_id']))
            cls = store.class_record(parts[1]) if membership else None
            if not cls:
                raise HttpError(404, 'class_id', 'no such class')
            units = []
            for unit in store.units_for_class(parts[1], student_visible=True):
                entry = {key: unit[key] for key in ('course_id', 'title', 'unit_order')}
                entry['player_api_path'] = f"/courses/{unit['join_code']}"
                entry['progress'] = store.unit_progress(unit['course_id'], user['user_id'])
                units.append(entry)
            return 200, {'class_id': cls['class_id'], 'name': cls['name'],
                         'units': units}
        elif parts[:1] == ['courses']:
            if len(parts) == 2 and method == 'GET':
                return student_course(parts[1], environ)
            if len(parts) == 3 and parts[2] == 'sessions' and method == 'POST':
                return create_student_session(parts[1], environ)
            if len(parts) == 3 and parts[2] == 'attempts' and method == 'POST':
                with course_attempt_lock, store.lock:
                    return attempt(environ, parts[1])
            if len(parts) == 3 and parts[2] == 'progress' and method == 'POST':
                return progress_route(environ, parts[1])
            if len(parts) == 3 and parts[2] == 'views' and method == 'POST':
                with store.lock:
                    return unit_view_route(environ, parts[1])
            if len(parts) == 3 and parts[2] == 'restart' and method == 'POST':
                with course_attempt_lock, store.lock:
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
        elif origin and not same_origin(environ, origin) and path.startswith(('/teacher/', '/student/', '/classes', '/accounts', '/feedback', '/waitlist',
                                         '/testimonials')):
            start_response('403 Forbidden', [('Content-Type', 'application/json; charset=utf-8'),
                                             ('Cache-Control', 'no-store')])
            return [b'{"error":{"field":"origin","message":"this origin is not allowed"}}']
        if method == 'OPTIONS':
            if not origin or origin not in allowed_origins:
                start_response('403 Forbidden', cors_headers)
                return [b'']
            cors_headers += [('Access-Control-Allow-Methods', 'GET, POST, PUT, PATCH, DELETE, OPTIONS'),
                             ('Access-Control-Allow-Headers', 'Content-Type, X-CSRF-Token, If-Match, X-Admin-Token, '
                              'Idempotency-Key, X-Notes-Rights-Confirmed'),
                             ('Access-Control-Max-Age', '600')]
            start_response('204 No Content', cors_headers)
            return [b'']
        try:
            account_token = account_cookie_token(environ)
            active_account = account_store.session(account_token) if account_token else None
            if active_account and not account_profile_complete(active_account) and not path.startswith('/accounts'):
                raise HttpError(403, 'profile', 'finish your profile before using ClipCademy',
                                code='PROFILE_INCOMPLETE')
            if path.startswith('/course-media/'):
                if method not in ('GET', 'HEAD') or '..' in path:
                    start_response('404 Not Found', [('Content-Type', 'text/plain')])
                    return [b'not found']
                return serve_media(environ, start_response, path)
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
