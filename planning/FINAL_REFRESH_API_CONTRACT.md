# Final refresh API contract (Member B → Member A handoff)

> **Superseded (2 December 2026).** Member A's backend (`learning/courses.py`, `learning/accounts.py`) uses different
> paths and shapes, and the React app now talks to it directly. `web/src/app/api/client.js` adapts its responses for the
> screens, and `web/src/app/api/mock.js` speaks its wire format. The live reference is
> [`FINAL_REFRESH_API_HANDOFF.md`](FINAL_REFRESH_API_HANDOFF.md), including its "React app wiring and gaps" section. This file is
> kept only as a record of the first draft.

**Status:** draft from Member B, written while building the React screens in [FINAL_REFRESH_WORK_SPLIT.md](FINAL_REFRESH_WORK_SPLIT.md) (B1 to B8). Member A owns the real endpoints (A1 to A6). Change anything here that doesn't fit the backend, then update `web/src/app/api/mock.js` to match. The React app's tests run against that mock, so the mock is the executable version of this document.

Every screen calls these routes through `web/src/app/api/client.js`. Running `VITE_API_MODE=mock npm run dev` answers them from the in-browser mock. Without that setting, the client calls the real server on the same origin.

## Conventions

- JSON in and out. Errors look like this: `{"error": {"code": "SNAKE_UPPER", "message": "Plain sentence for the user.", "field": "email" | null}}`. The screens show `message` and highlight `field`.
- Auth is a server-side session cookie (`HttpOnly`, `Secure`, `SameSite=Lax`), generalised from `teacher_sessions`. Any response that starts a session returns `csrf_token`. The client sends it as `X-CSRF-Token` on every `POST`, `PUT`, `PATCH` and `DELETE` except the public ones marked **public**.
- `401 SIGNED_OUT` on any route makes the app go to sign-in. `403 FORBIDDEN` shows "You don't have access to this."
- A `user` object looks like this: `{user_id, email, display_name, role: "teacher" | "student", plan: "free" | "premium", is_admin, tours_seen: ["teacher" | "student"]}`.

## Accounts (US-62 to US-66, A1)

| Method and path | Body | Success | Errors the UI handles |
| --- | --- | --- | --- |
| `POST /auth/signup` **public** | `{email, password, display_name, role}` | `202 {status: "verification_sent"}`, the same answer whether or not the email exists | `400 EMAIL_DOMAIN` (field `email`), `400 WEAK_PASSWORD` (field `password`, under 10 characters), `400 INVALID` (field) , `429 RATE_LIMITED` |
| `POST /auth/verify` **public** | `{token}` | `200 {user, csrf_token}` (signs in) | `400 TOKEN_INVALID` (expired, used or unknown) |
| `POST /auth/verify/resend` **public** | `{email}` | `202 {status: "verification_sent"}` | `429` |
| `POST /auth/signin` **public** | `{email, password, device_id}` | `200 {user, csrf_token}` or `202 {status: "code_required", challenge_id}` when the device is new or hasn't been used for 30 days | `401 INVALID_CREDENTIALS`, `403 EMAIL_UNVERIFIED`, `429 RATE_LIMITED` |
| `POST /auth/signin/code` **public** | `{challenge_id, code}` | `200 {user, csrf_token}` | `400 CODE_INVALID`, `400 CODE_EXPIRED` (after 5 wrong codes or 10 minutes) |
| `POST /auth/password/forgot` **public** | `{email}` | `202 {status: "reset_sent"}`, always | `429` |
| `POST /auth/password/reset` **public** | `{token, password}` | `200 {status: "password_reset"}`; all sessions end | `400 TOKEN_INVALID`, `400 WEAK_PASSWORD` |
| `GET /auth/me` | | `200 {user, csrf_token}` | `401 SIGNED_OUT` |
| `POST /auth/signout` | `{}` | `204` | |
| `DELETE /auth/me` | `{password}` | `204`: personal data removed, anonymised attempt counts kept | `401 INVALID_CREDENTIALS` |
| `POST /auth/me/tours` | `{tour: "teacher" \| "student"}` | `200 {user}` | |

`device_id` is a random ID the browser keeps in `localStorage` (`clipcademy-device`), so the server can remember a device for 30 days.

## Classes and units (US-67 to US-70, A2)

A class summary looks like this: `{class_id, name, join_code (teachers only), role: "teacher" | "student", unit_count, student_count}`.
A unit summary looks like this: `{unit_id, title, position, archived, status: "empty" | "outlining" | "outline_ready" | "generating" | "in_review" | "published" | "failed", published_version, progress?: {done, total, due}}`. `progress` is only sent to students.

| Method and path | Who | Body | Success | Errors |
| --- | --- | --- | --- | --- |
| `GET /classes` | any | | `200 {classes: [class summary]}` | |
| `POST /classes` | teacher | `{name}` | `201 {class}` | `400 INVALID` (field `name`) |
| `GET /classes/:class_id` | owner or member | | `200 {class, units: [unit summary], roster?: [{user_id, display_name, email, joined_at}]}`. Students get only published, non-archived units and no roster | `404 NOT_FOUND` |
| `PATCH /classes/:class_id` | owner | `{name}` | `200 {class}` | |
| `POST /classes/:class_id/code` | owner | `{}` | `200 {join_code}`; the old code stops working | |
| `DELETE /classes/:class_id/students/:user_id` | owner | | `204` | |
| `POST /classes/join` | student | `{code}` | `200 {class}` (joining twice is fine) | `404 CODE_UNKNOWN`, `403 FORBIDDEN` for teachers |
| `GET /classes/:class_id/progress` | owner | | `200 {units: [{unit_id, title}], students: [{user_id, display_name, units: {unit_id: {done, total, due, status}}}]}` | |
| `POST /classes/:class_id/units` | owner | `{title}` | `201 {unit}` | |
| `PATCH /units/:unit_id` | owner | `{title?, archived?}` | `200 {unit}` | |
| `POST /classes/:class_id/units/order` | owner | `{unit_ids: [...]}` | `200 {units}` | `400 INVALID` |

