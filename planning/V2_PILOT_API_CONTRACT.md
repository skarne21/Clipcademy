# v2 pilot API contract: student session and attempt foundation

This contract documents the current Member A implementation for issues [#97](https://github.com/skarne21/Clipcademy/issues/97) and [#98](https://github.com/skarne21/Clipcademy/issues/98). It is the backend handoff for Member B's student client. Numeric `version` remains in compatibility responses, with UUID `version_id` as the stable version identity.

## Create a session

`POST /courses/{join_code}/sessions`

The body is empty. The response is `201`:

```json
{
  "session_id": "UUID",
  "version": 2,
  "version_id": "UUID assigned to this version record",
  "session_token": "32 lowercase hexadecimal characters"
}
```

The token contains 128 random bits. SQLite stores only its SHA-256 digest. The client keeps the token in browser storage and sends it only in the `X-Session-Token` header. Never put it in a URL or log it. Sessions expire after 30 days of inactivity, capped at 60 days after creation.

Rate limits are persistent across process restarts: 20 join attempts per client IP per 10 minutes, 10 new sessions per client IP per hour, and 200 new sessions per course per day. Client IPs are stored as SHA-256 digests in rate-limit events, which are removed after 24 hours.

## Submit an attempt

`POST /courses/{join_code}/attempts`

Required header: `X-Session-Token: <session_token>`

```json
{
  "attempt_id": "UUID",
  "objective_id": "price_changes",
  "question_id": "q_123",
  "selected_choice_id": "B",
  "session_id": "UUID from session creation",
  "version": 2,
  "version_id": "UUID assigned to this version record",
  "expected_revision": 3,
  "confidence": "unsure"
}
```

`confidence` must be `sure`, `unsure`, or `guessed`. The server loads remediation state from SQLite; a client-supplied `remediation_state` is ignored. Each accepted attempt, the updated progress, revision, idempotency result, and session activity update are committed in one SQLite transaction.

The result includes the next integer `revision`. Retrying the same normalized request and `attempt_id` returns the stored result, including after restart. Reusing an ID with changed content returns `409`:

```json
{"error":{"field":"attempt_id","code":"ATTEMPT_ID_REUSED","message":"already used for a different submission"}}
```

An out-of-order question or stale expected revision returns `409 STATE_CONFLICT` with a safe snapshot that includes the session ID, numeric version, `version_id`, objective ID, revision, and remediation state. It never includes an answer key. Missing/invalid confidence or expected revision returns a structured JSON `400`. Invalid or expired session tokens return `401`. The `BIO101` grading route keeps its existing contract.

Generated clips and questions carry numeric `version` and UUID `version_id` values. Course version records use explicit states: `draft`, `generating`, `ready_for_review`, `approved`, `rejected`, `failed`, and `superseded`. Published media is stored under `media/{version_id}/`; the manifest records file hashes. `POST /teacher/courses/{course_id}/publish` requires `If-Match: <manifest_hash>`. Missing or stale hashes return `409 REVIEW_STALE`. Approval updates the active pointer, marks the new version approved, supersedes the previous version, and records the review in one transaction.

## Current limitations

- The client must create or resume its session before submitting attempts. The web class client now does this.
- Sessions pin both numeric version and `version_id`; old content and media remain available while an unexpired session references that version. Migration of existing beta rows into teacher-reviewable drafts and logged retention cleanup remain open in issue #97.
- Set IDs, version-scoped session records, due-set APIs, and complete state/event tables are still open work in issue #98.
