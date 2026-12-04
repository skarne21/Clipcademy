"""Isolated, bounded ElevenLabs client for generated courses.

The legacy biology renderer has a fingerprinted TTS implementation. Course-only retry and usage
tracking live here so course hardening does not invalidate its 35 published assets.
"""
import base64
import hashlib
import importlib.util
import json
import random
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIDEO = HERE.parent
API = 'https://api.elevenlabs.io/v1'
REQUEST_TIMEOUT_SECONDS = 90
CACHE = VIDEO / '.cache' / 'course-tts'
_calls = 0
_characters = 0

_spec = importlib.util.spec_from_file_location('clipcademy_legacy_tts_for_key', VIDEO / 'tts.py')
_legacy_tts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_legacy_tts)


def reset_metrics():
    global _calls, _characters
    _calls = _characters = 0


def usage_metrics():
    return {'provider_calls': _calls, 'characters': _characters}


def _api_key():
    return _legacy_tts.api_key()


def _request(method, path, body=None, query=''):
    global _calls, _characters
    key = _api_key()
    if not key:
        raise RuntimeError('voice provider key missing')
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f'{API}{path}{query}', data=data, method=method,
                                 headers={'xi-api-key': key, 'Content-Type': 'application/json',
                                          'Accept': 'application/json', 'User-Agent': 'clipcademy-renderer'})
    for attempt in range(2):
        _calls += 1
        _characters += len(body.get('text', '')) if isinstance(body, dict) else 0
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as err:
            if err.code not in {408, 429, 500, 502, 503, 504} or attempt:
                raise RuntimeError(f'voice provider request failed ({err.code})') from None
            retry_after = err.headers.get('Retry-After')
            try:
                delay = float(retry_after) if retry_after else 2.0
            except (TypeError, ValueError):
                delay = 2.0
            if delay < 0 or delay > 30:
                raise RuntimeError('voice provider retry window exceeds the job limit') from None
            time.sleep(delay + random.uniform(0, 1))
        except (TimeoutError, socket.timeout, urllib.error.URLError):
            if attempt:
                raise RuntimeError('voice provider request timed out') from None
            time.sleep(2 + random.uniform(0, 1))


def synthesize(text, cfg):
    if not cfg.get('voice_id'):
        raise RuntimeError('voice configuration missing')
    fmt = cfg.get('output_format', 'pcm_24000')
    rate = int(fmt.split('_')[1])
    body = {'text': text, 'model_id': cfg['model'],
            'voice_settings': {'stability': cfg['stability'], 'similarity_boost': cfg['similarity_boost'],
                               'style': cfg['style'], 'speed': cfg['speed'], 'use_speaker_boost': True}}
    key = hashlib.sha256(json.dumps([body, cfg['voice_id'], fmt], sort_keys=True).encode()).hexdigest()[:24]
    meta, audio = CACHE / f'{key}.json', CACHE / f'{key}.pcm'
    if meta.exists() and audio.exists():
        alignment, pcm = json.loads(meta.read_text(encoding='utf-8')), audio.read_bytes()
    else:
        result = _request('POST', f'/text-to-speech/{cfg["voice_id"]}/with-timestamps', body,
                          f'?output_format={fmt}')
        pcm, alignment = base64.b64decode(result['audio_base64']), result['alignment']
        CACHE.mkdir(parents=True, exist_ok=True)
        audio.write_bytes(pcm)
        meta.write_text(json.dumps(alignment), encoding='utf-8')
    return pcm, rate, _legacy_tts.word_times(text, alignment, len(pcm) / 2 / rate)
