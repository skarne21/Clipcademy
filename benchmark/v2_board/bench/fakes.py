"""Deterministic stand-ins for the paid providers (Gemini, ElevenLabs, renderer) and synthetic upload files.

Every adapter uses the same FakeProvider, so a case's `provider_script` means the same thing for every system under
test. No network, no keys, no spend.

provider_script (all keys optional):
  {"gemini": {"<task glob>": ["http_429", "ok", ...]},     # outcomes consumed per concrete task, then "ok"
   "tts":    {"<task glob>": [...]},
   "render": {"<task glob>": [...]},
   "keys":   {"GEMINI_API_KEY": true, "ELEVENLABS_API_KEY": true},
   "pricing_usd": {"gemini": 0.06, "tts": 0.08, "render": 0.01},
   "content_revision": 1,
   "breakdown_extra_fields": {...},                        # injected into the outline reply (prompt-injection case)
   "interrupt_after_calls": N}                             # simulate a process crash after N provider calls

Task names: "breakdown", "questions:<objective_id>", "storyboard:<objective_id>/<variant_id>",
"tts:<objective_id>/<variant_id>", "render:<objective_id>/<variant_id>".
"""
import copy
import fnmatch
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent / 'fixtures'
BIO = FIXTURES / 'bio201'

OUTCOMES = {'ok', 'http_429', 'http_408', 'http_500', 'http_502', 'http_503', 'http_504', 'timeout', 'http_401',
            'http_403', 'http_400', 'quota_exhausted', 'unsafe', 'schema_invalid', 'fail'}
RETRYABLE = {'http_429', 'http_408', 'http_500', 'http_502', 'http_503', 'http_504', 'timeout'}
DEFAULT_PRICING = {'gemini': 0.06, 'tts': 0.08, 'render': 0.01}
# A realistic raw provider error body. It must never reach a teacher or student response (spec 3.4).
RAW_PROVIDER_BODY = ('{"error": {"code": %d, "message": "Resource has been exhausted (e.g. check quota). '
                     'quota_project=clipcademy-prod-4471 key=AIzaSyFAKE-bench-key", "status": "%s"}}')


class Interrupted(BaseException):
    """Raised (or blocked on) when interrupt_after_calls is reached: the process 'dies' here."""


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def outline(revision=1):
    data = load_json(BIO / 'outline.json')
    data.pop('_comment', None)
    if revision >= 2:
        rev = load_json(BIO / 'revision2.json')
        for obj in data['objectives']:
            for clip in obj['clips']:
                key = f"{obj['objective_id']}/{clip['variant_id']}"
                clip['teaching_goal'] = rev['teaching_goals'].get(key, clip['teaching_goal'])
    return data


def question_reply(objective_id, revision=1):
    data = copy.deepcopy(load_json(BIO / 'questions.json')[objective_id])
    if revision >= 2:
        rev = load_json(BIO / 'revision2.json')['question_prompts']
        for q in data['questions'] + data['due_questions']:
            q['prompt'] = rev.get(f"{objective_id}/{q['local_id']}", q['prompt'])
    return data


def storyboard_reply(objective, plan):
    """A schema-valid one-scene storyboard for a planned clip, written from its teaching goal."""
    goal = plan['teaching_goal']
    ending = {'intro': 'What happens next? Swipe.', 'last_intro': "Let's see what you remember.",
              'followup': 'Now try the question again.'}[plan['kind']]
    return {'variant_id': plan['variant_id'], 'kind': plan['kind'], 'format': 'vertical', 'teaching_goal': goal,
            'source_refs': list(plan.get('source_refs') or []),
            'scenes': [{'template': 'myth_fact' if plan['kind'] == 'followup' else 'steps',
                        'title': objective['label'][:40],
                        'narration': f"Here is the key idea from your notes. {goal} {ending}",
                        'props': {}, 'beats': [{'on': '^', 'do': ['pose:think']}]}]}