## Teacher unit flow (US-72 to US-76, A4 and A5)

`GET /units/:unit_id/teacher` returns the teacher view, which is the old `GET /teacher/courses/:id` with these additions:

```json
{
  "unit": {"unit_id": "...", "class_id": "...", "title": "...", "status": "outline_ready"},
  "materials": [{"name": "notes.pdf", "size": 12345}],
  "settings": {"topic_cap": 4, "split_instructions": "", "style": "stick_figure", "character": "nerd", "background": "grass_sky"},
  "outline": {
    "status": "ready",
    "requested_cap": 6,
    "split_instructions": "one per lecture",
    "reason": "Your notes only support 3 distinct topics; you asked for up to 6.",
    "topics": [{"topic_id": "t1", "name": "...", "summary": "one line", "style": null, "character": null, "background": null}]
  },
  "estimate": {"topics": 3, "clips": 23, "minutes": 5, "cost_usd": 1.2},
  "job": {"status": "running", "stage": "...", "message": "..."},
  "draft": {"manifest_hash": "...", "completeness": [], "clips": [], "questions": []},
  "published": {"version": 2, "clips": [], "questions": []},
  "review_events": []
}
```

| Method and path | Body | Success | Errors |
| --- | --- | --- | --- |
| `PUT /units/:unit_id/materials/:name` | raw file | `200 {materials}` | existing upload errors (`400 FILE_*`, `413`) |
| `PUT /units/:unit_id/settings` | `{topic_cap (1–10), split_instructions (≤ 1,000 characters), style, character, background}` | `200 {settings, estimate}` | `400 INVALID` (field), `403 PLAN_REQUIRED` (field `style`, `character` or `background`) |
| `POST /units/:unit_id/outline` | `{}` (uses the saved settings; also how the outline is re-run) | `202 {outline: {status: "running"}}`. No voice or video spend | `400 NO_MATERIALS` |
| `PATCH /units/:unit_id/outline` | `{topics: [{topic_id, name, style?, character?, background?}]}` | `200 {outline}` | `400 INVALID`, `403 PLAN_REQUIRED` |
| `POST /units/:unit_id/outline/accept` | `{}` | `202 {job}`: paid generation starts only here | `409 OUTLINE_NOT_READY` |
| `POST /units/:unit_id/outline/cancel` | `{}` | `200 {outline: null}` | |
| `POST /units/:unit_id/publish` | `If-Match: <manifest_hash>`, `{reviewer, corrections, review_seconds, checks}` | `200` | `409 REVIEW_STALE`, `400 CHECKS_REQUIRED` |
| `POST /units/:unit_id/reject` | `If-Match`, `{reason, reviewer}` | `200` | `409 REVIEW_STALE` |
| `GET /catalog` | | `200 {plan, styles: [...], characters: [...], backgrounds: [...]}`. Each item is `{id, name, description, plan: "free" \| "premium", available}` | |

## Student player (US-69, US-71)

`GET /units/:unit_id/play` returns the existing course payload (`objectives` with `questions`, `clips`, `followups`, `retries`, plus `version` and `version_id`), with two additions:

- `progress`: `{objective_id: {revision, remediation_state}}`, which is the student's own server-side state, the same shape as today's progress snapshots.
- `update`: `null` or `{version, added_clips, changed_questions, removed_questions}` when the teacher re-approved the unit after the student started it. `POST /units/:unit_id/update/seen` clears it.

`POST /units/:unit_id/attempts`, `POST /units/:unit_id/restart` and `POST /units/:unit_id/progress` take the same bodies as today's `/courses/<code>/...` routes. The user session cookie replaces `X-Session-Token`. A `409` with `field: "course_version"` means the unit moved on, so the client reloads `/play`. A `409 STATE_CONFLICT` carries `snapshot`, as it does today.

## Feedback, waitlist and testimonials (US-79, US-80, US-82, A6)

| Method and path | Who | Body | Success | Errors |
| --- | --- | --- | --- | --- |
| `POST /feedback` **public** | anyone | `{rating (1–5), text (1–2,000 characters), email?, page?}` | `201 {status: "received"}` | `400 INVALID` (field), `429 RATE_LIMITED` |
| `GET /admin/feedback?rating=&since=` | admin | | `200 {items: [{feedback_id, rating, text, email, page, created_at}]}` | `403` |
| `POST /waitlist` **public** | anyone | `{email, role: "teacher" \| "student" \| "other", school?}` | `201 {status: "joined"}` (joining twice is fine) | `400 INVALID` (field) |
| `GET /admin/waitlist` | admin | | `200 {items: [{email, role, school, created_at}]}` | `403` |
| `GET /testimonials` **public** | anyone | | `200 {testimonials: [{quote, name, role}], pilot_results: null \| {headline, detail}}`. Only quotes with a recorded permission date are returned | |

The screens show text exactly as text and never insert it as HTML.

## Walkthrough (US-81)

The walkthrough makes no API calls except `POST /auth/me/tours` to remember that a tour was seen. Its sample outline, clips and questions are static files in `web/public/walkthrough/` (see `web/public/walkthrough/README.md`).
