import json
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / 'learning'))

import eval_source  # noqa: E402
import courses  # noqa: E402


class SourceEvaluation(unittest.TestCase):
    def test_seeded_error_corpus_has_at_least_twenty_distinct_cases(self):
        cases = eval_source.seeded_errors()
        self.assertGreaterEqual(len(cases), 20)
        self.assertEqual(len({case['case_id'] for case in cases}), len(cases))
        self.assertTrue(all(case['planted_error'] and case['excerpt'] not in case['source'] for case in cases))

    def test_seeded_errors_are_biology_misconceptions_from_all_four_lectures(self):
        cases = eval_source.seeded_errors()
        self.assertEqual({case['lecture'] for case in cases}, {19, 20, 21, 22})
        self.assertTrue(all(case['candidate_text'] and case['item_type'] for case in cases))
        self.assertGreaterEqual(len({case['planted_error'] for case in cases}), 8)

    def test_missing_teacher_verdicts_cannot_be_reported_as_a_golden_eval(self):
        with self.assertRaisesRegex(ValueError, '30–50 teacher-verdict cases'):
            eval_source.evaluate({'golden': [], 'seeded_errors': eval_source.seeded_errors()})

    def test_builtin_seeded_corpus_is_used_when_dataset_only_contains_golden_labels(self):
        dataset = {'golden': [
            {'case_id': str(i), 'source': 'A source sentence.', 'excerpt': 'A source sentence.',
             'teacher_verdict': 'supported'} for i in range(30)]}
        result = eval_source.evaluate(dataset)
        self.assertEqual(result['seeded_error_cases'], 20)
        self.assertEqual(result['seeded_error_catch_rate'], 1.0)

    def test_biology_lecture_golden_set_has_teacher_role_labels_and_passes_source_checks(self):
        path = HERE / 'eval' / 'biology-lectures-19-22-golden-v1.json'
        dataset = json.loads(path.read_text(encoding='utf-8'))
        self.assertGreaterEqual(len(dataset['golden']), 30)
        self.assertLessEqual(len(dataset['golden']), 50)
        self.assertEqual({item['lecture'] for item in dataset['golden']}, {19, 20, 21, 22})
        result = eval_source.evaluate(dataset, model_id='gemini-3.8-flash',
                                      prompt_version='v2.1-2026-11-19+v2.1-2026-11-19')
        self.assertEqual(result['golden_pass_rate'], 1.0, result['golden_disagreements'])
        self.assertEqual(result['seeded_error_catch_rate'], 1.0)
        self.assertEqual(result['seeded_error_set_version'], 'biology-L19-L22-seeded-v2')
        self.assertTrue(result['release_gate_pass'])

    def test_evaluation_scores_source_checks_and_persists_model_prompt_and_result(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as cleanup:
            # Keep the connection lifetime inside the temporary directory on Windows.
            store = courses.CourseStore(Path(folder) / 'courses.db')
            cleanup.callback(store.db.close)
            dataset = {'eval_set_version': 'test-v1', 'golden': [
                {'case_id': str(i), 'source': 'Water boils at 100 degrees Celsius.',
                 'excerpt': 'Water boils at 100 degrees Celsius.', 'teacher_verdict': 'supported'}
                for i in range(30)], 'seeded_errors': eval_source.seeded_errors()}
            result = eval_source.evaluate(dataset, model_id='gemini-3.8-flash', prompt_version='v2.1-test',
                                         store=store, release_id='release-test', commit_sha='abc123', build_id='build-7')
            self.assertEqual(result['golden_pass_rate'], 1.0)
            self.assertEqual(result['seeded_error_catch_rate'], 1.0)
            saved = store.eval_run(result['eval_run_id'])
            self.assertEqual(saved['model_id'], 'gemini-3.8-flash')
            self.assertEqual(saved['prompt_version'], 'v2.1-test')
            self.assertEqual(json.loads(saved['result_json']), result)
            self.assertTrue(store.has_passing_eval('gemini-3.8-flash', 'v2.1-test'))
            release = store.q('SELECT * FROM release_records WHERE release_id = ?', ('release-test',))[0]
            self.assertEqual(release['commit_sha'], 'abc123')
            self.assertEqual(json.loads(release['eval_result_json'])['eval_run_id'], result['eval_run_id'])

    def test_eval_rejects_a_source_check_regression(self):
        dataset = {'golden': [
            {'case_id': str(i), 'source': 'Rain falls.', 'excerpt': 'Rain falls.',
             'teacher_verdict': 'unsupported'} for i in range(30)],
            'seeded_errors': eval_source.seeded_errors()}
        result = eval_source.evaluate(dataset)
        self.assertEqual(result['golden_pass_rate'], 0.0)
        self.assertEqual(len(result['golden_disagreements']), 30)

    def test_release_gate_fails_when_seeded_error_catch_rate_is_below_80_percent(self):
        seeds = eval_source.seeded_errors()
        for case in seeds[:5]:
            case['excerpt'] = case['source']  # Plant no detectable error in five cases.
        dataset = {'eval_set_version': 'test-v1', 'golden': [
            {'case_id': str(i), 'source': 'Rain falls.', 'excerpt': 'Rain falls.',
             'teacher_verdict': 'supported'} for i in range(30)], 'seeded_errors': seeds}
        result = eval_source.evaluate(dataset)
        self.assertEqual(result['seeded_error_catch_rate'], 0.75)
        self.assertFalse(result['release_gate_pass'])


if __name__ == '__main__':
    unittest.main()
