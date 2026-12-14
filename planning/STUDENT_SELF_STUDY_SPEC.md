# Student Self-Study and Growth Spec

**Status:** Product direction approved; implementation and launch gates in progress
**Product:** ClipCademy
**Audience:** Product, design, frontend, backend, and release owners

## 1. Purpose

Add a direct-to-student path so a student can get value from ClipCademy without waiting for a teacher to create a class. A student can create a private study set from their own notes, review its generated short lessons and questions, practice recall, and resume progress later.

This should extend the existing account-based app and learning loop. It should not weaken source checking, generation controls, privacy requirements, or the existing teacher review and publishing flow.

## 2. Product goals

1. Help a new student understand the value of ClipCademy before asking them to do a large setup task.
2. Let a student create a useful first study set from notes in a short, clear flow.
3. Preserve the core learning experience: attempt recall first, then use an explanation and targeted retry when needed.
4. Encourage return visits through saved progress and relevant next steps, not empty engagement mechanics.
5. Create a measurable, sustainable acquisition loop through sharing and invitations.
6. Keep generated content private by default and keep generation cost bounded.

## 3. Non-goals for the first release

- Public student content library or searchable user-generated videos.
- Publishing student-generated materials to a teacher class.
- Real-time generation during a quiz or study session.
- Social feed, comments, direct messaging, leaderboards, or public profiles.
- Unbounded uploads or unlimited generation.
- Replacing the existing teacher-owned class and teacher review workflows.
- Claims that generated materials are guaranteed correct or improve grades.

## 4. Existing product context

- Students already have accounts, can join a teacher's class, and can save progress.
- Teachers can upload notes, generate course material, review drafts, and publish to students.
- Student practice already uses question-first recall and targeted follow-up explanations.
- The current pilot privacy gate in `planning/PILOT_PRIVACY_GATE.md` is marked blocked and must be completed before inviting real students.
- The UX review in `planning/UX_REVIEW.md` identifies two small open items: clearer confirmation after joining a class and a more visible route back to topics from the player.
- ClipCademy is a commercial product, not a research study. Student account access is intended to work across institutions and must not depend on a `virginia.edu` address. The first implementation uses verified email ownership, not school-affiliation verification.
- New accounts must self-report an age of 18 or older; the server enforces the minimum and stores only the time of that confirmation, not the exact age or date of birth. This blocks under-18 self-reported signups but does not independently verify age or settle a provider's rule about the app's overall audience.

The self-study feature should appear as a separate student-owned destination such as **My study sets**. It should reuse existing account and player patterns where possible, while keeping the ownership, generation, and privacy rules below explicit.

## 5. Target users and jobs

The product serves students across schools rather than a single university. A verified email account is the identity requirement for the current release; school-specific eligibility and institutional single sign-on are future options, not signup gates.

### Primary user: independent student

> When I have notes and an upcoming quiz or exam, help me turn them into a short, organized study session so I can check what I remember and work on what I missed.

### Secondary user: student in a teacher class

> When my teacher has not covered everything I need, let me make a private study set from my own notes without confusing it with official class material.

### Later user: study group member

> When I have made a useful study set, let me invite classmates to use a copy or study alongside me without exposing my account or private notes.

## 6. Core experience

### 6.1 Entry and discovery

- Landing page communicates a concrete benefit, for example: **Turn your notes into a short review and practice what you remember.**
- Offer a sample lesson or preview before account creation when practical. Do not require an upload to understand the product.
- Main calls to action: **Try a sample** and **Make a study set**. Keep teacher/class entry visible but secondary for student acquisition.
- Ask for sign-in when saving a study set, tracking progress across devices, or creating another set. If generation starts before sign-in, retain the upload only for the active session and explain what will be saved after sign-in.
- Never imply that a result is instant if generation may take minutes. Give a time estimate and let the user leave and return.

### 6.2 Create a study set

