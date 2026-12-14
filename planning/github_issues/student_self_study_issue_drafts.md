# Student self-study: GitHub issue drafts

**Status:** Filed in GitHub as [#159](https://github.com/skarne21/Clipcademy/issues/159)–[#166](https://github.com/skarne21/Clipcademy/issues/166).
**Spec:** `planning/STUDENT_SELF_STUDY_SPEC.md`
**Release constraint:** No student note processing until the named owner completes and approves `planning/PILOT_PRIVACY_GATE.md`. Product is commercial, not research; no IRB gate applies unless the purpose changes.

## US-106 — Create and manage a private student study set (implemented locally)

**GitHub issue:** [#159](https://github.com/skarne21/Clipcademy/issues/159)

**Status:** Implemented locally; the full `learning` backend suite passes (346 tests) under Python 3.11.

**User story**

As a student, I want to create and manage a private study set, so I can organize my own review material without joining a teacher's class.

**Acceptance criteria**

- A signed-in student can create, list, open, rename, archive, restore, and delete their own study sets.
- Sets are private by default and appear only in the owning student's list.
- Another account receives a not-found response when it guesses a set ID for read, update, or delete.
- Teacher accounts cannot use student study-set routes.
- Mutations require the existing CSRF token, and the server derives ownership from the verified session.
- Account deletion removes the account's study sets.
- Web component tests cover the dashboard create flow and set rename/archive/delete flow; backend API tests cover ownership, role, CSRF, and account deletion.

**Implementation note:** Adds a separate `student_study_sets` table, API, React dashboard section, and detail page. Upload and generation are not part of this story.

## US-107 — Upload notes to a study set with clear privacy and quota disclosure

**GitHub issue:** [#160](https://github.com/skarne21/Clipcademy/issues/160)

**Status:** Implemented locally; the full `learning` backend suite passes (346 tests). The feature remains disabled until an operator supplies an approved privacy notice, verifies the paid Gemini project, and enables the server flag.

**User story**

As a student, I want to upload supported notes after seeing file limits, processing details, privacy information, and my quota, so I can make an informed choice before sharing course material.

**Acceptance criteria**

- The server accepts only PDF, TXT, and Markdown, and enforces configured file count, byte, and page limits.
- Client checks provide feedback but do not replace server validation.
- Before upload, the UI states what is processed by providers, who can access it, retention, deletion, and remaining quota.
- The student confirms they own the notes or have permission to process them.
- Upload names are sanitized; file contents, tokens, and provider credentials never enter URLs, browser logs, or analytics.
- Invalid upload leaves the study-set draft intact and returns an actionable error.

## US-108 — Review a source-grounded outline before paid generation

**GitHub issue:** [#161](https://github.com/skarne21/Clipcademy/issues/161)

**Status:** Implemented locally with an asynchronous outline job, bounded/editable topics, source fingerprint validation, and cost/quota estimate. The full `learning` backend suite passes (346 tests).

**User story**

As a student, I want to inspect, remove, and rename topics extracted from my notes before rendering starts, so I can keep the generated study set focused and avoid unexpected generation costs.

**Acceptance criteria**

- Outline extraction is asynchronous and produces source references.
- Topic count is bounded and enforced on the server; the student sees the estimate and remaining quota before accepting.
- The student can remove or rename topics before generation; accepting an outline records its source/content fingerprint.
- Uploaded notes are treated as untrusted input and embedded instructions cannot override system generation rules.
- A stale or changed upload requires a new outline before generation.

## US-109 — Generate a resumable, validated study set

**GitHub issue:** [#162](https://github.com/skarne21/Clipcademy/issues/162)

**Status:** Implemented locally with idempotent generation/retry, safe job polling, validation, source references, and report/review pause flow. The full `learning` backend suite passes (346 tests).

**User story**

As a student, I want generation to continue safely in the background and resume after I leave, so I can return to finished material without paying for duplicate jobs.

**Acceptance criteria**

- Job states include queued, extracting, outline_ready, generating, ready, failed, and cancelled.
- Generation and retry use idempotency keys, per-account quota and concurrency limits, bounded provider retries, and safe errors.
- Reloads do not duplicate jobs; progress and generated assets are persisted.
- Content checks reject empty output, malformed question banks, missing answers, duplicates, and required source-reference gaps.
- A playable set labels generated content as AI-generated, shows source references, and offers issue reporting without requiring source text.

## US-110 — Study with recall first and resume progress

**GitHub issue:** [#163](https://github.com/skarne21/Clipcademy/issues/163)

**Status:** Implemented locally using the private course/session/progress/player path; React tests pass and the full `learning` backend suite passes (346 tests).

**User story**

As a student, I want to answer before seeing an explanation and resume saved progress across devices, so I can practice recall and revisit topics that need review.

**Acceptance criteria**

- A question is presented before its clip or transcript explanation.
- Incorrect answers use existing targeted remediation and a fresh retry question when available.
- Progress is scoped to owner, set, and version; IDs cannot be used to borrow another student's progress or media.
- The player always has a clear route back to the study set and topic list.
- Progress distinguishes started, completed, and needs-review states without claiming mastery from clip views.

## US-111 — Complete privacy readiness before the student pilot

**GitHub issue:** [#164](https://github.com/skarne21/Clipcademy/issues/164)

**Status:** Gate remains intentionally blocked pending operator evidence and a named reviewer. Feature defaults off. See `planning/PILOT_PRIVACY_GATE.md` and `planning/STUDENT_SELF_STUDY_OPERATIONS.md`.

**User story**

As the pilot owner, I want evidence for data flows, provider terms, age/consent requirements, retention, and deletion before invitations, so real students are not recruited before the collection is understood and approved.

**Acceptance criteria**

- Every privacy gate item names an owner and evidence location, including provider data use/retention and account tier, supported audience/age eligibility, user notice, note rights, backup expiry, and deletion contact.
- Student generation remains behind a server-side feature flag and operator-adjustable quota.
- Real-student invitations are blocked until the checklist is complete and a named reviewer records approval.
- A small consented cohort readout reports quality, cost, first-question activation, and return without raw note text or credentials in analytics.

**Current blocker:** Product direction is commercial and not research. The current Gemini API and Google Cloud generative-AI terms have audience/use restrictions that may not fit a broad student product, including apps likely to be accessed by under-18s. The owner must resolve intended age range, provider eligibility, paid project, privacy notice, retention, and operational evidence before enabling note processing. See `planning/PILOT_PRIVACY_GATE.md`.

## US-112 — Sign up from any school with a verified email (implemented locally)

**GitHub issue:** [#165](https://github.com/skarne21/Clipcademy/issues/165)

**User story**

As a student at any school, I want to create an account with my own email address, so I can use ClipCademy without needing a UVA account or a teacher-issued identity.

**Acceptance criteria**

- Valid school, personal, and international email domains are accepted and normalized case-insensitively.
- The account must verify ownership of its email before sign-in.
- Email verification is not presented as proof of a student's school or age.
- Invalid email syntax, duplicate-account privacy, password security, and sign-in rate limits continue to work.
- Tests cover non-UVA signup, verification, and sign-in.

**Implementation status:** Generic email normalization is implemented in `learning/accounts.py`; focused tests pass and all 346 `learning` backend tests pass under Python 3.11.

## US-113 — Require age 18 or older at signup

**GitHub issue:** [#166](https://github.com/skarne21/Clipcademy/issues/166)

**User story**

As a student or teacher creating an account, I must enter an age of at least 18, so ClipCademy can refuse self-reported under-18 registrations.

**Acceptance criteria**

- Signup displays a required numeric age field with minimum 18 and maximum 120.
- Browser validation and server validation reject missing, malformed, and under-18 ages.
- Successful signup records only an age-confirmation timestamp; it does not retain exact age or date of birth.
- Existing account databases migrate safely; old account rows keep a null age-confirmation timestamp.
- Tests cover age 17, missing age, age 18, API rejection, and legacy database migration.
- Product messaging explains that this is self-attestation, not identity-based age verification.

**Important provider note:** This signup gate excludes people who report an age under 18. It does not, by itself, establish that the app is not likely to be accessed by under-18s under Gemini's client-level terms.

**Implementation status:** Implemented in the signup UI, account API/store, and mock API. Focused and full test suites pass: 175 React tests, 346 `learning` backend tests, and the production web build.

## US-114 — Complete required profile fields on next sign-in

**GitHub issue:** Pending creation; GitHub App integration currently returns 403 and local `gh` credentials are invalid.

**User story**

As an existing user with missing required profile fields, I want to complete them the next time I sign in, so I can keep my account and continue using ClipCademy after updating it.

**Acceptance criteria**

- Keep existing accounts and their data; do not silently fabricate missing profile fields.
- On sign-in, send accounts with a missing name or missing 18+ age confirmation to a required profile-completion page.
- Ask for age only if no prior age confirmation exists; reject ages below 18 and above 120.
- Block normal API and private media access server-side until required fields are complete.
- Keep sign-out and account deletion available while profile completion is pending.
- Store only the age-confirmation timestamp, then return the user to the role dashboard.
- Cover the legacy account lifecycle, age rejection, and backend access guard with tests.

**Implementation status:** Implemented locally. The profile-completion flow passes the React regression and account API tests. See `planning/TDD_LOG.md` under US-114.

## US-115 — Finish the Phase 1 student acquisition and return loop

**GitHub issue:** Pending creation; the connected GitHub app currently lacks issue-write permission.

**User story**

As a student at any school, I want to create a study set with my exam date, find what to study next, and have my learning progress measured without exposing my notes, so I can use ClipCademy independently and the team can improve the product safely.

**Acceptance criteria**

- The public landing page leads with direct-to-student study sets, offers a sample, and does not position the service as UVA-only.
- Students can add and edit an optional exam date on a set.
- The dashboard prioritizes a continue/review action for an in-progress ready set.
- Student funnel analytics are allowlisted, idempotent, owner-derived, free of note contents, aggregated for operators, and removed on account deletion.
- Question, topic, generation, upload, report, and return-session milestones are recorded without sending names or note text.
- The player has an obvious route back to its topic list.

**Implementation status:** Implemented locally; 175 React tests, 346 `learning` backend tests, and the production web build pass. GitHub issue write access remains blocked.
