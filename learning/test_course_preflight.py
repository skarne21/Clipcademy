import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'video' / 'course'))

import course_worker  # noqa: E402


class StoreStub:
    def __init__(self, has_eval=True):
        self.has_eval = has_eval

    def active_version_id(self, course_id):
        return None

    def has_passing_eval(self, model_id, prompt_version):
        return self.has_eval


class PreflightBudget(unittest.TestCase):
    def test_refresh_worker_uses_the_preflight_call_budget_for_ten_topics(self):
        from unittest.mock import patch
        pipeline = course_worker.RealPipeline(env={'GEMINI_API_KEY': 'fake-key'})
        pipeline.metadata = {'approved_breakdown': {}, 'provider_calls_max': 302}
        with patch('gemini.Gemini') as gemini:
            pipeline.client()
        self.assertEqual(gemini.call_args.kwargs['max_calls'], 302)

    def test_outline_estimate_uses_preflight_cost_model_without_provider_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'notes.txt'
            source.write_text('A short passage.', encoding='utf-8')
            settings = {'CLIPCADEMY_TTS_USD_PER_1000_CHARS': '0.02',
                        'CLIPCADEMY_GEMINI_INPUT_USD_PER_MILLION': '0.05',
                        'CLIPCADEMY_GEMINI_OUTPUT_USD_PER_MILLION': '0.10'}
            pipeline = course_worker.RealPipeline(env=settings)
            estimate = pipeline.estimate_outline([source], 2)
            configured = course_worker.RealPipeline(env={**settings, 'GEMINI_API_KEY': 'fake-key',
                                                           'ELEVENLABS_API_KEY': 'fake-voice-key'})
            metadata = configured.preflight({'course_id': 'pilot', 'topic_cap': 2}, [source], source.parent, StoreStub())
            self.assertEqual(estimate['approx_usd'], metadata['estimated_cost_usd'])
            self.assertEqual(estimate['max_clips'], 18)

    def _preflight(self, store):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'courses'
            root.mkdir()
            source = Path(folder) / 'notes.txt'
            source.write_text('A short source passage.', encoding='utf-8')
            pipeline = course_worker.RealPipeline(env={
                'GEMINI_API_KEY': 'fake-gemini-key', 'ELEVENLABS_API_KEY': 'fake-voice-key'})
            return pipeline.preflight({'course_id': 'pilot', 'title': 'Pilot'}, [source], root, store)

    def test_budget_includes_transient_retry_plus_one_schema_repair(self):
        metadata = self._preflight(StoreStub())
        # Breakdown: two attempts; each of 18 clip calls and two question calls can retry transiently,
        # then use one schema repair: 2 + 18*3 + 2*3.
        self.assertEqual(metadata['provider_calls_max'], 62)

    def test_generation_preflight_requires_a_passing_model_prompt_evaluation(self):
        with self.assertRaisesRegex(RuntimeError, 'passing evaluation'):
            self._preflight(StoreStub(has_eval=False))

    def test_expired_default_price_snapshot_blocks_generation_preflight(self):
        from datetime import date
        from unittest.mock import patch
        with patch('course_worker.date') as mocked_date:
            mocked_date.today.return_value = date(2027, 1, 1)
            mocked_date.fromisoformat.return_value = date(2026, 12, 31)
            with self.assertRaisesRegex(RuntimeError, 'pricing snapshot is expired'):
                self._preflight(StoreStub())

    def test_expired_default_price_snapshot_can_be_replaced_by_explicit_rates(self):
        from datetime import date
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'courses'
            root.mkdir()
            source = Path(folder) / 'notes.txt'
            source.write_text('A short source passage.', encoding='utf-8')
            pipeline = course_worker.RealPipeline(env={
                'GEMINI_API_KEY': 'fake-gemini-key', 'ELEVENLABS_API_KEY': 'fake-voice-key',
                'CLIPCADEMY_GEMINI_INPUT_USD_PER_MILLION': '0.75',
                'CLIPCADEMY_GEMINI_OUTPUT_USD_PER_MILLION': '3.75',
                'CLIPCADEMY_TTS_USD_PER_1000_CHARS': '0.10'})
            with patch('course_worker.date') as mocked_date:
                mocked_date.today.return_value = date(2027, 1, 1)
                mocked_date.fromisoformat.return_value = date(2026, 12, 31)
                metadata = pipeline.preflight({'course_id': 'pilot', 'title': 'Pilot'}, [source], root, StoreStub())
        self.assertIn('pricing_snapshot', metadata)


if __name__ == '__main__':
    unittest.main()
