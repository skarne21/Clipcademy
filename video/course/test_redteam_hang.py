"""US-26/#66 and US-46/#86: provider failure must release dependent clips."""
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fixtures


def probe():
    import generate

    class FailingGemini:
        def generate_json(self, parts, system=None, temperature=None):
            prompt = '\n'.join(p.get('text', '') for p in parts)
            if 'Break the attached material' in prompt:
                return fixtures.breakdown_with_misconceptions()
            variant = prompt.split('- variant_id: ', 1)[1].splitlines()[0]
            if variant == 'demand_down_followup':
                raise RuntimeError('Gemini HTTP 429')
            replies = {'intro_1': fixtures.CLIP, 'intro_2': fixtures.last_intro_clip(),
                       **{c['variant_id']: c for c in fixtures.followup_clips()}}
            return replies[variant]

    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / 'notes.txt'
        source.write_text(fixtures.MATERIAL_TEXT, encoding='utf-8')
        result = generate.generate('econ101', [source], client=FailingGemini(),
                                   root=Path(temp) / 'courses', workers=4)
        assert any(s.get('variant_id') == 'demand_down_followup' for s in result['skipped']), result
        assert len(result['written']) > 0, result


class FailedGeminiCall(unittest.TestCase):
    def test_429_finishes_without_blocking_other_clips(self):
        try:
            run = subprocess.run([sys.executable, __file__, 'probe'], capture_output=True,
                                 text=True, timeout=8)
        except subprocess.TimeoutExpired:
            self.fail('a failed v1 Gemini call left its v2 clip waiting forever')
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_rate_limit_retries_with_a_call_budget(self):
        import gemini

        calls = []

        def transport(url, headers, body):
            calls.append(1)
            if len(calls) < 2:
                raise gemini.ProviderError(429, 'provider debug text')
            return {'candidates': [{'content': {'parts': [{'text': '{"ok": true}'}]}}]}

        client = gemini.Gemini('key', transport=transport, max_calls=2, sleep=lambda seconds: None)
        self.assertEqual(client.generate_json([{'text': 'hi'}]), {'ok': True})
        self.assertEqual(len(calls), 2)
        with self.assertRaises(gemini.CallBudgetExceeded):
            client.generate_json([{'text': 'hi'}])
        self.assertEqual(len(calls), 2)

    def test_provider_timeout_gets_only_one_retry(self):
        import gemini
        calls = []
        def transport(url, headers, body):
            calls.append(1)
            if len(calls) == 1:
                raise TimeoutError('timeout')
            return {'candidates': [{'content': {'parts': [{'text': '{"ok":true}'}]}}]}
        client = gemini.Gemini('key', transport=transport, sleep=lambda seconds: None)
        self.assertEqual(client.generate_json([{'text': 'x'}]), {'ok': True})
        self.assertEqual(len(calls), 2)

    def test_provider_calls_are_limited_to_two_concurrent_requests(self):
        import gemini
        active, maximum, lock = 0, 0, threading.Lock()
        def transport(url, headers, body):
            nonlocal active, maximum
            with lock:
                active += 1
                maximum = max(maximum, active)
            time.sleep(0.02)
            with lock:
                active -= 1
            return {'candidates': [{'content': {'parts': [{'text': '{"ok":true}'}]}}]}
        client = gemini.Gemini('key', transport=transport)
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda _: client.generate_json([{'text': 'x'}]), range(6)))
        self.assertLessEqual(maximum, 2)

    def test_non_retryable_bad_request_is_not_repeated(self):
        import gemini

        calls = []

        def transport(url, headers, body):
            calls.append(1)
            raise gemini.ProviderError(400, 'bad request details')

        client = gemini.Gemini('key', transport=transport, sleep=lambda seconds: None)
        with self.assertRaises(gemini.ProviderError):
            client.generate_json([{'text': 'hi'}])
        self.assertEqual(len(calls), 1)


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'probe':
        probe()
    else:
        unittest.main()
