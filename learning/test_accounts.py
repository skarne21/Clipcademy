import sys
import tempfile
import unittest
import io
import json
from unittest import mock
from pathlib import Path
from wsgiref.util import setup_testing_defaults

sys.path.insert(0, str(Path(__file__).resolve().parent))

import accounts


class UvaEmailTests(unittest.TestCase):
    def test_accepts_uva_domain_case_insensitively_and_normalizes(self):
        self.assertEqual(accounts.normalize_uva_email('Student@VIRGINIA.EDU'), 'student@virginia.edu')

    def test_rejects_suffix_and_username_spoofing(self):
        for address in (
            'x@virginia.edu.evil.com',
            'virginia.edu@gmail.com',
            'student@notvirginia.edu',
            'student@virginia.com',
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                accounts.normalize_uva_email(address)

    def test_rejects_malformed_email(self):
        for address in ('', 'student', 'student@@virginia.edu', 'student @virginia.edu'):
            with self.subTest(address=address), self.assertRaises(ValueError):
                accounts.normalize_uva_email(address)


class PasswordHashTests(unittest.TestCase):
    def test_hashes_with_scrypt_and_verifies_without_storing_plaintext(self):
        record = accounts.hash_password('a sufficiently long password')
        self.assertNotIn('password', record)
        self.assertNotIn('a sufficiently long password', repr(record))
        self.assertTrue(accounts.verify_password('a sufficiently long password', record))
        self.assertFalse(accounts.verify_password('a different password', record))

    def test_each_hash_uses_a_distinct_salt(self):
        first = accounts.hash_password('a sufficiently long password')
        second = accounts.hash_password('a sufficiently long password')
        self.assertNotEqual(first['salt'], second['salt'])
        self.assertNotEqual(first['digest'], second['digest'])

    def test_password_minimum_length_is_enforced(self):
        with self.assertRaises(ValueError):
            accounts.hash_password('short')


class AccountStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = accounts.AccountStore(Path(self.temp.name) / 'accounts.db')
        self.addCleanup(self.store.close)

    def test_signup_normalizes_email_hashes_password_and_stays_unverified(self):
        result = self.store.sign_up('Teacher@VIRGINIA.EDU', 'a sufficiently long password', 'Teacher One', 'teacher')
        user = self.store.user_by_email('teacher@virginia.edu')
        self.assertEqual(result['accepted'], True)
        self.assertIsNone(user['verified_at'])
        self.assertNotIn('a sufficiently long password', repr(dict(user)))

    def test_signup_can_recover_after_mail_transport_failure_without_disclosing_account(self):
        with mock.patch.object(self.store, 'mail_delivery', side_effect=TimeoutError('SMTP unavailable')):
            result = self.store.sign_up('retry@virginia.edu', 'a sufficiently long password', 'Retry', 'student')
        self.assertEqual(result, {'accepted': True})
        again = self.store.sign_up('retry@virginia.edu', 'a sufficiently long password', 'Retry', 'student')
        self.assertEqual(again, result)
        self.assertTrue(self.store.verify_email(self.store.last_local_email()['token']))

    def test_signin_rate_limits_canonicalize_account_addresses(self):
        for i in range(5):
            self.store.record_signin_failure(' USER@VIRGINIA.EDU ', f'client-{i}')
        self.assertTrue(self.store.signin_limited('user@virginia.edu', 'another-client'))

    def test_signup_returns_hashed_verification_token(self):
        result = self.store.sign_up('student@virginia.edu', 'a sufficiently long password', 'Student One', 'student')
        token = self.store.last_local_email()['token']
        self.assertNotEqual(result.get('verification_token'), token)
        self.assertTrue(self.store.verify_email(token))
        self.assertIsNotNone(self.store.user_by_email('student@virginia.edu')['verified_at'])

    def test_opening_a_verification_link_again_still_confirms_until_it_expires(self):
        # Mail scanners (Microsoft Safe Links) open links before the person does; a second open must not say "expired".
        self.store.sign_up('student@virginia.edu', 'a sufficiently long password', 'Student One', 'student')
        token = self.store.last_local_email()['token']
        self.assertTrue(self.store.verify_email(token, now='2026-01-01T00:00:00Z'))
        first = self.store.user_by_email('student@virginia.edu')['verified_at']
        self.assertTrue(self.store.verify_email(token, now='2026-01-01T00:05:00Z'))
        self.assertEqual(self.store.user_by_email('student@virginia.edu')['verified_at'], first)
        self.assertFalse(self.store.verify_email(token, now='2999-01-01T00:00:00Z'))

    def test_verification_link_of_a_deleted_account_does_not_confirm(self):
        self.store.sign_up('student@virginia.edu', 'a sufficiently long password', 'Student One', 'student')
        token = self.store.last_local_email()['token']
        self.assertTrue(self.store.verify_email(token))
        self.store.db.execute("UPDATE users SET deleted_at='2026-01-01T00:00:00Z'")
        self.assertFalse(self.store.verify_email(token))

    def test_verification_token_expires_and_duplicate_signup_is_indistinguishable(self):
        self.store.sign_up('student@virginia.edu', 'a sufficiently long password', 'Student One', 'student')
        first_token = self.store.last_local_email()['token']
        self.assertFalse(self.store.verify_email(first_token, now='2999-01-01T00:00:00Z'))
        count = self.store.user_count()
        result = self.store.sign_up('student@virginia.edu', 'a sufficiently long password', 'Other Name', 'student')
        self.assertEqual(result, {'accepted': True})
        self.assertEqual(self.store.user_count(), count)

    def test_unverified_account_cannot_authenticate(self):
        self.store.sign_up('student@virginia.edu', 'a sufficiently long password', 'Student One', 'student')
        self.assertIsNone(self.store.authenticate('student@virginia.edu', 'a sufficiently long password'))
        token = self.store.last_local_email()['token']
        self.store.verify_email(token)
        self.assertIsNotNone(self.store.authenticate('student@virginia.edu', 'a sufficiently long password'))

    def test_session_is_server_side_expires_and_can_be_revoked(self):
        self.store.sign_up('student@virginia.edu', 'a sufficiently long password', 'Student One', 'student')
        self.store.verify_email(self.store.last_local_email()['token'])
        user = self.store.authenticate('student@virginia.edu', 'a sufficiently long password')
        tokens = self.store.create_session(user['user_id'])
        session = self.store.session(tokens['session_token'])
        self.assertEqual(session['user_id'], user['user_id'])
        self.assertEqual(session['csrf_hash'], __import__('hashlib').sha256(tokens['csrf_token'].encode()).hexdigest())
        self.assertTrue(self.store.revoke_session(tokens['session_token']))
        self.assertIsNone(self.store.session(tokens['session_token']))

    def test_password_reset_is_single_use_expires_and_revokes_sessions(self):
        self.store.sign_up('student@virginia.edu', 'a sufficiently long password', 'Student One', 'student')
        self.store.verify_email(self.store.last_local_email()['token'])
        user = self.store.authenticate('student@virginia.edu', 'a sufficiently long password')
        session = self.store.create_session(user['user_id'])
        self.assertEqual(self.store.request_password_reset('student@virginia.edu'), {'accepted': True})
        reset_token = self.store.last_local_email()['token']
        self.assertFalse(self.store.verify_email(reset_token))
        self.assertFalse(self.store.reset_password(reset_token, 'updated password', now='2999-01-01T00:00:00Z'))
        self.assertTrue(self.store.reset_password(reset_token, 'updated password'))
        self.assertIsNone(self.store.session(session['session_token']))
        self.assertIsNone(self.store.authenticate('student@virginia.edu', 'a sufficiently long password'))
        self.assertIsNotNone(self.store.authenticate('student@virginia.edu', 'updated password'))
        self.assertFalse(self.store.reset_password(reset_token, 'another updated password'))

    def test_password_reset_response_does_not_disclose_unknown_email(self):
        self.assertEqual(self.store.request_password_reset('missing@virginia.edu'), {'accepted': True})
        self.assertEqual(list(self.store.email_dir.glob('*.json')), [])

    def test_account_deletion_removes_identity_and_keeps_only_aggregate_attempt_count(self):
        self.store.sign_up('student@virginia.edu', 'a sufficiently long password', 'Student One', 'student')
        self.store.verify_email(self.store.last_local_email()['token'])
        user = self.store.user_by_email('student@virginia.edu')
        self.store.record_attempt_count(user['user_id'], 3)
        session = self.store.create_session(user['user_id'])
        self.assertTrue(self.store.delete_account(user['user_id']))
        self.assertIsNone(self.store.user_by_email('student@virginia.edu'))
        self.assertIsNone(self.store.session(session['session_token']))
        self.assertEqual(self.store.anonymized_attempt_total(), 3)


class AccountApiTests(unittest.TestCase):
    def setUp(self):
        import courses
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.store = accounts.AccountStore(root / 'accounts.db', root / 'mail')
        self.addCleanup(self.store.close)
        self.course_store = courses.CourseStore(root / 'courses.db')
        self.addCleanup(self.course_store.db.close)
        self.app = courses.make_courses_app(self.course_store, root, 'legacy-secret', account_store=self.store,
                                            allow_legacy_bearer=True)

    def call(self, method, path, body=None, headers=None):
        data = json.dumps(body or {}).encode()
        env = {'REQUEST_METHOD': method, 'PATH_INFO': path, 'CONTENT_LENGTH': str(len(data)),
               'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(data)}
        env.update({'HTTP_' + k.upper().replace('-', '_'): v for k, v in (headers or {}).items()})
        setup_testing_defaults(env)
        out = {}
        def start(status, hdrs, exc_info=None):
            out.update(status=int(status.split()[0]), headers=dict(hdrs))
            out['headers']['cookies'] = [v for k, v in hdrs if k == 'Set-Cookie']
        payload = b''.join(self.app(env, start))
        content_type = out['headers'].get('Content-Type', '')
        return out['status'], out['headers'], json.loads(payload) if 'json' in content_type else payload

    def signed_in(self, email, role):
        body = {'email': email, 'password': 'a sufficiently long password',
                'display_name': role.title(), 'role': role}
        self.call('POST', '/accounts', body)
        self.call('POST', '/accounts/verify', {'token': self.store.last_local_email()['token']})
        self.call('POST', '/accounts/session', {'email': email, 'password': body['password']})
        code = self.store.last_local_email()['token']
        _, headers, signed_in = self.call('POST', '/accounts/session/verify',
                                          {'email': email, 'code': code, 'remember_device': True})
        session_cookie = next(value.split(';', 1)[0] for value in headers['cookies']
                              if value.startswith('clipcademy_session='))
        return {'Cookie': session_cookie, 'X-CSRF-Token': signed_in['csrf_token']}

    def test_signup_and_email_verification_are_available_as_api_routes(self):
        body = {'email': 'student@virginia.edu', 'password': 'a sufficiently long password',
                'display_name': 'Student One', 'role': 'student'}
        status, _, response = self.call('POST', '/accounts', body)
        self.assertEqual(status, 202)
        self.assertEqual(response, {'accepted': True})
        token = self.store.last_local_email()['token']
        status, _, response = self.call('POST', '/accounts/verify', {'token': token})
        self.assertEqual((status, response['verified']), (200, True))

    def test_resend_verification_emails_a_new_link_only_to_unverified_accounts(self):
        mail = Path(self.temp.name) / 'mail'
        body = {'email': 'student@virginia.edu', 'password': 'a sufficiently long password',
                'display_name': 'Student One', 'role': 'student'}
        self.call('POST', '/accounts', body)
        first = self.store.last_local_email()['token']
        status, _, response = self.call('POST', '/accounts/verify/resend', {'email': 'Student@Virginia.edu'})
        self.assertEqual((status, response), (202, {'accepted': True}))
        fresh = self.store.last_local_email()
        self.assertEqual((fresh['purpose'], fresh['to']), ('verify', 'student@virginia.edu'))
        self.assertNotEqual(fresh['token'], first)
        self.assertTrue(self.store.verify_email(fresh['token']))
        sent = len(list(mail.glob('*.json')))
        for email in ('student@virginia.edu', 'missing@virginia.edu', 'not-an-email', None):
            self.assertEqual(self.call('POST', '/accounts/verify/resend', {'email': email})[:3:2],
                             (202, {'accepted': True}))
        self.assertEqual(len(list(mail.glob('*.json'))), sent)

    def test_unverified_signin_fails_and_signup_does_not_disclose_duplicates(self):
        body = {'email': 'student@virginia.edu', 'password': 'a sufficiently long password',
                'display_name': 'Student One', 'role': 'student'}
        first = self.call('POST', '/accounts', body)
        email_count = len(list((Path(self.temp.name) / 'mail').glob('*.json')))
        second = self.call('POST', '/accounts', body)
        self.assertEqual(first[:1] + first[2:], second[:1] + second[2:])
        self.assertEqual(email_count, len(list((Path(self.temp.name) / 'mail').glob('*.json'))))
        self.assertEqual(self.call('POST', '/accounts/session', {'email': body['email'],
                                                                  'password': body['password']})[0], 401)

    def test_verified_signin_uses_http_only_cookie_and_csrf_protected_signout(self):
        body = {'email': 'student@virginia.edu', 'password': 'a sufficiently long password',
                'display_name': 'Student One', 'role': 'student'}
        self.call('POST', '/accounts', body)
        verify_token = self.store.last_local_email()['token']
        self.call('POST', '/accounts/verify', {'token': verify_token})
        status, _, needed = self.call('POST', '/accounts/session', {'email': body['email'],
                                                                    'password': body['password']})
        self.assertEqual(status, 202)
        self.assertTrue(needed['verification_required'])
        code = self.store.last_local_email()['token']
        status, headers, response = self.call('POST', '/accounts/session/verify',
                                              {'email': body['email'], 'code': code})
        self.assertEqual(status, 200)
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        cookie = headers['Set-Cookie'].split(';', 1)[0]
        self.assertEqual(self.call('DELETE', '/accounts/session', {}, {'Cookie': cookie})[0], 403)
        status, _, signed_out = self.call('DELETE', '/accounts/session', {},
                                          {'Cookie': cookie, 'X-CSRF-Token': response['csrf_token']})
        self.assertEqual((status, signed_out), (200, {'signed_out': True}))

    def test_failed_signins_are_limited_after_five_attempts(self):
        body = {'email': 'student@virginia.edu', 'password': 'a sufficiently long password',
                'display_name': 'Student One', 'role': 'student'}
        self.call('POST', '/accounts', body)
        self.call('POST', '/accounts/verify', {'token': self.store.last_local_email()['token']})
        for _ in range(5):
            self.assertEqual(self.call('POST', '/accounts/session', {'email': body['email'], 'password': 'wrong'})[0], 401)
        status, _, error = self.call('POST', '/accounts/session', {'email': body['email'], 'password': 'wrong'})
        self.assertEqual(status, 429)
        self.assertEqual(error['error']['code'], 'SIGNIN_RATE_LIMIT')

    def test_new_device_needs_email_code_and_remembered_device_skips_code_for_30_days(self):
        body = {'email': 'student@virginia.edu', 'password': 'a sufficiently long password',
                'display_name': 'Student One', 'role': 'student'}
        self.call('POST', '/accounts', body)
        self.call('POST', '/accounts/verify', {'token': self.store.last_local_email()['token']})
        status, _, response = self.call('POST', '/accounts/session', {'email': body['email'],
                                                                       'password': body['password']})
        self.assertEqual(status, 202)
        self.assertTrue(response['verification_required'])
        code = self.store.last_local_email()['token']
        self.assertEqual(len(code), 6)
        status, headers, signed_in = self.call('POST', '/accounts/session/verify',
                                               {'email': body['email'], 'code': code, 'remember_device': True})
        self.assertEqual(status, 200)
        self.assertTrue(signed_in['signed_in'])
        self.assertEqual(len(headers.get('cookies', [])), 2, headers)
        device_cookie = next(cookie.split(';', 1)[0] for cookie in headers['cookies']
                             if cookie.startswith('clipcademy_device='))
        status, _, second = self.call('POST', '/accounts/session', {'email': body['email'],
                                                                     'password': body['password']},
                                      {'Cookie': device_cookie})
        self.assertEqual(status, 200)
        self.assertIn('csrf_token', second)

    def test_verified_teacher_account_can_use_teacher_routes_with_csrf(self):
        body = {'email': 'teacher@virginia.edu', 'password': 'a sufficiently long password',
                'display_name': 'Teacher One', 'role': 'teacher'}
        self.call('POST', '/accounts', body)
        self.call('POST', '/accounts/verify', {'token': self.store.last_local_email()['token']})
        self.call('POST', '/accounts/session', {'email': body['email'], 'password': body['password']})
        code = self.store.last_local_email()['token']
        status, headers, signed_in = self.call('POST', '/accounts/session/verify',
                                               {'email': body['email'], 'code': code, 'remember_device': True})
        cookie = next(value.split(';', 1)[0] for value in headers['cookies']
                      if value.startswith('clipcademy_session='))
        self.assertEqual(self.call('GET', '/teacher/courses', headers={'Cookie': cookie})[0], 200)
        self.assertEqual(self.call('POST', '/teacher/courses', {'title': 'Class'}, {'Cookie': cookie})[0], 403)
        status, _, course = self.call('POST', '/teacher/courses', {'title': 'Class'},
                                      {'Cookie': cookie, 'X-CSRF-Token': signed_in['csrf_token']})
        self.assertEqual(status, 201)

    def test_signin_code_is_locked_after_five_wrong_tries(self):
        body = {'email': 'student@virginia.edu', 'password': 'a sufficiently long password',
                'display_name': 'Student One', 'role': 'student'}
        self.call('POST', '/accounts', body)
        self.call('POST', '/accounts/verify', {'token': self.store.last_local_email()['token']})
        self.call('POST', '/accounts/session', {'email': body['email'], 'password': body['password']})
        code = self.store.last_local_email()['token']
        wrong = '000001' if code == '000000' else '000000'
        for _ in range(5):
            self.assertEqual(self.call('POST', '/accounts/session/verify',
                                       {'email': body['email'], 'code': wrong})[0], 401)
        self.assertEqual(self.call('POST', '/accounts/session/verify',
                                   {'email': body['email'], 'code': code})[0], 401)

    def test_delete_account_requires_csrf_and_clears_server_session(self):
        body = {'email': 'student@virginia.edu', 'password': 'a sufficiently long password',
                'display_name': 'Student One', 'role': 'student'}
        self.call('POST', '/accounts', body)
        self.call('POST', '/accounts/verify', {'token': self.store.last_local_email()['token']})
        self.call('POST', '/accounts/session', {'email': body['email'], 'password': body['password']})
        code = self.store.last_local_email()['token']
        _, headers, signed_in = self.call('POST', '/accounts/session/verify',
                                          {'email': body['email'], 'code': code, 'remember_device': True})
        cookie = next(value.split(';', 1)[0] for value in headers['cookies']
                      if value.startswith('clipcademy_session='))
        self.assertEqual(self.call('DELETE', '/accounts/me', headers={'Cookie': cookie})[0], 403)
        status, _, result = self.call('DELETE', '/accounts/me', headers={'Cookie': cookie,
                                                                         'X-CSRF-Token': signed_in['csrf_token']})
        self.assertEqual((status, result), (200, {'deleted': True}))
        self.assertIsNone(self.store.user_by_email(body['email']))

    def test_teacher_class_ownership_and_student_membership_are_enforced(self):
        teacher_one = self.signed_in('teacher1@virginia.edu', 'teacher')
        teacher_two = self.signed_in('teacher2@virginia.edu', 'teacher')
        student = self.signed_in('student@virginia.edu', 'student')
        status, _, created = self.call('POST', '/teacher/classes', {'name': 'Biology 2100'}, teacher_one)
        self.assertEqual(status, 201)
        class_id, join_code = created['class_id'], created['join_code']
        status, _, classes = self.call('GET', '/teacher/classes', headers=teacher_two)
        self.assertEqual((status, classes['classes']), (200, []))
        status, _, joined = self.call('POST', '/classes/join', {'join_code': join_code}, student)
        self.assertEqual((status, joined['class_id']), (200, class_id))
        status, _, roster = self.call('GET', f'/teacher/classes/{class_id}/members', headers=teacher_two)
        self.assertEqual(status, 404)
        status, _, roster = self.call('GET', f'/teacher/classes/{class_id}/members', headers=teacher_one)
        self.assertEqual((status, len(roster['members'])), (200, 1))
        status, _, rotated = self.call('POST', f'/teacher/classes/{class_id}/join-code', {}, teacher_one)
        self.assertEqual(status, 200)
        self.assertNotEqual(rotated['join_code'], join_code)
        self.assertEqual(self.call('POST', '/classes/join', {'join_code': join_code}, student)[0], 404)
        status, _, another = self.call('POST', '/teacher/classes', {'name': 'Chemistry'}, teacher_one)
        self.assertEqual(status, 201)
        self.assertEqual(self.call('POST', '/classes/join', {'join_code': another['join_code']}, student)[0], 200)
        status, _, student_classes = self.call('GET', '/classes', headers=student)
        self.assertEqual((status, len(student_classes['classes'])), (200, 2))
        member_id = roster['members'][0]['user_id']
        self.assertEqual(self.call('DELETE', f'/teacher/classes/{class_id}/members/{member_id}', {}, teacher_two)[0], 404)
        status, _, removed = self.call('DELETE', f'/teacher/classes/{class_id}/members/{member_id}', {}, teacher_one)
        self.assertEqual((status, removed['removed']), (200, True))
        self.assertEqual(len(self.call('GET', '/classes', headers=student)[2]['classes']), 1)

    def test_class_units_support_order_rename_archive_and_student_visibility(self):
        teacher = self.signed_in('teacher@virginia.edu', 'teacher')
        student = self.signed_in('student@virginia.edu', 'student')
        _, _, cls = self.call('POST', '/teacher/classes', {'name': 'Biology'}, teacher)
        self.call('POST', '/classes/join', {'join_code': cls['join_code']}, student)
        status, _, unit_one = self.call('POST', f"/teacher/classes/{cls['class_id']}/units",
                                        {'title': 'Cell structure'}, teacher)
        self.assertEqual(status, 201)
        status, _, unit_two = self.call('POST', f"/teacher/classes/{cls['class_id']}/units",
                                        {'title': 'Genetics'}, teacher)
        self.assertEqual(status, 201)
        status, _, units = self.call('GET', f"/teacher/classes/{cls['class_id']}/units", headers=teacher)
        self.assertEqual([unit['title'] for unit in units['units']], ['Cell structure', 'Genetics'])
        status, _, renamed = self.call('PATCH', f"/teacher/classes/{cls['class_id']}/units/{unit_one['course_id']}",
                                       {'title': 'Cells'}, teacher)
        self.assertEqual((status, renamed['title']), (200, 'Cells'))
        status, _, reordered = self.call('POST', f"/teacher/classes/{cls['class_id']}/units/reorder",
                                         {'unit_ids': [unit_two['course_id'], unit_one['course_id']]}, teacher)
        self.assertEqual([unit['course_id'] for unit in reordered['units']],
                         [unit_two['course_id'], unit_one['course_id']])
        self.assertEqual(self.call('GET', f"/classes/{cls['class_id']}", headers=student)[2]['units'], [])
        status, _, archived = self.call('DELETE', f"/teacher/classes/{cls['class_id']}/units/{unit_one['course_id']}",
                                        {}, teacher)
        self.assertEqual((status, archived['archived']), (200, True))

    def test_teacher_accounts_cannot_list_or_read_another_teachers_course(self):
        first = self.signed_in('teacher1@virginia.edu', 'teacher')
        second = self.signed_in('teacher2@virginia.edu', 'teacher')
        status, _, created = self.call('POST', '/teacher/courses', {'title': 'Private course'}, first)
        self.assertEqual(status, 201)
        status, _, listing = self.call('GET', '/teacher/courses', headers=second)
        self.assertEqual((status, listing['courses']), (200, []))
        self.assertEqual(self.call('GET', f"/teacher/courses/{created['course_id']}", headers=second)[0], 404)

    def test_default_account_store_reuses_course_database_connection(self):
        import courses
        course_store = courses.CourseStore(Path(self.temp.name) / 'shared.db')
        self.addCleanup(course_store.db.close)
        with mock.patch('accounts.sqlite3.connect', side_effect=AssertionError('unexpected second SQLite connection')):
            app = courses.make_courses_app(course_store, self.temp.name, 'legacy-secret')
        self.assertIsNotNone(app)

    def test_server_mounts_student_class_routes(self):
        import courses
        for path in ('/classes', '/classes/join', '/classes/example'):
            with self.subTest(path=path):
                self.assertTrue(courses.handles(path))

    def test_share_link_lands_without_joining_and_accepts_authenticated_join(self):
        teacher = self.signed_in('share-teacher@virginia.edu', 'teacher')
        student = self.signed_in('share-student@virginia.edu', 'student')
        _, _, cls = self.call('POST', '/teacher/classes', {'name': 'Economics'}, teacher)
        link = cls['share_link']
        self.assertEqual(self.call('GET', link)[0], 401)
        self.assertEqual(self.call('GET', link, headers=student)[2]['name'], 'Economics')
        self.assertEqual(self.call('GET', '/classes', headers=student)[2]['classes'], [])
        self.assertEqual(self.call('POST', link, {}, student)[0], 200)
        self.assertEqual(self.call('POST', link, {}, student)[0], 200)
        self.assertEqual(len(self.call('GET', '/classes', headers=student)[2]['classes']), 1)

    def test_outline_can_be_replaced_and_only_the_current_outline_can_queue_once(self):
        from types import SimpleNamespace
        import courses
        propose = mock.Mock(return_value={'objectives': [{'label': 'Supply and demand', 'rationale': 'Explains price'}]})
        worker = SimpleNamespace(pipeline=SimpleNamespace(propose_outline=propose), submit=mock.Mock())
        self.app = courses.make_courses_app(self.course_store, self.temp.name, 'legacy-secret',
                                            worker=worker, account_store=self.store, admin_token='test-admin')
        auth = self.signed_in('outline@virginia.edu', 'teacher')
        _, _, course = self.call('POST', '/teacher/courses', {'title': 'Economics'}, auth)
        cid = course['course_id']
        uploads = Path(self.temp.name) / 'courses' / cid / 'uploads'
        uploads.mkdir(parents=True)
        (uploads / 'notes.txt').write_text('Economics notes', encoding='utf-8')
        self.course_store.add_material(cid, 'notes.txt', 15)
        base = f'/teacher/courses/{cid}'
        self.assertEqual(self.call('POST', base + '/generate', {}, auth)[0], 409)
        status, _, outline = self.call('POST', base + '/outline', {'topic_cap': 3}, auth)
        self.assertEqual(status, 200)
        self.assertTrue(outline['reason'])
        self.assertEqual(outline['topics'][0]['title'], 'Supply and demand')
        self.assertGreater(outline['estimate']['max_clips'], 0)
        worker.submit.assert_not_called()
        _, _, latest = self.call('POST', base + '/outline', {'topic_cap': 1}, auth)
        self.assertEqual(self.call('POST', base + '/generate', {'outline_id': outline['outline_id']}, auth)[0], 409)
        accepted = {'outline_id': latest['outline_id'], 'topic_titles': ['Prices']}
        self.assertEqual(self.call('POST', base + '/generate', {**accepted, 'unit_style': 'whiteboard'}, auth)[0], 403)
        self.assertEqual(self.call('POST', base + '/generate', {**accepted, 'topic_characters': ['unknown']}, auth)[0],
                         400)
        uid = self.store.user_by_email('outline@virginia.edu')['user_id']
        plan_path = f'/plans/pilot/{uid}'
        self.assertEqual(self.call('PATCH', plan_path, {'premium': True}, auth)[0], 401)
        self.assertEqual(self.call('PATCH', plan_path, {'premium': True}, {'X-Admin-Token': 'test-admin'})[0], 200)
        accepted.update(unit_style='whiteboard', topic_characters=['detective'])
        self.assertEqual(self.call('POST', base + '/generate', accepted, auth)[0], 202)
        worker.submit.assert_called_once()
        self.assertEqual(self.call('POST', base + '/generate', accepted, auth)[0], 409)

    def test_account_unit_progress_resumes_on_another_login_and_cannot_be_borrowed(self):
        teacher = self.signed_in('progress-teacher@virginia.edu', 'teacher')
        first = self.signed_in('progress-student@virginia.edu', 'student')
        second = self.signed_in('progress-other@virginia.edu', 'student')
        _, _, cls = self.call('POST', '/teacher/classes', {'name': 'Economics'}, teacher)
        _, _, unit = self.call('POST', f"/teacher/classes/{cls['class_id']}/units", {'title': 'Prices'}, teacher)
        for auth in (first, second):
            self.call('POST', '/classes/join', {'join_code': cls['join_code']}, auth)
        # Session ownership is independent of clip and grading validation.
        with mock.patch.object(self.course_store, 'clips', return_value=[{}]):
            base = f"/courses/{unit['join_code']}"
            _, _, session = self.call('POST', base + '/sessions', {}, first)
            _, _, another = self.call('POST', base + '/sessions', {}, first)
            self.assertEqual(session['session_id'], another['session_id'])
            self.assertNotIn('session_token', session)
            self.assertEqual(self.call('POST', base + '/progress', {}, first)[2]['session_id'], session['session_id'])
            self.assertEqual(self.call('POST', base + '/attempts', {'session_id': session['session_id']}, second)[0],
                             401)
        cid = unit['course_id']
        self.course_store.x('INSERT INTO course_versions(course_id,version) VALUES (?,0)', (cid,))
        self.course_store.x(
            "INSERT INTO course_reviews(course_id,version,reviewer,checks,reviewed_at,decision) "
            "VALUES (?,0,'Teacher','{}','2026-12-02','approved')", (cid,))
        class_id = cls['class_id']
        status, _, dashboard = self.call('GET', f'/classes/{class_id}', headers=first)
        self.assertEqual(status, 200)
        self.assertTrue(dashboard['units'][0]['progress']['started'])
        self.assertNotIn('join_code', dashboard['units'][0])
        status, _, teacher_report = self.call('GET', f'/teacher/classes/{class_id}/progress', headers=teacher)
        self.assertEqual(status, 200)
        self.assertEqual(len(teacher_report['students']), 2)
        self.assertEqual(teacher_report['units'][0]['students_started'], 1)

    def test_delete_student_removes_account_linked_membership_and_progress(self):
        import courses
        self.app = courses.make_courses_app(self.course_store, self.temp.name, 'legacy-secret')
        self.store = accounts.AccountStore(Path(self.temp.name) / 'courses.db', Path(self.temp.name) / 'emails',
                                          connection=self.course_store.db, lock=self.course_store.lock)
        teacher = self.signed_in('teacher@virginia.edu', 'teacher')
        student = self.signed_in('student@virginia.edu', 'student')
        _, _, cls = self.call('POST', '/teacher/classes', {'name': 'Economics'}, teacher)
        _, _, unit = self.call('POST', f"/teacher/classes/{cls['class_id']}/units", {'title': 'Prices'}, teacher)
        self.call('POST', '/classes/join', {'join_code': cls['join_code']}, student)
        uid = self.store.user_by_email('student@virginia.edu')['user_id']
        self.course_store.create_course_session(unit['course_id'], 'unused-token', 'test-key', user_id=uid)
        self.assertEqual(self.call('DELETE', '/accounts/me', headers=student)[0], 200)
        self.assertIsNone(self.course_store.account_course_session(unit['course_id'], uid))
        self.assertEqual(self.course_store.q('SELECT * FROM class_memberships WHERE user_id=?', (uid,)), [])

    def test_approved_update_carries_completed_questions_by_stable_id(self):
        import uuid
        from test_courses import fixtures
        teacher = self.signed_in('version-teacher@virginia.edu', 'teacher')
        student = self.signed_in('version-student@virginia.edu', 'student')
        _, _, cls = self.call('POST', '/teacher/classes', {'name': 'Economics'}, teacher)
        _, _, unit = self.call('POST', f"/teacher/classes/{cls['class_id']}/units", {'title': 'Prices'}, teacher)
        self.call('POST', '/classes/join', {'join_code': cls['join_code']}, student)
        cid = unit['course_id']
        base = f"/courses/{unit['join_code']}"
        clip = {**fixtures.CLIP, 'course_id': cid}
        clips = [(clip, {'video_file': 'clip.mp4', 'captions_file': 'clip.vtt'}, 'Prices')]
        question = {'objective_id': 'price_changes', 'question_id': 'keep', 'role': 'required',
                    'prompt': 'First?', 'choices': [{'choice_id': 'A', 'text': 'Yes'}], 'correct_choice_id': 'A'}
        def publish(version, questions):
            vid = str(uuid.uuid4())
            self.course_store.x(
                "INSERT INTO course_version_records(version_id,course_id,version,state,created_at,updated_at) "
                "VALUES (?,?,?,'ready_for_review','2026-12-02','2026-12-02')", (vid, cid, version))
            self.course_store.replace_content(cid, questions, clips, clear_draft=True, version_id=vid,
                                              reviewer='Teacher', checks={})
            return vid
        old_version = publish(1, [question, {**question, 'question_id': 'removed'}])
        _, _, session = self.call('POST', base + '/sessions', {}, student)
        store_session = self.course_store.course_session(session['session_id'])
        self.course_store.commit_course_attempt(str(uuid.uuid4()), cid, 1, session['session_id'], 'price_changes',
                                                {'question_id': 'keep', 'selected_choice_id': 'A'},
                                                {'revision': 1, 'correct': True},
                                                {'objective_status': 'in_progress', 'satisfied_question_ids': ['keep']},
                                                store_session['created_at'], old_version)
        self.course_store.commit_course_attempt(str(uuid.uuid4()), cid, 1, session['session_id'], 'price_changes',
                                                {'question_id': 'removed', 'selected_choice_id': 'A'},
                                                {'revision': 2, 'correct': True},
                                                {'objective_status': 'complete',
                                                 'satisfied_question_ids': ['keep', 'removed']},
                                                store_session['created_at'], old_version)
        replacement = publish(2, [question, {**question, 'question_id': 'new'}])
        status, _, progress = self.call('POST', base + '/progress', {}, student)
        self.assertEqual((status, progress['version_id']), (200, replacement))
        state = progress['objectives']['price_changes']['remediation_state']
        self.assertEqual(state['objective_status'], 'in_progress')
        self.assertEqual(state['expected_question_id'], 'new')
        self.assertEqual(len(state['satisfied_question_ids']), 1)
        self.assertEqual(progress['version_update']['new_questions'], 1)
        self.assertEqual(progress['version_update']['removed_questions'], 1)
        from datetime import datetime, timedelta, timezone
        self.course_store.cleanup_superseded_versions(datetime.now(timezone.utc) + timedelta(days=31))
        answers = self.call('POST', base + '/progress', {}, student)[2]['answers']
        self.assertEqual(answers, [{'question_id': state['satisfied_question_ids'][0], 'objective_id': 'price_changes',
                                    'selected_choice_id': 'A', 'correct': True}])
        status, _, error = self.call('POST', base + '/attempts',
                                     {**session, 'objective_id': 'price_changes'}, student)
        self.assertEqual(status, 409)
        self.assertEqual(error['error']['snapshot']['version_id'], replacement)

    def test_class_unit_cannot_be_accessed_by_legacy_teacher_or_unauthenticated_student(self):
        owner = self.signed_in('owner@virginia.edu', 'teacher')
        _, _, cls = self.call('POST', '/teacher/classes', {'name': 'Private class'}, owner)
        _, _, unit = self.call('POST', f"/teacher/classes/{cls['class_id']}/units", {'title': 'Unit'}, owner)
        legacy = {'Authorization': 'Bearer legacy-secret'}
        status, _, listing = self.call('GET', '/teacher/courses', headers=legacy)
        self.assertEqual((status, listing['courses']), (200, []))
        self.assertEqual(self.call('GET', f"/teacher/courses/{unit['course_id']}", headers=legacy)[0], 404)
        self.assertEqual(self.call('GET', f"/courses/{unit['join_code']}")[0], 401)
        other = self.signed_in('unrelated@virginia.edu', 'teacher')
        version_id = '12345678-1234-1234-1234-123456789abc'
        cid = unit['course_id']
        media = Path(self.temp.name) / 'courses' / cid / 'media' / version_id
        media.mkdir(parents=True)
        (media / 'clip.mp4').write_bytes(b'clip')
        path = f'/course-media/{cid}/{version_id}/clip.mp4'
        with mock.patch.object(self.course_store, 'clip_file', return_value=True):
            self.assertEqual(self.call('GET', path, headers=other)[0], 404)
            status, headers, clip = self.call('GET', path, headers=owner)
            self.assertEqual((status, clip), (200, b'clip'))
            self.assertEqual(headers['Cache-Control'], 'private, no-store')

    def test_legacy_migration_is_explicit_idempotent_and_preserves_browser_sessions(self):
        import migrate_refresh
        teacher = self.signed_in('migration@virginia.edu', 'teacher')
        student = self.signed_in('student@virginia.edu', 'student')
        course = self.course_store.create_course('Legacy course')
        self.course_store.x(
            'INSERT INTO course_sessions (session_id,course_id,version,token_hash,created_at,last_seen_at,expires_at) '
            'VALUES (?,?,?,?,?,?,?)', ('legacy-session', course['course_id'], 1, 'legacy-hash', 'a', 'b', 'z'))
        with self.assertRaises(ValueError):
            migrate_refresh.migrate(self.course_store, self.store, 'student@virginia.edu', 'Imported courses')
        self.assertIsNone(self.course_store.course(course['course_id'])['class_id'])
        report = migrate_refresh.migrate(self.course_store, self.store, 'migration@virginia.edu', 'Imported courses')
        self.assertEqual(report['migrated'], 1)
        cid = report['class_id']
        self.assertEqual(self.course_store.course(course['course_id'])['class_id'], cid)
        self.assertIsNotNone(self.course_store.course_session('legacy-session'))
        self.assertEqual(migrate_refresh.migrate(self.course_store, self.store, 'migration@virginia.edu',
                                                 'Imported courses')['migrated'], 0)
        self.assertEqual(len(self.call('GET', '/teacher/classes', headers=teacher)[2]['classes']), 1)
        self.assertEqual(self.call('GET', '/classes', headers=student)[2]['classes'], [])

if __name__ == '__main__':
    unittest.main()
