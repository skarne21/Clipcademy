"""US-61: a teacher sees how the published class is doing (written before the implementation, TDD red).

GET /teacher/courses/<id>/progress reports, for the active published version: students joined and answering, each
topic's status counts, first-try correct rate, mistakes chosen, answers by confidence, and each anonymous student's
place. Students are anonymous: the report never carries session tokens, token hashes, session IDs or IP data.
"""
import json
import unittest
import uuid

import test_course_loop
from test_courses import AUTH, REVIEW, call


class TeacherProgress(test_course_loop.Loop):
    def report(self, headers=AUTH):
        return call(self.app, 'GET', f"/teacher/courses/{self.course['course_id']}/progress", headers=headers)

    def join(self):
        session = call(self.app, 'POST', f'/courses/{self.code}/sessions', {})[2]
        return {'session': session, 'headers': {'X-Session-Token': session['session_token']}, 'revision': 0}

    def say(self, student, question, choice, confidence='unsure'):
        s = student['session']
        body = {'attempt_id': str(uuid.uuid4()), 'objective_id': 'price_changes', 'question_id': self.q(question),
                'selected_choice_id': choice, 'version': s['version'], 'version_id': s['version_id'],
                'session_id': s['session_id'], 'confidence': confidence, 'expected_revision': student['revision']}
        status, _, result = call(self.app, 'POST', f'/courses/{self.code}/attempts', body, student['headers'])
        self.assertEqual(status, 200, result)
        student['revision'] = result['revision']
        return result

    def topic(self, report):
        [topic] = report['objectives']
        return topic

    def test_teacher_sign_in_is_required(self):
        self.assertEqual(self.report(headers={})[0], 401)
        self.assertEqual(self.report()[0], 200, 'a signed-in teacher gets the report')

    def test_unknown_course_is_404(self):
        status, _, body = call(self.app, 'GET', '/teacher/courses/no_such_course/progress', headers=AUTH)
        self.assertEqual((status, body['error']['field']), (404, 'course_id'))

    def test_class_with_no_answers_yet(self):
        status, _, report = self.report()
        self.assertEqual(status, 200, report)
        self.assertEqual((report['version'], report['version_id']), (self.version, self.version_id))
        self.assertEqual((report['students_joined'], report['students_answered']), (1, 0))  # the fixture's own session
        topic = self.topic(report)
        self.assertEqual(topic['objective_id'], 'price_changes')
        self.assertEqual((topic['not_started'], topic['in_progress'], topic['complete'], topic['needs_review']),
                         (1, 0, 0, 0))
        self.assertEqual((topic['answers'], topic['first_try_correct_rate']), (0, None))

    def test_topic_counts_first_try_rate_mistakes_and_confidence(self):
        done, stuck, review = self.join(), self.join(), self.join()
        self.say(done, 'q1', 'A', 'sure')
        self.say(done, 'q2', 'B', 'sure')            # complete
        self.say(stuck, 'q1', 'B', 'sure')           # wrong and sure: demand_down mistake
        for question in ('q1', 'demand_down-r1', 'demand_down-r2'):
            self.say(review, question, 'B', 'guessed')  # two follow-up cycles, then needs_review
        report = self.report()[2]
        self.assertEqual((report['students_joined'], report['students_answered']), (4, 3))
        topic = self.topic(report)
        self.assertEqual((topic['not_started'], topic['in_progress'], topic['complete'], topic['needs_review']),
                         (1, 1, 1, 1))
        self.assertEqual(topic['answers'], 6)
        self.assertAlmostEqual(topic['first_try_correct_rate'], 1 / 3)
        self.assertEqual(topic['label'], 'How supply and demand move prices')
        self.assertEqual(topic['mistakes'], [{'misconception_id': 'demand_down',
                                              'label': 'Thinks more demand lowers the price', 'count': 4}])
        self.assertEqual(topic['confidence'], {'sure': {'right': 2, 'wrong': 1}, 'unsure': {'right': 0, 'wrong': 0},
                                               'guessed': {'right': 0, 'wrong': 3}})

    def test_students_are_numbered_by_join_order_with_their_topic_status(self):
        first, second = self.join(), self.join()
        self.say(second, 'q1', 'B')
        self.say(first, 'q1', 'A')
        self.say(first, 'q2', 'B')
        students = self.report()[2]['students']
        self.assertEqual([s['label'] for s in students], ['Student 1', 'Student 2', 'Student 3'])
        self.assertEqual([s['answers'] for s in students], [0, 2, 1])
        self.assertEqual([s['topics']['price_changes'] for s in students], ['not_started', 'complete', 'in_progress'])
        self.assertIsNone(students[0]['last_answer_at'])
        self.assertTrue(students[1]['last_answer_at'] and students[1]['joined_at'])

    def test_restarted_topic_counts_by_its_current_state(self):
        student = self.join()
        self.say(student, 'q1', 'A')
        self.say(student, 'q2', 'B')
        call(self.app, 'POST', f'/courses/{self.code}/restart', {'objective_id': 'price_changes'}, student['headers'])
        report = self.report()[2]
        self.assertEqual(self.topic(report)['complete'], 0)
        self.assertEqual(report['students'][1]['topics']['price_changes'], 'not_started')
        self.assertEqual(self.topic(report)['answers'], 2, 'past answers still count')

    def test_report_never_exposes_session_secrets_or_ids(self):
        student = self.join()
        self.say(student, 'q1', 'B')
        status, _, report = self.report()
        self.assertEqual(status, 200, report)
        self.assertEqual(len(report['students']), 2)
        text = json.dumps(report)
        for secret in (student['session']['session_token'], student['session']['session_id'], self.session_id):
            self.assertNotIn(secret, text)
        for field in ('session_token', 'token_hash', 'session_id', 'client_key'):
            self.assertNotIn(f'"{field}"', text)

    def test_students_on_an_older_version_are_counted_apart(self):
        student = self.join()
        self.say(student, 'q1', 'A')
        call(self.app, 'POST', f"/teacher/courses/{self.course['course_id']}/generate", {}, AUTH)
        self.worker.run_next()
        draft = self.view(self.course['course_id'])['draft']
        call(self.app, 'POST', f"/teacher/courses/{self.course['course_id']}/publish", REVIEW,
             {**AUTH, 'If-Match': draft['manifest_hash']})
        report = self.report()[2]
        self.assertEqual(report['version'], self.version + 1)
        self.assertEqual((report['students_joined'], report['students_answered']), (0, 0))
        self.assertEqual(report['students_on_older_versions'], 2)

    def test_unpublished_course_says_nothing_to_show(self):
        course = self.new_course('Draft only')
        status, _, report = call(self.app, 'GET', f"/teacher/courses/{course['course_id']}/progress", headers=AUTH)
        self.assertEqual(status, 200, report)
        self.assertEqual((report['version'], report['objectives'], report['students']), (0, [], []))


if __name__ == '__main__':
    unittest.main()
