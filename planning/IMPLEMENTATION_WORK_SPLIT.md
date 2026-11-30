# ClipCademy pilot completion plan

**Purpose:** split the remaining work for the narrow, teacher-reviewed v2.1 pilot between Team Member A and Team Member B. This plan uses the November 19 v2.1 board spec as the target. It does not treat the older alpha and beta checklists as the current product specification where they conflict.

## What “complete” means for this plan

The target is a pilot for one instructor and one course, with question-first practice, a delayed due set, private generated drafts, teacher approval, and evidence about learning, return use, and willingness to pay. The existing biology study app and general course beta are useful foundations, but neither is the v2.1 pilot flow. The current 25-case benchmark covers the beta; it is not a v2.1 release certification.

Teaching-style choices, a multi-teacher account system, and growth beyond the pilot limits are deferred until the pilot reads out. Do not include those in this implementation unless the product decision changes.

## Team Member A — backend, data, security, and generation

### A1. Versioned course storage and safe publication

- Replace the integer-only `course_versions` counter with version records and version-scoped content, reviews, jobs, sessions, and media manifests.
- Give every generated clip, question, answer key, source reference, media asset, and review decision a `version_id`.
- Store each version's files in its own immutable directory. Do not overwrite or delete assets used by an approved or active student session.
- Add explicit version states and enforce only the allowed transitions: draft, generating, ready for review, approved, rejected, failed, and superseded.
- Approval must verify a complete manifest and its hashes, and require `If-Match` with the manifest hash. A stale review must return `409 REVIEW_STALE`.
- Switch the active version and write the approval record in one short transaction. A failed, rejected, or incomplete replacement must leave the active version usable.
- Retain superseded versions for at least 30 days and while an unexpired student session still references them. Add logged cleanup that respects those references.
- Add migrations from the current beta database. Treat migrated beta content as draft until it receives the required review.

**Done when:** migration tests cover the current schema; a failed replacement cannot change active content; stale approval is rejected; new sessions pin the new approved version; existing sessions and media continue on their original version.

### A2. Student sessions, grading state, and durable attempts

- Create an opaque 128-bit session token at class join and store only its hash server-side. Keep the token out of URLs and logs.
- Pin each session to a course version; implement the specified expiry limits.
- Store sets, objective states, attempts, revisions, and idempotency results durably in SQLite. Do not trust client-submitted remediation or completion state.
- Validate the attempt's session, set, version, question, selected choice, expected revision, and order before grading.
- Accept and durably store the required `sure`, `unsure`, or `guessed` confidence value with each course attempt; reject missing or unsupported values with structured JSON `400` responses. Keep the legacy `BIO101` grading contract compatible.
- Make attempt storage and state transition one transaction. Identical retries of an `attempt_id` return the stored result; reused IDs with changed content return `409 ATTEMPT_ID_REUSED`.
- Return safe progress snapshots on conflicts. Preserve progress through refresh, process restart, and regeneration.
- Add join-attempt, session-creation, and per-course join limits with the pilot defaults in the v2.1 spec.
- Keep the legacy `BIO101` route isolated from v2 pilot data and metrics.

**Done when:** malformed and forged requests return structured errors; duplicate attempts remain idempotent after restart; confidence survives refresh; out-of-order submissions return a conflict snapshot; an old-version session continues after a new version is approved; rate limits are tested.

### A3. Teacher authentication, upload boundary, and API protections

- Replace browser-stored bearer-password authentication with an expiring server-side session cookie using `HttpOnly`, `Secure`, and `SameSite=Lax`; add sign-out and CSRF protection for mutations.
- Enforce the v2.1 failed-sign-in policy, an explicit production origin allowlist, and edge limits on upload and generation routes.
- Apply the agreed file count, raw size, PDF page, file validity, UTF-8, and combined provider-payload limits before queueing work. Save uploads using server-generated names.
- Validate PDF and text inputs; reject empty, encrypted, malformed, invalid-encoding, and over-limit uploads with structured errors.
- Keep uploaded content inert: it cannot become instructions, executable code, an arbitrary path, or a network URL.
- Bound renderer CPU, memory, and runtime where the host supports it; document residual limits where it does not.
- Keep provider response bodies, keys, uploaded text, and stack traces out of teacher-facing errors and client logs.

