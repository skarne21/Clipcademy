"""US-42: in a course class, a wrong answer plays the follow-up clip for that mistake and then a fresh retry question,
graded by the MVP's rules (learning/grading.py). Written before the implementation (TDD red).

The pipeline is a fake (no Gemini, ElevenLabs or Remotion); questions come from the real questions.py, fed a canned reply.
"""
import json
import hashlib
import sys
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'video' / 'course'))

import fixtures  # noqa: E402
from test_courses import AUTH, REVIEW, FakePipeline, Platform, call  # noqa: E402
from test_generate import FakeGemini  # noqa: E402
from test_questions import with_misconceptions  # noqa: E402


class LoopPipeline(FakePipeline):
    """Intro clips, four follow-up clips, 2 required questions and 4 retries for one objective."""

    def generate(self, course_id, title, materials, courses_root, progress=None, version_id=None):
        report = super().generate(course_id, title, materials, courses_root, progress, version_id)
        base = Path(courses_root) / course_id
        if version_id:
            base = base / 'versions' / version_id
        for clip in fixtures.followup_clips():
            clip = {**clip, 'course_id': course_id}
            path = base / 'scripts' / f"{clip['topic_id']}.{clip['objective_id']}.{clip['variant_id']}.json"
            path.write_text(json.dumps(clip), encoding='utf-8')
            report['written'].append(str(path))
        (base / 'breakdown.json').write_text(json.dumps({**fixtures.breakdown_with_misconceptions(), 'course_id': course_id}),
                                             encoding='utf-8')
        return report

    def questions(self, course_id, breakdown, progress=None):
        import questions
        return questions.generate_questions(FakeGemini([with_misconceptions()]), breakdown, course_id, progress=progress)


