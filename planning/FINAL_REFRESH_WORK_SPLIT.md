# ClipCademy final refresh work split

**Purpose:** turn [`FINAL_REFRESH_SPEC.md`](FINAL_REFRESH_SPEC.md) into an actionable, test-first split for Team Member A and Team Member B. This is the work plan for the final refresh described by US-62–US-84. It is separate from [`IMPLEMENTATION_WORK_SPLIT.md`](IMPLEMENTATION_WORK_SPLIT.md), which remains the plan for the narrower, teacher-reviewed v2.1 pilot.

**Estimate basis:** person-days of focused work, including writing the relevant failing tests before implementation, review, and normal integration. They exclude waiting on human decisions, email/vendor setup, account approvals, real-provider queue time, qualified content review, and deployment credentials. The spec's roughly 13 days per person is not a safe planning baseline for this scope; the ranges below are intentionally wider and should be refined as issues are broken down.

## What “complete” means for this plan

- Every story US-62–US-84 has an owner, acceptance evidence, and a working handoff.
- The refresh keeps private drafts and teacher approval as the publication boundary. Student-visible content is approved content only.
- The React pages and ported browser checks cover the refreshed teacher and student flows before the old pages are removed.
- Release and user-review work is recorded, with external decisions and human checks clearly identified rather than treated as code-complete.

## Recommended implementation order

| Stage | Work | Why / exit condition |
| --- | --- | --- |
| 0. Contract and decisions | Confirm open defaults that affect schema, routing, generation, or paid services; define API/data shapes and story issues. | Avoid building auth, class, generation, and plan contracts against different assumptions. |
| 1. App foundation and accounts | React shell (US-77) and account/session/privacy backend (US-62–66) begin in parallel; then class/unit data and APIs (US-67–70). | UI work can use stable routes/contracts, and class/unit ownership depends on identity. |
| 2. Core teaching flow | Teacher topic cap/outline (US-72–73), React upload/review screens, then approved-edit propagation (US-71). | Establish the upload-to-reviewed-unit lifecycle before adding more media choices. |
| 3. Media expansion | Style, scenery, characters, voices and plan enforcement (US-74–76, US-79) with the per-topic pickers. | Renderer/API contracts and style/character catalog must land before Premium entitlements and final walkthrough samples. |
| 4. Supporting product surfaces | Feedback (US-80), walkthrough (US-81), testimonials (US-82), and PWA/accessibility (US-83). | These depend on stable account roles, product screens, and sample content. Some can proceed in parallel once contracts settle. |
| 5. Migration, test completion, and user review | Finish browser-test port (US-78), remove old pages only after parity checks, run the full user walkthrough and fix findings (US-84). | The review must run against the integrated app, not prototypes. |

Within each stage, create one issue per user story as the spec requests. For cross-owner stories, keep one accountable driver and make the other owner's contract review and acceptance evidence explicit in that issue.

## Team Member A — backend, data, security, and generation

### A1. Account, session, privacy, and migration foundation — 7–10 days

**Stories:** US-62, US-63, US-64, US-65, US-66.

- Define account, role, verification-token, sign-in-code, password-reset, session, CSRF, and account-deletion data/API contracts. Include structured errors, rate limits, and audit-safe event behavior.
- Add UVA-domain validation on the server, sign-up with email/password/display name/role, scrypt password hashing, single-use expiring verification/reset tokens stored as hashes, email verification, remembered-device behavior if the default is accepted, and generic duplicate-signup responses.
- Generalize `teacher_sessions` to server-side user sessions; implement sign-in/out, reset, session revocation, and mutation CSRF checks while retaining the specified failed-sign-in controls.
- Implement account deletion and anonymized attempt-count retention; enforce role and class data access boundaries.
- Build local file-backed email delivery for development/tests and provider adapter/configuration for the selected transactional email service.
- Create and document the migration that assigns existing courses to a named teacher and turns them into units/classes once the class schema is ready. Preserve legacy browser progress separately as the spec directs. Retire the shared password only after the new flow is live and migration is rehearsed.
- Test first: domain edge cases, token expiry/reuse, lockouts, session lifecycle, CSRF, deletion/anonymization, migration rollback/re-run behavior, and access isolation.

**Handoff:** publish auth/session shapes and role/ownership rules to B before account screens are integrated. Coordinate the final migration ordering with A2 and class APIs.

### A2. Classes, units, membership, and student progress APIs — 5–7 days