**Done when:** session and CSRF checks protect every mutating teacher route; cross-origin requests receive no permissive production CORS response; invalid uploads fail before a job or paid call starts; safe error responses expose a job ID and error code without provider internals.

### A4. Bounded, costed, traceable generation

- Pin an exact dated Gemini model ID and prompt version. Refuse moving aliases such as `gemini-pro-latest` for pilot generation.
- Record model, prompt, voice, renderer, style-card, and manifest versions with each course version; include all relevant values in cache keys.
- Add preflight checks for provider keys, upload and item limits, payload size, disk space, and estimated spend. Fail before paid work if any limit or estimate is unavailable.
- Enforce the pilot job deadline, provider timeout, concurrency ceiling, retry rules, one schema repair, and the configured cost cap. Do not retry non-retryable errors or uncertain paid calls after restart.
- Log provider calls, retries, estimated and actual charges where available, render time, failures, and job IDs without logging sensitive payloads.
- Add the required automated source check before voice spend. Match text quotations exactly; make PDF source verification explicit and teacher-checkable.
- Enforce completeness before a draft becomes ready for review. Missing required questions, feedback, clips, captions, transcripts, source checks, or hashes fail the draft rather than silently publishing partial work.
- Build the 30–50 item teacher-verdict golden set and 20+ seeded-error corpus. Add an evaluation runner and persist model/prompt/eval results in `eval_runs` and release records.

**Done when:** fake tests cover timeout, retry, cap, bad schema, missing keys, failed render, restart, and partial output; no voice call occurs before structural and source checks pass; each ready draft has a complete verified manifest; model/prompt changes require a recorded evaluation run.

## Team Member B — student and teacher experience, release, and pilot evidence

### B1. Question-first student experience

- Replace the pilot's clip-first entry with a question-first assignment containing exactly three required questions per lecture.
- Hide answers and explanations until the student submits. After a wrong answer, show feedback, the approved misconception clip, and a fresh retry question; keep the retry available if video playback fails.
- Support the two-cycle `needs_review` outcome without dropping remaining required questions.
- Let students open an intro clip from the question screen if available, then return to the same question and its saved answer/confidence state; opening a clip must never precede the first required question.
- Require a confidence selection (`sure`, `unsure`, or `guessed`) before answer submission and show feedback that identifies the student's selected answer and explains why it is correct or does not fit.
- Build refresh and conflict recovery around the server's pinned session and progress snapshot. Clearly explain that a lost anonymous session token cannot recover prior progress.
- Keep the biology alpha app and the v2 pilot experience visibly separate where both remain available.

**Done when:** browser/API coverage proves question-before-explanation, optional intro-clip return to the same question, required and refresh-persistent confidence, answer-specific explanatory feedback, fresh retries, two-cycle review, refresh during follow-up and retry, conflict recovery, and continuation when a clip is unavailable.

### B2. Due set and teacher prompt flow

- Add a second set of exactly three new questions for the same concepts, unlocked 24 hours after the first set is completed.
- Prioritize objectives marked `needs_review` or missed in the first set. If an unused retry item is unavailable, include its key points and flag it for the teacher.
- Show the due set and weak concept on the student home screen.
- Show the teacher a ready-to-send class message with the join link when the first due set unlocks. Record that sending it counts as `instructor_prompted`.
- Keep `unprompted`, `instructor_prompted`, and `reminder_driven` use separate in reports. The pilot has no automated reminder channel, so reminder-driven returns should remain zero.

**Done when:** due-set timing, uniqueness, weak-objective priority, and prompt logging are covered by API and browser checks; the dashboard makes the next teacher action clear.

### B3. Teacher review workflow and review-effort capture

