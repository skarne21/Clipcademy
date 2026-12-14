# Audited gap user stories — issue drafts

These four stories are ready to file in GitHub. GitHub CLI could not authenticate when this set was prepared, so no remote issues have been created yet.

## US-88 — Delete teacher-owned data with the account

**User story**

As a teacher, I want deleting my account to remove my classes, units, source notes, and generated media, so the app's deletion promise is true and my teaching materials do not remain orphaned.

**Acceptance criteria**

- Deleting a student account continues to remove only that student's memberships, answers, sessions, and identity.
- Deleting a teacher account removes that teacher's classes and all owned courses/units, including uploads, jobs, drafts, versions, reviews, attempts, progress, sessions, and media files.
- Data belonging to another teacher is unchanged.
- If an owned course has queued or running generation, deletion returns a clear conflict and removes nothing; the teacher can retry after the job finishes.
- Deletion remains CSRF protected, revokes account sessions, and records only the existing anonymized aggregate.
- Backend tests cover teacher deletion, another teacher's data, active jobs, and student deletion.

## US-89 — Run React checks in CI

**User story**

As a maintainer, I want the React screen tests and browser journey to run in CI, so changes to the current app cannot pass release checks based only on legacy pages.

**Acceptance criteria**

- CI runs the React Vitest suite on every push and pull request.
- CI runs the React browser journey against the real server with offline providers and local email, or a deterministic mock where the real-server process is not viable.
- CI runs `npm audit --audit-level=high`; high-severity web dependency advisories block the workflow.
- A failure blocks the workflow and is visible in release evidence.
- Existing legacy smoke checks remain in place until their routes are retired.

## US-90 — Make the current app the canonical setup path

**User story**

As a developer or pilot operator, I want the root README and deployment quickstart to describe the account-based React app, so I can set up the product that is actually being developed.

**Acceptance criteria**

- The default local and Docker instructions open `/app.html` and describe UVA teacher/student accounts.
- Shared teacher-token and anonymous-student instructions are labeled as legacy-only where they remain relevant.
- The course platform and biology study app routes are distinguished accurately.
- No current setup section contradicts the account-based flow documented later in `DEPLOY.md`.

## US-91 — Gate student invitations on privacy readiness

**User story**

As the pilot owner, I want an evidence-backed privacy readiness checklist before inviting students, so the team knows what data is stored, who receives it, and how deletion and retention work.

**Acceptance criteria**

- A release checklist names an owner and evidence location for each item: data inventory, vendor data terms/retention, student age range, consent and IRB determination, instructor rights attestation, retention/deletion including backups, and contact for deletion requests.
- The checklist states that unverified items block real student invitations.
- Release records link to a completed checklist rather than treating documentation existence as completion.
