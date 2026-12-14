# Data inventory (current build)

**Owner:** Team Member B (B5) with the security and privacy lead. **Status:** describes what the code on this branch
(Member A's v2 backend merged with Member B's work) actually stores and sends, so it can be checked against the spec (§3.11). The spec's pilot defaults are proposals;
where the current build differs, the row says so. **No real student may join until the open items at the end are
closed** (board resolution 3, spec mandate 10).

## What is held, where it goes, how long, how it is deleted

| Data | Where stored | Sent to | Retention | Deletion |
| --- | --- | --- | --- | --- |
| Instructor notes (uploaded PDF, .txt, .md) | `/data/courses/<course>/uploads/`, server-generated file name | **Gemini: the whole file** (PDFs as base64) when the teacher presses Make clips. The spec asks for cited excerpts of 2 KiB or less per call; this is not built yet (Member A, A3/A4). | Not enforced (spec default: life of the course plus 30 days) | Manual only: no course-delete route or cleanup job yet |
| Topic breakdown, clip scripts, questions | `/data/courses/<course>/versions/<version_id>/` and `courses.db` (`drafts`, `clips`, `questions`, `course_version_records`), one immutable set per version | ElevenLabs: narration text of each clip only | Superseded versions: 30 days, and while an unexpired student session pins them (Member A, A1) | `cleanup_superseded_versions` (logged); rejected and failed drafts have no cleanup yet |
| Rendered clips and captions | `/data/courses/<course>/media/<version_id>/`, with a SHA-256 per file in the version manifest | None (served to students of that class and pinned sessions) | As the version above | As the version above |
| Review records | `courses.db` `course_reviews`: reviewer name as typed, decision, checklist, reason, corrections, review time, upload-to-decision time, manifest hash | None | Not enforced | Manual only |
| Student session | Browser `localStorage`: session ID, 128-bit session token, class code and progress. `courses.db` `course_sessions`: session ID, **SHA-256 of the token only**, pinned version, expiry; `course_progress`: grading state and revision per topic | **No third party.** No student data is ever sent to Gemini or ElevenLabs; students never trigger a provider call | Session expires after 30 days without use, at most 60 days after joining; rows are not deleted on expiry (spec default: 180 days after the pilot ends) | Manual delete by session ID; no "My data" panel yet (spec §3.11) |
| Student answers and confidence | `courses.db` `course_attempts`: each attempt's request (selected choice, confidence, question, session ID) and result, stored durably for idempotent retries (Member A, A2) | No third party | Not enforced | Manual delete by session ID |
| Student self-study notes, outlines and generated content | `/data/courses/<course_id>/uploads/`; `courses.db` `student_study_sets`, `student_study_materials`, `generation_outlines`, jobs, drafts, clips, questions, progress; `/data/courses/<course_id>/media/` | Gemini receives uploaded files (PDF inline/base64) and generation context including set title; configured ElevenLabs TTS receives generated narration text. No separate account ID is intentionally included in provider requests. | App has no scheduled source-upload retention; content remains until set/account deletion. Provider retention depends on the actual account/tier/settings. Host log and backup retention are unknown. | Set/account deletion removes local rows/files; it cannot remove provider logs or external backups. Rehearse and document backup expiry separately. |
| Join and session rate-limit events | `courses.db` `course_join_events`: **SHA-256 of the client IP**, course, event type, time | No third party | 24 hours | Deleted automatically after 24 hours |
| Biology study app events and attempts | `/data/study.db` (participant code `P01`…, events, attempts, build ID) | No third party | Per the alpha consent form | Per the alpha consent form |
| Teacher password and session | Password: server environment variable only, sent once at sign-in. Session: `HttpOnly` `Secure` `SameSite=Lax` cookie; `courses.db` `teacher_sessions` stores only hashes of the session and CSRF tokens; the CSRF token is in the tab's `sessionStorage` | None | 8 hours | Sign-out deletes the session; expired rows are removed when next read |
| Server logs | Host logs: method, path, error type. No request bodies, keys or uploaded text | Host provider | Host default (**Decision needed**) | Host rotation |
| Backups | `learning/backup.py` archives (databases plus media) | Wherever archives are kept (**Decision needed**) | **Decision needed** (spec default: 30 days rolling) | Expiry; deletions reach backups only when old archives expire |
| Instructor contact details | Not stored by the app | — | — | — |
| Account identity and age eligibility | `courses.db` `users`: verified email, display name, role, password hash, `age_confirmed_at` timestamp | Account email provider receives verification/sign-in/password links. The app does not store the entered numeric age or date of birth. | Until account deletion; email provider retention remains to be verified | Account deletion removes the user row; external email and backups follow provider/backup retention |

## Rules the code already follows

- Classroom practice does not call model providers or send student answers/identifiers. **Student self-study is an exception:** uploaded notes and the set title are sent to Gemini during outline/generation, and generated narration can be sent to ElevenLabs. The user-provided set title can contain identifying text, so disclose this and discourage entering personal details.
- Generated drafts are private: student routes and media URLs cannot reach them without the draft's private key.
- Provider error bodies, keys and stack traces are kept out of teacher-facing errors.

## Open items (must be closed before the first student invite)

| Item | Owner | Status |
| --- | --- | --- |
| Confirm Gemini API terms: no training on submitted data, retention period, tier used | Security and privacy lead | **Not done** (must be confirmed with the provider, not assumed) |
| Student self-study audience eligibility under Gemini API age terms; prove active-paid project and document paid-tier abuse retention | Product/security owner | **Blocked**: app audience/access policy and exact API project billing are unknown; see `PILOT_PRIVACY_GATE.md` |
| Confirm ElevenLabs API terms: no training, retention period, tier used | Security and privacy lead | **Not done** |
| Send excerpts, not whole files, to Gemini; or record the whole-file upload as an accepted risk | Member A (A3/A4) | Not built |
| Retention periods and a cleanup job for uploads, sessions, attempts and rejected drafts | Member A (A1) | Partly built: superseded versions are cleaned up after 30 days; the rest is not |
| Student data access and deletion path ("My data" panel or via the instructor) | Members A and B | Not built |
| Age confirmation: new accounts self-report age 18 or older; decide whether this is adequate for launch and provider terms | Product lead | **Implemented as self-attestation; not independent age verification and does not resolve Google's app-audience restriction** |
| Instructor's attestation of rights to the notes, with timestamp | Member A (upload form) | Not built |
| Encryption at rest for `/data` and backups, or a written residual risk | Engineering lead | **Decision needed** (host dependent) |
| Rate limits on class join and session creation | Member A (A2) | **Built**: 20 joins per IP per 10 minutes, 10 sessions per IP per hour, 200 sessions per course per day |