**Stories:** US-67, US-68, US-69, US-70; backend portion of US-65.

- Add classes, class membership, teacher ownership, join-code rotation, and one-time join-by-code/share-link APIs.
- Convert course concepts to units without bypassing the existing private-draft/review/approval lifecycle. Add unit rename, reorder, archive, and approved-unit visibility rules.
- Define durable per-account student progress and class/unit/student progress summaries for the dashboards.
- Add authorization checks for teacher rosters, student membership, and unit data; migrate existing course records as units under the selected teacher's class.
- Test first: membership transitions, code rotation, multiple classes per student/teacher, access leakage, migration, approved-only student queries, and progress ownership.

**Handoff:** versioned class/unit routes and response shapes to B; align unit identifiers with A3 so progress follows edits correctly.

### A3. Approved edits and version migration — 3–5 days

**Story:** US-71.

- Specify how a re-approved unit advances active student sessions, maps retained progress by objective/question ID, handles removed/new questions, and reports update counts.
- Implement version switch and `409` stale-attempt snapshot behavior without losing progress; retain superseded media while referenced and preserve the existing 30-day rule.
- Test first: no switch on failed/rejected edit, retained answers, dropped removed questions, unseen new questions, stale submissions, and old-media availability.

**Handoff:** give B the update notice fields and reload/conflict contract before final student-player integration.

### A4. Topic cap, prompt guidance, and outline generation — 3–5 days

**Stories:** US-72, US-73.

- Add validated topic-cap and free-text splitting-instruction fields. Keep uploaded content inert and pass teacher guidance as preference, not system instruction.
- Add the cheap outline-only generation endpoint, with proposed topic names, one-line rationale, and an explanation when the notes cannot support the requested cap/instructions.
- Enforce that paid voice/video generation cannot start until the teacher accepts an outline; support edited names/instructions and re-run.
- Return bounded clip/time/cost estimates to the UI. Keep the estimate aligned with actual configured pricing and limits.
- Test first: cap boundaries, malformed guidance, mismatch reasons, cancel/no-spend behavior, accept-to-generate transition, and outline reruns.

**Handoff:** API contract and sample outline fixtures to B for upload/review screens and walkthrough.

### A5. Styles, scenery, character catalog, and server plan limits — 9–13 days

**Stories:** US-74, US-75, US-76; entitlement portion of US-79.

- Add the whiteboard drawing scene with timed SVG strokes; add a curated prop library and safe fixed-list prop selection; keep existing stick-figure scenes working.
- Add in-house/CC0 scenery behind the character and board, with license records in `video/media/ASSETS.md`.
- Implement per-topic style/character/background metadata and defaulting from the unit style. Extend voice selection and style cards with licensed distinct voices; block voice cloning and prohibited imitation.
- Preserve captions, 15–30 second pacing, no still stretch over 3 seconds, and source checks across every style. Add/extend preview and rendering fixtures.
- Enforce free/premium character/style limits server-side, support the pilot admin premium flag, and expose a catalog/entitlement API to B.
- Test first: scene timing/rendering, caption and pacing invariants, allowed catalog IDs, entitlement bypass, prompt/style-card constraints, and asset-license manifest checks.

**Handoff:** publish the catalog, entitlement responses, scene configuration, and renderer version needs before B completes pickers and Premium comparison.

### A6. Feedback, waitlist, and testimonial data/admin APIs — 2–4 days

**Stories:** backend/admin portions of US-79, US-80, US-82.

- Add waitlist storage and admin listing; collect email, role, optional school without payment processing.
- Add rate-limited feedback intake for signed-in and anonymous users, validation, escaped plain-text display, and admin rating/date filters.
- Add testimonial records with permission date and publication state; never seed fabricated quotes. Support real quotes only after supplied and permission-confirmed.
- Test first: required fields/length/rating, IP throttling, text escaping, admin authorization/filtering, waitlist validation, and unpublished testimonial behavior.

**Handoff:** API shapes and admin permission model to B for forms and admin views.

### A7. Shared integration, privacy, and release support — 4–6 days

**Stories:** cross-cutting US-62–84, with US-84 shared.

- Review API compatibility across account, class/unit, outline, media, entitlement, feedback, and waitlist work; close contract mismatches with B.
- Support React cutover and confirm the shared teacher password is removed only after account and migration acceptance.
- Provide deployed data/API support for the full teacher and student walkthrough; triage backend findings and implement assigned fixes.
- Make release configuration, migrations, provider secrets, and operational setup safe and documented. This is support for the refresh scope, not a substitute for the separate pilot's release/recovery gates.