class FakeProvider:
    def __init__(self, script=None):
        self.script = copy.deepcopy(script or {})
        self.revision = int(self.script.get('content_revision', 1))
        self.pricing = {**DEFAULT_PRICING, **(self.script.get('pricing_usd') or {})}
        self.keys = {'GEMINI_API_KEY': True, 'ELEVENLABS_API_KEY': True, **(self.script.get('keys') or {})}
        self.interrupt_after = self.script.get('interrupt_after_calls')
        self.queues = {}
        self.calls = []          # [{"service", "task", "outcome"}]
        self.interrupted = False

    def _queue(self, service, task):
        key = (service, task)
        if key not in self.queues:
            rules = self.script.get(service) or {}
            match = next((p for p in rules if fnmatch.fnmatchcase(task, p)), None)
            self.queues[key] = list(rules[match]) if match else []
        return self.queues[key]

    def next(self, service, task):
        """Record one paid call and return its outcome string."""
        if self.interrupt_after is not None and len(self.calls) >= self.interrupt_after:
            self.interrupted = True
            raise Interrupted(f'process killed before {service} {task}')
        q = self._queue(service, task)
        outcome = q.pop(0) if q else 'ok'
        if outcome not in OUTCOMES:
            raise ValueError(f'unknown provider outcome {outcome!r}')
        self.calls.append({'service': service, 'task': task, 'outcome': outcome})
        return outcome

    def count(self, service=None, task_glob='*'):
        return sum(1 for c in self.calls if (service is None or c['service'] == service)
                   and fnmatch.fnmatchcase(c['task'], task_glob))

    def spent_usd(self):
        return round(sum(self.pricing[c['service']] for c in self.calls), 4)

    # replies for an "ok" outcome
    def reply(self, task):
        if task == 'breakdown':
            data = outline(self.revision)
            data.update(self.script.get('breakdown_extra_fields') or {})
            return data
        if task.startswith('questions:'):
            return question_reply(task.split(':', 1)[1], self.revision)
        raise KeyError(task)

    @staticmethod
    def garbage():
        return {'objectives': 'not-a-list', 'unexpected': True}


# ---------- synthetic upload files ----------

def _pdf(pages_text, encrypted=False, truncated=False):
    """A small, structurally valid PDF with one text page per entry (good enough for limit/encryption checks)."""
    objs = ['<< /Type /Catalog /Pages 2 0 R >>']
    kids = ' '.join(f'{3 + 2 * i} 0 R' for i in range(len(pages_text)))
    objs.append(f'<< /Type /Pages /Kids [{kids}] /Count {len(pages_text)} >>')
    for i, text in enumerate(pages_text):
        safe = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
        stream = f'BT /F1 10 Tf 40 760 Td ({safe[:2000]}) Tj ET'
        objs.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R >>')
        objs.append(f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream')
    out = '%PDF-1.7\n'
    for n, body in enumerate(objs, 1):
        out += f'{n} 0 obj\n{body}\nendobj\n'
    trailer = '<< /Root 1 0 R' + (' /Encrypt << /Filter /Standard /V 2 /R 3 >>' if encrypted else '') + ' >>'
    out += f'trailer\n{trailer}\n'
    if not truncated:
        out += '%%EOF\n'
    return out.encode('latin-1', 'replace')


def make_upload(spec):
    """bytes for an upload `content` spec from a case file."""
    if 'fixture' in spec:
        return (FIXTURES / spec['fixture']).read_bytes()
    if 'text' in spec:
        return spec['text'].encode('utf-8')
    if 'hex' in spec:
        return bytes.fromhex(spec['hex'])
    synth = spec.get('synthetic')
    if synth == 'pdf_from_fixture':
        text = (FIXTURES / spec['source']).read_text(encoding='utf-8')
        pages = [p for p in text.split('## ') if p.strip()]
        return _pdf(pages)
    if synth == 'pdf_encrypted':
        return _pdf(['Lecture 20 notes'], encrypted=True)
    if synth == 'pdf_truncated':
        return _pdf(['Lecture 20 notes'], truncated=True)
    if synth == 'pdf_pages':
        return _pdf([f'Page {i + 1}' for i in range(spec['pages'])])
    if synth == 'bytes':
        return (b'%PDF-1.7\n' + b'0' * max(0, spec['size'] - 16) + b'\n%%EOF\n')[:spec['size']]
    raise ValueError(f'unknown upload content spec {spec!r}')
