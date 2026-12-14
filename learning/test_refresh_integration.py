"""Member A refresh walkthrough through the real HTTP server with offline providers."""

import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit
from wsgiref.simple_server import WSGIRequestHandler, make_server

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_courses import FakePipeline, REVIEW


class OfflineRefreshPipeline(FakePipeline):
    def propose_outline(self, course, paths, topic_cap, splitting_instructions):
        return {'objectives': [{'label': 'Supply and demand', 'rationale': 'Explain what moves prices.'}]}


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


class RefreshHttp(unittest.TestCase):
    def setUp(self):
        import server
        self.folder = tempfile.TemporaryDirectory(prefix='clipcademy-refresh-http-')
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.pipeline = OfflineRefreshPipeline()
        with mock.patch.dict('os.environ', {'CLIPCADEMY_EMAIL_MODE': 'local', 'CLIPCADEMY_ALLOWED_ORIGINS': '',
                                            'CLIPCADEMY_DB': ':memory:'}):
            app = server.make_server_app(self.root, self.root / 'dist', None, pipeline=self.pipeline)
        self.addCleanup(app.worker.store.db.close)
        self.addCleanup(app.worker.stop)
        httpd = make_server('127.0.0.1', 0, app, handler_class=QuietHandler)
        self.addCleanup(httpd.server_close)
        self.address = f'127.0.0.1:{httpd.server_port}'
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(httpd.shutdown)

    def request(self, method, path, expected, body=None, auth=None, **headers):
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        request_headers = {'Origin': f'http://{self.address}', **(auth or {}), **headers}
        connection = http.client.HTTPConnection(self.address, timeout=10)
        try:
            connection.request(method, path, body=data, headers=request_headers)
            reply = connection.getresponse()
            payload = reply.read()
            self.assertEqual(reply.status, expected, (method, path, payload))
            if 'json' in (reply.getheader('Content-Type') or ''):
                payload = json.loads(payload)
            return payload, reply.getheaders()
        finally:
            connection.close()

    def mail(self, email, purpose):
        for path in (self.root / 'emails').glob('*.json'):
            row = json.loads(path.read_text(encoding='utf-8'))
            if row['to'] == email and row['purpose'] == purpose:
                return row['token']
        self.fail(f'missing local {purpose} email')

    def account(self, role):
        email = f'{role}@virginia.edu'
        password = 'a local testing password'
        self.request('POST', '/accounts', 202,
                     {'email': email, 'password': password, 'display_name': role.title(), 'role': role, 'age': 18})
        self.request('POST', '/accounts/verify', 200, {'token': self.mail(email, 'verify')})
        self.request('POST', '/accounts/session', 202, {'email': email, 'password': password})
        signin, headers = self.request('POST', '/accounts/session/verify', 200,
                                       {'email': email, 'code': self.mail(email, 'signin')})
        cookie = next(value for key, value in headers if key.lower() == 'set-cookie')
        self.assertIn('HttpOnly', cookie)
        self.assertIn('Secure', cookie)
        auth = {'Cookie': cookie.split(';', 1)[0]}
        session, headers = self.request('GET', '/accounts/me', 200, auth=auth)
        self.assertEqual(session['user']['role'], role)
        self.assertEqual(session['csrf_token'], signin['csrf_token'])
        self.assertIn(('Cache-Control', 'no-store'), headers)
        return {**auth, 'X-CSRF-Token': session['csrf_token']}

    def draft(self, teacher, unit_path):
        outline, _ = self.request('POST', unit_path + '/outline', 200, {'topic_cap': 2}, teacher)
        self.assertTrue(outline['reason'])
        self.request('POST', unit_path + '/generate', 202, {'outline_id': outline['outline_id']}, teacher)
        for _ in range(80):
            course, _ = self.request('GET', unit_path, 200, auth=teacher)
            if course.get('draft'):
                return course['draft']
            if (course.get('job') or {}).get('status') == 'failed':
                self.fail(course['job'])
            time.sleep(.05)
        self.fail('background worker did not prepare a draft')

    def test_signup_to_publication_and_durable_student_progress(self):
        legacy, _ = self.request('POST', '/teacher/session', 401, {'password': 'shared'})
        self.assertEqual(legacy['error']['code'], 'LEGACY_LOGIN_DISABLED')
        teacher, student = self.account('teacher'), self.account('student')
        classroom, _ = self.request('POST', '/teacher/classes', 201, {'name': 'Economics'}, teacher)
        self.request('POST', classroom['share_link'], 200, {}, student)
        class_id = classroom['class_id']
        unit, _ = self.request('POST', f'/teacher/classes/{class_id}/units', 201, {'title': 'Prices'}, teacher)
        unit_path = f"/teacher/courses/{unit['course_id']}"
        self.request('PUT', unit_path + '/materials/notes.txt', 201, b'Prices change when demand changes.', teacher)
        self.request('POST', unit_path + '/generate', 409, {}, teacher)
        draft = self.draft(teacher, unit_path)
        hidden, _ = self.request('GET', f'/classes/{class_id}', 200, auth=student)
        self.assertEqual(hidden['units'], [])
        preview = urlsplit(draft['clips'][0]['video_url'])
        self.request('GET', preview.path + '?' + preview.query, 404, auth=student)
        self.request('POST', unit_path + '/publish', 200, REVIEW, teacher, **{'If-Match': draft['manifest_hash']})
        visible, _ = self.request('GET', f'/classes/{class_id}', 200, auth=student)
        player = visible['units'][0]['player_api_path']
        session, _ = self.request('POST', player + '/sessions', 200, {}, student)
        content, _ = self.request('GET', player, 200, auth=student)
        objective = content['objectives'][0]
        self.request('GET', objective['clips'][0]['video_url'], 206, auth=student, Range='bytes=0-7')
        clip_view = {'clip_id': objective['clips'][0]['clip_id'], 'version_id': session['version_id']}
        for _ in range(2):
            self.request('POST', player + '/views', 200, clip_view, student)
        response, _ = self.request('POST', player + '/attempts', 200,
                                   {**session, 'attempt_id': str(uuid.uuid4()), 'expected_revision': 0,
                                    'objective_id': objective['objective_id'],
                                    'question_id': objective['questions'][0]['question_id'],
                                    'selected_choice_id': 'A', 'confidence': 'sure'}, student)
        self.assertTrue(response['correct'])
        next_draft = self.draft(teacher, unit_path)
        progress, _ = self.request('POST', player + '/progress', 200, {}, student)
        self.assertEqual(progress['version_id'], session['version_id'])
        self.request('POST', unit_path + '/publish', 200, REVIEW, teacher,
                     **{'If-Match': next_draft['manifest_hash']})
        progress, _ = self.request('POST', player + '/progress', 200, {}, student)
        self.assertNotEqual(progress['version_id'], session['version_id'])
        self.assertEqual(progress['answers'][0]['selected_choice_id'], 'A')
        dashboard, _ = self.request('GET', f'/classes/{class_id}', 200, auth=student)
        unit_progress = dashboard['units'][0]['progress']
        self.assertEqual(unit_progress['answers'], 1)
        self.assertEqual(unit_progress['clips_viewed'], 1)
        self.assertEqual(unit_progress['clips_total'], 2)
        self.request('POST', player + '/views', 409, clip_view, student)
        self.assertEqual(self.pipeline.runs, 2)

    def test_refresh_preflight_checks_the_cutover_without_credentials(self):
        import contextlib
        import io
        import preflight
        record = self.root / 'preflight.json'
        with contextlib.redirect_stdout(io.StringIO()) as output:
            result = preflight.main(['--refresh', '--url', f'http://{self.address}', '--json', str(record)])
        self.assertEqual(result, 0, output.getvalue())
        summary = json.loads(record.read_text(encoding='utf-8'))
        self.assertEqual(summary['mode'], 'refresh')
        self.assertTrue(summary['ok'])
        self.assertEqual(len(summary['checks']), 4)
        self.assertIn('live email and browser checks', output.getvalue())