**Member A estimate:** approximately **33–50 days**, depending on migration complexity, renderer changes, and provider integration.

## Team Member B — React experience, pages, and browser/release checks

### B1. React shell, design system, routes, and responsive foundations — 5–7 days

**Stories:** US-77.

- Build React + React Router within the existing Vite setup and retain/adapt `web/src/api.js`.
- Implement shared Button, Input, Card, Modal, Toast, Nav, ProgressBar, and EmptyState components, plus route/layout foundations.
- Establish the calm high-contrast, typography-led design direction with one accent, generous spacing, and quiet motion; use original product copy/assets rather than Harvey branding or assets.
- Build the landing-page shell with slots for product media and testimonials/pilot-results state.
- Implement keyboard/focus, responsive behavior, semantic structure, and mobile baseline as reusable standards rather than page-specific cleanup.
- Test first: route access, reusable component states, responsive breakpoints, keyboard flow, focus visibility, and reduced-motion behavior.

**Handoff:** shell, component API, route map, and responsive tokens available to all page work before deeper flows are built.

### B2. Account, class, dashboard, and unit screens — 6–9 days

**Stories:** UI portions of US-62–70.

- Build sign-up, sign-in, verification, emailed-code prompts if enabled, password-reset, privacy notice, and account deletion flows.
- Build teacher dashboard, class creation/editing/roster/6-character code rotation, unit management/review entry, student class join, student class/unit dashboard, and teacher progress views.
- Show progress tied to the signed-in student account across classes and units; keep class code as join mechanism only.
- Add update notice and safe reload/recovery behavior for US-71 after A provides the contract.
- Test first: auth role routes, verification states, form errors, joins, class membership, unit visibility, dashboard progress, and update notice/conflict handling.

**Handoff:** consume A's auth/class/progress APIs; report missing contract fields before UI behaviors are hard-coded.

### B3. Upload, outline confirmation, and topic controls — 3–5 days

**Stories:** UI portions of US-72, US-73.

- Add class/unit selection, upload, topic cap, optional splitting guidance, and pre-generation estimate display.
- Build the outline review state for every generation, including reasons for fewer topics, inline topic-name/instruction edits, rerun, accept, and cancel.
- Clearly indicate that voice/video generation begins only after acceptance.
- Test first: validation, estimate display, outline editing/rerun, acceptance gate, cancel state, and responsive behavior.

**Handoff:** align with A4 outline response shape and A5 style/topic data model.

### B4. Teacher style, character, and background pickers; review experience — 5–8 days

**Stories:** UI portions of US-68, US-74–76; review surfaces supporting US-71.

- Add per-topic style, character, and background selection with unit defaults and visible Free/Premium availability.
- Build the version review UI around private drafts: state, progress, safe errors, completeness, source references, answer keys, feedback, captions, transcripts, and rendered media.
- Make PDF source-page verification explicit; bind approve/reject actions to the manifest hash and show stale review state.
- Show the approved unit remains available while a replacement is under review; capture reviewer checklist/corrections/time where the API supports it.
- Test first: catalog/entitlement states, per-topic defaults, keyboard selection, draft-only visibility, stale review affordance, and approval/rejection UI paths.

**Handoff:** A5 catalog/entitlements and A3 review/version contract required before final acceptance flows.

### B5. Student player, updated version behavior, and walkthrough — 4–7 days

**Stories:** student-side US-69, US-71, and US-81.

- Integrate account-backed student sessions, unit player, progress display, teacher-update notice, and recovery on stale version response.
- Create pre-generated teacher and student walkthrough content/screens. Teacher tour covers upload through approval plus student tour; student tour covers playback, answering, wrong-answer follow-up/new question, and due reviews.
- Ensure sample walkthrough is generated once from an approved demo unit and does not call AI providers or spend credits at runtime.
- Implement first-sign-in launch, skip, replay from help, role-specific paths, and mobile behavior.
- Test first: role-specific sequence, navigation, skip/replay, sample-only network behavior, and version-change reload.

**Handoff:** walkthrough fixture/API and update fields from A; final walkthrough waits on stable upload, review, and student screens.

### B6. Feedback, Premium, and testimonials pages — 3–5 days

