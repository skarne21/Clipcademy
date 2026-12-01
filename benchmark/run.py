"""Deterministic, isolated end-to-end benchmark for the course platform on the v2 pilot contract.

The cases follow planning/V2_PILOT_API_CONTRACT.md: a generated course goes live only after a named teacher approves the
draft with If-Match on its manifest hash, students answer through a session (X-Session-Token, pinned version_id,
expected_revision, confidence), and unsafe upload names are refused rather than rewritten. Case IDs are unchanged
from the beta suite so results stay comparable.

Run from the repository root: python benchmark/run.py --output benchmark/results.json
No provider keys, network, browser, or paid calls are used. Each case gets a fresh
SQLite database and course directory. The fake pipeline writes real script/media
artifacts and uses the same teacher, worker, student, grading and media routes.
"""
import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'learning'), str(ROOT / 'video' / 'course')]

import course_worker  # noqa: E402
import courses  # noqa: E402
import fixtures  # noqa: E402
from test_courses import FakePipeline, call  # noqa: E402
from test_course_loop import LoopPipeline  # noqa: E402
from test_questions import with_misconceptions  # noqa: E402

TOKEN = 'benchmark-teacher-secret'
AUTH = {'Authorization': f'Bearer {TOKEN}'}
CASES = []


def case(domain, critical=False):
    def register(fn):
        CASES.append((fn.__name__, domain, critical, fn))
        return fn
    return register


class Harness:
    def __init__(self, mode='basic', fail=None):
        self.root = Path(tempfile.mkdtemp(prefix='clipcademy-benchmark-'))
        self.pipeline = (LoopPipeline() if mode == 'loop' else FakePipeline(fail=fail))
        self.store = courses.CourseStore(self.root / 'courses.db')
        self.worker = course_worker.Worker(self.store, self.root, self.pipeline, autostart=False)
        self.app = courses.make_courses_app(self.store, self.root, TOKEN, self.worker, allow_legacy_bearer=True)
        self.trace = []
        self.checks = []
        self.course = None
        self.session = None
        self.revision = 0

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def request(self, method, path, body=None, headers=None, raw=None, length=None):
        status, response_headers, result = call(self.app, method, path, body, headers, raw, length)
        supplied = {'method': method, 'path': path, 'headers': headers or {}}
        if body is not None:
            supplied['body'] = body
        if raw is not None:
            supplied['raw_utf8'] = raw.decode('utf-8', errors='replace') if len(raw) < 4096 else f'<{len(raw)} bytes>'
        if length is not None:
            supplied['content_length'] = length
        observed = result if isinstance(result, (dict, list)) else f'<{len(result)} bytes>'
        self.trace.append({'input': supplied, 'observed': {'status': status, 'body': observed}})
        return status, response_headers, result

    def expect(self, label, actual, expected):
        self.checks.append({'check': label, 'expected': expected, 'actual': actual, 'pass': actual == expected})
        if actual != expected:
            raise AssertionError(f'{label}: expected {expected!r}, got {actual!r}')

    def truth(self, label, value):
        self.expect(label, bool(value), True)

    def create(self, title='Intro Economics: Supply and Demand'):
        status, _, body = self.request('POST', '/teacher/courses', {'title': title}, AUTH)
        self.expect('create status', status, 201)
        self.course = body
        return body

    def upload(self, name='lecture-3.txt', content=fixtures.MATERIAL_TEXT.encode()):
        return self.request('PUT', f"/teacher/courses/{self.course['course_id']}/materials/{name}",
                            headers=AUTH, raw=content)

    def generate(self):
        path = f"/teacher/courses/{self.course['course_id']}/generate"
        status, _, job = self.request('POST', path, {}, AUTH)
        self.expect('queued status', status, 202)
        self.worker.run_next()
        return job

    def publish(self):
        """v2: a named teacher approves the private draft, bound to the manifest hash they reviewed."""
        draft = self.view()['draft']
        status, _, body = self.request('POST', f"/teacher/courses/{self.course['course_id']}/publish",
                                       {'reviewer': 'Benchmark Teacher',
                                        'checks': {'clips': True, 'questions': True, 'sources': True}},
                                       {**AUTH, 'If-Match': draft['manifest_hash']})
        self.expect('publish status', status, 200)
        return body

    def ready(self):
        self.create()
        self.expect('upload status', self.upload()[0], 201)
        self.generate()
        self.expect('job done', self.view()['job']['status'], 'done')
        self.publish()

    def view(self):
        return self.request('GET', f"/teacher/courses/{self.course['course_id']}", headers=AUTH)[2]

    def student(self):
        return self.request('GET', f"/courses/{self.course['join_code']}")[2]

    def join(self):
        status, _, session = self.request('POST', f"/courses/{self.course['join_code']}/sessions", {})
        self.expect('session status', status, 201)
        self.session = session
        return session

    def qid(self, tail='q1'):
        return f"{self.course['course_id']}-price_changes-{tail}"

    def answer(self, tail, choice, attempt_id=None, revision=None):
        """v2 attempt: the server holds the state; the client sends its session, pinned version and revision."""
        session = self.session or self.join()
        body = {'attempt_id': attempt_id or str(uuid.uuid4()), 'objective_id': 'price_changes',
                'question_id': self.qid(tail), 'selected_choice_id': choice, 'confidence': 'unsure',
                'session_id': session['session_id'], 'version': session['version'],
                'version_id': session['version_id'],
                'expected_revision': self.revision if revision is None else revision}
        status, _, result = self.request('POST', f"/courses/{self.course['join_code']}/attempts", body,
                                         {'X-Session-Token': session['session_token']})
        if status == 200:
            self.revision = result['revision']
        return status, result, body


