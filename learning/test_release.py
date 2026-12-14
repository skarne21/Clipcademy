"""B4: release gate pieces.

1. Restore rehearsal: back up a data folder with a published class and a student's progress, restore it into a new
   folder, verify it, and serve the same class and progress from the copy.
2. Table-driven grading transitions: every (state, event) pair the course loop can meet has one row giving the
   expected action and next state, or the expected 409.
"""
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import backup  # noqa: E402
import courses  # noqa: E402
import demo  # noqa: E402
import grading  # noqa: E402
import release_record  # noqa: E402
from test_courses import call  # noqa: E402


class PrivacyReleaseGate(unittest.TestCase):
    def test_release_record_requires_a_named_privacy_gate_approval(self):
        with tempfile.TemporaryDirectory() as temp:
            smoke = Path(temp) / 'smoke.json'
            smoke.write_text('{"ok": true, "url": "https://example.test", "class_code": "ABC123", "checks": []}',
                             encoding='utf-8')
            record = release_record.build({'ci': 'success'}, smoke_path=smoke, human={})
        self.assertIn('privacy_gate_approved', record['human_gates'])
        self.assertEqual(record['human_gates']['privacy_gate_approved'], 'needs a person')
        self.assertFalse(record['releasable'])

    def test_documented_human_gate_evidence_counts_as_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            smoke = Path(temp) / 'smoke.json'
            smoke.write_text('{"ok": true, "url": "https://example.test", "class_code": "ABC123", "checks": []}',
                             encoding='utf-8')
            human = {key: 'pass: Reviewer One, 2026-12-07, evidence.md'
                     for key, _ in release_record.HUMAN_GATES}
            record = release_record.build({'ci': 'success'}, smoke_path=smoke, human=human)
        self.assertTrue(record['releasable'])

    def test_placeholder_human_gate_evidence_does_not_count_as_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            smoke = Path(temp) / 'smoke.json'
            smoke.write_text('{"ok": true, "url": "https://example.test", "class_code": "ABC123", "checks": []}',
                             encoding='utf-8')
            human = {key: 'pass: <reviewer>, <date>, <evidence path>'
                     for key, _ in release_record.HUMAN_GATES}
            record = release_record.build({'ci': 'success'}, smoke_path=smoke, human=human)
        self.assertFalse(record['releasable'])

    def test_privacy_gate_needs_reviewer_date_and_evidence_reference(self):
        with tempfile.TemporaryDirectory() as temp:
            smoke = Path(temp) / 'smoke.json'
            smoke.write_text('{"ok": true, "url": "https://example.test", "class_code": "ABC123", "checks": []}',
                             encoding='utf-8')
            human = {key: 'pass: Reviewer One, 2026-12-07, evidence.md'
                     for key, _ in release_record.HUMAN_GATES}
            human['privacy_gate_approved'] = 'pass: Reviewer One, 2026-12-07'
            record = release_record.build({'ci': 'success'}, smoke_path=smoke, human=human)
        self.assertFalse(record['releasable'])


class RestoreRehearsal(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='clipcademy-restore-'))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.live = self.root / 'live'
        demo.reset(self.live, 'Prof. Reviewer')

    def app(self, data):
        store = courses.CourseStore(data / 'courses.db')
        self.addCleanup(store.db.close)
        return courses.make_courses_app(store, data, 'secret', allow_legacy_bearer=True)

    def answer_once(self, app):
        course = call(app, 'GET', '/courses/TRYME2')[2]
        obj = course['objectives'][0]
        session = call(app, 'POST', '/courses/TRYME2/sessions', {})[2]
        headers = {'X-Session-Token': session['session_token']}
        status, _, result = call(app, 'POST', '/courses/TRYME2/attempts', {
            'attempt_id': str(uuid.uuid4()), 'objective_id': obj['objective_id'],
            'question_id': obj['questions'][0]['question_id'], 'selected_choice_id': 'A',
            'version': session['version'], 'version_id': session['version_id'], 'session_id': session['session_id'],
            'confidence': 'sure', 'expected_revision': 0}, headers)
        self.assertEqual(status, 200, result)
        return course, headers

    def test_backup_restore_verify_and_serve_the_same_class(self):
        live = self.app(self.live)
        course, headers = self.answer_once(live)
        before = call(live, 'POST', '/courses/TRYME2/progress', {}, headers)[2]
        self.assertEqual(before['objectives'][course['objectives'][0]['objective_id']]['revision'], 1)
        archive = self.root / 'snap.tar.gz'
        self.assertGreater(backup.backup(self.live, archive)['files'], 10)
        restored = self.root / 'restored'
        result = backup.restore(archive, restored)
        self.assertTrue(result['ok'], result)
        copy = self.app(restored)
        self.assertEqual(call(copy, 'GET', '/courses/TRYME2')[2], course)
        self.assertEqual(call(copy, 'POST', '/courses/TRYME2/progress', {}, headers)[2], before,
                         'the student session token and its progress survive the restore')
        clip = course['objectives'][0]['clips'][0]['video_url']
        self.assertEqual(call(copy, 'GET', clip)[0], 200)

    def test_restore_refuses_a_non_empty_folder_and_verify_catches_damage(self):
        archive = self.root / 'snap.tar.gz'
        backup.backup(self.live, archive)
        with self.assertRaises(SystemExit):
            backup.restore(archive, self.live)
        restored = self.root / 'restored'
        backup.restore(archive, restored)
        next((restored / 'courses').rglob('*.vtt')).write_text('tampered')
        self.assertFalse(backup.verify(restored)['ok'])


