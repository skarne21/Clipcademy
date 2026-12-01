"""Member B work packages B1 and B3 (planning/IMPLEMENTATION_WORK_SPLIT.md), server side.

B3: approve and reject are bound to the draft the teacher saw (stale review -> 409 REVIEW_STALE), reject keeps the
published class, and each decision records reviewer, checklist, corrections, review time and upload-to-decision time.
B1: a student's browser can read the server's grading state (refresh / second-tab recovery) and restart a topic.
"""
import unittest
import uuid

import test_course_loop
from test_courses import AUTH, REVIEW, Platform, call, reviewed


class Review(Platform):
    def draft(self):
        course = self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        return course

    def post(self, course, action, body):
        return call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/{action}", body, AUTH)

    def test_draft_view_has_a_hash_and_a_completeness_summary(self):
        course = self.draft()
        draft = self.view(course['course_id'])['draft']
        self.assertRegex(draft['hash'], r'^[0-9a-f]{64}$')
        [topic] = draft['completeness']
        self.assertEqual((topic['objective_id'], topic['intro_clips'], topic['required_questions']), ('price_changes', 2, 1))

    def test_publish_without_the_current_hash_is_stale(self):
        course = self.draft()
        status, _, body = self.post(course, 'publish', REVIEW)
        self.assertEqual((status, body['error']['code']), (409, 'REVIEW_STALE'))
        stale = reviewed(self.app, course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()  # a new draft replaces the one the teacher was reviewing
        status, _, body = self.post(course, 'publish', stale)
        self.assertEqual((status, body['error']['code']), (409, 'REVIEW_STALE'))
        self.assertEqual(self.view(course['course_id'])['clips'], [], 'nothing was published')
        self.assertEqual(self.post(course, 'publish', reviewed(self.app, course['course_id']))[0], 200)

    def test_approval_records_review_effort(self):
        course = self.draft()
        body = {**reviewed(self.app, course['course_id']), 'corrections': 'Fixed the wording of question 1.',
                'review_seconds': 754}
        self.assertEqual(self.post(course, 'publish', body)[0], 200)
        [event] = self.view(course['course_id'])['review_events']
        self.assertEqual((event['decision'], event['reviewer'], event['review_seconds'], event['version']),
                         ('approved', 'Test Teacher', 754, 1))
        self.assertEqual(event['corrections'], 'Fixed the wording of question 1.')
        self.assertTrue(all(event['checks'].values()))
        self.assertIsInstance(event['upload_to_decision_seconds'], int)

    def test_implausible_review_time_is_dropped_not_stored(self):
        course = self.draft()
        self.post(course, 'publish', {**reviewed(self.app, course['course_id']), 'review_seconds': -5})
        self.assertIsNone(self.view(course['course_id'])['review_events'][0]['review_seconds'])

    def test_reject_needs_a_reviewer_and_a_reason(self):
        course = self.draft()
        hashed = reviewed(self.app, course['course_id'])
        self.assertEqual(self.post(course, 'reject', {'draft_hash': hashed['draft_hash'], 'reason': 'wrong'})[0], 400)
        self.assertEqual(self.post(course, 'reject', {**hashed, 'reason': ''})[0], 400)
        self.assertIsNotNone(self.view(course['course_id'])['draft'])

    def test_reject_discards_the_draft_and_keeps_the_published_class(self):
        course = self.draft()
        self.post(course, 'publish', reviewed(self.app, course['course_id']))
        live = call(self.app, 'GET', f"/courses/{course['join_code']}")[2]
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        status, _, view = self.post(course, 'reject', {**reviewed(self.app, course['course_id']),
                                                       'reason': 'Clip 2 says supply rises when it falls.',
                                                       'review_seconds': 300})
        self.assertEqual(status, 200, view)
        self.assertIsNone(view['draft'])
        self.assertEqual(call(self.app, 'GET', f"/courses/{course['join_code']}")[2], live)
        self.assertEqual([e['decision'] for e in view['review_events']], ['rejected', 'approved'])
        self.assertEqual(view['review_events'][0]['reason'], 'Clip 2 says supply rises when it falls.')

    def test_reject_of_a_stale_draft_is_refused(self):
        course = self.draft()
        status, _, body = self.post(course, 'reject', {**REVIEW, 'reason': 'no', 'draft_hash': '0' * 64})
        self.assertEqual((status, body['error']['code']), (409, 'REVIEW_STALE'))


class Progress(test_course_loop.Loop):
    def snapshot(self, version=None, session_id=None):
        return call(self.app, 'POST', f'/courses/{self.code}/progress',
                    {'version': self.version if version is None else version,
                     'session_id': session_id or self.session_id})

    def restart(self, objective_id='price_changes', version=None):
        return call(self.app, 'POST', f'/courses/{self.code}/restart',
                    {'version': self.version if version is None else version, 'session_id': self.session_id,
                     'objective_id': objective_id})

    def test_snapshot_returns_the_servers_grading_state(self):
        self.assertEqual(self.snapshot()[2]['objectives'], {})
        self.answer('q1', 'A')
        status, _, body = self.snapshot()
        self.assertEqual(status, 200)
        self.assertEqual(body['objectives']['price_changes']['expected_question_id'], self.q('q2'))

    def test_snapshot_is_per_session(self):
        self.answer('q1', 'A')
        self.assertEqual(self.snapshot(session_id=str(uuid.uuid4()))[2]['objectives'], {})

    def test_snapshot_and_restart_reject_an_old_version_or_bad_session(self):
        self.assertEqual(self.snapshot(version=self.version + 1)[0], 409)
        self.assertEqual(self.snapshot(session_id='not-a-uuid')[0], 400)
        self.assertEqual(self.restart(version=self.version + 1)[0], 409)
        self.assertEqual(self.restart(objective_id='nope')[0], 400)

    def test_restart_after_complete_lets_the_student_answer_again(self):
        self.answer('q1', 'A')
        self.answer('q2', 'B')
        self.state = {}
        self.assertEqual(self.answer('q1', 'A')[0], 409, 'complete topics refuse answers until restarted')
        status, _, body = self.restart()
        self.assertEqual((status, body['remediation_state']), (200, {}))
        self.assertEqual(self.answer('q1', 'A')[0], 200)


if __name__ == '__main__':
    unittest.main()