**Stories:** page portions of US-79, US-80, US-82.

- Build Feedback form and admin feedback view with filters, escaped content, and signed-in email prefill.
- Build Premium “Coming soon” comparison, waitlist form, and admin waitlist view; no payments. Show server-derived plan availability.
- Add testimonials section hidden without approved real quotes; support the spec's pilot-results alternative only after team agreement and evidence approval.
- Test first: validation, waitlist success/error states, filters, admin access, hidden-empty state, and disclosure of “Coming soon.”

**Handoff:** A6 APIs and entitlement data; testimonials content requires real quotes and documented permission.

### B7. PWA, browser-test port, cutover, and user review — 6–9 days

**Stories:** US-78, US-83, US-84.

- Port all nine existing `web/e2e/` checks to React and run them against the new routes; keep the legacy pages until all relevant ports pass.
- Add manifest, icons, theme color, standalone display, service worker, shell-only caching, explicit offline screen, and network-only API/media behavior.
- Verify Lighthouse PWA installability and WCAG AA contrast, keyboard navigation, focus states, alt text, and clip captions as scoped by US-83.
- Walk the complete teacher and student journeys in a browser after account/class flows are integrated. Produce `planning/UX_REVIEW.md` with screenshots and issues; create issues for findings and fix the agreed findings on both sides.
- Test first: ported flows, offline/API/media cache rules, manifest/installability, mobile layout, and a repeatable UX review checklist.

**Handoff:** A supports deployed data and fixes; US-84 cannot be closed until the written report and resulting fixes are tracked.

### B8. Cross-cutting acceptance and release coordination — 3–5 days

**Stories:** cross-cutting US-62–84.

- Maintain the story-to-browser-check matrix; coordinate issue sequencing, demos, and acceptance sign-off with A.
- Verify every new page at phone widths, preserve the privacy and safe-error language in user-facing states, and remove legacy routes only after ported checks pass.
- Coordinate final integrated build/release evidence and surface any environment or human dependency as a blocker with an owner.

**Member B estimate:** approximately **35–55 days**, including test-first development and the full test-port/cutover effort.

## Shared contracts and handoffs

1. **A publishes backend contracts early:** account/session and role model; classes, membership and units; version/update behavior; outline request/response; style catalog and entitlements; feedback, waitlist and testimonial APIs. B uses these shapes in pages and browser checks.
2. **B publishes screen and acceptance contracts early:** route map, auth states, teacher review checklist and UI fields, outline review interaction, walkthrough sample needs, and responsive/accessibility expectations. A uses these in API responses and stored review data.
3. **Both keep one publication boundary:** generated work remains private until teacher approval. Styles and characters affect presentation, not factual content; uploaded material stays inert; students never initiate provider calls.
4. **Run test-first per story:** write a failing focused test, implement the behavior, then record evidence in `planning/TDD_LOG.md` as the spec requires. Ported browser checks must pass before deleting their old page counterparts.
5. **One driver per issue:** the owner listed above drives implementation; the counterpart reviews the contract and acceptance evidence. Cross-owner features are not “shared” without a named driver.
6. **Human gates stay human-owned:** choose the email provider and confirm terms, supply real testimonial quotes/permission, approve whether pilot results may be shown, and conduct the full browser UX review. Code cannot provide those decisions or evidence by itself.

## Refresh versus v2.1 pilot: scope conflicts to resolve explicitly

This document does not rewrite or supersede `IMPLEMENTATION_WORK_SPLIT.md`. The two plans target different releases and should not be combined into a single issue queue without a product decision.