def packet():
    """One objective, two required questions, two misconceptions with two retries each (the biology shape)."""
    return grading.PACKETS['synthesis_direction_and_primer']


Q1, Q2 = packet()['required_question_ids']
MIS = {m: info for m, info in packet()['misconceptions'].items() if m}
DIR, PRIMER = 'growth_direction', 'primer_requirement'


def wrong(qid, misconception):
    return next(c for c, v in grading.KEY[qid]['choices'].items() if v['misconception_id'] == misconception)


def right(qid):
    return grading.KEY[qid]['correct_choice_id']


def state(**kw):
    base = {'objective_status': 'in_progress', 'expected_question_id': Q1, 'remediation_count': 0,
            'satisfied_question_ids': [], 'asked_retry_ids': []}
    return {**base, **kw}


R1, R2 = MIS[DIR]['retry_question_ids']
P1, _ = MIS[PRIMER]['retry_question_ids']

# (name, state, question, choice, expected action or HTTP status, expected next question, expected status)
TABLE = [
    ('fresh, right on q1', {}, Q1, right(Q1), 'continue_questions', Q2, 'in_progress'),
    ('fresh, wrong on q1', {}, Q1, wrong(Q1, DIR), 'review_again', R1, 'in_progress'),
    ('fresh, answers q2 out of order', {}, Q2, right(Q2), 409, None, None),
    ('on q2, right completes', state(expected_question_id=Q2, satisfied_question_ids=[Q1]), Q2, right(Q2),
     'complete', None, 'complete'),
    ('retry 1, right counts for q1', state(expected_question_id=R1, remediation_count=1, asked_retry_ids=[R1]),
     R1, right(R1), 'continue_questions', Q2, 'in_progress'),
    ('retry 1, same mistake again gives v2 and second retry',
     state(expected_question_id=R1, remediation_count=1, asked_retry_ids=[R1]), R1, wrong(R1, DIR), 'review_again',
     R2, 'in_progress'),
    ('two cycles used, any miss is needs_review',
     state(expected_question_id=R2, remediation_count=2, asked_retry_ids=[R1, R2]), R2, wrong(R2, DIR), 'needs_review',
     None, 'needs_review'),
    ('exhausted retry pool for this misconception is needs_review',
     state(expected_question_id=Q2, remediation_count=1, asked_retry_ids=[R1, R2], satisfied_question_ids=[Q1]),
     Q2, wrong(Q2, DIR), 'needs_review', None, 'needs_review'),
    ('second misconception while one cycle used starts its own retry',
     state(expected_question_id=Q2, remediation_count=1, asked_retry_ids=[R1], satisfied_question_ids=[Q1]),
     Q2, wrong(Q2, PRIMER), 'review_again', P1, 'in_progress'),
    ('complete topic refuses answers', state(objective_status='complete', expected_question_id=None), Q1, right(Q1),
     409, None, None),
    ('needs_review topic refuses answers', state(objective_status='needs_review', expected_question_id=None), Q1,
     right(Q1), 409, None, None),
    ('right answer keeps the remediation count', state(expected_question_id=R1, remediation_count=1,
                                                       asked_retry_ids=[R1]), R1, right(R1), 'continue_questions', Q2,
     'in_progress'),
]


class TransitionTable(unittest.TestCase):
    def test_every_row(self):
        for name, start, qid, choice, expect, next_q, status in TABLE:
            with self.subTest(name):
                req = {'attempt_id': str(uuid.uuid4()), 'objective_id': packet()['objective_id'], 'question_id': qid,
                       'selected_choice_id': choice, 'remediation_state': start}
                if isinstance(expect, int):
                    with self.assertRaises(grading.GradingError) as e:
                        grading.grade(req, {})
                    self.assertEqual(e.exception.status, expect)
                    continue
                result = grading.grade(req, {})
                self.assertEqual((result['action'], result['next_question_id'],
                                  result['remediation_state']['objective_status']), (expect, next_q, status))
                if expect == 'continue_questions' and start.get('remediation_count'):
                    self.assertEqual(result['remediation_state']['remediation_count'], start['remediation_count'])

    def test_two_objectives_in_remediation_keep_separate_state(self):
        other = grading.PACKETS['error_correction']
        oq = other['required_question_ids'][0]
        miss = next(c for c, v in grading.KEY[oq]['choices'].items() if v['misconception_id'])
        a = grading.grade({'attempt_id': str(uuid.uuid4()), 'objective_id': packet()['objective_id'], 'question_id': Q1,
                           'selected_choice_id': wrong(Q1, DIR), 'remediation_state': {}}, {})
        b = grading.grade({'attempt_id': str(uuid.uuid4()), 'objective_id': other['objective_id'], 'question_id': oq,
                           'selected_choice_id': miss, 'remediation_state': {}}, {})
        self.assertEqual((a['action'], b['action']), ('review_again', 'review_again'))
        self.assertEqual(a['remediation_state']['remediation_count'], 1)
        self.assertEqual(b['remediation_state']['remediation_count'], 1)
        self.assertNotEqual(a['next_question_id'], b['next_question_id'])
        again = grading.grade({'attempt_id': str(uuid.uuid4()), 'objective_id': packet()['objective_id'],
                               'question_id': R1, 'selected_choice_id': right(R1),
                               'remediation_state': a['remediation_state']}, {})
        self.assertEqual(again['action'], 'continue_questions')


if __name__ == '__main__':
    unittest.main()