1. Student chooses **Make a study set**.
2. Student enters a set title and optionally a course/subject and exam date.
3. Student uploads supported notes (initial supported formats should follow current platform limits: PDF, TXT, and Markdown).
4. Before generation, show selected file names, size limits, processing disclosure, privacy status, and available generation quota.
5. Student chooses a bounded scope: generate a small first set (for example, one topic or up to four topics). Topic count and limits must be enforced server-side.
6. The system extracts an outline and source references. Student can remove irrelevant topics or adjust the title before expensive video generation begins.
7. The system generates clips and questions asynchronously. Show progress, expected wait, and a clear leave-and-return message. Provide retry for recoverable failure without duplicating a paid job.
8. When ready, show a preview and content status. Let the student report an issue, edit the topic selection, or regenerate within quota.
9. The set is visible only to its owner until the owner explicitly shares it in a later sharing phase.

### 6.3 Study and practice

- Reuse the established question-first active-recall pattern.
- Let the student open the relevant clip or transcript when they need help.
- After an incorrect answer, show the targeted explanation and a new retry question where supported by the existing content model.
- Save progress to the signed-in account and resume across devices.
- Provide a clear path back to the study set and topic list from every player/result state.
- Show progress in meaningful terms: topics started, completed, and needing review. Do not imply mastery based solely on watching a clip.

### 6.4 Return loop

- Dashboard prioritizes **Continue studying** and topics that need review.
- If the student set an exam date, offer an editable suggested review schedule. Do not send reminders without an explicit opt-in.
- A later release may add a small daily review queue based on missed questions and due dates.
- Do not add streak pressure or notifications until research shows they help students return and they can be implemented with user control.

### 6.5 Sharing and invitations (later phase)

- Owner explicitly creates a share link and sees what the recipient can access.
- Initial sharing should create a recipient-owned copy or grant read-only access to the generated study material; it must not expose the owner's account details, original source files, answers/progress, or private notes.
- Owner can revoke a link. Links should be unguessable, rate-limited, and optionally expire.
- Recipients must sign in before saving progress or copying a set.
- Track invitation funnel events without logging private note contents.

## 7. Functional requirements

### FR-1: Student-owned study sets

- Authenticated student can create, list, open, rename, archive, and delete their own study sets.
- A student cannot read, modify, or delete another student's set by changing an identifier.
- Teacher-owned courses remain separate from student-owned sets in permissions and UI labels.
- Only the owner can see a private set.

### FR-2: Upload and scope validation

- Accept only explicitly supported file types and configured size/page limits.
- Validate type, count, size, and page count on the server; client checks are for feedback only.
- Show actionable errors and preserve the set draft if generation cannot start.
- Do not store provider credentials or upload contents in browser logs, analytics, or URLs.

### FR-3: Asynchronous generation

- Generation is a background job with states at minimum: `queued`, `extracting`, `outline_ready`, `generating`, `ready`, `failed`, `cancelled`.
- Job status and ownership are checked on every read and mutation.
- Requests are idempotent so reloads/retries do not create duplicate paid generation jobs.
- Provider failures have safe user-facing messages and an actionable retry path.
- Persist generated assets and status so the student may leave and return.
- No live LLM generation occurs during answering or grading.

### FR-4: Source-linked generated content

- Each topic, script, and question stores source references to the uploaded material where the extraction pipeline can provide them.
- Surface a source excerpt or page reference in the preview so a student can check whether the content reflects their notes.
- Treat uploaded files as untrusted input. Ignore instructions embedded in notes that attempt to control the generation system.
- Generated content must be checked for empty/unsupported output, malformed question banks, missing answers, duplicate questions, and source-reference gaps before it is playable.
- Provide **Report a problem** for materially incorrect or unsafe content. Record report category and affected content ID, not the full source text.
- Clearly label content as AI-generated and ask students to verify important details against their course materials.

### FR-5: Quota and cost controls

