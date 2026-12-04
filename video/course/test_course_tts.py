import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import course_tts  # noqa: E402


class CourseTTS(unittest.TestCase):
    def setUp(self):
        course_tts.reset_metrics()

    def test_transient_provider_error_retries_once_with_bounded_timeout(self):
        err = urllib.error.HTTPError('https://api.elevenlabs.io', 429, 'Rate limited',
                                     {'Retry-After': '0'}, None)
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'{"audio_base64":"","alignment":{}}'
        with mock.patch.object(course_tts, '_api_key', return_value='fake'), \
                mock.patch.object(course_tts.urllib.request, 'urlopen', side_effect=[err, response]) as call, \
                mock.patch.object(course_tts.time, 'sleep'):
            course_tts._request('POST', '/text-to-speech/voice/with-timestamps', {'text': 'hello'})
        self.assertEqual(call.call_count, 2)
        self.assertTrue(all(kwargs['timeout'] <= 90 for _, kwargs in call.call_args_list))
        self.assertEqual(course_tts.usage_metrics(), {'provider_calls': 2, 'characters': 10})

    def test_permanent_provider_error_is_safe_and_not_retried(self):
        err = urllib.error.HTTPError('https://api.elevenlabs.io', 401, 'Unauthorized', {}, None)
        with mock.patch.object(course_tts, '_api_key', return_value='never-log-this'), \
                mock.patch.object(course_tts.urllib.request, 'urlopen', side_effect=err) as call:
            with self.assertRaisesRegex(RuntimeError, r'failed \(401\)') as caught:
                course_tts._request('POST', '/text-to-speech/voice', {'text': 'hello'})
        self.assertEqual(call.call_count, 1)
        self.assertNotIn('never-log-this', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