- Update the teacher UI to show each version's state, generation stage, safe errors, completeness, source references, answer keys, feedback, captions, transcripts, and rendered media.
- Make PDF excerpts visibly require teacher verification against the source page. Do not imply that an AI/source-format check proves factual correctness.
- Add explicit approve and reject actions bound to the manifest hash. Show when a review page is stale and require re-review.
- Capture reviewer identity, checklist, corrections, review duration, and review decision with the version.
- Preserve the previous approved class while a draft is generated and reviewed.
- Record upload-to-approved-class time, corrections, and time spent by teachers and founders for unit economics.

**Done when:** a teacher can create, upload, generate, inspect, reject or approve a complete draft; student routes cannot see drafts; browser coverage proves old content remains live during regeneration and after rejection.

### B4. Release gate, deployed checks, and recovery runbook

- Extend the release workflow beyond the current beta benchmark to run the v2 migration, transaction, provider-failure, security, state-machine, teacher-browser, and student-browser checks on a clean Linux/container build.
- Add table-driven coverage for every required student state/event pair, including two simultaneous remediation objectives, exhausted retry pools, due-set weak objectives, and refresh/conflict cases.
- Run a bounded multi-job and multi-student load check; record queue wait and memory use, and verify configured concurrency and resource limits under that load.
- Run the real provider/render failure canary (including a provider 429 and failed render) against an isolated draft before release; demonstrate that the next queued job proceeds and the active class remains untouched.
- Verify the deployed build ID, every manifest media/caption URL, byte-range playback, one full teacher flow, and one complete student flow.
- Run and record real-device checks on iOS Safari and Android Chrome, including sound, captions, safe areas, and failed playback recovery. A past 0/35 hosted-media result must be rechecked on the intended release; do not assume it still describes the host.
- Write the exact database/media backup and restore steps, perform a restore rehearsal on a copy, set disk and error alerts, and name the on-call owner and recovery target.
- Record commit SHA, build ID, migration, test pass/fail/skip list, deployed URL, device/browser, smoke result, and any incident in a release record.

**Done when:** the release record is reproducible and complete; no required gate is silently skipped; a backup restore succeeds; real-phone playback and deployed flows are signed off.

### B6. Final-project showcase code readiness

**Owner: Team Member B**, with Team Member A supporting demo data, server preflight, and deployment checks.

This work package covers the code and deployment needed for classmates and guests to try the existing beta at a showcase. It does not make the larger v2.1 pilot, study, poster, pitch, or video deliverables prerequisites for the beta demo.

- Add an isolated, deterministic demo setup with a clearly labeled, teacher-reviewed sample course and known student join code. Seed and reset only demo data; do not call Gemini, ElevenLabs, or incur provider charges when preparing a fresh demo.
- Add a preflight/smoke command that checks the configured app URL, server readiness, student class route, published media and captions, byte-range playback, and required persistent storage. Fail with actionable messages and never print API keys or the teacher secret.
- Add a showcase browser check for the visitor path: open the known class, enter a question before an explanation, submit an answer, see feedback, and continue through the follow-up/retry path. Run it against the same build used at the beta station.
- Document the exact clean-checkout build/start/reset steps and required environment variables. Reconcile `README.md` and `DEPLOY.md`; both must describe private drafts and teacher approval consistently with the implemented flow.
- Publish the intended branch and record its commit SHA, deployed URL, build ID, demo class code, and smoke result. Keep credentials out of the repository and use a demo-only course/data volume for visitor testing.
- If the poster reports the new benchmark, run it on the published commit, preserve the CI artifact, and state that it uses deterministic fakes and measures beta engineering behavior rather than live AI quality or v2.1 pilot readiness.

**Done when:** a fresh checkout can be built and reset from the documented steps; a guest can complete the browser-smoke journey on the deployed build; required media plays; the demo is isolated from non-demo data; and the published commit and benchmark evidence match what is shown at the showcase.

### B5. Pilot protocol, content review, and commercial evidence

