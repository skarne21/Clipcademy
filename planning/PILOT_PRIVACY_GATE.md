# Pilot privacy readiness gate

**Purpose:** this gate must be complete before inviting any real student. It implements Mandate 10 and the data protection decisions in [`CLIPCADEMY_V2_BOARD_SPEC.md`](CLIPCADEMY_V2_BOARD_SPEC.md). A checked box means evidence was reviewed and linked; creating this file or passing CI does not count as completion.

**Current decision: BLOCKED.** All evidence fields below must be completed and reviewed by the named privacy/release owner before the first real student invitation. Keep this file with the release record for each pilot cohort.

## Data inventory

Record exact table/file locations, people and providers who can access the data, retention, deletion behavior (including backups), and the evidence reviewed. The locations below are initial code-based leads, not a completed privacy assessment.

| Data | Known location | Recipients / access to verify | Retention and deletion evidence | Status |
|---|---|---|---|---|
| Account identity, password hashes, sessions, sign-in and reset tokens | `courses.db`: `users`, `account_sessions`, `account_tokens`, `account_signin_codes`, `account_trusted_devices` | App operators, database/backup operators, email provider for verification/reset/sign-in messages | Complete policy and verify account deletion plus backup expiry | Pending |
| Student answers, progress and clip views | `courses.db`: `course_sessions`, `course_progress`, `course_attempts`, `course_clip_views` | Student; teachers with access to their own class reports; app/database operators | Verify account deletion, class/unit deletion, retention window, and backup expiry | Pending |
| Student-uploaded notes and private generated study sets | `/data/courses/<course_id>/uploads` and generated media; `courses.db`: `student_study_sets`, `student_study_materials`, `generation_outlines`, job, draft, clip, question, and progress tables | Student account owner; app/database/storage operators; Gemini receives whole uploaded files and prompts; configured ElevenLabs TTS may receive generated narration text | Set deletion and account deletion remove app records/files; external provider retention and host backups are outside this deletion path. Define and test retention/backup expiry. | Pending; provider/audience blocker |
| Teacher notes and generated course material | `/data/courses/<course_id>/uploads`, database course/version tables, generated media under `/data/courses` | Owning teacher, authorized students after publication, app operators; verify Gemini/ElevenLabs data handling from the actual request paths | Verify deletion, superseded-version cleanup, and backup expiry | Pending |
| Email messages and link/code credentials | SMTP provider in production; local JSON outbox under `/data/emails` in local mode | Account owner, SMTP provider, app operators; verify that links/codes and logs are not retained longer than needed | Document expiry, local outbox cleanup, provider retention, and deletion | Pending |
| Feedback, waitlist and operational logs | `courses.db`: `feedback`, `waitlist`; host/container logs | Admins and app operators; provider access if logs are exported | Set retention and document deletion/export procedure | Pending |
| Backups and study exports | Backup archives and any export locations used by the pilot | Name the storage location and every person/service with access | Set encryption, off-volume location, rolling retention, and deletion evidence | Pending |

## Required evidence before invitation

- [ ] **Inventory reviewed:** every student-data type has a precise location, recipient, purpose, retention period, deletion path, and backup treatment. Evidence: `<link or path>`.
- [ ] **Vendor terms reviewed:** record the exact Gemini API project and paid/unpaid status, ElevenLabs workspace/plan and retention settings, email, hosting, and backup products/tiers; confirm data use, training, retention, region, subprocessors, and account controls against current terms. Evidence/date: `<link or path>`.
- [ ] **Age and product audience confirmed:** assess each vendor's age and audience terms against the app's actual audience and access controls. For Gemini API this includes the rule against clients directed toward or likely to be accessed by people under 18; an adult-only pilot plan by itself does not establish that the app satisfies that rule. Record the applicable product decision and evidence. Evidence: `<link or path>`.
- [ ] **Consent and institutional review resolved:** publish the plain-language consent/data notice; record UVA's IRB determination or exemption before recruitment. Evidence/date: `<link or path>`.
- [ ] **Instructor rights recorded:** each instructor attests that uploaded notes are theirs or they have permission to process them. Evidence: `<form or release record>`.
- [ ] **Deletion and retention rehearsed:** verify student and teacher account deletion, course cleanup, backup expiry, and a deletion request contact. Record a dated rehearsal. Evidence: `<link or path>`.
- [ ] **Access and incident owner named:** identify the person responsible for access reviews, deletion requests, incidents, and student questions. Owner/contact: `<name and contact>`.
- [ ] **Release owner approval:** reviewer name and date: `<name, date>`.

