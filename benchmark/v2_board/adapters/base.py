"""The adapter contract: how a benchmark case talks to a system under test.

Cases never call HTTP routes directly. They call these operations, and an adapter maps each one to the system it
drives. That keeps one set of 25 cases usable against the v2 reference model, the current beta code, and the real
v2 server once it exists. An adapter that cannot express an operation returns {"unsupported": "<why>"}, which the
engine scores as a missing capability (not as a crash).

Every observation is a dict. Common keys: status (HTTP-like int), body (dict), headers (dict),
error_code (str or None). Extra keys per op are listed below.

Question ids are logical: "<objective>.q1" (required), "<objective>.d1" (due set), "<objective>.<misconception>.r1"
(retry). Clip ids are "<objective>/<variant_id>". Adapters translate to and from their own ids.

op                 args                                                         extra observation keys
-----------------  -----------------------------------------------------------  -----------------------------------
teacher_signin     secret ("correct" = the adapter's real secret), ip, origin   cookie {HttpOnly, Secure, SameSite,
                                                                                Max-Age}, acao
create_course      title, auth {session: valid|none, csrf: valid|missing},      acao
                   origin
upload             course_id, filename, content (see bench/fakes.make_upload)
generate           course_id, lectures [{lecture_id, materials, objectives}],   job {job_id, state, error_code,
                   provider_script (see bench/fakes.py)                        message, version_id, version_state,
                                                                                failed_items, omitted},
                                                                                calls {gemini, tts, render, total,
                                                                                by_task}, estimated_cost_usd
restart_server     -                                                            body.interrupted_jobs
job_status         course_id                                                    job, calls (cumulative)
course_state       course_id                                                    body {active_version_id, versions}
version_view       course_id, version_id                                        body {state, manifest_sha256,
                                                                                items, media_urls, source_status}
verify_sources     course_id, version_id                                        -
tamper_draft       course_id, version_id                                        -
approve            course_id, version_id, if_match, decision, checklist,       body {active_version_id,
                   review_seconds                                               version_state}
join               join_code, as                                                body {session_id, version_id,
                                                                                set_id, revision, first_screen}
student_class      as                                                           body {version_id, questions,
                                                                                media_urls}
media              url, as | teacher, range                                     headers
attempt            as, question_id, choice, set (first|due), attempt_id,        body (result, or error + snapshot)
                   expected_revision, version_id, extra {..}, override {..}
progress           as, set                                                      body {set_state, revision,
                                                                                current_question_id, objectives}
due_set            as                                                           body {state, due_at, question_ids}
clock_advance      hours                                                        -
analyze_pilot      dataset (fixture path)                                       body {returns, contribution...}
"""

CHECKLIST_KEYS = ['source_support', 'answer_correctness', 'misleading_distractors', 'misconception_mapping',
                  'clip_factual_accuracy', 'style_consistency', 'caption_readability', 'v2_differs_from_v1']


class Adapter:
    name = 'base'

    def __init__(self, options=None):
        self.options = options or {}

    def start(self, case):
        """Fresh, empty system for one case."""

    def op(self, name, args):
        handler = getattr(self, 'op_' + name, None)
        if handler is None:
            return {'unsupported': f'{self.name} has no operation {name!r}'}
        return handler(**args)

    def stop(self):
        pass


def unsupported(why):
    return {'unsupported': why}
