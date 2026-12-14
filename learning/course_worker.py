"""Background worker for the course platform (US-31): turns uploaded notes into clips and questions.

A generate request only queues a job; this worker thread runs it, one job at a time:
Gemini clip scripts (video/course/generate.py) → Gemini quiz questions (video/course/questions.py)
→ one ElevenLabs + Remotion render per clip (video/course/render_course.py). Progress and errors are
written to the job row, so the teacher page can show them. A failing job never crashes the server.
"""
import json
import hashlib
import logging
import math
import os
import shutil
import sys
import threading
import time
import traceback
import uuid
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
COURSE_CODE = HERE.parent / 'video' / 'course'
sys.path.insert(0, str(COURSE_CODE))

from courses import now  # noqa: E402

LOG = logging.getLogger(__name__)
PRICING_SNAPSHOT_DATE = '2026-11-30'
PRICING_VALID_THROUGH = '2026-12-31'


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


class RealPipeline:
    """Gemini + ElevenLabs + Remotion. The keys come from the environment or video/.env."""

    def __init__(self, env=None, env_file=None):
        self.env, self.env_file = env, env_file
        self._client = None
        self.job_id = None
        self.deadline = None
        self.metadata = {}
        self.tts_reserved_characters = 0

    def start_job(self, job_id, metadata_json=None):
        self.job_id = job_id
        self.metadata = json.loads(metadata_json or '{}')
        self.deadline = __import__('time').monotonic() + min(1800, int(self.metadata.get('deadline_seconds', 1800)))
        self._client = None  # A fresh provider budget for every queued course job.
        self.tts_reserved_characters = 0
        import course_tts
        course_tts.reset_metrics()

    def generation_budget(self, materials, objective_limit, voice_engine):
        env = self.env if self.env is not None else os.environ
        if len(materials) > 2 or any(not path.is_file() for path in materials):
            raise RuntimeError('source file limit exceeded')
        raw_bytes = sum(path.stat().st_size for path in materials)
        if raw_bytes > 24 * 1024 * 1024:
            raise RuntimeError('source bytes exceed the pilot limit')
        input_tokens = 0
        for path in materials:
            content = path.read_bytes()
            if path.suffix.lower() == '.pdf':
                pages = len(__import__('re').findall(rb'/Type\s*/Page\b', content))
                if not 1 <= pages <= 100:
                    raise RuntimeError('PDF page limit exceeded')
                input_tokens += pages * 5000
            else:
                input_tokens += math.ceil(len(content.decode('utf-8')) / 3)

        clips_per_objective = 9
        max_clips = objective_limit * clips_per_objective
        # A successful transient retry may still be followed by one schema repair: two
        # attempts for the breakdown, then up to three calls per clip/question pool.
        provider_calls = 2 + max_clips * 3 + objective_limit * 3
        estimated_input_tokens = input_tokens + (provider_calls - 1) * 2048
        # Assumes 4096 output tokens per call. Gemini requests no longer send maxOutputTokens (see video/course/gemini.py),
        # so this is an estimate, not a ceiling, until a per-request cap is added back.
        estimated_output_tokens = provider_calls * 4096
        input_rate = float(env.get('CLIPCADEMY_GEMINI_INPUT_USD_PER_MILLION', '0.75'))
        output_rate = float(env.get('CLIPCADEMY_GEMINI_OUTPUT_USD_PER_MILLION', '3.75'))
        voice_rate = float(env.get('CLIPCADEMY_TTS_USD_PER_1000_CHARS', '0.10'))
        rate_keys = ('CLIPCADEMY_GEMINI_INPUT_USD_PER_MILLION', 'CLIPCADEMY_GEMINI_OUTPUT_USD_PER_MILLION',
                     'CLIPCADEMY_TTS_USD_PER_1000_CHARS')
        if date.today() > date.fromisoformat(PRICING_VALID_THROUGH) and not all(key in env for key in rate_keys):
            raise RuntimeError('provider pricing snapshot is expired; configure all provider pricing rates')
        cost_cap = float(env.get('CLIPCADEMY_COST_CAP_USD', '5.00'))
        if not all(math.isfinite(v) and v >= 0 for v in (input_rate, output_rate, voice_rate)) \
                or not math.isfinite(cost_cap) or cost_cap <= 0:
            raise RuntimeError('cost estimate configuration is invalid')
        tts_chars = max_clips * 600 if voice_engine == 'elevenlabs' else 0
        estimate = (estimated_input_tokens * input_rate + estimated_output_tokens * output_rate) / 1_000_000
        estimate += (tts_chars * 2 * voice_rate) / 1000  # reserve a full transient TTS retry
        estimate *= 1.2  # 20% contingency for tokenization and provider accounting variance
        return {'estimated_cost_usd': round(estimate, 4), 'cost_cap_usd': cost_cap,
                'pricing_snapshot': env.get('CLIPCADEMY_PRICING_SNAPSHOT') or
                (PRICING_SNAPSHOT_DATE if not all(key in env for key in rate_keys) else 'environment-rates'),
                'estimated_input_tokens': estimated_input_tokens,
                'estimated_output_tokens': estimated_output_tokens, 'estimated_tts_characters': tts_chars,
                'tts_characters_budget': tts_chars * 2,
                'gemini_input_usd_per_million': input_rate, 'gemini_output_usd_per_million': output_rate,
                'tts_usd_per_1000_characters': voice_rate,
                'provider_calls_max': provider_calls, 'max_clips': max_clips,
                'max_objectives': objective_limit}

    def estimate_outline(self, materials, topic_count):
        import render_course
        env = self.env if self.env is not None else os.environ
        voice_engine = env.get('CLIPCADEMY_VOICE') or render_course.base.TEMPLATE['tts']['engine']
        budget = self.generation_budget(materials, topic_count, voice_engine)
        return {'max_clips': budget['max_clips'], 'approx_seconds': topic_count * 90,
                'approx_usd': budget['estimated_cost_usd'], 'cost_cap_usd': budget['cost_cap_usd']}

    def preflight(self, course, materials, courses_root, store):
        """Verify credentials, limits, disk and a conservative cost ceiling without calling providers."""
        import gemini
        import render_course
        import generate
        import questions
        env = self.env if self.env is not None else os.environ
        model_id = str(env.get('GEMINI_MODEL') or gemini.PILOT_MODEL)
        key = gemini.load_key(env=env, env_file=self.env_file or gemini.ENV_FILE)
        # Constructor rejects aliases before any provider request can happen.
        gemini.Gemini(key, model=model_id)
        eval_prompt_version = f'{generate.PROMPT_VERSION}+{questions.PROMPT_VERSION}'
        if not hasattr(store, 'has_passing_eval') or not store.has_passing_eval(model_id, eval_prompt_version):
            raise RuntimeError('a passing evaluation is required for this model and prompt version')
        template = render_course.base.TEMPLATE
        voice_engine = str(env.get('CLIPCADEMY_VOICE') or template['tts']['engine'])
        voice_id = template['tts'].get('voice_id') or ''
        if voice_engine == 'elevenlabs':
            voice_key = env.get('ELEVENLABS_API_KEY')
            if not voice_key and self.env is None:
                import tts
                voice_key = tts.api_key()
            if not voice_key:
                raise RuntimeError('voice provider key missing')
            if not voice_id:
                raise RuntimeError('voice configuration missing')

        budget = self.generation_budget(materials, int(course.get('topic_cap', 2)), voice_engine)
        if budget['estimated_cost_usd'] > budget['cost_cap_usd']:
            raise RuntimeError('estimated generation spend exceeds the configured cap')

        active_id = store.active_version_id(course['course_id'])
        active_dir = Path(courses_root) / course['course_id'] / 'media' / (active_id or '')
        active_bytes = sum(p.stat().st_size for p in active_dir.rglob('*') if p.is_file()) if active_dir.is_dir() else 0
        free_bytes = shutil.disk_usage(Path(courses_root).parent).free
        reserve_bytes = active_bytes + 300 * 1024 * 1024
        if free_bytes < reserve_bytes:
            raise RuntimeError('insufficient free disk for an active class and replacement draft')

        renderer_digest = hashlib.sha256()
        for path in render_course.code_files():
            renderer_digest.update(path.read_bytes())
        return {'model_id': model_id, 'prompt_version': generate.PROMPT_VERSION,
                'question_prompt_version': questions.PROMPT_VERSION, 'voice_id': voice_id,
                'eval_prompt_version': eval_prompt_version,
                'voice_engine': voice_engine,
                'renderer_version': renderer_digest.hexdigest()[:16],
                'style_version': str(template.get('version', 'unknown')),
                **budget, 'deadline_seconds': 1800, 'required_questions_per_objective': 2,
                'required_followups': True}

    def client(self):
        import gemini
        if self._client is None:
            kwargs = {'env': self.env} if self.env is not None else {}
            if self.env_file is not None:
                kwargs['env_file'] = self.env_file
            limit = 302 if 'approved_breakdown' in self.metadata else 100
            self._client = gemini.Gemini(gemini.load_key(**kwargs), job_id=self.job_id,
                                         model=self.metadata.get('model_id') or None,
                                         max_calls=min(limit, int(self.metadata.get('provider_calls_max', 100))),
                                         deadline=self.deadline)
        return self._client

    def propose_outline(self, course, materials, topic_cap, splitting_instructions):
        import gemini
        import generate
        env = self.env if self.env is not None else os.environ
        key = gemini.load_key(env=env, env_file=self.env_file or gemini.ENV_FILE)
        client = gemini.Gemini(key, model=env.get('GEMINI_MODEL') or gemini.PILOT_MODEL,
                               max_calls=2, deadline=time.monotonic() + 45)
        return generate.propose_breakdown(course['course_id'], materials, client, course['title'], topic_cap,
                                          splitting_instructions, review=True)

    def generate(self, course_id, title, materials, courses_root, progress=None, version_id=None):
        import generate
        return generate.generate(course_id, materials, client=self.client(), root=courses_root, title=title,
                                 max_objectives=int(self.metadata.get('topic_cap', 2)), workers=2, progress=progress,
                                 version_id=version_id,
                                 splitting_instructions=self.metadata.get('splitting_instructions', ''),
                                 approved_breakdown=self.metadata.get('approved_breakdown'))

    def questions(self, course_id, breakdown, progress=None):
        import questions
        return questions.generate_questions(self.client(), breakdown, course_id, progress=progress)

    def render(self, script, courses_root):
        import render_course
        LOG.info('render_call job=%s variant=%s', self.job_id or '-', script.get('variant_id'))
        chars = len((script.get('scenes') or [{}])[0].get('narration', ''))
        budget = int(self.metadata.get('tts_characters_budget', 0))
        uses_tts = self.metadata.get('voice_engine') == 'elevenlabs'
        if uses_tts and self.tts_reserved_characters + chars > budget:
            raise RuntimeError('TTS cost budget exhausted before the next voice call')
        if uses_tts:
            self.tts_reserved_characters += chars  # Reserve before the call; a timeout may still be billable.
        return render_course.render(script, root=courses_root)

    def usage_metrics(self):
        import course_tts
        client = self._client
        tts_usage = course_tts.usage_metrics()
        if not self.metadata:
            return {'tts_provider_calls': tts_usage['provider_calls'],
                    'tts_provider_characters': tts_usage['characters'], 'billed_cost_usd': None}
        gemini_cost = None
        if client and (client.input_tokens or client.output_tokens):
            gemini_cost = (client.input_tokens * self.metadata['gemini_input_usd_per_million'] +
                           client.output_tokens * self.metadata['gemini_output_usd_per_million']) / 1_000_000
        tts_cost = tts_usage['characters'] * self.metadata.get('tts_usd_per_1000_characters', 0) / 1000
        return {'model_id': self.metadata.get('model_id'), 'prompt_version': self.metadata.get('prompt_version'),
                'gemini_input_tokens': client.input_tokens if client else 0,
                'gemini_output_tokens': client.output_tokens if client else 0,
                'gemini_estimated_cost_usd': round(gemini_cost, 5) if gemini_cost is not None else None,
                'tts_provider_calls': tts_usage['provider_calls'],
                'tts_provider_characters': tts_usage['characters'], 'tts_estimated_cost_usd': round(tts_cost, 5),
                'estimated_provider_cost_usd': round(gemini_cost + tts_cost, 5) if gemini_cost is not None else None,
                'billed_cost_usd': None}


