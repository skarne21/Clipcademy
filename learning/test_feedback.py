import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from wsgiref.util import setup_testing_defaults

sys.path.insert(0, str(Path(__file__).resolve().parent))

import courses
import accounts


class ProductDataApiTests(unittest.TestCase):
    def test_public_plans_show_free_and_coming_soon_without_checkout(self):
        status, _, payload = self.call('GET', '/plans')
        self.assertEqual(status, 200)
        free, premium = payload['plans']
        self.assertEqual((free['price_label'], premium['price_label']), ('Free', 'Coming soon'))
        self.assertEqual((free['estimated_units_per_month'], premium['estimated_units_per_month']), (3, 20))
        self.assertEqual(premium['waitlist_path'], '/waitlist')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = courses.CourseStore(self.root / 'courses.db')
        self.addCleanup(self.store.db.close)
        self.account_store = accounts.AccountStore(self.root / 'accounts.db')
        self.addCleanup(self.account_store.close)
        self.app = courses.make_courses_app(self.store, self.root, 'legacy-secret', admin_token='admin-secret',
                                            account_store=self.account_store)

    def call(self, method, path, body=None, headers=None, remote='203.0.113.10'):
        raw = json.dumps(body or {}).encode()
        env = {'REQUEST_METHOD': method, 'PATH_INFO': path.split('?', 1)[0],
               'QUERY_STRING': path.split('?', 1)[1] if '?' in path else '',
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json',
               'REMOTE_ADDR': remote, 'wsgi.input': io.BytesIO(raw)}
        env.update({'HTTP_' + k.upper().replace('-', '_'): v for k, v in (headers or {}).items()})
        setup_testing_defaults(env)
        out = {}
        payload = b''.join(self.app(env, lambda status, hdrs: out.update(status=int(status.split()[0]),
                                                                          headers=dict(hdrs))))
        return out['status'], out['headers'], json.loads(payload) if payload else {}

    def test_feedback_validates_rating_text_and_rate_limits_ip(self):
        for rating in (0, 6, True):
            self.assertEqual(self.call('POST', '/feedback', {'rating': rating, 'text': 'feedback'})[0], 400)
        self.assertEqual(self.call('POST', '/feedback', {'rating': 5, 'text': ''})[0], 400)
        self.assertEqual(self.call('POST', '/feedback', {'rating': 5, 'text': 'x' * 2001})[0], 400)
        valid = {'rating': 4, 'text': '<script>alert(1)</script>', 'email': 'user@example.edu'}
        self.assertEqual(self.call('POST', '/feedback', valid)[0], 201)
        for _ in range(4):
            self.assertEqual(self.call('POST', '/feedback', valid)[0], 201)
        self.assertEqual(self.call('POST', '/feedback', valid)[0], 429)

    def test_feedback_admin_filtering_requires_admin_and_keeps_text_plain(self):
        self.call('POST', '/feedback', {'rating': 5, 'text': '<b>helpful</b>', 'email': 'a@example.edu'})
        self.call('POST', '/feedback', {'rating': 2, 'text': 'needs work'})
        self.assertEqual(self.call('GET', '/feedback/admin')[0], 401)
        status, _, result = self.call('GET', '/feedback/admin?rating=5', headers={'Authorization': 'Bearer admin-secret'})
        self.assertEqual(status, 200)
        self.assertEqual(len(result['feedback']), 1)
        self.assertEqual(result['feedback'][0]['text'], '<b>helpful</b>')

    def test_waitlist_is_validated_stored_and_admin_only(self):
        self.assertEqual(self.call('POST', '/waitlist', {'email': 'x@elsewhere.com', 'role': 'teacher'})[0], 201)
        self.assertEqual(self.call('POST', '/waitlist', {'email': 'bad', 'role': 'teacher'})[0], 400)
        self.assertEqual(self.call('POST', '/waitlist', {'email': 'b@example.edu', 'role': 'admin'})[0], 400)
        self.assertEqual(self.call('GET', '/waitlist/admin')[0], 401)
        status, _, result = self.call('GET', '/waitlist/admin', headers={'X-Admin-Token': 'admin-secret'})
        self.assertEqual(status, 200)
        self.assertEqual([(x['email'], x['role']) for x in result['waitlist']], [('x@elsewhere.com', 'teacher')])

    def test_public_intake_rejects_unapproved_cross_origin_posts(self):
        status, _, _ = self.call('POST', '/feedback', {'rating': 5, 'text': 'hello'},
                                 {'Origin': 'https://evil.example'})
        self.assertEqual(status, 403)

    def test_testimonials_remain_hidden_until_permission_is_recorded_and_published(self):
        status, _, empty = self.call('GET', '/testimonials')
        self.assertEqual((status, empty['testimonials']), (200, []))
        status, _, created = self.call('POST', '/testimonials/admin',
                                       {'name': 'Teacher One', 'role': 'Teacher', 'quote': 'It helped.',
                                        'permission_date': '2026-12-01'},
                                       {'X-Admin-Token': 'admin-secret'})
        self.assertEqual(status, 201)
        self.assertFalse(created['published'])
        self.assertEqual(self.call('PATCH', f"/testimonials/admin/{created['testimonial_id']}",
                                   {'published': True}, {'X-Admin-Token': 'admin-secret'})[0], 200)
        self.assertEqual(self.call('GET', '/testimonials')[2]['testimonials'][0]['quote'], 'It helped.')
        self.assertEqual(self.call('POST', '/testimonials/admin',
                                   {'name': 'No permission', 'role': 'Teacher', 'quote': 'Fake',
                                    'permission_date': ''},
                                   {'X-Admin-Token': 'admin-secret'})[0], 400)


if __name__ == '__main__':
    unittest.main()
