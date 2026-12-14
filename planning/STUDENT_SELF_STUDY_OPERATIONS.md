# Student self-study operator setup

## Product and account scope

ClipCademy is a commercial product, not a research study. Student accounts are open across schools: any valid email address may be used, and the owner must verify control of that address. A school-domain email or UVA affiliation is not required. New accounts must self-report an age of at least 18; the server rejects lower ages and stores only an age-confirmation timestamp, not the exact age or birth date. This is self-attestation, not identity-based age verification, and does not by itself prove that the app is not likely to be accessed by under-18s under provider terms.

Student note upload and generation are disabled unless both the feature flag and a non-empty data notice are configured. Keep them disabled until the privacy gate in [`PILOT_PRIVACY_GATE.md`](PILOT_PRIVACY_GATE.md) has an approved owner and evidence.

## Server settings

Set these only in the server's secret/configuration store, never in browser variables:

```text
CLIPCADEMY_STUDENT_GENERATION_ENABLED=true
CLIPCADEMY_STUDENT_GEMINI_PAID_SERVICE_CONFIRMED=true
CLIPCADEMY_STUDENT_DAILY_JOBS=1
CLIPCADEMY_STUDENT_DATA_NOTICE=<approved notice text>
```

The job limit accepts values from 1 to 5 and defaults to 1. All three controls are required for student note upload/generation: the generation flag defaults off, the paid-service confirmation defaults off, and a missing data notice keeps generation disabled. The paid-service setting is an operator attestation; the app does not query Google Cloud billing. Set it only after verifying the exact project used by `GEMINI_API_KEY` has active Cloud Billing and that student requests use that project.

## Required notice content

Before enabling the feature, replace the placeholder with concise, approved language that identifies:

- which configured providers receive uploaded notes and generated prompts;
- provider data-use and retention terms, using verified terms rather than assumptions;
- who in ClipCademy can access uploads and generated materials;
- how long source files and generated content are retained, including backups;
- how a student can delete the material and request account-data deletion;
- any age, guardian-consent, or cohort restrictions for the pilot.
- that the Gemini API account is the paid service tier; unpaid service terms permit product improvement and human review of inputs and outputs.

Do not enable the flag with a generic placeholder or unverified provider claims. The notice is returned by the authenticated study-set API and displayed before upload/generation. Revisit it whenever providers, retention, access, or pilot eligibility change.

## Provider and audience gates

- Google’s current [Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms) distinguish unpaid from paid service. Unpaid service may use submitted content and responses to improve products and may involve human review; the terms warn against submitting sensitive, confidential, or personal information. The paid Gemini API tier requires the API to be called through a Cloud project with an active billing account; Google says it does not use prompts/responses to improve products, but retains them for a limited period for abuse and legal purposes. Google's [abuse monitoring page](https://ai.google.dev/gemini-api/docs/usage-policies) currently states 55 days. Verify the exact project and account before enabling.
- The product owner approved Gemini as the preferred model provider. The same Gemini terms say API users must be at least 18 and the API must not be used in API clients directed toward or likely to be accessed by people under 18. They also describe Gemini API use as for professional/business purposes, not consumer use. Google Cloud's current generative-AI service terms include a similar under-18 audience restriction, so Vertex AI is not an automatic workaround. ClipCademy now intends to serve students across schools; that broad audience may include minors. Treat Gemini-based student and teacher generation as disabled until the product's intended ages and provider eligibility are resolved. Commercial intent does not itself resolve these terms.
- ElevenLabs’ [Zero Retention Mode documentation](https://elevenlabs.io/docs/eleven-api/resources/zero-retention-mode) says default history preservation is enabled; API deletion removes the associated audio/text from its database, while debugging/moderation logs may remain and database items can remain in backups up to 30 days. Zero Retention Mode is an enterprise option. Verify the actual workspace tier/settings and applicable terms before representing any retention promise.
- The code sends full uploaded notes (including PDFs) to Gemini during outline/generation. Generated narration text may be sent to ElevenLabs when that voice provider is configured. See `learning/course_worker.py`, `video/course/generate.py`, `video/course/gemini.py`, and `video/course/course_tts.py`.

This section records a code and public-terms review, not acceptance of provider terms or legal advice. The product owner has confirmed commercial use and no research purpose; IRB review is not a product launch gate. Keep student generation off until the provider/audience, billing, privacy notice, and operational blockers in `PILOT_PRIVACY_GATE.md` are resolved by the named owner and reviewer.

## Runtime behavior

- Student uploads require an explicit rights confirmation and are private to the owning account.
- Uploads and generation requests use idempotency keys; generation is quota-limited per account.
- Student-created course material remains private and is served with owner checks and no-store caching.
- A content report places the set on review hold. An administrator must dismiss or remove the report before normal playback resumes.
- Account deletion removes study-set records and associated student uploads through the account deletion path.
- Real-student invitations remain blocked until the privacy gate is approved; configuring the feature flag alone is not pilot approval.
