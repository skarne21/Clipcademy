# Pilot privacy readiness gate

**Purpose:** this gate must be complete before inviting any real student. It implements Mandate 10 and the data protection decisions in [`CLIPCADEMY_V2_BOARD_SPEC.md`](CLIPCADEMY_V2_BOARD_SPEC.md). A checked box means evidence was reviewed and linked; creating this file or passing CI does not count as completion.

**Current decision: BLOCKED.** All evidence fields below must be completed and reviewed by the named privacy/release owner before the first real student invitation. Keep this file with the release record for each pilot cohort.

## Data inventory

Record exact table/file locations, people and providers who can access the data, retention, deletion behavior (including backups), and the evidence reviewed. The locations below are initial code-based leads, not a completed privacy assessment.

| Data | Known location | Recipients / access to verify | Retention and deletion evidence | Status |
|---|---|---|---|---|
| Account identity, password hashes, sessions, sign-in and reset tokens | `courses.db`: `users`, `account_sessions`, `account_tokens`, `account_signin_codes`, `account_trusted_devices` | App operators, database/backup operators, email provider for verification/reset/sign-in messages | Complete policy and verify account deletion plus backup expiry | Pending |
| Student answers, progress and clip views | `courses.db`: `course_sessions`, `course_progress`, `course_attempts`, `course_clip_views` | Student; teachers with access to their own class reports; app/database operators | Verify account deletion, class/unit deletion, retention window, and backup expiry | Pending |
| Teacher notes and generated course material | `/data/courses/<course_id>/uploads`, database course/version tables, generated media under `/data/courses` | Owning teacher, authorized students after publication, app operators; verify Gemini/ElevenLabs data handling from the actual request paths | Verify deletion, superseded-version cleanup, and backup expiry | Pending |
| Email messages and link/code credentials | SMTP provider in production; local JSON outbox under `/data/emails` in local mode | Account owner, SMTP provider, app operators; verify that links/codes and logs are not retained longer than needed | Document expiry, local outbox cleanup, provider retention, and deletion | Pending |
| Feedback, waitlist and operational logs | `courses.db`: `feedback`, `waitlist`; host/container logs | Admins and app operators; provider access if logs are exported | Set retention and document deletion/export procedure | Pending |
| Backups and study exports | Backup archives and any export locations used by the pilot | Name the storage location and every person/service with access | Set encryption, off-volume location, rolling retention, and deletion evidence | Pending |

## Required evidence before invitation

- [ ] **Inventory reviewed:** every student-data type has a precise location, recipient, purpose, retention period, deletion path, and backup treatment. Evidence: `<link or path>`.
- [ ] **Vendor terms reviewed:** record the exact Gemini, ElevenLabs, email, hosting, and backup products/tiers; confirm data use, training, retention, region, and subprocessors against current terms. Evidence/date: `<link or path>`.
- [ ] **Age and audience confirmed:** the pilot is limited to students aged 18 or older, or a separate approved process for younger participants is documented. Evidence: `<link or path>`.
- [ ] **Consent and institutional review resolved:** publish the plain-language consent/data notice; record UVA's IRB determination or exemption before recruitment. Evidence/date: `<link or path>`.
- [ ] **Instructor rights recorded:** each instructor attests that uploaded notes are theirs or they have permission to process them. Evidence: `<form or release record>`.
- [ ] **Deletion and retention rehearsed:** verify student and teacher account deletion, course cleanup, backup expiry, and a deletion request contact. Record a dated rehearsal. Evidence: `<link or path>`.
- [ ] **Access and incident owner named:** identify the person responsible for access reviews, deletion requests, incidents, and student questions. Owner/contact: `<name and contact>`.
- [ ] **Release owner approval:** reviewer name and date: `<name, date>`.

## Release rule

Do not create or distribute real student invitations while any required item is Pending, missing evidence, or has an unresolved vendor/privacy question. A demo with synthetic/test accounts is not a real-student pilot and must use separate demo data. Link the completed gate and reviewer approval in [`RELEASE_RUNBOOK.md`](RELEASE_RUNBOOK.md) and the release record.
