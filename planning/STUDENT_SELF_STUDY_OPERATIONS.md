# Student self-study operator setup

Student note upload and generation are disabled unless both the feature flag and a non-empty data notice are configured. Keep them disabled until the privacy gate in [`PILOT_PRIVACY_GATE.md`](PILOT_PRIVACY_GATE.md) has an approved owner and evidence.

## Server settings

Set these only in the server's secret/configuration store, never in browser variables:

```text
CLIPCADEMY_STUDENT_GENERATION_ENABLED=true
CLIPCADEMY_STUDENT_DAILY_JOBS=1
CLIPCADEMY_STUDENT_DATA_NOTICE=<approved notice text>
```

The job limit accepts values from 1 to 5 and defaults to 1. The generation flag defaults off. A notice is required in addition to the flag; a missing notice keeps generation disabled.

## Required notice content

Before enabling the feature, replace the placeholder with concise, approved language that identifies:

- which configured providers receive uploaded notes and generated prompts;
- provider data-use and retention terms, using verified terms rather than assumptions;
- who in ClipCademy can access uploads and generated materials;
- how long source files and generated content are retained, including backups;
- how a student can delete the material and request account-data deletion;
- any age, guardian-consent, or cohort restrictions for the pilot.

Do not enable the flag with a generic placeholder or unverified provider claims. The notice is returned by the authenticated study-set API and displayed before upload/generation. Revisit it whenever providers, retention, access, or pilot eligibility change.

## Runtime behavior

- Student uploads require an explicit rights confirmation and are private to the owning account.
- Uploads and generation requests use idempotency keys; generation is quota-limited per account.
- Student-created course material remains private and is served with owner checks and no-store caching.
- A content report places the set on review hold. An administrator must dismiss or remove the report before normal playback resumes.
- Account deletion removes study-set records and associated student uploads through the account deletion path.
- Real-student invitations remain blocked until the privacy gate is approved; configuring the feature flag alone is not pilot approval.
