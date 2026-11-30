"""Red-team regression tests linked to course issues #71, #74 and #82."""
import unittest

from test_courses import Platform, call, AUTH
from test_grading import attempt
from grading import GradingError, grade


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
        self.assertEqual(len(view['clips']), 1)
        self.assertEqual(len(view['job']['report']['skipped']), 1)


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
