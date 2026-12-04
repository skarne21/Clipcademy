# Member A GitHub issue drafts

Published as [A1 #97](https://github.com/skarne21/Clipcademy/issues/97), [A2 #98](https://github.com/skarne21/Clipcademy/issues/98), [A3 #99](https://github.com/skarne21/Clipcademy/issues/99), and [A4 #100](https://github.com/skarne21/Clipcademy/issues/100). The issue descriptions preserve the user stories and acceptance criteria below.

## A1 — Versioned course storage and safe publication

**User story**

As an instructor, I want each generated course revision reviewed and published as an immutable version, so students keep using the last approved class while a replacement is incomplete, rejected, or under review.

**Acceptance criteria**

- Migrate existing beta course data without losing content; migrated content starts as draft pending review.
- Persist version records with allowed state transitions: draft, generating, ready for review, approved, rejected, failed, and superseded.
- Scope all generated content, review records, jobs, sessions, and media manifests to a version and store version assets in immutable directories.
- Approval requires a complete manifest, matching file hashes, and `If-Match`; stale review returns `409 REVIEW_STALE`.
- Switch the active version and write the approval record atomically; failed or rejected replacements leave active content unchanged.
- New sessions pin the active approved version; existing sessions and their media remain available for their pinned version.
- Retain superseded versions for 30 days and while referenced by an unexpired session; cleanup logs deletions and skips references.

**Implementation**

- [#97](https://github.com/skarne21/Clipcademy/issues/97): immutable version directories, hash-bound
  approval/rejection, version state transitions, session-pinned media, cleanup retention, and migration coverage in
  [`learning/courses.py`](../../learning/courses.py), [`learning/course_worker.py`](../../learning/course_worker.py),
  and [`learning/test_courses.py`](../../learning/test_courses.py).

## A2 — Durable, version-pinned student attempts

**User story**

As a student, I want my anonymous session and answer progress to survive refreshes and server restarts, so a lost response or a new approved course revision does not corrupt my work.

**Acceptance criteria**

- Create a random 128-bit session token at join, store only its hash, keep it out of URLs and logs, and enforce the specified expiry limits.
- Pin each session to a course version; an approval change affects new sessions only.
- Persist set state, objective state, attempts, revisions, and idempotency results in SQLite.
- Validate session, set, version, question, selected choice, expected revision, and order against server-owned state; never trust client remediation/completion fields.
- Require `sure`, `unsure`, or `guessed` on v2 attempts with structured JSON `400` errors while preserving the `BIO101` contract.
- Commit each accepted attempt and state transition atomically. Identical retries return the stored result after restart; a reused ID with changed content returns `409 ATTEMPT_ID_REUSED`.
- Conflicts include a safe progress snapshot; refresh/restart/regeneration preserve progress.
- Test join-attempt, session creation, and per-course join limits; keep legacy `BIO101` isolated from v2 metrics and data.

**Implementation**

- [#98](https://github.com/skarne21/Clipcademy/issues/98): durable attempts, session-token hashing, version pinning,
  transaction/idempotency/conflict behavior, and join limits in [`learning/courses.py`](../../learning/courses.py),
  [`learning/test_courses.py`](../../learning/test_courses.py), and
  [`learning/test_course_loop.py`](../../learning/test_course_loop.py).

**Implementation link**

- Current branch change: durable course attempt idempotency result and progress transaction in `learning/courses.py`, with restart/reuse coverage in `learning/test_course_loop.py`.

## A3 — Teacher sessions and hardened upload/API boundary

**User story**

As an instructor, I want secure teacher sessions and safe upload validation, so only authorized, bounded inputs reach generation and sensitive provider details never leak to the browser.

**Acceptance criteria**

- Replace browser bearer-password storage with expiring `HttpOnly`, `Secure`, `SameSite=Lax` server sessions; add sign-out and CSRF protection to every mutation.
- Enforce failed-sign-in policy, production origin allowlist, and edge rate limits on upload/generation.
- Validate file count, raw and combined bytes, PDF pages, file validity, UTF-8, and provider-payload size before job creation or paid calls.
- Store uploads under server-generated names; reject empty, encrypted, malformed, invalid-encoding, and over-limit files with structured safe errors.
- Treat uploaded content as inert data; enforce renderer CPU/memory/runtime limits where supported and document residual host limits.
- Never expose provider response bodies, keys, uploaded text, or stack traces in client responses/logs.

**Implementation**

- [#99](https://github.com/skarne21/Clipcademy/issues/99): cookie and CSRF auth, origin checks, server-generated
  upload names, validation, persistent per-IP upload and generation throttles, and sanitized errors in
  [`learning/courses.py`](../../learning/courses.py); browser auth in [`web/src/platform/`](../../web/src/platform/);
  host memory-limit guidance in [`DEPLOY.md`](../../DEPLOY.md).

## A4 — Bounded, costed, traceable generation

**User story**

As the pilot operator, I want generation pinned to known model/prompt versions and bounded by time, concurrency, retries, and spend, so a failed or incomplete job cannot incur runaway cost or appear ready to publish.

**Acceptance criteria**

- Pin an exact dated Gemini model ID and prompt version; reject moving aliases. Record model, prompt, voice, renderer, style-card, and manifest versions per course version and include them in cache keys.
- Preflight provider credentials, pilot limits, payload size, disk, and estimated spend; fail before paid work when a check fails or estimate is unavailable.
- Enforce the job deadline, provider timeout, concurrency ceiling, retry classification, one schema repair, and cost cap; never blindly retry an uncertain paid call after restart.
- Log provider call metadata, retries, estimates/actual charges when available, render time, failures, and job IDs without sensitive payloads.
- Run automated source checks before voice spend; text quotations match exactly and PDF source checks are teacher-checkable.
- Only mark a draft ready when required questions, feedback, clips, captions, transcripts, source checks, and manifest hashes are complete.
- Build the golden set and seeded-error corpus; persist evaluation runs and link model/prompt changes to passing recorded evaluations.
- Cover timeout, retry, cap, schema, missing key, failed render, restart, and partial-output behavior with fake-provider tests.

**Implementation**

- [#100](https://github.com/skarne21/Clipcademy/issues/100): pinned Gemini requests, provider budgets/deadlines,
  course-scoped ElevenLabs retry and accounting, immutable manifests, completeness checks, and preflight tests in
  [`video/course/`](../../video/course/), [`learning/test_course_preflight.py`](../../learning/test_course_preflight.py),
  and [`learning/course_worker.py`](../../learning/course_worker.py).
- The seeded source-error corpus and evaluation/persistence runner are in
  [`video/course/eval_source.py`](../../video/course/eval_source.py) and
  [`video/course/EVALUATION.md`](../../video/course/EVALUATION.md). A 32-item set for biology Lectures 19–22 is now
  labeled in [`video/course/eval/biology-lectures-19-22-golden-v1.json`](../../video/course/eval/biology-lectures-19-22-golden-v1.json)
  using assistant teacher-role judgments at the user's direction. The labels remain provisional pending independent
  instructor sign-off; the evaluation measures exact citation matching, not full semantic correctness.