| Area | Final refresh spec | Existing v2.1 pilot plan / board direction | Planning impact |
| --- | --- | --- | --- |
| Accounts | UVA email/password accounts for teachers and students; named student progress; multi-class structure. | Pilot allows one trusted teacher and anonymous student session tokens; multi-teacher identities are deferred until after pilot. | Decide whether refresh starts after the pilot, replaces it, or runs as a separately gated track. Auth migration and student progress semantics cannot be assumed compatible. |
| Student learning flow | Describes existing clip/question loop and dashboard progress; does not specify the pilot's exact question-first protocol. | Exactly three required questions before explanation, confidence capture, fresh retries, then a second set of three new questions after 24 hours. | US-69/US-71 student UI and progress mapping need an explicit contract if refresh is expected to preserve pilot behavior. |
| Teacher edits/versioning | US-71 moves sessions to the newly approved version and carries progress by objective/question. | Pilot pins sessions to immutable versions so old sessions and media continue on their original version. | This is a direct version/session policy conflict. Resolve migration and session semantics before A3 implementation; preserve an auditable path for current pilot sessions. |
| Teaching styles | US-74–76 add styles, characters, voices, props and backgrounds in the refresh. | Board review and pilot plan defer teaching styles until after pilot readout; styles must be pre-rendered and never student-triggered if later restored. | Treat these as refresh-only work unless a board/product decision changes pilot scope; preserve pre-rendering and approval rules. |
| Frontend replacement | Full React rewrite and removal of old pages after test ports. | Pilot work is based on current beta/v2.1 surfaces and release gates, not a React rewrite. | Keep the pilot release path stable; define a cutover boundary and migration window. |
| Delivery priority | Default refresh order puts accounts/classes first, then React, topic controls, edits, styles, supporting pages. | Pilot plan prioritizes versioning, auth/security, durable sessions, question-first flow, due set, release rehearsal and pilot evidence; it explicitly says styles/multi-teacher work are deferred. | Do not apply refresh ranking to pilot commitments. If both tracks run, allocate separate release gates and people rather than interleaving incompatible assumptions. |
| Release evidence | US-83 installability and US-84 user walkthrough are in the refresh. | Pilot requires real provider/render canary, clean Linux/container gate, deployed/device checks, restore rehearsal, content review, privacy/study/commercial gates. | Refresh UX/PWA completion does not satisfy pilot readiness. Keep pilot gates intact unless separately revised. |

## Open decisions and defaults that affect effort or order

The refresh spec says work proceeds on its defaults until changed. Confirm the decisions below before their dependent work starts; changes can alter implementation and estimates.

| Decision in `FINAL_REFRESH_SPEC.md` | Current default | Affected tasks / likely effect |
| --- | --- | --- |
| Email verification at sign-in (Q1.1) | Emailed code for a new device or after 30 days | A1, B2; changes email, device-trust, session and recovery flows. |
| Transactional email vendor | Mailjet Free | A1; sender verification, deployment credentials, and live delivery acceptance are external dependencies. |
| Student class joining (Q1.3) | Signed-in student joins once by code or share link | A2, B2; affects deep links, attribution and membership edge cases. |
| Teacher-role eligibility | Any verified `@virginia.edu` user may choose teacher role during pilot | A1, B2; changes role assignment and abuse/admin expectations. |
| Topic cap | 1–10 topics | A4, B3; estimates assume ten-topic cap and the stated cost/time estimate is accurate. |
| Premium numbers | 3 vs 9 characters, one vs three styles, 3 vs 20 units/month | A5–A6, B4/B6; numbers are proposed and need product/cost confirmation before enforcement. |
| Character roster and voices | Nine proposed personas and separate licensed voices, without real-person/ethnic/accent imitation | A5, B4; voice catalog availability, licensing and runtime costs may change scope. |
| Background source | In-house SVG/Remotion or CC0 assets with license ledger | A5; asset availability and verification are part of the estimate. |
| Pilot results before testimonials | May show pilot results if the team agrees | B6; requires evidence/content approval; otherwise section remains hidden. |
| Chrome request interpretation | Installable PWA plus baseline accessibility | B7; broader accessibility requirements would increase effort. |
| Q8.1 priority and Q2.3 deadline | Recommended order in spec; deadline “asap” | Whole plan; no calendar dates are estimable until team capacity and parallelism are known. |

## Source of truth and boundaries

- Product requirements for this work split: [`FINAL_REFRESH_SPEC.md`](FINAL_REFRESH_SPEC.md).
- Clarification source: [`CHANGE_REQUEST_QUESTIONS.md`](CHANGE_REQUEST_QUESTIONS.md).
- Separate pilot plan: [`IMPLEMENTATION_WORK_SPLIT.md`](IMPLEMENTATION_WORK_SPLIT.md), with pilot direction and gates in [`CLIPCADEMY_V2_BOARD_SPEC.md`](CLIPCADEMY_V2_BOARD_SPEC.md), [`BOARD_REVIEW_2026-11-19.md`](BOARD_REVIEW_2026-11-19.md), and [`REDTEAM_RELEASE_PLAN.md`](REDTEAM_RELEASE_PLAN.md).
- Estimated days are planning ranges, not commitments. Re-estimate after the open decisions are settled and API contracts are reviewed.