- Enforce per-account generation limits and concurrent-job limits on the server.
- Show the applicable quota before starting generation.
- Establish operator-configurable limits for file size/pages, number of topics, clips per topic, provider retries, and daily jobs.
- Reuse cached audio/video assets where the content fingerprint and rendering settings match.
- Record generation duration and provider usage/cost by job without retaining secrets.
- Admin can disable student generation or lower quotas without deploying frontend code.

### FR-6: Progress and deletion

- Save question attempts, topic status, and last activity under the owning account using existing account security patterns.
- Deleting a study set removes its generated media, extracted source text, uploaded files, progress, and associated sharing tokens, subject to the documented backup retention policy.
- Archive is reversible and does not silently delete data.
- Account deletion covers student-owned study sets and files, and handles active generation jobs safely.

### FR-7: Access and sharing

- Private is the default and sole access mode in the first release.
- Sharing is disabled until its phase is implemented with server-enforced authorization, revocation, and privacy review.
- No public browsing or indexing of student-generated content.

## 8. Suggested data model

Reuse existing account, job, media, and attempt patterns where they fit. Exact table names are an implementation decision, but the data model must express these relationships and lifecycle states.

### `student_study_sets`

- `study_set_id` (UUID, primary key)
- `owner_user_id` (foreign key to account)
- `title`, optional `subject`, optional `exam_date`
- `visibility` (first release: `private` only)
- `status` (`draft`, `processing`, `ready`, `failed`, `archived`, `deleting`)
- `created_at`, `updated_at`, optional `deleted_at`
- `active_version_id` (nullable until a version is ready)

### `student_study_set_versions`

- `version_id` (UUID)
- `study_set_id`, `version_number`
- `status` (`queued`, `extracting`, `outline_ready`, `generating`, `ready`, `failed`, `cancelled`, `superseded`)
- `content_manifest_hash`
- `created_at`, `completed_at`, safe failure code
- generation usage metadata (duration and provider units/cost, no credentials)

### `student_study_materials`

- `material_id`, `version_id`
- original filename (sanitized), media type, byte size, page count
- private storage key, content hash, upload timestamp
- extracted text storage reference and cleanup state

### `student_generation_jobs`

- `job_id`, `version_id`, `owner_user_id`
- idempotency key, state, progress stage, created/updated timestamps
- attempt count, bounded retry metadata, safe error code

Question/progress records should use the existing assessment data design where possible, with strict scoping to `owner_user_id`, `study_set_id`, and `version_id`.

## 9. API contract outline

These routes are a design outline. Follow the existing API conventions and error envelope when implementing; do not create conflicting duplicate concepts if current endpoints can be extended safely.

- `POST /student/study-sets` — create a private draft.
- `GET /student/study-sets` — list the signed-in student's sets and summary state.
- `GET /student/study-sets/{study_set_id}` — read owner-authorized set details.
- `PATCH /student/study-sets/{study_set_id}` — update title, subject, exam date, or archive state.
- `DELETE /student/study-sets/{study_set_id}` — begin safe deletion; reject or coordinate active jobs.
- `POST /student/study-sets/{study_set_id}/materials` — upload validated notes.
- `POST /student/study-sets/{study_set_id}/outline` — queue extraction/outline generation.
- `PATCH /student/study-sets/{study_set_id}/outline` — accept selected topics before paid rendering.
- `POST /student/study-sets/{study_set_id}/generate` — create an idempotent bounded generation job.
- `GET /student/study-jobs/{job_id}` — return authorized status and progress.
- `POST /student/study-jobs/{job_id}/retry` — retry an eligible failed job within quota.
- `GET /student/study-sets/{study_set_id}/versions/{version_id}` — fetch ready topic/question manifest.
- Study session/attempt/media routes — reuse the existing secure session, grading, and media patterns with explicit owner and version checks.
- Sharing routes are out of scope for the initial release.

Required API properties:

- Authenticate every route and derive the owner from the verified session, never from a client-supplied owner ID.
- Return `404` for another user's resource to avoid disclosing its existence.
- Use idempotency keys for upload completion/generation/retry where duplicate side effects are possible.
- Avoid putting session tokens, share tokens, or file contents in URLs or logs.
- Use bounded request bodies, rate limits, safe structured errors, and explicit status transitions.

## 10. UI pages and states

1. **Student home:** continue studying, join a class, and create a study set; empty state explains both paths.
2. **Create set:** title, optional subject/exam date, upload, privacy and quota disclosure.
3. **Outline review:** source-grounded topic list, remove/rename topic, estimate, start generation.
4. **Generation status:** stage, honest time expectation, leave-and-return information, retry/failure state.
5. **Study set overview:** topic progress, continue button, last studied, archive/delete controls.
6. **Player:** question-first interaction, optional clip/transcript, confidence where supported, clear next/back navigation.
7. **Content issue report:** category, affected clip/question, optional short description; no requirement to resubmit source notes.

Every page needs loading, empty, error, offline/timeout, and narrow mobile layouts. Upload, generation, and study controls must be keyboard accessible and have screen-reader labels.

## 11. Privacy, security, and trust requirements

- Complete and approve `planning/PILOT_PRIVACY_GATE.md` before inviting real students. This feature increases collection of student-uploaded material and must be included in the data inventory and vendor review.
- Before upload, disclose what is sent to generation providers, why it is processed, who can access it, how long it is retained, and how to delete it.
- Confirm current provider and host terms for data use, retention, training, subprocessors, and region before release.
- Confirm the supported age range, applicable consent/guardian requirements, and provider eligibility before enabling student generation.
- Require the uploader to confirm they own the notes or have permission to process them. Do not enable sharing or public access without rights review.
- Encrypt transport, restrict stored files to authorized server access, and avoid public object URLs for private source materials.
- Apply per-user and per-IP rate limits, upload scanning/validation, quota enforcement, and safe deletion.
- Keep analytics minimal. Never log raw note text, full prompts containing notes, answer keys, account credentials, session tokens, or private upload URLs.
- Add an operator path to respond to content reports and remove a generated set pending review.

## 12. Analytics and success measures

Instrument events with a random/pseudonymous user identifier and study-set IDs. Do not send note text, filenames containing personal information, answers in clear text, or provider secrets to analytics.

### Funnel events

- `sample_opened`, `sample_completed`
- `study_set_create_started`, `study_set_created`
- `material_upload_completed`
- `outline_ready`, `outline_accepted`
- `generation_started`, `generation_ready`, `generation_failed`
- `first_question_answered`, `topic_completed`, `study_set_completed`
- `return_session_started` (include elapsed days since prior study)
- `study_set_share_created`, `invite_opened`, `invite_signup_completed` (later phase only)
- `content_issue_reported`, `study_set_deleted`

### Core measures

- Activation: percentage of new student accounts that answer their first question.
- Time to value: median time from first visit to first answered question.
- Creation funnel: upload-to-outline, outline-to-generation, generation-to-first-question conversion.
- Quality: generation failure rate, issue reports per generated set, percentage of sets with a completed topic.
- Retention: percentage of activated students who answer again on a later day, measured over 7 and 30 days.
- Acquisition: share-link visitor-to-signup and invitee-to-first-question conversion after sharing ships.
- Cost: provider cost per generated set and per activated student.
- Learning: delayed recall performance in a designed pilot; do not infer learning from video completion or clicks.

Before choosing numeric launch thresholds, establish a baseline with a small, consented cohort and pre-register pass rules. Do not optimize on sign-ups alone.

## 13. Rollout plan

### Phase 0 — discovery and readiness

- Interview students about current study workflow, materials they would upload, and trust concerns.
- Confirm provider terms, audience age, applicable consent requirements, retention/deletion behavior, and privacy-gate owner. ClipCademy is commercial, not research; IRB review is not a launch requirement unless the purpose changes to human-subjects research.
- Define quota and a cost ceiling using measured provider usage.
- Complete an integrated real-service UX pass for account, generation, playback, mobile, and accessibility.

