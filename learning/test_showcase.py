"""B6: the showcase demo seeds and resets only its own course, needs no provider call, and passes the preflight.

The preflight runs against a real server (learning/server.py's app on a local port) over HTTP.
"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import accounts  # noqa: E402
import courses  # noqa: E402
import demo  # noqa: E402
import preflight  # noqa: E402
from test_courses import call  # noqa: E402


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


class Seed(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix='clipcademy-demo-'))
        self.addCleanup(shutil.rmtree, self.data, True)

    def app(self):
        store = courses.CourseStore(self.data / 'courses.db')
        self.addCleanup(store.db.close)
        return courses.make_courses_app(store, self.data, 'secret', allow_legacy_bearer=True)

    def test_reset_publishes_a_reviewed_class_with_the_fixed_code(self):
        out = demo.reset(self.data, 'Prof. Reviewer')
        self.assertEqual((out['join_code'], out['objectives']), ('TRYME2', 2))
        app = self.app()
        status, _, course = call(app, 'GET', '/courses/TRYME2')
        self.assertEqual(status, 200, course)
        self.assertTrue(course['title'].startswith('Sample course (demo)'))
        for obj in course['objectives']:
            self.assertTrue(obj['questions'] and obj['clips'] and obj['followups'] and obj['retries'], obj['objective_id'])
            for clip in obj['clips'] + list(obj['followups'].values()):
                version_id, name = clip['video_url'].split('/')[-2:]
                self.assertEqual(version_id, course['version_id'], 'media is scoped to the approved version')
                self.assertTrue((self.data / 'courses' / demo.DEMO_ID / 'media' / version_id / name).is_file())
        view = call(app, 'GET', f'/teacher/courses/{demo.DEMO_ID}', headers={'Authorization': 'Bearer secret'})[2]
        self.assertEqual(view['review']['reviewer'], 'Prof. Reviewer')
        self.assertEqual(view['review_events'][0]['decision'], 'approved')

    def test_wrong_answer_plays_the_renamed_follow_up_clip(self):
        demo.reset(self.data, 'Prof. Reviewer')
        app = self.app()
        course = call(app, 'GET', '/courses/TRYME2')[2]
        obj = course['objectives'][0]
        first = obj['questions'][0]
        wrong = next(c['choice_id'] for c in first['choices'] if c['choice_id'] != demo.grading.KEY[
            first['question_id'].removeprefix(demo.PREFIX)]['correct_choice_id'])
        session = call(app, 'POST', '/courses/TRYME2/sessions', {})[2]
        status, _, result = call(app, 'POST', '/courses/TRYME2/attempts', {
            'attempt_id': str(uuid.uuid4()), 'objective_id': obj['objective_id'], 'question_id': first['question_id'],
            'selected_choice_id': wrong, 'version': session['version'], 'version_id': session['version_id'],
            'session_id': session['session_id'], 'confidence': 'guessed', 'expected_revision': 0},
            {'X-Session-Token': session['session_token']})
        self.assertEqual((status, result['action']), (200, 'review_again'), result)
        self.assertIn(result['next_video_request']['variant_id'], obj['followups'])
        self.assertIn(result['next_question_id'], obj['retries'])

    def test_reset_is_repeatable_and_leaves_other_courses_alone(self):
        store = courses.CourseStore(self.data / 'courses.db')
        other = store.create_course('Real class')
        store.db.close()
        demo.reset(self.data, 'A')
        out = demo.reset(self.data, 'B')
        app = self.app()
        self.assertEqual(call(app, 'GET', '/courses/TRYME2')[2]['version'], 1, 'reset starts the demo over')
        auth = {'Authorization': 'Bearer secret'}
        self.assertEqual(call(app, 'GET', f'/teacher/courses/{demo.DEMO_ID}', headers=auth)[2]['review']['reviewer'], 'B')
        self.assertEqual(call(app, 'GET', f"/teacher/courses/{other['course_id']}", headers=auth)[0], 200)
        self.assertEqual(out['join_code'], 'TRYME2')

    def test_reset_refuses_without_a_reviewer_or_with_a_taken_code(self):
        with self.assertRaises(demo.DemoError):
            demo.reset(self.data, '  ')
        store = courses.CourseStore(self.data / 'courses.db')
        taken = store.create_course('Real class')['join_code']
        store.db.close()
        with self.assertRaises(demo.DemoError):
            demo.reset(self.data, 'A', code=taken)
        with self.assertRaises(demo.DemoError):
            demo.reset(self.data, 'A', code='BAD-01')


class DemoClass(unittest.TestCase):
    """The React app's students join classes, not courses: with --teacher-email the demo unit sits in a class
    whose code is TRYME2, so a signed-in UVA student can join it and play it."""

    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix='clipcademy-demo-class-'))
        self.addCleanup(shutil.rmtree, self.data, True)

    def user(self, email, role, verified=True):
        store = courses.CourseStore(self.data / 'courses.db')
        users = accounts.AccountStore(self.data / 'courses.db', self.data / 'emails', connection=store.db, lock=store.lock)
        users.sign_up(email, 'correct horse battery', role.title(), role, 18)
        if verified:
            with store.db:
                store.db.execute('UPDATE users SET verified_at=? WHERE email=?', (courses.now(), email))
        user = users.user_by_email(email)
        session = users.create_session(user['user_id'])
        store.db.close()
        return {'Cookie': f"clipcademy_session={session['session_token']}", 'X-CSRF-Token': session['csrf_token']}

    def app(self):
        store = courses.CourseStore(self.data / 'courses.db')
        self.addCleanup(store.db.close)
        users = accounts.AccountStore(self.data / 'courses.db', self.data / 'emails', connection=store.db, lock=store.lock)
        return courses.make_courses_app(store, self.data, 'secret', account_store=users)

    def test_signed_in_student_joins_the_demo_class_and_plays_the_unit(self):
        self.user('teacher@virginia.edu', 'teacher')
        student = self.user('student@virginia.edu', 'student')
        out = demo.reset(self.data, 'Prof. Reviewer', teacher_email='teacher@virginia.edu')
        self.assertEqual(out['class_code'], 'TRYME2')
        app = self.app()
        status, _, joined = call(app, 'POST', '/classes/join', {'join_code': 'tryme2'}, student)
        self.assertEqual(status, 200, joined)
        status, _, cls = call(app, 'GET', f"/classes/{joined['class_id']}", headers=student)
        self.assertEqual(status, 200, cls)
        self.assertEqual([u['title'] for u in cls['units']], [demo.DEMO_TITLE])
        status, _, course = call(app, 'GET', cls['units'][0]['player_api_path'], headers=student)
        self.assertEqual(status, 200, course)
        self.assertEqual(len(course['objectives']), out['objectives'])

    def test_reset_keeps_the_class_and_its_students(self):
        self.user('teacher@virginia.edu', 'teacher')
        student = self.user('student@virginia.edu', 'student')
        first = demo.reset(self.data, 'A', teacher_email='teacher@virginia.edu')
        call(self.app(), 'POST', '/classes/join', {'join_code': 'TRYME2'}, student)
        second = demo.reset(self.data, 'B', teacher_email='teacher@virginia.edu')
        self.assertEqual(first['class_id'], second['class_id'])
        status, _, mine = call(self.app(), 'GET', '/classes', headers=student)
        self.assertEqual([c['class_id'] for c in mine['classes']], [second['class_id']])

    def test_refuses_an_unverified_or_non_teacher_owner_and_a_taken_class_code(self):
        self.user('pending@virginia.edu', 'teacher', verified=False)
        self.user('student@virginia.edu', 'student')
        for email in ('pending@virginia.edu', 'student@virginia.edu', 'nobody@virginia.edu'):
            with self.assertRaises(demo.DemoError):
                demo.reset(self.data, 'A', teacher_email=email)
        self.user('teacher@virginia.edu', 'teacher')
        store = courses.CourseStore(self.data / 'courses.db')
        taken = store.create_class('someone-else', 'Real class')['join_code']
        store.db.close()
        with self.assertRaises(demo.DemoError):
            demo.reset(self.data, 'A', code=taken, teacher_email='teacher@virginia.edu')


class Preflight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.root = Path(tempfile.mkdtemp(prefix='clipcademy-preflight-'))
        cls.data, web = cls.root / 'data', cls.root / 'web'
        web.mkdir()
        for page in ('home.html', 'class.html', 'teach.html', 'index.html'):
            (web / page).write_text('<!doctype html><title>t</title>', encoding='utf-8')
        demo.reset(cls.data, 'Prof. Reviewer')
        app = server.make_server_app(cls.data, web, 'teacher-secret', start_worker=False)
        cls.httpd = make_server('127.0.0.1', 0, app, handler_class=Quiet)
        cls.url = f'http://127.0.0.1:{cls.httpd.server_port}'
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(cls.root, True)

    def run_preflight(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = preflight.main(['--url', self.url, *args])
        return code, out.getvalue()

    def test_seeded_demo_passes_and_writes_a_json_record(self):
        record = self.root / 'smoke.json'
        code, out = self.run_preflight('--data', str(self.data), '--min-free-mb', '1', '--json', str(record))
        self.assertEqual(code, 0, out)
        summary = json.loads(record.read_text())
        self.assertTrue(summary['ok'])
        self.assertTrue(any('byte ranges' in c['check'] for c in summary['checks']))
        self.assertNotIn('teacher-secret', out + record.read_text())

    def test_unknown_class_fails_with_a_fix(self):
        code, out = self.run_preflight('--code', 'ZZZZZZ')
        self.assertEqual(code, 1)
        self.assertIn('-> seed the demo', out)

    def test_missing_media_fails(self):
        media = self.data / 'courses' / demo.DEMO_ID / 'media'
        victim = next(media.rglob('*.mp4'))
        moved = victim.with_suffix('.bak')
        victim.rename(moved)
        self.addCleanup(moved.rename, victim)
        code, out = self.run_preflight()
        self.assertEqual(code, 1)
        self.assertIn('FAIL', out)
        self.assertIn('0/35', out)


if __name__ == '__main__':
    unittest.main()
