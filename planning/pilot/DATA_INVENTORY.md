# Data inventory (current build)

**Owner:** Team Member B (B5) with the security and privacy lead. **Status:** describes what the code on this branch
actually stores and sends, so it can be checked against the spec (§3.11). The spec's pilot defaults are proposals;
where the current build differs, the row says so. **No real student may join until the open items at the end are
closed** (board resolution 3, spec mandate 10).

## What is held, where it goes, how long, how it is deleted

| Data | Where stored | Sent to | Retention | Deletion |
| --- | --- | --- | --- | --- |
| Instructor notes (uploaded PDF, .txt, .md) | `/data/courses/<course>/uploads/`, server-generated file name | **Gemini: the whole file** (PDFs as base64) when the teacher presses Make clips. The spec asks for cited excerpts of 2 KiB or less per call; this is not built yet (Member A, A3/A4). | Not enforced (spec default: life of the course plus 30 days) | Manual only: no course-delete route or cleanup job yet |
| Topic breakdown, clip scripts, questions | `/data/courses/<course>/` and `courses.db` (`drafts`, `clips`, `questions`) | ElevenLabs: narration text of each clip only | Until the next publish replaces them; superseded content is deleted on publish | Publish replaces; no cleanup job for old files yet |
| Rendered clips and captions | `/data/courses/<course>/media/` | None (served to students of that class) | Not enforced | Manual only |
| Review records | `courses.db` (`course_reviews`, `review_events`): reviewer name as typed, checklist, corrections, reason, review time | None | Not enforced | Manual only |
| Student session | Browser `localStorage`: a random session UUID, class code and progress; `courses.db` `course_progress`: session UUID and grading state per topic | **No third party.** No student data is ever sent to Gemini or ElevenLabs; students never trigger a provider call | Not enforced (spec default: 180 days after the pilot ends) | Manual delete by session UUID; no "My data" panel yet (spec §3.11) |
| Student answers and confidence | Graded on the server; kept only in an in-memory cache to answer a re-sent request (lost on restart). **Not stored durably yet** (Member A, A2) | No third party | Process lifetime | Restart |
| Biology study app events and attempts | `/data/study.db` (participant code `P01`…, events, attempts, build ID) | No third party | Per the alpha consent form | Per the alpha consent form |
| Teacher password | Server environment variable; teacher's browser `sessionStorage` for that tab only | None | Tab lifetime | Closing the tab |
| Server logs | Host logs: method, path, error type. No request bodies, keys or uploaded text | Host provider | Host default (**Decision needed**) | Host rotation |
| Backups | `learning/backup.py` archives (databases plus media) | Wherever archives are kept (**Decision needed**) | **Decision needed** (spec default: 30 days rolling) | Expiry; deletions reach backups only when old archives expire |
| Instructor contact details | Not stored by the app | — | — | — |

## Rules the code already follows

- No student identifier, answer or free text is sent to a model provider; providers are called only while a teacher's
  draft is generated (`video/course/`), never in a student request.
- Generated drafts are private: student routes and media URLs cannot reach them without the draft's private key.
- Provider error bodies, keys and stack traces are kept out of teacher-facing errors.

## Open items (must be closed before the first student invite)

| Item | Owner | Status |
| --- | --- | --- |
| Confirm Gemini API terms: no training on submitted data, retention period, tier used | Security and privacy lead | **Not done** (must be confirmed with the provider, not assumed) |
| Confirm ElevenLabs API terms: no training, retention period, tier used | Security and privacy lead | **Not done** |
| Send excerpts, not whole files, to Gemini; or record the whole-file upload as an accepted risk | Member A (A3/A4) | Not built |
| Retention periods and a cleanup job for uploads, media and sessions | Member A (A1) | Not built |
| Student data access and deletion path ("My data" panel or via the instructor) | Members A and B | Not built |
| Age confirmation: pilot limited to students 18 or older | Instructor and product lead | **Decision needed** |
| Instructor's attestation of rights to the notes, with timestamp | Member A (upload form) | Not built |
| Encryption at rest for `/data` and backups, or a written residual risk | Engineering lead | **Decision needed** (host dependent) |
| Rate limits on class join and session creation | Member A (A2) | Not built |
