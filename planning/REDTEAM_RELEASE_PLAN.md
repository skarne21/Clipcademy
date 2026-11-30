# Red-team remediation and pilot gate

This plan supersedes the course platform's automatic publication rule in historical US-44/#84. The red-team report reviewed `part-2-beta` at `6e0e90a`; this implementation is on the current remediation branch. Existing story history remains intact.

## Founder decision

Ship a **teacher-reviewed pilot**, not an automatically published course generator. The smallest credible product is a class that survives provider failures, keeps prior content available while a replacement is reviewed, and gives a student a clear path when the class changes. Do not use learning or completion numbers for credit until the server owns progress state. A single trusted teacher can use the shared password for the technical pilot; individual teacher identities are required before the multi-teacher pilot.

## GitHub user stories

| Story | Purpose | Local status | Release gate |
| --- | --- | --- | --- |
| [US-50/#90](https://github.com/skarne21/Clipcademy/issues/90) | Bounded generation, safe regeneration, versioned classes | Code and fake-provider tests pass | Run a real 429/failed-render canary without touching a live class |
| [US-51/#91](https://github.com/skarne21/Clipcademy/issues/91) | Typed grading, bounded attempts, server-held progress | Code and grading tests pass | Recheck hosted API response shape |
| [US-52/#92](https://github.com/skarne21/Clipcademy/issues/92) | Private draft and named teacher review before Publish | API and browser tests pass | A teacher reviews a real generated class and PDF quotes |
| [US-53/#93](https://github.com/skarne21/Clipcademy/issues/93) | Throttled sign-in, scoped deletes, CORS and upload limits, safe errors | Code and tests pass for one trusted teacher | Rotate the shared password; add identities before a second teacher |
| [US-54/#94](https://github.com/skarne21/Clipcademy/issues/94) | Repeatable release checks, load and content review | Workflow and smoke checks added | CI green, actual phone and hosted run, named per-course review record |

## Implementation sequence and TDD evidence

1. **Stop the production failures.** Red `29ddb5a` reproduced the Gemini hang, lost class content, and malformed grading input. Green `2b38273` released dependent work, staged rendered records, replaced content transactionally, and validated IDs.
2. **Bound resources.** Red `06c87d9` covered retries, attempt cache, and combined upload size. Green `8622ae8` added retry/backoff with a 100-call per-job Gemini cap, a 10,000-entry course attempt LRU, and a 14 MiB combined-upload gate.
3. **Review before Publish.** Red `72144a2`, `6588ae0`, and `e34a1d3` covered private drafts, class versions, and named review. Green `e5a61bc` added a private preview, teacher publication, versioned student sessions, scoped deletes, throttled teacher sign-in, and review records.
4. **Protect progress and error details.** Red `b7098ed`, `ef5ae3d`, and `c576b6c` reproduced forged progress, provider response leakage, and raw study API errors. Green `f4a8331` moved course progress to SQLite and sanitized provider and server errors.
5. **Check the product flow.** `learning/test_redteam_load.py` drains three queued jobs and grades 40 concurrent student sessions. `web/e2e/teacher-review.mjs` covers upload, generation, private preview, review, publication, and student access. `web/e2e/class-loop.mjs` covers the student flow. The GitHub Actions release workflow runs these on Linux with Remotion and Pillow.

## Exact acceptance checks for older stories

- **US-20 and US-27:** A named reviewer scores each clip on a 1–5 readability rubric. The pilot records clip completion and drop-off from `events.csv`; the decision report uses the planned ≥70% topic-completion bar.
- **US-30, US-34 and US-48:** Unknown class code returns JSON 404 with `error.field=code`; an unpublished class returns JSON 409 with `error.field=course`; a wrong teacher password returns JSON 401 and repeated attempts return 429. Combined uploads over 14 MiB return 413 before a job is queued.
- **US-39:** Record date, commit SHA, hosted URL, device/browser, real provider job result, and student join/answer result in the pilot log. “Live run” alone is not evidence.
- **US-44:** Historical automatic publication is superseded by US-52. New courses are private drafts. A teacher provides a name and checks clips, questions, and source quotes before publication. The stored review includes course version and UTC time.
- **Generated content review:** For each clip, watch the full 9:16 video with sound, check caption timing and legibility, compare narration and diagrams to the source, check that the v2 follow-up explains the idea differently, and verify PDF excerpts against the uploaded PDF. Check each question, answer, and feedback. Record corrections before Publish.

## Release decision

Keep #94 open until the Linux workflow passes on the pushed commit and a real teacher reviews a generated course on a hosted build and an actual phone. Keep the multi-teacher launch gated on individual teacher identities. Do not treat the local fake-provider tests or the mocked browser flow as proof that Gemini, ElevenLabs, and Remotion work with live keys.
