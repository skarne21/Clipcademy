"""US-30, US-31, US-33 and US-34: the course platform API, background worker, review and class code.

The pipeline (Gemini, ElevenLabs, Remotion) is replaced by a fake, so these tests are fast and free.
Written before the implementation (TDD red). Run: python3 -m pytest learning/test_courses.py
"""
import io
import hashlib
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from wsgiref.util import setup_testing_defaults

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'video' / 'course'))

import fixtures  # noqa: E402  (video/course/fixtures.py)

TOKEN = 'teacher-secret'
PDF_SAMPLE = b'%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n%%EOF\n'
AUTH = {'Authorization': f'Bearer {TOKEN}'}
REVIEW = {'reviewer': 'Test Teacher', 'checks': {'clips': True, 'questions': True, 'sources': True}}


def call(app, method, path, body=None, headers=None, raw=None, length=None):
    data = raw if raw is not None else (b'' if body is None else json.dumps(body).encode())
    env = {'REQUEST_METHOD': method, 'PATH_INFO': path, 'CONTENT_LENGTH': str(len(data) if length is None else length),
           'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(data)}
    env.update({'HTTP_' + k.upper().replace('-', '_'): v for k, v in (headers or {}).items()})
    setup_testing_defaults(env)
    out = {}
    chunks = app(env, lambda status, hdrs: out.update(status=int(status.split()[0]), headers=dict(hdrs)))
    payload = b''.join(chunks)
    ctype = out['headers'].get('Content-Type', '')
    return out['status'], out['headers'], (json.loads(payload) if 'json' in ctype and payload else payload)


class FakePipeline:
    """Stands in for Gemini + ElevenLabs + Remotion: writes tiny media files and returns what the real one would."""

    def __init__(self, fail=None):
        self.fail = fail
        self.runs = 0
        self.store, self.stages = None, []  # US-46: set store to record the job stage each progress call shows

    def seen(self, course_id):
        if self.store:
            self.stages.append(self.store.latest_job(course_id)['stage'])

    def generate(self, course_id, title, materials, courses_root, progress=None, version_id=None):
        if self.fail:
            raise self.fail
        if progress:
            progress(1, 2)
            self.seen(course_id)
        self.runs += 1
        base = Path(courses_root) / course_id
        if version_id:
            base = base / 'versions' / version_id
        scripts = base / 'scripts'
        scripts.mkdir(parents=True, exist_ok=True)
        written = []
        for clip in (fixtures.CLIP, fixtures.last_intro_clip()):
            clip = {**clip, 'course_id': course_id}
            path = scripts / f"{clip['topic_id']}.{clip['variant_id']}.json"
            path.write_text(json.dumps(clip), encoding='utf-8')
            written.append(str(path))
        breakdown = {**fixtures.BREAKDOWN, 'course_id': course_id}
        (base / 'breakdown.json').write_text(json.dumps(breakdown), encoding='utf-8')
        return {'course_id': course_id, 'written': written, 'skipped': []}

    def questions(self, course_id, breakdown, progress=None):
        if progress:
            progress(1, 1)
            self.seen(course_id)
        return {'questions': [{
            'question_id': f'{course_id}-price_changes-q1', 'topic_id': 'supply_and_demand',
            'objective_id': 'price_changes', 'prompt': 'What happens to the price when demand rises?',
            'choices': [{'choice_id': 'A', 'text': 'It rises'}, {'choice_id': 'B', 'text': 'It falls'}],
            'correct_choice_id': 'A', 'feedback': {'A': 'Correct. It rises.', 'B': 'It falls when supply rises.'},
            'source_refs': ['econ101-lecture3-p1']}], 'skipped': []}

    def render(self, script, courses_root):
        media = Path(courses_root) / script['course_id'] / 'media'
        media.mkdir(parents=True, exist_ok=True)
        stem = f"{script['topic_id']}.{script['variant_id']}.run{self.runs}"
        (media / f'{stem}.mp4').write_bytes(b'\x00\x00\x00\x18ftypmp42' + bytes(200))
        (media / f'{stem}.vtt').write_text('WEBVTT\n', encoding='utf-8')
        return {'video_file': f'{stem}.mp4', 'captions_file': f'{stem}.vtt',
                'transcript': script['scenes'][0]['narration'], 'fingerprint': f'run{self.runs}',
                'duration_seconds': 20.0, 'source_refs': script['source_refs']}


class Platform(unittest.TestCase):
    def setUp(self):
        import course_worker
        import courses
        self.data = Path(tempfile.mkdtemp(prefix='clipcademy-platform-'))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.pipeline = FakePipeline()
        self.store = courses.CourseStore(self.data / 'courses.db')
        self.worker = course_worker.Worker(self.store, self.data, self.pipeline, autostart=False)
        self.app = courses.make_courses_app(self.store, self.data, TOKEN, self.worker, allow_legacy_bearer=True)

    # helpers
    def new_course(self, title='Intro Economics'):
        status, _, body = call(self.app, 'POST', '/teacher/courses', {'title': title}, AUTH)
        self.assertEqual(status, 201, body)
        return body

    def upload(self, course_id, name='lecture3.pdf', data=PDF_SAMPLE):
        return call(self.app, 'PUT', f'/teacher/courses/{course_id}/materials/{name}', raw=data,
                    headers={**AUTH, 'Content-Type': 'application/pdf'})

    def generated(self):
        course = self.new_course()
        self.upload(course['course_id'])
        status, _, job = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.assertEqual(status, 202, job)
        self.worker.run_next()
        draft = self.view(course['course_id'])['draft']
        status, _, body = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/publish", REVIEW,
                               {**AUTH, 'If-Match': draft['manifest_hash']})
        self.assertEqual(status, 200, body)
        return course

    def view(self, course_id):
        status, _, body = call(self.app, 'GET', f'/teacher/courses/{course_id}', headers=AUTH)
        self.assertEqual(status, 200, body)
        return body

    def test_legacy_unversioned_course_content_is_preserved_as_an_inactive_draft(self):
        import courses
        legacy_path = self.data / 'legacy.db'
        legacy = courses.CourseStore(legacy_path)
        course = legacy.create_course('Legacy class')
        cid = course['course_id']
        legacy.x('INSERT INTO clips (clip_id, course_id, topic_id, objective_id, objective_label, variant_id, '
                 'script, record, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                 ('old-clip', cid, 'topic', 'objective', 'Objective', 'intro1', '{}', '{}', 'approved'))
        legacy.db.close()

        # Recreate the pre-versioning schema and data to exercise an actual upgrade.
        conn = __import__('sqlite3').connect(str(legacy_path))
        for table in ('course_version_records', 'course_versions'):
            conn.execute(f'DROP TABLE {table}')
        for table in ('clips', 'questions'):
            cols = [row[1] for row in conn.execute(f'PRAGMA table_info({table})')]
            for column in ('version', 'version_id'):
                if column in cols:
                    # SQLite cannot drop columns on all supported versions; rebuild the table below.
                    pass
        conn.execute('ALTER TABLE clips RENAME TO clips_new')
        conn.execute('CREATE TABLE clips (clip_id TEXT PRIMARY KEY, course_id TEXT NOT NULL, topic_id TEXT, '
                     'objective_id TEXT, objective_label TEXT, variant_id TEXT, script TEXT, record TEXT, '
                     'status TEXT NOT NULL, note TEXT, preview_key TEXT UNIQUE, created_at TEXT, reviewed_at TEXT)')
        conn.execute('INSERT INTO clips (clip_id, course_id, topic_id, objective_id, objective_label, variant_id, '
                     'script, record, status, note, preview_key, created_at, reviewed_at) '
                     'SELECT clip_id, course_id, topic_id, objective_id, objective_label, variant_id, script, record, '
                     'status, note, preview_key, created_at, reviewed_at FROM clips_new')
        conn.execute('DROP TABLE clips_new')
        conn.commit()
        conn.close()

        migrated = courses.CourseStore(legacy_path)
        self.addCleanup(migrated.db.close)
        self.assertEqual(migrated.clips(cid), [])
        self.assertEqual(migrated.course_version(cid), 0)
        self.assertEqual(migrated.q('SELECT status, version FROM clips WHERE clip_id = ?', ('old-clip',)),
                         [{'status': 'approved', 'version': 0}])
        [legacy_clip] = migrated.q('SELECT version_id FROM clips WHERE clip_id = ?', ('old-clip',))
        self.assertEqual(migrated.version_record(legacy_clip['version_id'])['state'], 'draft')
        self.assertEqual(migrated.create_job(cid)['version'], 1)

    def test_superseded_version_cleanup_respects_retention_and_live_sessions(self):
        import uuid
        course = self.new_course('Retention')
        version_id = str(uuid.uuid4())
        old = '2020-01-01T00:00:00Z'
        self.store.x('INSERT INTO course_version_records (version_id, course_id, version, state, created_at, updated_at) '
                     'VALUES (?, ?, 1, ?, ?, ?)', (version_id, course['course_id'], 'superseded', old, old))
        session_id = self.store.create_course_session(course['course_id'], 'a' * 32, 'client')['session_id']
        self.store.x('UPDATE course_sessions SET version = 1, version_id = ?, expires_at = ? WHERE session_id = ?',
                     (version_id, '2099-01-01T00:00:00Z', session_id))
        media = self.data / 'courses' / course['course_id'] / 'media' / version_id
        media.mkdir(parents=True)
        (media / 'old.mp4').write_bytes(b'old')

        self.assertEqual(self.store.cleanup_superseded_versions(), [])
        self.assertTrue(media.exists())
        self.store.x('UPDATE course_sessions SET expires_at = ? WHERE session_id = ?',
                     ('2020-01-01T00:00:00Z', session_id))
        deleted = self.store.cleanup_superseded_versions()
        self.assertEqual(deleted, [version_id])
        self.assertFalse(media.exists())
        self.assertIsNone(self.store.version_record(version_id))


class TeacherAuth(Platform):
    def test_teacher_requests_need_the_password(self):
        self.assertEqual(call(self.app, 'GET', '/teacher/courses')[0], 401)
        self.assertEqual(call(self.app, 'GET', '/teacher/courses', headers={'Authorization': 'Bearer nope'})[0], 401)
        self.assertEqual(call(self.app, 'GET', '/teacher/courses', headers=AUTH)[0], 200)

    def test_no_password_configured_locks_teacher_pages(self):
        import courses
        app = courses.make_courses_app(self.store, self.data, None, self.worker)
        status, _, body = call(app, 'GET', '/teacher/courses', headers={'Authorization': 'Bearer '})
        self.assertEqual(status, 401)
        self.assertIn('CLIPCADEMY_TEACHER_TOKEN', body['error']['message'])

    def test_teacher_login_uses_expiring_httponly_secure_cookie_and_csrf(self):
        status, headers, body = call(self.app, 'POST', '/teacher/session', {'password': TOKEN})
        self.assertEqual(status, 200, body)
        cookie = headers['Set-Cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('Secure', cookie)
        self.assertIn('SameSite=Lax', cookie)
        self.assertIn('Max-Age=28800', cookie)
        cookie = cookie.split(';', 1)[0]
        self.assertEqual(call(self.app, 'GET', '/teacher/courses', headers={'Cookie': cookie})[0], 200)
        self.assertEqual(call(self.app, 'POST', '/teacher/courses', {'title': 'CSRF'},
                              {'Cookie': cookie})[0], 403)
        status, _, _ = call(self.app, 'POST', '/teacher/courses', {'title': 'CSRF'},
                            {'Cookie': cookie, 'X-CSRF-Token': body['csrf_token']})
        self.assertEqual(status, 201)

    def test_teacher_signout_revokes_session(self):
        _, headers, body = call(self.app, 'POST', '/teacher/session', {'password': TOKEN})
        cookie = headers['Set-Cookie'].split(';', 1)[0]
        status, out_headers, _ = call(self.app, 'DELETE', '/teacher/session', headers={
            'Cookie': cookie, 'X-CSRF-Token': body['csrf_token']})
        self.assertEqual(status, 200)
        self.assertIn('Max-Age=0', out_headers['Set-Cookie'])
        self.assertEqual(call(self.app, 'GET', '/teacher/courses', headers={'Cookie': cookie})[0], 401)

    def test_concurrent_logins_keep_each_cookie_paired_with_its_csrf_token(self):
        count = 8
        barrier = threading.Barrier(count)
        original = self.store.create_teacher_session

        def synchronized_session(token, csrf):
            expires = original(token, csrf)
            barrier.wait(timeout=5)
            return expires

        self.store.create_teacher_session = synchronized_session
        try:
            with ThreadPoolExecutor(max_workers=count) as pool:
                results = list(pool.map(lambda _: call(self.app, 'POST', '/teacher/session', {'password': TOKEN}),
                                        range(count)))
        finally:
            self.store.create_teacher_session = original
        for status, headers, body in results:
            self.assertEqual(status, 200)
            token = headers['Set-Cookie'].split(';', 1)[0].split('=', 1)[1]
            session = self.store.teacher_session(token)
            self.assertIsNotNone(session)
            self.assertEqual(session['csrf_hash'], hashlib.sha256(body['csrf_token'].encode()).hexdigest())

    def test_teacher_origin_must_be_explicitly_allowed(self):
        import courses
        app = courses.make_courses_app(self.store, self.data, TOKEN, self.worker,
                                       allowed_origins=['https://teacher.example'])
        status, headers, _ = call(app, 'POST', '/teacher/session', {'password': TOKEN},
                                  {'Origin': 'https://attacker.example'})
        self.assertEqual(status, 403)
        self.assertNotIn('Access-Control-Allow-Origin', headers)


class Courses(Platform):
    def test_create_course_makes_id_and_class_code(self):
        import templates
        course = self.new_course('Intro Economics!')
        self.assertTrue(templates.COURSE_ID.match(course['course_id']))
        self.assertTrue(course['course_id'].startswith('intro_economics'))
        self.assertRegex(course['join_code'], r'^[A-HJ-NP-Z2-9]{6}$')
        _, _, listing = call(self.app, 'GET', '/teacher/courses', headers=AUTH)
        self.assertEqual([c['course_id'] for c in listing['courses']], [course['course_id']])

    def test_title_required(self):
        self.assertEqual(call(self.app, 'POST', '/teacher/courses', {'title': '  '}, AUTH)[0], 400)


class Uploads(Platform):
    def test_pdf_upload_is_stored_in_the_course(self):
        course = self.new_course()
        status, _, body = self.upload(course['course_id'])
        self.assertEqual(status, 201, body)
        self.assertRegex(body['name'], r'^source_[0-9a-f]{32}\.pdf$')
        self.assertTrue((self.data / 'courses' / course['course_id'] / 'uploads' / body['name']).is_file())
        self.assertEqual([m['name'] for m in self.view(course['course_id'])['materials']], [body['name']])

    def test_invalid_utf8_text_is_rejected_before_it_is_saved(self):
        course = self.new_course()
        status, _, body = self.upload(course['course_id'], 'notes.txt', b'\xff\xfe')
        self.assertEqual(status, 422)
        self.assertEqual(body['error']['code'], 'INVALID_TEXT_ENCODING')
        self.assertEqual(self.store.materials(course['course_id']), [])

    def test_malformed_and_encrypted_pdfs_are_rejected(self):
        course = self.new_course()
        for payload, code in ((b'%PDF-1.4 missing eof', 'INVALID_PDF'),
                              (b'%PDF-1.4 /Encrypt true\n%%EOF', 'ENCRYPTED_PDF')):
            status, _, body = self.upload(course['course_id'], 'notes.pdf', payload)
            self.assertEqual(status, 422)
            self.assertEqual(body['error']['code'], code)
        self.assertEqual(self.store.materials(course['course_id']), [])

    def test_upload_count_is_limited_to_two(self):
        course = self.new_course()
        self.assertEqual(self.upload(course['course_id'], 'one.txt', b'first')[0], 201)
        self.assertEqual(self.upload(course['course_id'], 'two.md', b'second')[0], 201)
        status, _, body = self.upload(course['course_id'], 'three.txt', b'third')
        self.assertEqual(status, 413)
        self.assertEqual(body['error']['code'], 'UPLOAD_COUNT_LIMIT')
        self.assertEqual(len(self.store.materials(course['course_id'])), 2)

    def test_upload_route_has_a_per_ip_edge_limit_across_courses(self):
        for i in range(10):
            course = self.new_course(f'Upload limit {i}')
            self.assertEqual(self.upload(course['course_id'], 'notes.txt', b'notes')[0], 201)
        course = self.new_course('Upload limit overflow')
        status, _, body = self.upload(course['course_id'], 'notes.txt', b'notes')
        self.assertEqual(status, 429)
        self.assertEqual(body['error']['code'], 'UPLOAD_RATE_LIMIT')

    def test_unsupported_type_is_refused(self):
        course = self.new_course()
        status, _, body = self.upload(course['course_id'], 'slides.pptx', b'x')
        self.assertEqual(status, 400)
        self.assertIn('PDF', body['error']['message'])

    def test_too_large_is_refused_before_reading(self):
        import courses
        course = self.new_course()
        status, _, _ = call(self.app, 'PUT', f"/teacher/courses/{course['course_id']}/materials/big.pdf", raw=b'x',
                            headers=AUTH, length=courses.MAX_UPLOAD + 1)
        self.assertEqual(status, 413)

    def test_unsafe_names_stay_inside_the_course(self):
        course = self.new_course()
        status, _, body = self.upload(course['course_id'], '..%2F..%2Fescape.pdf')
        self.assertEqual(status, 400, body)
        self.assertEqual(body['error']['code'], 'UNSAFE_FILENAME')
        self.assertFalse((self.data / 'courses' / course['course_id'] / 'uploads').exists())
        self.assertFalse((self.data / 'escape.pdf').exists())

    def test_unknown_course(self):
        self.assertEqual(self.upload('no_such_course')[0], 404)


class Jobs(Platform):
    def test_generation_accepts_topic_cap_and_teacher_splitting_preference(self):
        course = self.new_course('Topic controls')
        self.upload(course['course_id'], 'notes.txt', b'one lecture per chapter')
        status, _, job = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate",
                             {'topic_cap': 6, 'splitting_instructions': 'one topic per chapter'}, AUTH)
        self.assertEqual(status, 202)
        self.assertEqual(job['preflight']['topic_cap'], 6)
        self.assertEqual(job['preflight']['splitting_instructions'], 'one topic per chapter')

    def test_topic_cap_and_splitting_instruction_validation_happens_before_queue(self):
        course = self.new_course('Invalid topic controls')
        self.upload(course['course_id'], 'notes.txt', b'notes')
        for cap in (0, 11, True, 1.5, '5'):
            status, _, body = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate",
                                   {'topic_cap': cap}, AUTH)
            self.assertEqual(status, 400, (cap, body))
        status, _, body = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate",
                               {'topic_cap': 4, 'splitting_instructions': 'x' * 1001}, AUTH)
        self.assertEqual(status, 400, body)
        self.assertIsNone(self.store.latest_job(course['course_id']))

    def test_generate_needs_material(self):
        course = self.new_course()
        self.assertEqual(call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)[0], 400)

    def test_generated_scripts_and_breakdown_are_scoped_to_immutable_version_directory(self):
        course = self.generated()
        version_id = self.store.active_version_id(course['course_id'])
        version_dir = self.data / 'courses' / course['course_id'] / 'versions' / version_id
        self.assertTrue((version_dir / 'breakdown.json').is_file())
        self.assertEqual(len(list((version_dir / 'scripts').glob('*.json'))), 2)

    def test_draft_manifest_hash_binds_model_and_prompt_metadata(self):
        import uuid
        course = self.new_course()
        version_id = str(uuid.uuid4())
        self.store.set_draft(course['course_id'], [], [], version=1, version_id=version_id,
                             metadata={'model_id': 'gemini-3.8-flash', 'prompt_version': 'v1'})
        first = self.store.draft(course['course_id'])['manifest_hash']
        self.store.set_draft(course['course_id'], [], [], version=1, version_id=version_id,
                             metadata={'model_id': 'gemini-3.8-flash', 'prompt_version': 'v2'})
        self.assertNotEqual(self.store.draft(course['course_id'])['manifest_hash'], first)

    def test_preflight_failure_does_not_queue_or_start_paid_work(self):
        course = self.new_course()
        self.upload(course['course_id'], 'notes.txt', b'notes')
        calls = []
        self.pipeline.preflight = lambda *args: (_ for _ in ()).throw(RuntimeError('private provider details'))
        self.pipeline.generate = lambda *args, **kwargs: calls.append('paid-call')
        status, _, body = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.assertEqual(status, 503)
        self.assertEqual(body['error']['code'], 'PREFLIGHT_FAILED')
        self.assertNotIn('private provider details', str(body))
        self.assertIsNone(self.store.latest_job(course['course_id']))
        self.assertEqual(calls, [])

    def test_one_job_at_a_time(self):
        course = self.new_course()
        self.upload(course['course_id'])
        path = f"/teacher/courses/{course['course_id']}/generate"
        self.assertEqual(call(self.app, 'POST', path, {}, AUTH)[0], 202)
        self.assertEqual(call(self.app, 'POST', path, {}, AUTH)[0], 409)

    def test_generation_route_has_a_ten_minute_per_ip_limit_across_courses(self):
        for i in range(3):
            course = self.new_course(f'Generate limit {i}')
            self.upload(course['course_id'], 'notes.txt', b'notes')
            self.assertEqual(call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)[0], 202)
        course = self.new_course('Generate limit overflow')
        self.upload(course['course_id'], 'notes.txt', b'notes')
        status, _, body = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.assertEqual(status, 429)
        self.assertEqual(body['error']['code'], 'GENERATION_RATE_LIMIT')
        self.assertEqual(body['error']['retry_after_seconds'], 600)

    def test_failed_generation_checks_do_not_use_up_the_hourly_limit(self):
        course = self.new_course()
        self.upload(course['course_id'], 'notes.txt', b'notes')
        path = f"/teacher/courses/{course['course_id']}/generate"
        self.pipeline.preflight = lambda *args: (_ for _ in ()).throw(RuntimeError('server not set up yet'))
        for _ in range(3):
            self.assertEqual(call(self.app, 'POST', path, {}, AUTH)[0], 503)
        self.pipeline.preflight = lambda *args: {}
        status, _, body = call(self.app, 'POST', path, {}, AUTH)
        self.assertEqual(status, 202, body)

    def test_job_makes_clips_and_questions_live_for_the_class(self):
        # The helper publishes the generated draft before checking the student-visible class.
        course = self.generated()
        view = self.view(course['course_id'])
        self.assertEqual(view['job']['status'], 'done')
        self.assertEqual(len(view['clips']), 2)
        self.assertTrue(all(c['video_url'].startswith(f"/course-media/{course['course_id']}/") for c in view['clips']))
        for item in view['clips'] + view['questions']:
            self.assertFalse({'status', 'note', 'preview_url'} & set(item), item)
        self.assertIn('review', view['job']['message'])
        self.assertEqual(len(view['questions']), 1)
        self.assertEqual(view['questions'][0]['correct_choice_id'], 'A')  # teachers see the answer

    def test_publish_requires_the_current_manifest_hash(self):
        course = self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        status, _, result = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/publish", REVIEW, AUTH)
        self.assertEqual(status, 409)
        self.assertEqual(result['error']['code'], 'REVIEW_STALE')
        self.assertEqual(self.store.course_version(course['course_id']), 0)

    def test_rejecting_a_replacement_is_hash_bound_audited_and_keeps_active_version(self):
        course = self.generated()
        active_version_id = self.store.active_version_id(course['course_id'])
        active_clips = {clip['clip_id'] for clip in self.view(course['course_id'])['clips']}
        self.upload(course['course_id'], 'replacement.txt', b'replacement material')
        status, _, _ = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.assertEqual(status, 202)
        self.worker.run_next()
        draft = self.view(course['course_id'])['draft']
        status, _, body = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/reject",
                               {'reviewer': 'Test Teacher', 'reason': 'Source excerpts need correction.'},
                               {**AUTH, 'If-Match': draft['manifest_hash']})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.store.version_record(draft['version_id'])['state'], 'rejected')
        self.assertEqual(self.store.active_version_id(course['course_id']), active_version_id)
        self.assertEqual({clip['clip_id'] for clip in self.view(course['course_id'])['clips']}, active_clips)
        [review] = self.store.q('SELECT * FROM course_reviews WHERE version_id = ?', (draft['version_id'],))
        self.assertEqual((review['decision'], review['reason'], review['reviewer']),
                         ('rejected', 'Source excerpts need correction.', 'Test Teacher'))
        self.assertIsNone(self.view(course['course_id'])['draft'])

    def test_reject_requires_the_current_manifest_hash(self):
        course = self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        draft = self.view(course['course_id'])['draft']
        status, _, body = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/reject",
                               {'reviewer': 'Test Teacher', 'reason': 'Needs review.'},
                               {**AUTH, 'If-Match': 'stale'})
        self.assertEqual(status, 409)
        self.assertEqual(body['error']['code'], 'REVIEW_STALE')
        self.assertEqual(self.store.version_record(draft['version_id'])['state'], 'ready_for_review')

    def test_version_state_moves_from_generating_to_review_to_approved(self):
        course = self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        job = self.store.latest_job(course['course_id'])
        version_id = job['version_id']
        self.assertEqual(job['version'], 1)
        self.assertEqual(self.store.version_record(version_id)['state'], 'generating')
        self.worker.run_next()
        self.assertEqual(self.store.version_record(version_id)['state'], 'ready_for_review')
        draft = self.view(course['course_id'])['draft']
        self.assertEqual(draft['version_id'], version_id)
        status, _, _ = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/publish", REVIEW,
                             {**AUTH, 'If-Match': draft['manifest_hash']})
        self.assertEqual(status, 200)
        self.assertEqual(self.store.version_record(version_id)['state'], 'approved')

    def test_stale_manifest_cannot_publish_changed_draft(self):
        course = self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        original = self.view(course['course_id'])['draft']
        content = self.store.draft(course['course_id'])
        questions = content['questions']
        questions[0] = {**questions[0], 'prompt': 'Changed after review opened'}
        self.store.set_draft(course['course_id'], questions, content['clips'])
        status, _, result = call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/publish", REVIEW,
                                 {**AUTH, 'If-Match': original['manifest_hash']})
        self.assertEqual(status, 409)
        self.assertEqual(result['error']['code'], 'REVIEW_STALE')
        self.assertEqual(self.store.course_version(course['course_id']), 0)

    def test_job_stage_shows_clip_and_question_progress(self):
        # US-46: a long stage reports how far it has got, so it doesn't look frozen.
        self.pipeline.store = self.store
        self.generated()
        self.assertEqual(self.pipeline.stages, ['Writing clip 1 of 2', 'Writing questions for topic 1 of 1'])

    def test_teacher_sees_the_topic_breakdown(self):
        # US-47: how the notes were split into topics, with quotes, planned clips and mistakes.
        course = self.generated()
        [topic] = self.view(course['course_id'])['topics']
        self.assertEqual((topic['objective_id'], topic['label']), ('price_changes', 'How supply and demand move prices'))
        self.assertEqual(topic['excerpts'][0]['ref'], 'econ101-lecture3-p1')
        self.assertEqual([c['teaching_goal'] for c in topic['clips']],
                         ['When demand beats supply, prices go up.', 'When supply beats demand, prices go down.'])
        self.assertEqual(topic['misconceptions'], [])

    def test_no_breakdown_yet_means_no_topics(self):
        course = self.new_course()
        self.assertEqual(self.view(course['course_id'])['topics'], [])

    def test_failure_is_reported_not_raised(self):
        import gemini
        self.pipeline.fail = gemini.MissingKey('GEMINI_API_KEY is not set.')
        course = self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        job = self.view(course['course_id'])['job']
        self.assertEqual(job['status'], 'failed')
        self.assertNotIn('GEMINI_API_KEY', job['message'])
        self.assertIn('generation service request failed', job['message'])

    def test_provider_exception_text_never_reaches_teacher_job_message(self):
        self.pipeline.fail = RuntimeError('uploaded note text: secret key=private-token')
        course = self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        message = self.view(course['course_id'])['job']['message']
        self.assertNotIn('uploaded note text', message)
        self.assertNotIn('private-token', message)

    def test_provider_deadline_expires_with_the_specific_safe_error_code(self):
        import gemini
        self.pipeline.fail = gemini.JobDeadlineExceeded('private deadline detail')
        course = self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        job = self.view(course['course_id'])['job']
        self.assertEqual(job['error_code'], 'DEADLINE_EXCEEDED')
        self.assertIn('time limit', job['message'])
        self.assertNotIn('private deadline detail', job['message'])

    def test_regenerating_replaces_the_courses_clips_and_questions(self):
        import courses
        course = self.generated()
        old_version_id = self.store.active_version_id(course['course_id'])
        before = {c['clip_id'] for c in self.view(course['course_id'])['clips']}
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        self.assertEqual(before, {c['clip_id'] for c in self.view(course['course_id'])['clips']})
        draft = self.view(course['course_id'])['draft']
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/publish", REVIEW,
             {**AUTH, 'If-Match': draft['manifest_hash']})
        view = self.view(course['course_id'])
        new_version_id = self.store.active_version_id(course['course_id'])
        self.assertEqual(self.store.version_record(old_version_id)['state'], 'superseded')
        self.assertEqual(self.store.version_record(new_version_id)['state'], 'approved')
        with self.assertRaises(courses.HttpError):
            self.store.transition_version(old_version_id, 'failed')
        self.assertEqual(len(view['clips']), 2)
        self.assertFalse(before & {c['clip_id'] for c in view['clips']})
        self.assertEqual(len(view['questions']), 1)

    def test_real_pipeline_without_a_key_fails_with_the_key_name(self):
        import course_worker
        course = self.new_course()
        self.upload(course['course_id'], 'notes.txt', fixtures.MATERIAL_TEXT.encode())
        worker = course_worker.Worker(self.store, self.data,
                                      course_worker.RealPipeline(env={}, env_file=self.data / 'none.env'), autostart=False)
        app = __import__('courses').make_courses_app(self.store, self.data, TOKEN, worker, allow_legacy_bearer=True)
        status, _, body = call(app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.assertEqual(status, 503)
        self.assertEqual(body['error']['code'], 'PREFLIGHT_FAILED')
        self.assertIsNone(self.store.latest_job(course['course_id']))

    def test_worker_thread_runs_queued_jobs(self):
        import course_worker
        import courses
        worker = course_worker.Worker(self.store, self.data, self.pipeline, autostart=True, poll_seconds=0.05)
        self.addCleanup(worker.stop)
        app = courses.make_courses_app(self.store, self.data, TOKEN, worker, allow_legacy_bearer=True)
        course = self.new_course()
        self.upload(course['course_id'])
        call(app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        deadline = time.time() + 5
        while time.time() < deadline and self.view(course['course_id'])['job']['status'] != 'done':
            time.sleep(0.05)
        self.assertEqual(self.view(course['course_id'])['job']['status'], 'done')


class Delete(Platform):
    """US-44: the teacher removes a bad clip or question instead of approving each one."""

    def test_deleted_clip_and_question_leave_the_class(self):
        course = self.generated()
        view = self.view(course['course_id'])
        clip, question = view['clips'][0], view['questions'][0]
        self.assertEqual(call(self.app, 'DELETE', f"/teacher/courses/{course['course_id']}/clips/{clip['clip_id']}", headers=AUTH)[0], 200)
        self.assertEqual(call(self.app, 'DELETE', f"/teacher/courses/{course['course_id']}/questions/{question['question_id']}", headers=AUTH)[0], 200)
        view = self.view(course['course_id'])
        self.assertNotIn(clip['clip_id'], [c['clip_id'] for c in view['clips']])
        self.assertEqual(view['questions'], [])
        _, _, student = call(self.app, 'GET', f"/courses/{course['join_code']}")
        self.assertEqual([c['clip_id'] for c in student['objectives'][0]['clips']], [view['clips'][0]['clip_id']])
        self.assertEqual(call(self.app, 'GET', clip['video_url'])[0], 404)

    def test_unknown_item_and_missing_password(self):
        course = self.generated()
        clip = self.view(course['course_id'])['clips'][0]['clip_id']
        self.assertEqual(call(self.app, 'DELETE', f"/teacher/courses/{course['course_id']}/clips/nope", headers=AUTH)[0], 404)
        self.assertEqual(call(self.app, 'DELETE', f"/teacher/courses/{course['course_id']}/clips/{clip}")[0], 401)

    def test_review_endpoint_is_gone(self):
        course = self.generated()
        clip = self.view(course['course_id'])['clips'][0]['clip_id']
        self.assertEqual(call(self.app, 'POST', f'/teacher/clips/{clip}/review', {'decision': 'approve'}, AUTH)[0], 404)


class Students(Platform):
    def test_unknown_code(self):
        self.assertEqual(call(self.app, 'GET', '/courses/ZZZZZZ')[0], 404)

    def test_students_see_generated_items_without_answers(self):
        course = self.generated()
        status, _, body = call(self.app, 'GET', f"/courses/{course['join_code'].lower()}")
        self.assertEqual(status, 200, body)
        self.assertEqual(body['title'], 'Intro Economics')
        [obj] = body['objectives']
        self.assertEqual([c['variant_id'] for c in obj['clips']], ['intro_1', 'intro_2'])
        self.assertTrue(obj['clips'][0]['video_url'].startswith(f"/course-media/{course['course_id']}/"))
        [q] = obj['questions']
        self.assertNotIn('correct_choice_id', q)
        self.assertNotIn('feedback', q)


class Media(Platform):
    def test_clips_stream_with_ranges(self):
        course = self.generated()
        _, _, body = call(self.app, 'GET', f"/courses/{course['join_code']}")
        url = body['objectives'][0]['clips'][0]['video_url']
        status, headers, data = call(self.app, 'GET', url)
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'video/mp4')
        status, headers, data = call(self.app, 'GET', url, headers={'Range': 'bytes=0-9'})
        self.assertEqual((status, len(data)), (206, 10))

    def test_bad_media_paths(self):
        course = self.generated()
        for path in ('/course-media/../courses.db', '/course-media/x/../../courses.db', '/course-media/preview/abc.mp4',
                     f"/course-media/{course['course_id']}/not-a-clip.mp4"):
            self.assertEqual(call(self.app, 'GET', path)[0], 404, path)


if __name__ == '__main__':
    unittest.main()