## Code and public-terms review (2026-12-13)

This review supplies evidence leads and identifies blockers; it does not complete the vendor account review or approve a pilot.

- **Data flow verified in source:** `learning/course_worker.py` queues student outline and generation jobs. `video/course/generate.py` adds each uploaded file as a Gemini file part; `video/course/gemini.py` sends PDF bytes inline and other supported files through the model request. The student set title is also passed to generation. `video/course/course_tts.py` sends narration text to ElevenLabs when the configured TTS path is used. The prior `planning/pilot/DATA_INVENTORY.md` statement that no student data ever reaches a model provider was true only for class practice and is now inaccurate for student self-study; update it before release.
- **Gemini terms blocker:** the current [Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms), effective March 23, 2026, say API users must be at least 18 and API clients must not be directed toward or likely to be accessed by under-18s. Unpaid service may use submitted content and responses to improve products and may involve human review; the terms say not to submit sensitive, confidential, or personal information to unpaid services. The API is a Paid Service only through a Cloud project with active billing. Paid prompts/responses are not used to improve products but may be logged for a limited period for abuse and legal purposes; Google's [abuse monitoring page](https://ai.google.dev/gemini-api/docs/usage-policies) currently states 55 days. The app’s audience suitability, active billing project, and exact account settings are not verified. Do not enable student processing until all three are resolved.
- **ElevenLabs terms lead:** the [Zero Retention Mode documentation](https://elevenlabs.io/docs/eleven-api/resources/zero-retention-mode) says default history preservation is enabled; API deletion removes stored audio/text, but debugging/moderation logs may remain and deleted database items may remain in backups up to 30 days. Zero Retention Mode is an enterprise option. The account tier, setting, applicable agreement, and request logging configuration are unknown.
- **UVA review process lead:** UVA HRPP says student research intended for a thesis, publication, or public presentation must go through the IRB process before enrollment; exemption determinations are made by IRB staff or members rather than self-approved by the project team. See [Student Researchers and Faculty Advisors](https://hrpp.research.virginia.edu/teams/irb-sbs/researcher-guide-irb-sbs/student-researchers-and-faculty-advisors-faculty-sponsors) and [Determination of Exemption](https://hrpp.research.virginia.edu/teams/irb-hsr/researcher-guide-irb-hsr/determination-exemption). The project’s actual purpose and review classification are not recorded here, so no determination is inferred.
- **App deletion evidence lead:** study-set deletion removes the set's database rows and course files; account deletion removes owned records and invokes course-file cleanup. This does not delete provider logs or external backups. The host, backup destination, rotation period, encryption, and backup deletion rehearsal remain unverified.
- **Current server guard:** student processing requires an operator flag, a nonempty approved notice, and `CLIPCADEMY_STUDENT_GEMINI_PAID_SERVICE_CONFIRMED=true`. That value is an operator attestation, not a billing API check. It reduces accidental use of an unpaid key but cannot verify the underlying project itself. Generation remains off until the full gate is approved.

## Remaining decisions requiring named people

- Product/security owner: identify the actual Gemini project, prove active billing, and determine with the provider/privacy reviewer whether this API client is eligible under the under-18 audience terms.
- Privacy/research owner: obtain and record UVA's IRB determination or exemption and approve the consent/data notice and eligible cohort definition.
- Deployment owner: identify the real host and backup store; set, verify, and rehearse retention, access, encryption, deletion, and expiry.
- Vendor account owner: verify the active ElevenLabs workspace plan, history preservation, opt-out/retention controls, and agreement; verify email-provider and host retention as well.
- Release owner: enter name/contact, review the evidence above, and record an approval date only after every required item is closed.

No owner names, vendor account identifiers, billing state, IRB determination, or reviewer approval were discoverable in the repository. These fields deliberately remain unapproved rather than being inferred.

## Release rule

Do not create or distribute real student invitations while any required item is Pending, missing evidence, or has an unresolved vendor/privacy question. A demo with synthetic/test accounts is not a real-student pilot and must use separate demo data. Link the completed gate and reviewer approval in [`RELEASE_RUNBOOK.md`](RELEASE_RUNBOOK.md) and the release record.