@case('teacher_auth', True)
def teacher_list_requires_password(h):
    h.expect('anonymous status', h.request('GET', '/teacher/courses')[0], 401)
    h.expect('no courses created', len(h.store.courses()), 0)


@case('teacher_auth', True)
def wrong_teacher_password(h):
    h.expect('bad token status', h.request('POST', '/teacher/courses', {'title': 'Intro Economics'},
                                           {'Authorization': 'Bearer wrong-password'})[0], 401)
    h.expect('no courses created', len(h.store.courses()), 0)


@case('teacher_workflow')
def create_and_list_course(h):
    c = h.create('Intro Economics: Supply and Demand')
    h.truth('six character join code', len(c['join_code']) == 6)
    h.expect('listed title', h.request('GET', '/teacher/courses', headers=AUTH)[2]['courses'][0]['title'],
             'Intro Economics: Supply and Demand')


@case('upload', True)
def upload_supported_lecture(h):
    h.create()
    status, _, body = h.upload()
    h.expect('upload status', status, 201)
    h.expect('stored content', (h.root / 'courses' / h.course['course_id'] / 'uploads' / body['name']).read_bytes(),
             fixtures.MATERIAL_TEXT.encode())


@case('upload', True)
def reject_unsupported_slides(h):
    h.create()
    h.expect('pptx status', h.upload('lecture-3.pptx', b'PK\x03\x04slides')[0], 400)
    h.expect('no material stored', len(h.store.materials(h.course['course_id'])), 0)


@case('upload', True)
def reject_oversized_upload(h):
    h.create()
    path = f"/teacher/courses/{h.course['course_id']}/materials/lecture-3.pdf"
    h.expect('oversize status', h.request('PUT', path, headers=AUTH, raw=b'x',
                                        length=courses.MAX_UPLOAD + 1)[0], 413)
    h.expect('no material stored', len(h.store.materials(h.course['course_id'])), 0)


@case('upload')
def reject_empty_notes(h):
    h.create()
    h.expect('empty status', h.upload('lecture-3.md', b'')[0], 400)


@case('upload', True)
def sanitize_upload_filename(h):
    # v2 (A3): a name with a path is refused outright, and accepted files get a server-generated name.
    h.create()
    status, _, body = h.upload('..%2F..%2Flecture-3.txt')
    h.expect('path upload status', status, 400)
    h.expect('path upload code', body['error'].get('code'), 'UNSAFE_FILENAME')
    h.expect('no escaped file', (h.root / 'lecture-3.txt').exists(), False)
    status, _, body = h.upload()
    h.expect('plain upload status', status, 201)
    h.truth('server-generated name', body['name'].startswith('source_') and body['name'].endswith('.txt'))


@case('generation')
def generation_requires_material(h):
    h.create()
    h.expect('no material status', h.request('POST', f"/teacher/courses/{h.course['course_id']}/generate",
                                              {}, AUTH)[0], 400)


@case('generation', True)
def only_one_queued_job(h):
    h.create()
    h.upload()
    path = f"/teacher/courses/{h.course['course_id']}/generate"
    h.expect('first queue', h.request('POST', path, {}, AUTH)[0], 202)
    h.expect('second queue', h.request('POST', path, {}, AUTH)[0], 409)
    h.expect('pipeline not yet called', h.pipeline.runs, 0)