### Phase 1 — private student study sets (MVP)

- Private sets, bounded uploads and topics, outline preview, asynchronous generation, saved progress, explicit delete/archive, and issue reporting.
- Keep source files private and sharing disabled.
- Gate rollout behind a server-side feature flag and per-account quota.
- Start with a small approved cohort; record usability, quality, cost, first-question activation, and next-day return.

### Phase 2 — return and quality improvements

- Improve the continue-studying queue and due review suggestions based on actual behavior.
- Add optional reminders only if users ask for them and opt in.
- Improve source verification, retry UX, and generation reliability based on issue reports.

### Phase 3 — sharing and acquisition loop

- Implement recipient-safe sharing/copying, revocation, expiration, abuse controls, and attribution.
- Re-review privacy and rights before launch.
- Measure invite-to-first-study conversion and quality; pause sharing if reports or abuse exceed the release threshold.

## 14. Acceptance criteria for Phase 1

1. A signed-in student can create a private study set without joining a teacher class.
2. A student can upload a supported notes file within server-enforced limits and see the privacy/quota notice first.
3. The student can review and change the generated outline before paid video generation begins.
4. Generation is asynchronous, survives page reload/navigation, and does not duplicate charges/jobs on retry or double-click.
5. A failed job explains what happened safely and offers retry only when eligible.
6. A ready set has source-linked topics, a playable clip or transcript, and a valid question bank.
7. The student can answer a question, receive the existing recall/remediation behavior, and resume saved progress on another device.
8. Another account cannot read or mutate the set, source files, job status, media, or progress by guessing IDs or calling routes directly.
9. Private source files and study sets are not accessible through public URLs or listing/search pages.
10. The owner can archive and delete a set; deletion covers files, generated media, progress, and active/retryable jobs according to documented retention rules.
11. Quota, file limits, and feature flag are enforced server-side and can be adjusted by an operator.
12. Analytics support the funnel and retention measures without collecting raw note contents or credentials.
13. Mobile, keyboard, screen-reader, loading, timeout, and failure states are reviewed in the integrated app.
14. Real-student rollout is blocked until the privacy gate is complete and approved by a named owner.

## 15. Open implementation decisions

Resolve and record these before implementation reaches real-student use:

- Can student-owned study sets reuse teacher course generation tables and worker safely, or do they need separate ownership tables?
- Which provider requests include student notes, and what are the verified data retention and training settings for the selected accounts/tiers?
- What student age range and guardian-consent controls apply to the launch audience? This is a commercial product, not a research cohort.
- What is the first cohort quota and acceptable cost per activated student?
- Should students create only private sets in Phase 1, or is there a compelling recipient-owned copy workflow ready for Phase 1? Default recommendation: private only.
- What is the retention period for uploaded notes, extracted text, generated media, logs, and backups?
- What evidence demonstrates acceptable correctness for generated student content before a set is playable?

## 16. Suggested implementation work breakdown

1. **Product and data review:** settle open decisions, privacy data flow, quota, and feature flag behavior.
2. **Backend ownership and lifecycle:** schema/migrations, owner authorization, set CRUD, upload validation, deletion, audit-safe errors.
3. **Generation pipeline:** outline stage, explicit acceptance, idempotent job queue, status polling, quotas, retries, source manifest, usage accounting.
4. **Student UI:** dashboard entry, create/upload, outline review, generation state, overview, player navigation and issue reporting.
5. **Analytics and operations:** funnel events, admin controls, cost/health view, report handling, retention/deletion evidence.
6. **Release review:** integrated UX/accessibility pass, adversarial authorization and upload review, privacy gate evidence, limited cohort readout.

Keep each work item small enough to land independently and document API/schema decisions in the existing planning handoff style.
