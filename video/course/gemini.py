"""A small Gemini client (US-25, US-26): send text or PDF parts, get JSON back. Standard library only.

The key is read from GEMINI_API_KEY in the environment or video/.env (git-ignored), and is sent in the
x-goog-api-key header, never in the URL, so it can't leak into logs. The model is GEMINI_MODEL if set.
"""
import base64
import json
import logging
import os
import random
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV_FILE = HERE.parent / '.env'
API = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
PILOT_MODEL = 'gemini-3.8-flash'  # Stable model pin for the pilot; change only with a recorded evaluation.
DEFAULT_MODEL = PILOT_MODEL
PROVIDER_TIMEOUT_SECONDS = 90
MAX_INLINE_BYTES = 18 * 1024 * 1024  # inline request data must stay under Gemini's ~20 MB request limit
LOG = logging.getLogger(__name__)


class ProviderError(RuntimeError):
    def __init__(self, status, detail='', retry_after=None):
        self.status, self.detail, self.retry_after = status, detail, retry_after
        super().__init__(f'Gemini request failed with HTTP {status}')


class CallBudgetExceeded(RuntimeError):
    pass


class JobDeadlineExceeded(RuntimeError):
    pass


class MissingKey(RuntimeError):
    pass


def load_key(env=None, env_file=ENV_FILE):
    env = os.environ if env is None else env
    if env.get('GEMINI_API_KEY'):
        return env['GEMINI_API_KEY'].strip()
    if Path(env_file).is_file():
        for line in Path(env_file).read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if line.startswith('export '):
                line = line[7:].strip()
            if not line.startswith('GEMINI_API_KEY') or '=' not in line:
                continue
            name, value = (x.strip() for x in line.split('=', 1))
            if name != 'GEMINI_API_KEY':
                continue
            if value[:1] in ('"', "'") and value[-1:] == value[:1]:
                value = value[1:-1]
            else:
                value = value.split(' #', 1)[0].strip()
            if value:
                return value
    raise MissingKey('GEMINI_API_KEY is not set. Add GEMINI_API_KEY=... to video/.env (git-ignored) or the environment. '
                     'Get a key at https://aistudio.google.com/apikey.')


def text_part(text):
    return {'text': text}


def file_part(path):
    """A PDF as inline file data, or a text/markdown file as text."""
    path = Path(path)
    data = path.read_bytes()
    if path.suffix.lower() == '.pdf':
        if len(data) > MAX_INLINE_BYTES:
            raise ValueError(f'{path.name} is {len(data) // 1_000_000} MB; split it into files under 18 MB')
        return {'inline_data': {'mime_type': 'application/pdf', 'data': base64.b64encode(data).decode('ascii')}}
    return {'text': data.decode('utf-8')}


def _urllib_transport(url, headers, body, timeout=PROVIDER_TIMEOUT_SECONDS):
    request = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as err:
        detail = err.read().decode('utf-8', 'replace')[:500]
        raise ProviderError(err.code, detail, err.headers.get('Retry-After')) from None


def parse_json(text):
    text = text.strip()
    fenced = re.match(r'^```(?:json)?\s*(.*?)\s*```$', text, re.S)
    return json.loads(fenced.group(1) if fenced else text)


class Gemini:
    def __init__(self, key, model=None, transport=None, max_calls=100, sleep=None, job_id=None, deadline=None):
        self.key = key
        self.model = model or os.environ.get('GEMINI_MODEL') or DEFAULT_MODEL
        if not isinstance(self.model, str) or not re.fullmatch(r'gemini-[a-z0-9.]+(?:-[a-z0-9.]+)*', self.model) \
                or any(marker in self.model for marker in ('latest', 'preview', 'experimental', 'exp')):
            raise ValueError('GEMINI_MODEL must be an exact stable model ID')
        self.transport = transport or _urllib_transport
        self.max_calls, self.sleep, self.job_id = max_calls, sleep or time.sleep, job_id
        self.calls, self.lock = 0, threading.Lock()
        self.provider_slots = threading.BoundedSemaphore(2)
        self.input_tokens = 0
        self.output_tokens = 0
        self.deadline = deadline

    def generate_json(self, parts, system=None, temperature=0.4):
        # The 4096 maxOutputTokens cap is removed for now: the model's thinking tokens count against it, and a topic
        # breakdown of a 777 KB PDF stopped at MAX_TOKENS (2,359 thinking + 1,733 reply), cutting the JSON off.
        # Without it the model's own output limit applies, so course_worker's per-call cost estimate (4096 output
        # tokens) is no longer an upper bound. Put a larger, per-request cap back with a matching estimate.
        body = {'contents': [{'role': 'user', 'parts': parts}],
                'generationConfig': {'responseMimeType': 'application/json', 'temperature': temperature}}
        if system:
            body['systemInstruction'] = {'parts': [{'text': system}]}
        payload = json.dumps(body).encode('utf-8')
        for attempt in range(2):
            if self.deadline is not None and time.monotonic() >= self.deadline:
                raise JobDeadlineExceeded('generation job exceeded its 30 minute deadline')
            with self.lock:
                if self.calls >= self.max_calls:
                    raise CallBudgetExceeded('Gemini call limit reached for this job')
                self.calls += 1
                call_number = self.calls
            try:
                with self.provider_slots:
                    if self.deadline is not None and time.monotonic() >= self.deadline:
                        raise JobDeadlineExceeded('generation job exceeded its 30 minute deadline')
                    reply = self.transport(API.format(model=self.model),
                                           {'Content-Type': 'application/json', 'x-goog-api-key': self.key}, payload)
                LOG.info('gemini_call job=%s call=%s result=ok', self.job_id or '-', call_number)
                break
            except ProviderError as err:
                LOG.warning('gemini_call job=%s call=%s result=http_%s', self.job_id or '-', call_number, err.status)
                if err.status not in {408, 429, 500, 502, 503, 504} or attempt == 1:
                    raise
                if err.retry_after:
                    try:
                        wait = float(err.retry_after)
                    except ValueError:
                        wait = 2
                    if wait > 30:
                        raise
                    wait = min(30, wait)
                else:
                    wait = 2
                self.sleep(wait + random.uniform(0, 1))
            except (TimeoutError, socket.timeout, urllib.error.URLError):
                LOG.warning('gemini_call job=%s call=%s result=network_timeout', self.job_id or '-', call_number)
                if attempt == 1:
                    raise
                self.sleep(2 + random.uniform(0, 1))
        try:
            text = ''.join(p.get('text', '') for p in reply['candidates'][0]['content']['parts'])
        except (KeyError, IndexError, TypeError):
            raise RuntimeError('Gemini returned no usable content') from None
        usage = reply.get('usageMetadata', {})
        self.input_tokens += int(usage.get('promptTokenCount') or 0)
        self.output_tokens += int(usage.get('candidatesTokenCount') or 0)
        return parse_json(text)