@case('generation', True)
def failed_pipeline_is_terminal(h):
    from gemini import MissingKey
    h.pipeline.fail = MissingKey('GEMINI_API_KEY is not set.')
    h.create()
    h.upload()
    h.generate()
    job = h.view()['job']
    h.expect('failed status', job['status'], 'failed')
    # v2 (A3): the teacher sees a safe message, never the provider's exception text.
    h.truth('safe reason visible', 'generation service request failed' in job['message'])
    h.expect('provider text hidden', 'GEMINI_API_KEY' in job['message'], False)
    h.expect('class not live', h.request('GET', f"/courses/{h.course['join_code']}")[0], 409)


@case('generation', True)
def generated_course_is_live(h):
    # v2: the generated draft is private until approved; after approval it is the live class.
    h.create()
    h.upload()
    h.generate()
    h.expect('private before approval', h.request('GET', f"/courses/{h.course['join_code']}")[0], 409)
    h.publish()
    view = h.view()
    h.expect('clip count', len(view['clips']), 2)
    h.expect('question count', len(view['questions']), 1)
    h.expect('job report', [view['job']['report']['clips'], view['job']['report']['questions']], [2, 1])


@case('generation')
def teacher_sees_source_breakdown(h):
    h.ready()
    obj = h.view()['topics'][0]
    h.expect('source reference', obj['excerpts'][0]['ref'], 'econ101-lecture3-p1')
    h.expect('teaching goals', [c['teaching_goal'] for c in obj['clips']],
             ['When demand beats supply, prices go up.', 'When supply beats demand, prices go down.'])


@case('student_view', True)
def student_answer_key_is_hidden(h):
    h.ready()
    question = h.student()['objectives'][0]['questions'][0]
    h.expect('prompt', question['prompt'], 'What happens to the price when demand rises?')
    h.expect('answer key absent', 'correct_choice_id' in question, False)
    h.expect('feedback absent', 'feedback' in question, False)
    h.expect('teacher sees key', h.view()['questions'][0]['correct_choice_id'], 'A')


@case('student_view')
def unknown_class_code(h):
    h.expect('unknown code status', h.request('GET', '/courses/ZZZZZZ')[0], 404)


@case('media', True)
def published_video_is_retrievable(h):
    h.ready()
    url = h.student()['objectives'][0]['clips'][0]['video_url']
    status, headers, data = h.request('GET', url)
    h.expect('full media status', status, 200)
    h.expect('media type', headers['Content-Type'], 'video/mp4')
    h.expect('media signature', data[:12], b'\x00\x00\x00\x18ftypmp42')


@case('media', True)
def published_video_supports_ranges(h):
    h.ready()
    url = h.student()['objectives'][0]['clips'][0]['video_url']
    status, _, data = h.request('GET', url, headers={'Range': 'bytes=0-9'})
    h.expect('range status', status, 206)
    h.expect('range bytes', data, b'\x00\x00\x00\x18ftypmp')


@case('media', True)
def arbitrary_media_is_denied(h):
    h.ready()
    for path in ('/course-media/../courses.db',
                 f"/course-media/{h.course['course_id']}/not-a-clip.mp4"):
        h.expect(f'denied {path}', h.request('GET', path)[0], 404)


@case('teacher_workflow', True)
def deleting_clip_removes_media(h):
    h.ready()
    clip = h.view()['clips'][0]
    h.expect('delete status', h.request('DELETE', f"/teacher/courses/{h.course['course_id']}/clips/{clip['clip_id']}",
                                         headers=AUTH)[0], 200)
    h.expect('media denied after delete', h.request('GET', clip['video_url'])[0], 404)
    h.expect('one clip remains', len(h.student()['objectives'][0]['clips']), 1)


@case('teacher_workflow')
def deleting_question_removes_student_item(h):
    h.ready()
    qid = h.view()['questions'][0]['question_id']
    h.expect('delete status', h.request('DELETE', f"/teacher/courses/{h.course['course_id']}/questions/{qid}",
                                         headers=AUTH)[0], 200)
    h.expect('student question count', len(h.student()['objectives'][0]['questions']), 0)


@case('grading', True)
def correct_answers_complete_objective(h):
    h.ready()
    h.expect('first correct action', h.answer('q1', 'A')[1]['action'], 'continue_questions')
    h.expect('second correct action', h.answer('q2', 'B')[1]['action'], 'complete')


@case('grading', True)
def wrong_answer_selects_v1_and_fresh_retry(h):
    h.ready()
    status, result, _ = h.answer('q1', 'B')
    h.expect('attempt status', status, 200)
    h.expect('wrong answer action', result['action'], 'review_again')
    h.expect('v1 clip', result['next_video_request']['variant_id'], 'demand_down_followup')
    h.expect('fresh retry', result['next_question_id'], h.qid('demand_down-r1'))
    h.expect('misconception feedback', result['feedback'],
             'Prices fall when supply rises, not when demand rises.')
    retry = h.student()['objectives'][0]['retries'][h.qid('demand_down-r1')]
    h.expect('retry prompt', retry['prompt'], 'Buyers double and supply stays put. The price?')
    h.expect('retry answer hidden', 'correct_choice_id' in retry, False)