class IncompleteDraft(RuntimeError):
    pass


def _message(err):
    if isinstance(err, IncompleteDraft):
        return 'The generated draft did not pass completeness checks; regenerate it after reviewing the sources.'
    if isinstance(err, TimeoutError) or type(err).__name__ == 'JobDeadlineExceeded':
        return 'Generation exceeded its time limit; retry with smaller source materials.'
    return 'A generation service request failed; check the server logs and try again.'


class Worker:
    def __init__(self, store, data_dir, pipeline=None, autostart=True, poll_seconds=2.0):
        self.store, self.root = store, Path(data_dir) / 'courses'
        self.pipeline = pipeline or RealPipeline()
        self.poll_seconds = poll_seconds
        self.wake, self.stopping = threading.Event(), threading.Event()
        self.thread = None
        store.fail_interrupted()
        if autostart:
            self.thread = threading.Thread(target=self._loop, name='clipcademy-course-worker', daemon=True)
            self.thread.start()

    def submit(self, job_id):
        self.wake.set()

    def stop(self):
        self.stopping.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=5)

    def _loop(self):
        while not self.stopping.is_set():
            try:
                ran = self.run_next()
            except Exception:  # never let the thread die
                traceback.print_exc()
                ran = False
            if not ran:
                self.wake.wait(self.poll_seconds)
                self.wake.clear()

    def run_next(self):
        job = self.store.next_queued()
        if not job:
            return False
        self.run(job)
        return True

    def run(self, job):
        jid, cid = job['job_id'], job['course_id']
        job_metadata = json.loads(job.get('metadata_json') or '{}')
        if job_metadata.get('task') == 'student_outline':
            return self.run_student_outline(job, job_metadata)
        deadline = time.monotonic() + min(1800, int(json.loads(job.get('metadata_json') or '{}').get(
            'deadline_seconds', 1800)))
        def check_deadline():
            if time.monotonic() >= deadline:
                raise TimeoutError('DEADLINE_EXCEEDED')
        stage = lambda text: self.store.update_job(jid, stage=text)  # noqa: E731
        self.store.update_job(jid, status='running', stage='Starting')
        try:
            if hasattr(self.pipeline, 'start_job'):
                self.pipeline.start_job(jid, job.get('metadata_json'))
            course = self.store.course(cid)
            uploads = sorted((self.root / cid / 'uploads').glob('*'))
            approved_sources = json.loads(job.get('metadata_json') or '{}').get('approved_sources')
            if approved_sources is not None:
                uploads = [path for path in uploads if path.name in approved_sources]
                if {path.name: _sha256_file(path) for path in uploads} != approved_sources:
                    raise RuntimeError('accepted outline sources changed')
            if not uploads:
                raise RuntimeError('No uploaded files found for this course.')
            stage('Gemini is breaking your notes into clips')
            check_deadline()
            report = self.pipeline.generate(cid, course['title'], uploads, self.root,
                                            progress=lambda n, total: stage(f'Writing clip {n} of {total}'),
                                            version_id=job.get('version_id'))
            version_root = self.root / cid / 'versions' / str(job.get('version_id') or '')
            breakdown_path = version_root / 'breakdown.json'
            if not breakdown_path.is_file():  # Legacy fake pipelines may not produce immutable source artifacts.
                breakdown_path = self.root / cid / 'breakdown.json'
            breakdown = json.loads(breakdown_path.read_text(encoding='utf-8'))
            labels = {o.get('objective_id'): o.get('label', '') for o in breakdown.get('objectives') or []}
            stage('Gemini is writing quiz questions')
            check_deadline()
            qs = self.pipeline.questions(cid, breakdown,
                                         progress=lambda n, total: stage(f'Writing questions for topic {n} of {total}'))
            scripts = [json.loads(Path(p).read_text(encoding='utf-8')) for p in report.get('written', [])]
            if not scripts:
                raise RuntimeError('Gemini made no usable clips. ' + '; '.join(
                    s.get('reason', '') for s in report.get('skipped', []))[:400])
            questions = qs.get('questions') or []
            incomplete_reasons = []
            stage('Validating required questions, remediation, and source fields')
            check_deadline()
            if not questions:
                incomplete_reasons.append('no usable questions were generated')
            study_set_id = self.store.student_study_set_by_course(cid, course.get('owner_id')) \
                if course.get('owner_id') else None
            if study_set_id:
                seen_prompts = set()
                for question in questions:
                    prompt_key = ' '.join(str(question.get('prompt') or '').casefold().split())
                    choices = question.get('choices') or []
                    choice_ids = {choice.get('choice_id') for choice in choices if isinstance(choice, dict)}
                    refs = question.get('source_refs')
                    if not prompt_key or prompt_key in seen_prompts:
                        incomplete_reasons.append('question bank contains an empty or duplicate prompt')
                    seen_prompts.add(prompt_key)
                    if question.get('correct_choice_id') not in choice_ids:
                        incomplete_reasons.append('question bank contains a missing answer')
                    if not isinstance(refs, list) or not refs:
                        incomplete_reasons.append('question source references are missing')
            if qs.get('skipped'):
                incomplete_reasons.append('one or more question pools failed validation')
            metadata = json.loads(job.get('metadata_json') or '{}')
            if metadata.get('required_questions_per_objective'):
                for objective in breakdown.get('objectives') or []:
                    required = [q for q in questions if q.get('objective_id') == objective.get('objective_id')
                                and q.get('role', 'required') == 'required']
                    if len(required) < int(metadata['required_questions_per_objective']):
                        incomplete_reasons.append(f"question pool incomplete for {objective.get('objective_id')}")
            if metadata.get('required_followups'):
                variants = {s.get('variant_id') for s in scripts}
                for objective in breakdown.get('objectives') or []:
                    misconceptions = objective.get('misconceptions')
                    if not isinstance(misconceptions, list) or len(misconceptions) != 2:
                        incomplete_reasons.append(f"misconception outline incomplete for {objective.get('objective_id')}")
                        continue
                    for misconception in misconceptions:
                        mid = misconception.get('misconception_id') if isinstance(misconception, dict) else None
                        for suffix in ('_followup', '_followup_2'):
                            if not isinstance(mid, str) or f'{mid}{suffix}' not in variants:
                                incomplete_reasons.append(f"required remediation clip missing for {mid or objective.get('objective_id')}")
            if incomplete_reasons:
                raise IncompleteDraft('; '.join(incomplete_reasons))
            version = job.get('version') or self.store.course_version(cid) + 1
            version_id = job.get('version_id') or str(uuid.uuid4())
            rendered, errors, render_seconds = [], [], 0.0
            for n, script in enumerate(scripts, 1):
                check_deadline()
                script['version'] = version
                script['version_id'] = version_id
                stage(f'Rendering clip {n} of {len(scripts)}')
                render_started = time.monotonic()
                try:
                    record = self.pipeline.render(script, self.root)
                except Exception as err:
                    errors.append({'variant_id': script.get('variant_id'), 'reason': _message(err)})
                    continue
                finally:
                    render_seconds += time.monotonic() - render_started
                rendered.append((script, record, labels.get(script['objective_id'], '')))
            made = len(rendered)
            summary = {'clips': made, 'questions': len(qs.get('questions', [])),
                       'skipped': report.get('skipped', []) + qs.get('skipped', []) + errors,
                       'render_seconds': round(render_seconds, 3)}
            if hasattr(self.pipeline, 'usage_metrics'):
                summary['provider_usage'] = self.pipeline.usage_metrics()
            if errors or made == 0:
                if self.store.student_study_set_by_course(cid, course.get('owner_id')):
                    self.store.set_student_study_status(cid, 'failed')
                if job.get('version_id'):
                    self.store.transition_version(job['version_id'], 'failed')
                self.store.update_job(jid, status='failed', stage='Draft validation failed', report=summary,
                                      finished_at=now(), message='Required draft media could not be validated or rendered.',
                                      error_code='INCOMPLETE_DRAFT')
            else:
                questions = [{**q, 'objective_label': q.get('objective_label') or labels.get(q['objective_id'], '')}
                             for q in qs.get('questions', [])]
                media_root = self.root / cid / 'media'
                version_media_root = media_root / version_id
                version_media_root.mkdir(parents=True, exist_ok=True)
                for script, record, _ in rendered:
                    hashes = {}
                    for field in ('video_file', 'captions_file'):
                        name = record.get(field)
                        if not isinstance(name, str) or Path(name).name != name:
                            raise RuntimeError('Renderer returned an unsafe media path.')
                        media_path = media_root / name
                        if not media_path.is_file() or media_path.stat().st_size == 0:
                            raise RuntimeError('Renderer output is missing or empty.')
                        if field == 'captions_file' and not media_path.read_bytes().startswith(b'WEBVTT'):
                            raise RuntimeError('Renderer captions failed validation.')
                        version_path = version_media_root / name
                        media_path.replace(version_path)
                        hashes[name] = _sha256_file(version_path)
                    if record.get('sha256') and record['sha256'] != hashes[record['video_file']]:
                        raise RuntimeError('Rendered video hash does not match its manifest.')
                    record['media_hashes'] = hashes
                    record['version'] = version
                    record['version_id'] = version_id
                    record['media_dir'] = version_id
                    if not isinstance(record.get('transcript'), str) or not record['transcript'].strip():
                        raise RuntimeError('Renderer transcript is missing.')
                    if not script.get('source_refs'):
                        raise IncompleteDraft('clip source references are missing')
                self.store.set_draft(cid, questions, rendered, version=version, version_id=job.get('version_id'),
                                     metadata=json.loads(job.get('metadata_json') or '{}'))
                if study_set_id:
                    draft = self.store.draft(cid)
                    self.store.publish_draft(cid, 'Automated source and question checks',
                                             {'clips': True, 'questions': True, 'sources': True},
                                             draft['manifest_hash'], corrections='Automated generation checks passed.')
                    self.store.set_student_study_status(cid, 'ready')
                    self.store.update_job(jid, status='done', stage='Ready to study', report=summary,
                                          finished_at=now(), message=f'{made} clips and {summary["questions"]} questions are ready to study.')
                else:
                    self.store.update_job(jid, status='done', stage='Ready for review', report=summary, finished_at=now(),
                                          message=f'{made} clips and {summary["questions"]} questions are ready to review.')
        except Exception as err:
            LOG.error('generation_failed job=%s course=%s error_type=%s', jid, cid, type(err).__name__)
            if job.get('version_id'):
                record = self.store.version_record(job['version_id'])
                if record and record['state'] in {'draft', 'generating'}:
                    self.store.transition_version(job['version_id'], 'failed')
            code = 'INCOMPLETE_DRAFT' if isinstance(err, IncompleteDraft) else (
                'DEADLINE_EXCEEDED' if isinstance(err, TimeoutError) or
                type(err).__name__ == 'JobDeadlineExceeded' or 'DEADLINE_EXCEEDED' in str(err)
                else 'GENERATION_FAILED')
            self.store.update_job(jid, status='failed', stage='Stopped', message=_message(err), finished_at=now(),
                                  error_code=code)
            if self.store.student_study_set_by_course(cid, self.store.course(cid).get('owner_id')):
                self.store.set_student_study_status(cid, 'failed')

    def run_student_outline(self, job, metadata):
        jid, cid = job['job_id'], job['course_id']
        self.store.update_job(jid, status='running', stage='Extracting topics')
        try:
            if hasattr(self.pipeline, 'start_job'):
                self.pipeline.start_job(jid, job.get('metadata_json'))
            course = self.store.course(cid)
            if not course or not self.store.student_study_set_by_course(cid, course.get('owner_id')):
                raise RuntimeError('study set no longer exists')
            uploads = sorted((self.root / cid / 'uploads').glob('*'))
            source_hashes = {path.name: _sha256_file(path) for path in uploads}
            if not uploads or source_hashes != metadata.get('sources'):
                raise RuntimeError('uploaded source changed after outline request')
            if not hasattr(self.pipeline, 'propose_outline'):
                raise RuntimeError('outline provider is unavailable')
            breakdown = self.pipeline.propose_outline(course, uploads, int(metadata['topic_cap']),
                                                      metadata.get('splitting_instructions', ''))
            objectives = breakdown.get('objectives')
            cap = int(metadata['topic_cap'])
            if not isinstance(objectives, list) or not 1 <= len(objectives) <= cap:
                raise ValueError('outline topic count is invalid')
            topics = []
            for objective in objectives:
                if not isinstance(objective, dict):
                    raise ValueError('outline topic is malformed')
                for field in ('background', 'visual_style', 'character'):
                    objective.pop(field, None)
                label = objective.get('label')
                rationale = objective.get('rationale')
                if not isinstance(label, str) or not 1 <= len(label.strip()) <= 120 or \
                        not isinstance(rationale, str) or not 1 <= len(rationale.strip()) <= 300 or '\n' in rationale:
                    raise ValueError('outline topic text is invalid')
                topics.append({'topic_id': objective.get('objective_id'), 'title': label.strip(),
                               'rationale': rationale.strip(), 'source_refs': objective.get('source_refs', [])})
            if self.pipeline and hasattr(self.pipeline, 'estimate_outline'):
                estimate = self.pipeline.estimate_outline(uploads, len(topics))
            else:
                estimate = {'max_clips': len(topics) * 9, 'approx_seconds': len(topics) * 90,
                            'approx_usd': round(len(topics) * 0.40, 2)}
            outline_id = uuid.uuid4().hex
            payload = {'topic_cap': cap, 'splitting_instructions': metadata.get('splitting_instructions', ''),
                       'sources': source_hashes, 'breakdown': breakdown,
                       'estimate': estimate, 'reason': str(breakdown.get('reason') or '')[:500]}
            self.store.x('INSERT INTO generation_outlines VALUES (?,?,?) ON CONFLICT(course_id) DO UPDATE SET '
                         'outline_id=excluded.outline_id,payload=excluded.payload',
                         (cid, outline_id, json.dumps(payload, ensure_ascii=False)))
            report = {'outline': {'outline_id': outline_id, 'topics': topics,
                                  'reason': str(breakdown.get('reason') or '')[:500], 'estimate': estimate}}
            self.store.set_student_study_status(cid, 'outline_ready')
            self.store.update_job(jid, status='done', stage='Outline ready', report=report, finished_at=now(),
                                  message='Your topics are ready to review.')
        except Exception as err:
            LOG.warning('student_outline_failed job=%s error_type=%s', jid, type(err).__name__)
            self.store.set_student_study_status(cid, 'failed')
            self.store.update_job(jid, status='failed', stage='Outline failed', message='We could not prepare a safe outline. Check the notes and try again.',
                                  finished_at=now(), error_code='OUTLINE_FAILED')
