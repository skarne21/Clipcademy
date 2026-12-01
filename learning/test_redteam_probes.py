"""Red-team regression tests linked to course issues #71, #74 and #82."""
import unittest
from unittest.mock import patch

from test_courses import Platform, call, AUTH, reviewed
from test_grading import attempt
from grading import GradingError, grade

REVIEW = {'reviewer': 'Test Teacher', 'checks': {'clips': True, 'questions': True, 'sources': True}}


class FailedRegenerate(Platform):
    def test_failed_render_keeps_the_old_student_class(self):
        course = self.generated()
        code = course['join_code']
        before = call(self.app, 'GET', f'/courses/{code}')[2]
        self.pipeline.render = lambda script, root: (_ for _ in ()).throw(RuntimeError('renderer unavailable'))
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        after = call(self.app, 'GET', f'/courses/{code}')[2]
        self.assertEqual(self.view(course['course_id'])['job']['status'], 'failed')
        self.assertEqual(after, before)

    def test_partial_render_swaps_together_after_all_rendering(self):
        course = self.generated()
        original = self.pipeline.render
        calls = []

        def fail_one(script, root):
            calls.append(script['variant_id'])
            if len(calls) == 1:
                raise RuntimeError('one clip failed')
            # The old class remains available while replacement clips render.
            self.assertEqual(len(call(self.app, 'GET', f"/courses/{course['join_code']}")[2]['objectives'][0]['clips']), 2)
            return original(script, root)

        self.pipeline.render = fail_one
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        view = self.view(course['course_id'])
        self.assertEqual(view['job']['status'], 'done')
        self.assertEqual(len(view['clips']), 2)
        self.assertEqual(len(view['draft']['clips']), 1)
        self.assertEqual(len(view['job']['report']['skipped']), 1)
        self.assertEqual(call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/publish", reviewed(self.app, course['course_id']), AUTH)[0], 200)
        self.assertEqual(len(self.view(course['course_id'])['clips']), 1)


class MalformedAttempts(unittest.TestCase):
    def test_unhashable_ids_are_rejected_as_400(self):
        valid = attempt('rep-q1', 'B', {})
        for field in ('objective_id', 'question_id', 'selected_choice_id'):
            for value in ([], {}):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(GradingError) as caught:
                        grade({**valid, field: value}, {})
                    self.assertEqual((caught.exception.status, caught.exception.field), (400, field))

    def test_unhashable_ids_in_state_are_rejected_as_400(self):
        for field in ('satisfied_question_ids', 'asked_retry_ids'):
            with self.subTest(field=field):
                with self.assertRaises(GradingError) as caught:
                    grade(attempt('rep-q1', 'B', {field: [[]]}), {})
                self.assertEqual((caught.exception.status, caught.exception.field), (400, 'remediation_state.' + field))


class BoundedAttempts(unittest.TestCase):
    def test_old_attempts_are_evicted_but_recent_duplicates_remain_idempotent(self):
        from courses import AttemptCache

        attempts = AttemptCache(max_size=2)
        first = attempt('rep-q1', 'B', {}, 'first')
        second = attempt('rep-q1', 'B', {}, 'second')
        third = attempt('rep-q1', 'B', {}, 'third')
        original = grade(first, attempts)
        grade(second, attempts)
        self.assertEqual(grade(first, attempts), original)  # makes first most recent
        grade(third, attempts)
        self.assertEqual(len(attempts), 2)
        self.assertIn(first['attempt_id'], attempts)
        self.assertNotIn(second['attempt_id'], attempts)


class UploadBudget(Platform):
    def test_combined_pdf_size_is_checked_before_generation(self):
        import courses

        course = self.new_course()
        cid = course['course_id']
        self.upload(cid, 'one.pdf', b'%PDF' + b'a' * (courses.MAX_TOTAL_UPLOAD // 2))
        self.upload(cid, 'two.pdf', b'%PDF' + b'b' * (courses.MAX_TOTAL_UPLOAD // 2))
        status, _, body = call(self.app, 'POST', f'/teacher/courses/{cid}/generate', {}, AUTH)
        self.assertEqual(status, 413, body)
        self.assertIsNone(self.store.latest_job(cid))


class DraftPublication(Platform):
    def make_draft(self):
        course = self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        return course

    def publish(self, course):
        return call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/publish", reviewed(self.app, course['course_id']), AUTH)

    def test_publish_requires_named_reviewer_and_checked_sources(self):
        course = self.make_draft()
        path = f"/teacher/courses/{course['course_id']}/publish"
        self.assertEqual(call(self.app, 'POST', path, {}, AUTH)[0], 400)
        self.assertEqual(call(self.app, 'POST', path, {**reviewed(self.app, course['course_id']),
                                                   'checks': {**REVIEW['checks'], 'sources': False}}, AUTH)[0], 400)
        self.assertEqual(self.publish(course)[0], 200)
        self.assertEqual(self.view(course['course_id'])['review']['reviewer'], 'Test Teacher')

    def test_class_is_hidden_until_teacher_publishes(self):
        course = self.make_draft()
        view = self.view(course['course_id'])
        self.assertEqual(view['clips'], [])
        self.assertEqual(len(view['draft']['clips']), 2)
        status, _, body = call(self.app, 'GET', f"/courses/{course['join_code']}")
        self.assertEqual((status, body['error']['field']), (409, 'course'))
        self.assertEqual(self.publish(course)[0], 200)
        self.assertEqual(call(self.app, 'GET', f"/courses/{course['join_code']}")[0], 200)
        self.assertIsNone(self.view(course['course_id'])['draft'])

    def test_regenerate_keeps_published_class_until_next_publish(self):
        course = self.make_draft()
        self.publish(course)
        before = call(self.app, 'GET', f"/courses/{course['join_code']}")[2]
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        self.assertEqual(call(self.app, 'GET', f"/courses/{course['join_code']}")[2], before)
        self.assertEqual(self.publish(course)[0], 200)
        self.assertNotEqual(call(self.app, 'GET', f"/courses/{course['join_code']}")[2], before)

    def test_draft_media_requires_private_preview_key(self):
        course = self.make_draft()
        url = self.view(course['course_id'])['draft']['clips'][0]['video_url']
        self.assertIn('preview=', url)
        path, query = url.split('?', 1)
        self.assertEqual(call(self.app, 'GET', path)[0], 404)
        self.assertEqual(call(self.app, 'GET', path, headers={'X-Preview': query.split('=', 1)[1]})[0], 200)

    def test_old_student_session_gets_class_updated_error(self):
        course = self.make_draft()
        self.publish(course)
        first = call(self.app, 'GET', f"/courses/{course['join_code']}")[2]
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        self.publish(course)
        second = call(self.app, 'GET', f"/courses/{course['join_code']}")[2]
        self.assertGreater(second['version'], first['version'])
        status, _, body = call(self.app, 'POST', f"/courses/{course['join_code']}/attempts",
                               {'version': first['version']})
        self.assertEqual((status, body['error']['field']), (409, 'course_version'))


class AccessAndErrors(Platform):
    def test_repeated_bad_teacher_passwords_are_throttled(self):
        for _ in range(5):
            self.assertEqual(call(self.app, 'GET', '/teacher/courses', headers={'Authorization': 'Bearer wrong'})[0], 401)
        self.assertEqual(call(self.app, 'GET', '/teacher/courses', headers={'Authorization': 'Bearer wrong'})[0], 429)

    def test_delete_requires_matching_course_in_path(self):
        own = self.generated()
        other = self.new_course('Other')
        clip = self.view(own['course_id'])['clips'][0]['clip_id']
        path = f"/teacher/courses/{other['course_id']}/clips/{clip}"
        self.assertEqual(call(self.app, 'DELETE', path, headers=AUTH)[0], 404)
        self.assertEqual(len(self.view(own['course_id'])['clips']), 2)
        self.assertEqual(call(self.app, 'DELETE', f'/teacher/clips/{clip}', headers=AUTH)[0], 404)
        self.assertEqual(call(self.app, 'DELETE', f"/teacher/courses/{own['course_id']}/clips/{clip}", headers=AUTH)[0], 200)

    def test_unexpected_failure_returns_json_error(self):
        self.store.courses = lambda: (_ for _ in ()).throw(RuntimeError('private provider text'))
        status, headers, body = call(self.app, 'GET', '/teacher/courses', headers=AUTH)
        self.assertEqual(status, 500)
        self.assertIn('application/json', headers['Content-Type'])
        self.assertNotIn('private provider text', str(body))

    def test_provider_response_body_is_not_shown_in_job_report(self):
        course = self.new_course()
        self.upload(course['course_id'])
        self.pipeline.render = lambda script, root: (_ for _ in ()).throw(
            RuntimeError('ElevenLabs POST /text-to-speech failed (503): private provider text'))
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        job = self.view(course['course_id'])['job']
        self.assertEqual(job['status'], 'failed')
        self.assertNotIn('private provider text', str(job))


class StudyApiErrors(unittest.TestCase):
    def test_unexpected_grading_fault_returns_json_500(self):
        from test_app import new_app, call as study_call

        with patch('grading.grade', side_effect=RuntimeError('private traceback text')):
            status, headers, body = study_call(new_app(), 'POST', '/attempts', {})
        self.assertEqual(status, 500)
        self.assertIn('application/json', headers['Content-Type'])
        self.assertNotIn('private traceback text', str(body))