class Loop(Platform):
    def setUp(self):
        super().setUp()
        self.pipeline = LoopPipeline()
        self.worker.pipeline = self.pipeline
        self.course = self.generated()
        self.code = self.course['join_code']
        self.version = call(self.app, 'GET', f'/courses/{self.code}')[2]['version']
        status, _, self.session = call(self.app, 'POST', f'/courses/{self.code}/sessions', {})
        self.assertEqual(status, 201, self.session)
        self.session_id = self.session['session_id']
        self.version_id = self.session['version_id']
        self.session_headers = {'X-Session-Token': self.session['session_token']}
        self.revision = 0
        self.state = {}
        self.q = lambda tail: f"{self.course['course_id']}-price_changes-{tail}"

    def test_session_token_is_128_bits_and_only_its_hash_is_stored(self):
        token = self.session['session_token']
        self.assertRegex(token, r'^[0-9a-f]{32}$')
        [row] = self.store.q('SELECT token_hash FROM course_sessions WHERE session_id = ?', (self.session_id,))
        self.assertEqual(row['token_hash'], hashlib.sha256(token.encode()).hexdigest())
        self.assertNotEqual(row['token_hash'], token)

    def test_attempt_requires_the_session_token(self):
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes', 'question_id': self.q('q1'),
                'selected_choice_id': 'A', 'remediation_state': {}, 'version': self.version,
                'version_id': self.version_id,
                'session_id': self.session_id, 'confidence': 'sure', 'expected_revision': 0}
        status, _, result = call(self.app, 'POST', f'/courses/{self.code}/attempts', body)
        self.assertEqual(status, 401)
        self.assertEqual(result['error']['field'], 'session_token')

    def test_attempt_requires_the_expected_revision(self):
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes', 'question_id': self.q('q1'),
                'selected_choice_id': 'A', 'remediation_state': {}, 'version': self.version,
                'version_id': self.version_id,
                'session_id': self.session_id, 'confidence': 'sure'}
        status, _, result = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)
        self.assertEqual(status, 400)
        self.assertEqual(result['error']['field'], 'expected_revision')

    def test_stale_revision_conflict_returns_safe_progress_snapshot(self):
        self.assertEqual(self.answer('q1', 'A')[0], 200)
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes', 'question_id': self.q('q2'),
                'selected_choice_id': 'B', 'remediation_state': {}, 'version': self.version,
                'version_id': self.version_id,
                'session_id': self.session_id, 'confidence': 'sure', 'expected_revision': 0}
        status, _, result = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)
        self.assertEqual(status, 409)
        self.assertEqual(result['error']['code'], 'STATE_CONFLICT')
        self.assertEqual(result['error']['snapshot']['revision'], 1)
        self.assertEqual(result['error']['snapshot']['remediation_state']['expected_question_id'], self.q('q2'))
        self.assertNotIn('correct_choice_id', result['error']['snapshot'])

    def test_existing_session_continues_on_its_pinned_version_after_republish(self):
        self.assertEqual(self.answer('q1', 'A')[0], 200)
        old_clip_ids = {row['clip_id'] for row in self.store.clips(self.course['course_id'])}
        status, _, _ = call(self.app, 'POST', f"/teacher/courses/{self.course['course_id']}/generate", {}, AUTH)
        self.assertEqual(status, 202)
        self.worker.run_next()
        draft = call(self.app, 'GET', f"/teacher/courses/{self.course['course_id']}", headers=AUTH)[2]['draft']
        status, _, _ = call(self.app, 'POST', f"/teacher/courses/{self.course['course_id']}/publish", REVIEW,
                             {**AUTH, 'If-Match': draft['manifest_hash']})
        self.assertEqual(status, 200)
        self.assertEqual(self.store.course_version(self.course['course_id']), self.version + 1)
        old_clips = self.store.clips(self.course['course_id'], version=self.version)
        self.assertEqual(old_clip_ids, {row['clip_id'] for row in old_clips})
        old_media = json.loads(old_clips[0]['record'])['video_file']
        self.assertTrue((self.data / 'courses' / self.course['course_id'] / 'media' /
                         self.version_id / old_media).is_file())
        self.assertEqual(call(self.app, 'GET', f"/course-media/{self.course['course_id']}/{self.version_id}/{old_media}")[0], 200)
        pinned = call(self.app, 'GET', f'/courses/{self.code}', headers=self.session_headers)
        current = call(self.app, 'GET', f'/courses/{self.code}')
        self.assertEqual(pinned[2]['version'], self.version)
        self.assertEqual(current[2]['version'], self.version + 1)
        status, result = self.answer('q2', 'B')
        self.assertEqual(status, 200, result)
        self.assertEqual(result['action'], 'complete')

    def test_join_attempts_are_limited_per_ip(self):
        for _ in range(19):  # setUp already recorded one successful join attempt from this test IP.
            status, _, _ = call(self.app, 'POST', '/courses/UNKNOWN/sessions', {})
            self.assertEqual(status, 404)
        status, _, result = call(self.app, 'POST', '/courses/UNKNOWN/sessions', {})
        self.assertEqual(status, 429)
        self.assertEqual(result['error']['field'], 'join_limit')

    def test_new_sessions_are_limited_per_ip(self):
        for _ in range(9):  # setUp already created the first session from this test IP.
            status, _, _ = call(self.app, 'POST', f'/courses/{self.code}/sessions', {})
            self.assertEqual(status, 201)
        status, _, result = call(self.app, 'POST', f'/courses/{self.code}/sessions', {})
        self.assertEqual(status, 429)
        self.assertEqual(result['error']['field'], 'session_limit')

    def answer(self, question, choice, state=None, confidence='unsure'):
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes', 'question_id': self.q(question),
                'selected_choice_id': choice, 'remediation_state': self.state if state is None else state,
                'version': self.version, 'version_id': self.version_id, 'session_id': self.session_id,
                'confidence': confidence,
                'expected_revision': self.revision}
        status, _, result = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)
        if status == 200:
            self.state = result['remediation_state']
            self.revision = result['revision']
        return status, result

    def test_student_view_splits_intros_followups_questions_and_retries(self):
        _, _, body = call(self.app, 'GET', f'/courses/{self.code}')
        [obj] = body['objectives']
        self.assertEqual([c['variant_id'] for c in obj['clips']], ['intro_1', 'intro_2'])
        self.assertEqual(sorted(obj['followups']), ['demand_down_followup', 'demand_down_followup_2',
                                                    'supply_none_followup', 'supply_none_followup_2'])
        self.assertEqual([q['question_id'] for q in obj['questions']], [self.q('q1'), self.q('q2')])
        self.assertEqual(len(obj['retries']), 4)
        for q in obj['questions'] + list(obj['retries'].values()):
            self.assertFalse({'correct_choice_id', 'feedback', 'misconceptions', 'counts_for'} & set(q), q)

    def test_right_answers_complete_the_objective(self):
        _, first = self.answer('q1', 'A')
        self.assertEqual((first['action'], first['next_question_id']), ('continue_questions', self.q('q2')))
        _, last = self.answer('q2', 'B')
        self.assertEqual(last['action'], 'complete')

    def test_wrong_answer_plays_its_v1_clip_then_a_fresh_retry(self):
        _, result = self.answer('q1', 'B')  # B means demand_down
        self.assertFalse(result['correct'])
        self.assertEqual(result['action'], 'review_again')
        self.assertEqual(result['next_video_request']['variant_id'], 'demand_down_followup')
        self.assertEqual(result['next_question_id'], self.q('demand_down-r1'))
        self.assertEqual(result['feedback'], 'Prices fall when supply rises, not when demand rises.')

    def test_missing_it_again_plays_the_v2_clip_and_second_retry(self):
        self.answer('q1', 'B')
        _, result = self.answer('demand_down-r1', 'B')
        self.assertEqual(result['next_video_request']['variant_id'], 'demand_down_followup_2')
        self.assertEqual(result['next_question_id'], self.q('demand_down-r2'))

    def test_two_cycles_then_needs_review_with_the_intro_teaching_goals(self):
        self.answer('q1', 'B')
        self.answer('demand_down-r1', 'B')
        _, result = self.answer('demand_down-r2', 'B')
        self.assertEqual(result['action'], 'needs_review')
        self.assertEqual(result['review_points'], ['When demand beats supply, prices go up.',
                                                   'When supply beats demand, prices go down.'])

    def test_right_retry_counts_for_the_missed_question(self):
        self.answer('q1', 'B')
        _, result = self.answer('demand_down-r1', 'A')
        self.assertEqual((result['action'], result['next_question_id']), ('continue_questions', self.q('q2')))

    def test_deleted_followup_clip_still_leads_to_the_retry(self):
        view = self.view(self.course['course_id'])
        clip = next(c for c in view['clips'] if c['variant_id'] == 'demand_down_followup')
        call(self.app, 'DELETE', f"/teacher/courses/{self.course['course_id']}/clips/{clip['clip_id']}", headers=AUTH)
        _, _, body = call(self.app, 'GET', f'/courses/{self.code}')
        self.assertNotIn('demand_down_followup', body['objectives'][0]['followups'])
        _, result = self.answer('q1', 'B')
        self.assertEqual((result['action'], result['next_question_id']), ('review_again', self.q('demand_down-r1')))

    def test_out_of_order_and_unknown_answers_are_refused(self):
        self.assertEqual(self.answer('q2', 'A')[0], 409)
        self.assertEqual(self.answer('q1', 'Z')[0], 400)
        self.assertEqual(self.answer('nope', 'A')[0], 400)

    def test_answer_confidence_is_required_and_limited_to_supported_values(self):
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes', 'question_id': self.q('q1'),
                'selected_choice_id': 'A', 'remediation_state': {}, 'version': self.version,
                'version_id': self.version_id,
                'session_id': self.session_id, 'expected_revision': 0}
        status, _, result = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)
        self.assertEqual(status, 400)
        self.assertEqual(result['error']['field'], 'confidence')
        body['confidence'] = 'certainly'
        status, _, result = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)
        self.assertEqual(status, 400)
        self.assertEqual(result['error']['field'], 'confidence')
        body['confidence'] = []
        status, _, result = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)
        self.assertEqual(status, 400)
        self.assertEqual(result['error']['field'], 'confidence')

    def test_forged_browser_progress_cannot_skip_the_first_question(self):
        forged = {'objective_status': 'in_progress', 'expected_question_id': self.q('q2'),
                  'remediation_count': 0, 'satisfied_question_ids': [self.q('q1')], 'asked_retry_ids': []}
        self.assertEqual(self.answer('q2', 'A', state=forged)[0], 409)
        self.assertEqual(self.answer('q1', 'A')[0], 200)
        # The server remembers q1 even when the browser sends an empty progress state.
        self.assertEqual(self.answer('q2', 'B', state={})[0], 200)

    def test_same_attempt_sent_twice_gets_the_same_result(self):
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes', 'question_id': self.q('q1'),
                'selected_choice_id': 'B', 'remediation_state': {}, 'version': self.version,
                'version_id': self.version_id,
                'session_id': self.session_id, 'confidence': 'guessed', 'expected_revision': 0}
        status, _, first = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)
        again = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)[2]
        self.assertEqual(status, 200, first)
        self.assertEqual(first, again)

    def test_attempt_retry_survives_app_restart(self):
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes', 'question_id': self.q('q1'),
                'selected_choice_id': 'B', 'remediation_state': {}, 'version': self.version,
                'version_id': self.version_id,
                'session_id': self.session_id, 'confidence': 'guessed', 'expected_revision': 0}
        status, _, first = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)
        self.assertEqual(status, 200, first)

        import courses
        restarted = courses.make_courses_app(self.store, self.data, 'teacher-secret', self.worker, allow_legacy_bearer=True)
        again = call(restarted, 'POST', f'/courses/{self.code}/attempts', body, self.session_headers)
        self.assertEqual(again[0], 200)
        self.assertEqual(again[2], first)

    def test_reusing_attempt_id_with_changed_content_conflicts_after_restart(self):
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes', 'question_id': self.q('q1'),
                'selected_choice_id': 'B', 'remediation_state': {}, 'version': self.version,
                'version_id': self.version_id,
                'session_id': self.session_id, 'confidence': 'guessed', 'expected_revision': 0}
        self.assertEqual(call(self.app, 'POST', f'/courses/{self.code}/attempts', body,
                              self.session_headers)[0], 200)

        import courses
        restarted = courses.make_courses_app(self.store, self.data, 'teacher-secret', self.worker, allow_legacy_bearer=True)
        changed = {**body, 'selected_choice_id': 'A'}
        status, _, result = call(restarted, 'POST', f'/courses/{self.code}/attempts', changed, self.session_headers)
        self.assertEqual(status, 409)
        self.assertEqual(result['error']['field'], 'attempt_id')
        self.assertEqual(result['error']['code'], 'ATTEMPT_ID_REUSED')


class OlderCourse(Platform):
    def test_wrong_answer_without_misconceptions_ends_in_needs_review(self):
        # Courses made before US-40/41 have no follow-ups; a wrong answer can't loop, so it shows the key points.
        course = self.generated()
        version = call(self.app, 'GET', f"/courses/{course['join_code']}")[2]['version']
        session = call(self.app, 'POST', f"/courses/{course['join_code']}/sessions", {})[2]
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes',
                'question_id': f"{course['course_id']}-price_changes-q1", 'selected_choice_id': 'B',
                'remediation_state': {}, 'version': version, 'version_id': session['version_id'],
                'session_id': session['session_id'], 'confidence': 'sure',
                'expected_revision': 0}
        status, _, result = call(self.app, 'POST', f"/courses/{course['join_code']}/attempts", body,
                                 {'X-Session-Token': session['session_token']})
        self.assertEqual((status, result['action']), (200, 'needs_review'))
        self.assertEqual(result['feedback'], 'It falls when supply rises.')


if __name__ == '__main__':
    unittest.main()
