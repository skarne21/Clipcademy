"""US-54/#94: bounded smoke load for the serial worker and concurrent student grading."""
import concurrent.futures
import time
import tracemalloc
import uuid

from test_courses import Platform, call, AUTH


class CourseLoad(Platform):
    def test_failed_provider_job_does_not_block_the_next_course(self):
        first, second = self.new_course('First'), self.new_course('Second')
        for course in (first, second):
            self.upload(course['course_id'])
            self.assertEqual(call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)[0], 202)
        self.pipeline.fail = RuntimeError('Gemini HTTP 429')
        self.assertTrue(self.worker.run_next())
        self.assertEqual(self.view(first['course_id'])['job']['status'], 'failed')
        self.pipeline.fail = None
        self.assertTrue(self.worker.run_next())
        self.assertEqual(self.view(second['course_id'])['job']['status'], 'done')

    def test_three_queued_jobs_and_forty_student_sessions(self):
        courses = []
        for n in range(3):
            course = self.new_course(f'Load Course {n}')
            self.upload(course['course_id'])
            self.assertEqual(call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/generate", {}, AUTH)[0], 202)
            courses.append(course)
        tracemalloc.start()
        try:
            start = time.monotonic()
            for _ in courses:
                self.assertTrue(self.worker.run_next())
            queue_seconds = time.monotonic() - start
            _, queue_peak_bytes = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        for course in courses:
            self.assertEqual(self.view(course['course_id'])['job']['status'], 'done')
        self.assertLess(queue_seconds, 10, 'the fake worker queue took unexpectedly long')
        self.assertLess(queue_peak_bytes, 64 * 1024 * 1024,
                        'the fake worker queue used unexpectedly much Python memory')

        course = courses[0]
        draft = self.view(course['course_id'])['draft']
        self.assertEqual(call(self.app, 'POST', f"/teacher/courses/{course['course_id']}/publish",
                              {'reviewer': 'Load test', 'checks': {'clips': True, 'questions': True, 'sources': True}},
                              {**AUTH, 'If-Match': draft['manifest_hash']})[0], 200)
        student = call(self.app, 'GET', f"/courses/{course['join_code']}")[2]
        version, version_id = student['version'], student['version_id']

        def answer(_):
            token = uuid.uuid4().hex
            session = self.store.create_course_session(course['course_id'], token, uuid.uuid4().hex)
            body = {'attempt_id': str(uuid.uuid4()), 'session_id': session['session_id'], 'version': version,
                    'version_id': version_id, 'expected_revision': 0,
                    'objective_id': 'price_changes',
                    'question_id': f"{course['course_id']}-price_changes-q1",
                    'selected_choice_id': 'A', 'remediation_state': {}, 'confidence': 'sure'}
            return call(self.app, 'POST', f"/courses/{course['join_code']}/attempts", body,
                        {'X-Session-Token': token})[0]

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
            statuses = list(pool.map(answer, range(40)))
        self.assertEqual(statuses, [200] * 40)
        self.assertEqual(self.store.q('SELECT COUNT(*) AS n FROM course_progress')[0]['n'], 40)
