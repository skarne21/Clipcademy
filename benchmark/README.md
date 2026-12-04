# End-to-end benchmark: course platform (v2 pilot contract)

This is a **25-case, executable baseline for the current course platform on the v2 pilot API contract** (`planning/V2_PILOT_API_CONTRACT.md`), not a certification of the v2.1 pilot. "Ready" below means: create, upload, generate, then a named teacher approves the private draft with `If-Match` on its manifest hash. Student answers go through a session (`X-Session-Token`, pinned `version_id`, `expected_revision`, `confidence`). Case IDs are unchanged from the earlier beta suite so results stay comparable. Each case starts with a fresh SQLite database and course directory. The harness calls the same WSGI routes used by the teacher and student pages and runs the real background worker synchronously. Gemini, ElevenLabs, and Remotion are replaced by the deterministic `FakePipeline` / `LoopPipeline` in `learning/test_courses.py` and `learning/test_course_loop.py`. No network, API keys, voice credits, or render service are needed.

## Run and inspect full evidence

From the repository root:

```sh
python3 benchmark/run.py --output benchmark/results.json
```

On Windows, use an available Python 3 interpreter in place of `python3`. The command exits nonzero if any case fails. `results.json` contains, for every case, every HTTP request (including the complete lecture text or request JSON), the observed response, each exact expected value, the comparison result, duration, and fake pipeline run count. It is ignored by Git because course IDs and attempt IDs vary between runs. CI publishes it as a run artifact even when a case fails.

The shared **full lecture input** is `fixtures.MATERIAL_TEXT` in `video/course/fixtures.py`: a four-sentence supply-and-demand lecture. The deterministic complete topic outline and clip script are `fixtures.BREAKDOWN`, `fixtures.CLIP`, and `fixtures.last_intro_clip()` in that same file. The question and remediation inputs for loop cases are `with_misconceptions()` in `video/course/test_questions.py`; they contain full prompts, answer choices, answer keys, feedback, source references, misconception mappings, and four retry items. `LoopPipeline` also supplies the four complete follow-up scripts from `fixtures.followup_clips()`. These are realistic teaching artifacts, but they are **controlled test content**, not live AI output or a teacher accuracy verdict.

Every case's complete request construction and exact assertions are in [`run.py`](run.py). The table below is the review index; `results.json` supplies the expanded inputs and expected/observed values for a run. `ready` means: teacher creates `Intro Economics: Supply and Demand`, uploads `lecture-3.txt` containing the complete lecture above, queues generation, runs the worker, and checks the job is `done`. `loop ready` does the same with misconception and retry fixtures.

