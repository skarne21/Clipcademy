"""Member B work packages B1 and B3 (planning/IMPLEMENTATION_WORK_SPLIT.md), server side, on Member A's v2 API
(planning/V2_PILOT_API_CONTRACT.md): versioned drafts approved with If-Match, and token-authenticated student sessions.

B3: the draft view lists what each topic contains and lacks; approve and reject record corrections, review time and
upload-to-decision time; every decision appears in the review history; a replaced draft cannot be approved.
B1: a student's own session (X-Session-Token) can read its server grading state for every topic and restart a topic.
"""
import unittest

import test_course_loop
from test_courses import AUTH, REVIEW, Platform, call


class Review(Platform):
    def draft(self, course=None):
        course = course or self.new_course()
        self.upload(course['course_id'])
        call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        return course, self.view(course['course_id'])['draft']

    def decide(self, course, action, body, manifest_hash):
        return call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/{action}", body,
                    {**AUTH, 'If-Match': manifest_hash})

    def test_draft_view_has_a_completeness_summary(self):
        _, draft = self.draft()
        [topic] = draft['completeness']
        self.assertEqual((topic['objective_id'], topic['intro_clips'], topic['required_questions']), ('price_changes', 2, 1))
        self.assertIsInstance(topic['problems'], list)

    def test_a_draft_replaced_during_review_cannot_be_approved(self):
        course, first = self.draft()
        self.decide(course, 'reject', {'reviewer': 'T', 'reason': 'redo'}, first['manifest_hash'])
        _, second = self.draft(course)
        status, _, body = self.decide(course, 'publish', REVIEW, first['manifest_hash'])
        self.assertEqual((status, body['error']['code']), (409, 'REVIEW_STALE'))
        self.assertEqual(self.view(course['course_id'])['clips'], [], 'nothing was published')
        self.assertEqual(self.decide(course, 'publish', REVIEW, second['manifest_hash'])[0], 200)

    def test_approval_records_review_effort(self):
        course, draft = self.draft()
        body = {**REVIEW, 'corrections': 'Fixed the wording of question 1.', 'review_seconds': 754}
        self.assertEqual(self.decide(course, 'publish', body, draft['manifest_hash'])[0], 200)
        [event] = self.view(course['course_id'])['review_events']
        self.assertEqual((event['decision'], event['reviewer'], event['review_seconds'], event['version']),
                         ('approved', 'Test Teacher', 754, 1))
        self.assertEqual(event['corrections'], 'Fixed the wording of question 1.')
        self.assertTrue(all(event['checks'].values()))
        self.assertIsInstance(event['upload_to_decision_seconds'], int)

    def test_implausible_review_time_is_dropped_not_stored(self):
        course, draft = self.draft()
        self.decide(course, 'publish', {**REVIEW, 'review_seconds': -5}, draft['manifest_hash'])
        self.assertIsNone(self.view(course['course_id'])['review_events'][0]['review_seconds'])

    def test_corrections_must_be_short_text(self):
        course, draft = self.draft()
        status, _, _ = self.decide(course, 'publish', {**REVIEW, 'corrections': 'x' * 2001}, draft['manifest_hash'])
        self.assertEqual(status, 400)
        self.assertIsNotNone(self.view(course['course_id'])['draft'])

    def test_reject_needs_a_reviewer_and_a_reason(self):
        course, draft = self.draft()
        self.assertEqual(self.decide(course, 'reject', {'reason': 'wrong'}, draft['manifest_hash'])[0], 400)
        self.assertEqual(self.decide(course, 'reject', {'reviewer': 'T', 'reason': ''}, draft['manifest_hash'])[0], 400)
        self.assertIsNotNone(self.view(course['course_id'])['draft'])

    def test_rejection_and_approval_both_appear_in_the_review_history(self):
        course, draft = self.draft()
        self.decide(course, 'publish', REVIEW, draft['manifest_hash'])
        live = call(self.app, 'GET', f"/courses/{course['join_code']}")[2]
        _, replacement = self.draft(course)
        status, _, view = self.decide(course, 'reject', {'reviewer': 'Test Teacher', 'review_seconds': 300,
                                                         'reason': 'Clip 2 says supply rises when it falls.'},
                                      replacement['manifest_hash'])
        self.assertEqual(status, 200, view)
        self.assertIsNone(view['draft'])
        self.assertEqual(call(self.app, 'GET', f"/courses/{course['join_code']}")[2], live)
        self.assertEqual([e['decision'] for e in view['review_events']], ['rejected', 'approved'])
        self.assertEqual((view['review_events'][0]['reason'], view['review_events'][0]['review_seconds']),
                         ('Clip 2 says supply rises when it falls.', 300))


class Progress(test_course_loop.Loop):
    def snapshot(self, headers=None):
        return call(self.app, 'POST', f'/courses/{self.code}/progress', {},
                    self.session_headers if headers is None else headers)

    def restart(self, objective_id='price_changes', headers=None):
        return call(self.app, 'POST', f'/courses/{self.code}/restart', {'objective_id': objective_id},
                    self.session_headers if headers is None else headers)

    def test_snapshot_returns_the_servers_grading_state_and_revision(self):
        status, _, body = self.snapshot()
        self.assertEqual((status, body['objectives'], body['version_id']), (200, {}, self.version_id))
        self.answer('q1', 'A')
        topic = self.snapshot()[2]['objectives']['price_changes']
        self.assertEqual((topic['revision'], topic['remediation_state']['expected_question_id']), (1, self.q('q2')))

    def test_snapshot_is_per_session_and_needs_the_token(self):
        self.answer('q1', 'A')
        other = call(self.app, 'POST', f'/courses/{self.code}/sessions', {})[2]
        self.assertEqual(self.snapshot({'X-Session-Token': other['session_token']})[2]['objectives'], {})
        self.assertEqual(self.snapshot({})[0], 401)
        self.assertEqual(self.snapshot({'X-Session-Token': 'f' * 32})[0], 401)
        self.assertEqual(self.restart(headers={})[0], 401)

    def test_restart_rejects_an_unknown_topic(self):
        self.assertEqual(self.restart('nope')[0], 400)

    def test_restart_after_complete_lets_the_student_answer_again(self):
        self.answer('q1', 'A')
        self.answer('q2', 'B')
        self.assertEqual(self.answer('q1', 'A')[0], 409, 'a complete topic refuses answers until restarted')
        status, _, body = self.restart()
        self.assertEqual((status, body['remediation_state'], body['revision']), (200, {}, 3))
        self.revision, self.state = body['revision'], {}
        self.assertEqual(self.answer('q1', 'A')[0], 200)

    def test_restart_moves_the_revision_so_a_stale_tab_gets_a_snapshot(self):
        self.answer('q1', 'A')
        stale = self.revision
        self.restart()
        self.revision = stale
        status, result = self.answer('q1', 'A')
        self.assertEqual((status, result['error']['code']), (409, 'STATE_CONFLICT'))
        self.assertEqual(result['error']['snapshot']['remediation_state'], {})


if __name__ == '__main__':
    unittest.main()