- Draft and lock the pilot preregistration before recruitment: primary outcome is new-item delayed recall at least 48 hours later; define counterbalancing, chatbot comparison prompt/time, sample target, stopping rule, consent, missing-data handling, and institutional IRB answer.
- Prepare a content-review packet for the pilot course. A qualified reviewer must check source support, question/answer correctness, feedback, distractors, misconception mapping, clip accuracy, captions, and whether v2 explains the idea differently.
- If the biology study app is also being released, reconcile all 148 pending rows in `Context/content-audit.csv` with a qualified reviewer, reset changed items to pending, and run its content-freeze gate. Do not mark review complete without the actual review.
- Publish a data inventory with storage, vendors, retention, deletion (including backups), age limits, consent path, and instructor rights attestation. Confirm current Gemini and ElevenLabs terms with the providers before real student data or course content is submitted.
- Write the one-page business case before recruiting: named buyer, test price, teacher-review hourly rate, contribution target, competitor/substitute comparison, and a named channel/list for instructors 2–10.
- Ask the pilot instructor for a priced next-term commitment. Record the answer as yes, no, or a stated condition.
- Report raw anonymized outcomes, delayed recall, return source, review time, provider/render cost, corrections, second assignment, priced ask, limitations, and uncertainty. Do not claim product-market fit or broad causal advantage from a small pilot.

**Done when:** recruitment has not started until content, privacy, consent/IRB, commercial, and protocol gates are ready; the completed pilot has a written readout with raw evidence and a go/no-go decision.

## Shared contracts and handoffs

1. **Member A publishes the API and data contract first:** version/session/set/attempt shapes, error codes, due-set fields, review states, manifest checks, and event names. Member B uses these exact shapes in the UI and browser checks.
2. **Member B supplies product and study requirements:** three-question pools, fresh delayed items, weak-objective priority, review checklist, consent language, business-case inputs, and pilot outcomes. Member A uses them in storage, validation, and reports.
3. **Both review the safety boundary:** provider calls happen only during bounded draft generation; student sessions use approved pre-rendered assets; student identifiers and answers are never sent to providers.
4. **Integrate in this order:** versioning and API contract → teacher auth and draft workflow → durable student sessions → question-first flow → due set and teacher prompt → source/cost/evaluation gates → deployed release rehearsal → pilot.
5. **One accountable owner per task:** the assigned member drives implementation and evidence; the other reviews the contract and acceptance result. Human course review, vendor-term confirmation, consent/IRB decisions, and the priced ask must be done by the appropriate people and cannot be replaced by code or automated checks.

## Explicitly deferred

- Student-selected teaching styles, guide/voice choices, and the Layer 2 engagement review.
- Multi-teacher accounts/SSO, multiple worker hosts, object storage, and broad scaling work.
- A general course library or claims of universal course coverage.
- Any live LLM or TTS generation during a student session.

Revisit these only after the pilot reports due-set return, the instructor's second assignment, measured review/cost per lecture, delayed learning results, and the priced ask.

## Source of truth

- `planning/CLIPCADEMY_V2_BOARD_SPEC.md` — pilot behavior, data model, release, privacy, study, and commercial gates.
- `planning/BOARD_REVIEW_2026-11-19.md` — board resolutions and owners.
- `planning/REDTEAM_RELEASE_PLAN.md` and `Context/readteaming/FOUNDER_REDTEAM_RESPONSE.md` — fixes already made and release evidence still required.
- `planning/USER_STORIES.md` and `planning/redteam_issues/US-50.md`–`US-55.md` — acceptance criteria and remediation stories; US-55 is in progress and its confidence/optional-clip requirements are included above.
- `planning/PRODUCT_WEAKNESSES_SOLUTIONS.md` — product decisions, evidence rules, and release checks carried into the pilot scope.
- `benchmark/README.md` — current deterministic beta benchmark and its explicit limits.
- `validation/study/RESULTS.md` and `Context/content-audit.csv` — alpha outcomes and current biology content-review status.