@case('grading', True)
def second_miss_selects_v2_and_new_retry(h):
    h.ready()
    h.answer('q1', 'B')
    result = h.answer('demand_down-r1', 'B')[1]
    h.expect('v2 clip', result['next_video_request']['variant_id'], 'demand_down_followup_2')
    h.expect('second fresh retry', result['next_question_id'], h.qid('demand_down-r2'))


@case('grading', True)
def two_failed_cycles_need_review(h):
    h.ready()
    h.answer('q1', 'B')
    h.answer('demand_down-r1', 'B')
    result = h.answer('demand_down-r2', 'B')[1]
    h.expect('terminal action', result['action'], 'needs_review')
    h.expect('key points', result['review_points'],
             ['When demand beats supply, prices go up.', 'When supply beats demand, prices go down.'])


@case('grading', True)
def invalid_and_replayed_attempts(h):
    h.ready()
    h.expect('out of order', h.answer('q2', 'A')[0], 409)
    h.expect('unknown choice', h.answer('q1', 'Z')[0], 400)
    attempt_id = str(uuid.uuid4())
    first = h.answer('q1', 'B', attempt_id=attempt_id)[1]
    replay = h.answer('q1', 'B', attempt_id=attempt_id, revision=0)[1]
    h.expect('idempotent result', replay, first)
    h.expect('stale revision', h.answer('demand_down-r1', 'A', revision=0)[1]['error']['code'], 'STATE_CONFLICT')


def run_one(name, domain, critical, fn):
    h = Harness('loop' if domain == 'grading' else 'basic')
    start = time.perf_counter()
    failure = None
    try:
        fn(h)
    except Exception as err:
        failure = f'{type(err).__name__}: {err}'
    finally:
        duration = round((time.perf_counter() - start) * 1000, 2)
        result = {'id': name, 'domain': domain, 'critical': critical,
                  'status': 'fail' if failure else 'pass', 'duration_ms': duration,
                  'checks': h.checks, 'requests': h.trace, 'fake_pipeline_runs': h.pipeline.runs,
                  'failure': failure}
        h.close()
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, help='Write full JSON evidence, including inputs, outputs and checks')
    args = parser.parse_args()
    results = [run_one(*entry) for entry in CASES]
    total = len(results)
    assert total == 25, f'expected 25 cases, found {total}'
    passed = sum(r['status'] == 'pass' for r in results)
    domains = {d: {'passed': sum(r['status'] == 'pass' for r in results if r['domain'] == d),
                   'total': sum(r['domain'] == d for r in results)} for d in sorted({r['domain'] for r in results})}
    summary = {'suite': 'course_platform_e2e_v2', 'scope': 'course platform on the v2 pilot contract, deterministic local fakes',
               'environment': {'python': platform.python_version(), 'system': platform.platform(),
                               'commit': os.environ.get('GITHUB_SHA', 'local')},
               'fixture_inputs': {'lecture_utf8': fixtures.MATERIAL_TEXT,
                                  'topic_breakdown': fixtures.breakdown_with_misconceptions(),
                                  'intro_clip_scripts': [fixtures.CLIP, fixtures.last_intro_clip()],
                                  'followup_clip_scripts': fixtures.followup_clips(),
                                  'loop_questions_provider_reply': with_misconceptions()},
               'metrics': {'passed': passed, 'failed': total - passed, 'skipped': 0,
                           'pass_rate': round(passed / total, 4),
                           'critical_failures': sum(r['critical'] and r['status'] != 'pass' for r in results),
                           'assertions': sum(len(r['checks']) for r in results),
                           'fake_pipeline_runs': sum(r['fake_pipeline_runs'] for r in results),
                           'provider_calls': 0, 'voice_calls': 0, 'estimated_provider_spend_usd': 0,
                           'domains': domains, 'runtime_ms': round(sum(r['duration_ms'] for r in results), 2)},
               'cases': results}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, indent=2, default=lambda v: v.decode('latin1') if isinstance(v, bytes) else str(v)), encoding='utf-8')
    for r in results:
        print(f"{r['status'].upper():4} {r['id']} ({r['duration_ms']} ms)" + (f" — {r['failure']}" if r['failure'] else ''))
    print(json.dumps(summary['metrics'], indent=2))
    return 0 if passed == total else 1


if __name__ == '__main__':
    raise SystemExit(main())