| # | Case | Full-input path or distinguishing input | Expected output and side effect |
|---:|---|---|---|
| 1 | `teacher_list_requires_password` | `GET /teacher/courses`, no Authorization | `401`; zero courses |
| 2 | `wrong_teacher_password` | `POST /teacher/courses`, title `Intro Economics`, bearer `wrong-password` | `401`; zero courses |
| 3 | `create_and_list_course` | Create title `Intro Economics: Supply and Demand`; list with teacher bearer | `201`; six-character join code; same title in listing |
| 4 | `upload_supported_lecture` | Create; PUT `lecture-3.txt` with full lecture bytes | `201`; stored bytes exactly equal input |
| 5 | `reject_unsupported_slides` | Create; PUT `lecture-3.pptx` with ZIP-like bytes | `400`; no material row |
| 6 | `reject_oversized_upload` | Create; PUT `lecture-3.pdf` with `Content-Length=MAX_UPLOAD+1` | `413`; no material row |
| 7 | `reject_empty_notes` | Create; PUT empty `lecture-3.md` | `400` |
| 8 | `sanitize_upload_filename` | Create; PUT `..%2F..%2Flecture-3.txt`, then a plain `lecture-3.txt` | `400 UNSAFE_FILENAME`, no escaped file; then `201` with a server-generated `source_….txt` name |
| 9 | `generation_requires_material` | Create; POST generate with `{}` and no upload | `400` |
| 10 | `only_one_queued_job` | Create and upload; POST generate twice before worker runs | `202`, then `409`; fake pipeline has not run |
| 11 | `failed_pipeline_is_terminal` | Create and upload; fake raises missing `GEMINI_API_KEY` | Job `failed` with a safe message (no provider text); class answers `409`, not live |
| 12 | `generated_course_is_live` | Create, upload, generate; student GET; approve; teacher GET | `409` before approval (private draft); then two clips, one question, matching job report |
| 13 | `teacher_sees_source_breakdown` | Ready; teacher GET course | Cited `econ101-lecture3-p1`; both expected teaching goals |
| 14 | `student_answer_key_is_hidden` | Ready; student GET class, teacher GET course | Student gets prompt without key/feedback; teacher sees key `A` |
| 15 | `unknown_class_code` | GET `/courses/ZZZZZZ` | `404` |
| 16 | `published_video_is_retrievable` | Ready; GET first published video URL | `200`, `video/mp4`, MP4 signature bytes |
| 17 | `published_video_supports_ranges` | Ready; GET first video with `Range: bytes=0-9` | `206`; exact first ten bytes |
| 18 | `arbitrary_media_is_denied` | Ready; GET traversal path and unregistered MP4 | Both `404` |
| 19 | `deleting_clip_removes_media` | Ready; DELETE `/teacher/courses/{id}/clips/{clip}`; GET its video | `200` delete, then `404` media; one student clip left |
| 20 | `deleting_question_removes_student_item` | Ready; DELETE `/teacher/courses/{id}/questions/{question}` | `200`; zero student questions |
| 21 | `correct_answers_complete_objective` | Loop ready; join a session; answer q1 `A`, then q2 `B` with the returned revision | `continue_questions`, then `complete` |
| 22 | `wrong_answer_selects_v1_and_fresh_retry` | Loop ready; answer q1 `B` (demand-down misconception) | `review_again`; `demand_down_followup`; new `demand_down-r1` item |
| 23 | `second_miss_selects_v2_and_new_retry` | Loop ready; q1 `B`, retry r1 `B` | `demand_down_followup_2`; new `demand_down-r2` item |
| 24 | `two_failed_cycles_need_review` | Loop ready; q1 `B`, r1 `B`, r2 `B` | `needs_review`; two key points from teaching goals |
| 25 | `invalid_and_replayed_attempts` | Loop ready; q2 before q1, q1 with `Z`, the same attempt UUID/body twice, then an answer with a stale revision | `409`, `400`, identical replay result, then `409 STATE_CONFLICT` |

## Metrics and decision rule

The runner computes `pass_rate = passed / 25`, domain pass counts, `critical_failures`, assertion count, and summed case runtime. A run passes only when **all 25** cases pass; CI exits nonzero otherwise. Each case records the exact checks, so a status-only success cannot mask a missing file, wrong bytes, leaked key, or wrong grading transition. `fake_pipeline_runs` counts complete fake generation runs. Provider calls, voice calls, and estimated provider spend are zero **by test design**; these numbers are not a measured production cost or proof of a cost cap. No cases are silently skipped.

## Board review and scope limits

The simulated board agents in `.claude/agents/` reviewed the benchmark against `planning/CLIPCADEMY_V2_BOARD_SPEC.md` and `Context/TEACHING_STYLES_AND_AI_REVIEW.md`. Their joint decision is to keep this deterministic engineering gate separate from the v2.1 release, learning, and commercial gates. The v2.1 document explicitly calls itself a proposal. Generated items are private drafts until a teacher approves them.

| v2.1 target still requiring implementation or separate evidence | Source |
|---|---|
| Private teacher-reviewed drafts; immutable approved versions; stale approval and regeneration isolation | v2.1 §§3.2, 3.6, 3.9 |
| Server-owned student session, revision conflicts, durable idempotency, question-first and 24-hour due set | v2.1 §§3.1, 3.2, 3.7 |
| Exact source checks before voice spend, bounded retries/cost, model and prompt pinning | v2.1 §§3.4–3.5.1 |
| Separate 30–50 teacher-verdict golden items plus at least 20 seeded-error scripts with real model calls | v2.1 §3.5.1 |
| Browser, deployed media, 320px/reduced-motion, and real-device playback evidence | v2.1 §3.9 |
| Preregistered equal-time learning comparison, delayed new-item test, instructor second assignment, priced ask and actual contribution | v2.1 §§3.8, 3.13 |

Teaching-style variants are deferred in pilot 1 (§3.12 and the teaching-styles review). A green 25-case result means the platform's listed workflows work with controlled fixtures. It makes no claim about generated content accuracy, learning gain, student privacy certification, real playback, retention, or business viability.
