# Final refresh backend handoff

## Accounts

- `POST /accounts` accepts `email`, `password`, `display_name`, and `role`. The response is a generic
  acceptance. `POST /accounts/verify` consumes the email's verification token.
- `POST /accounts/session` accepts email and password. A new device gets an emailed code. Submit that
  code and email to `POST /accounts/session/verify`. Successful sign-in sets an HTTP-only cookie and returns the
  CSRF token and account data. Send the token as `X-CSRF-Token` on session-authenticated mutations.
- Call `GET /accounts/me` on reload to restore the current account and its CSRF token. A signed-out or expired
  session returns 401. The response is never cached.
- `POST /accounts/password-reset` starts recovery and `POST /accounts/password-reset/confirm` accepts the reset
  token and replacement password. `DELETE /accounts/session` signs out. `DELETE /accounts/me` deletes the account.

## Teacher generation

1. Upload notes using `PUT /teacher/courses/{course_id}/materials/{filename}`.
2. Call `POST /teacher/courses/{course_id}/outline` with an integer `topic_cap` from 1 to 10 and optional
   `splitting_instructions`. The response contains `outline_id`, `topics` with title and rationale,
   an optional `reason`, and a clip, time, and cost estimate. This step only calls the text model.
3. Submit the current `outline_id` to `POST /teacher/courses/{course_id}/generate`. An optional `topic_titles`
   array renames the topics in the same order. An optional `topic_backgrounds` array selects one catalog ID per
   topic. The default is Meadow. Use `unit_style` and `unit_character` for defaults. Use
   `topic_styles` and `topic_characters` to override them in outline order. A null array entry inherits the
   unit default. Generation starts after this request succeeds.
4. To cancel, call `DELETE /teacher/courses/{course_id}/outline`. To rerun, post updated settings to the outline
   endpoint. An outdated outline or changed upload requires a fresh review. Existing draft approval remains separate.

## Student progress

The signed-in student joins through `POST /classes/join` with `join_code`. The class detail response from
`GET /classes/{class_id}` includes approved units and each unit's `player_api_path` and `progress`.
The player uses the account cookie, plus the CSRF token for mutations. Create or recover its durable unit session
using `POST {player_api_path}/sessions`. Read progress using `POST {player_api_path}/progress`.
After playback, use `POST {player_api_path}/views` with the current `version_id` and the completed `clip_id`.
Retrying is safe. The class dashboard returns `clips_viewed`, `clips_total`, retained answer count, and
`objectives_need_review` from server-held grading state.

An approved replacement can add `version_update` to the player or progress response. A stale attempt returns
`409 STATE_CONFLICT` with a snapshot for the current version. Reload the unit before submitting another answer.
Account progress includes `answers` for retained questions in the current version. Removed questions are omitted.
The teacher class report is at `GET /teacher/classes/{class_id}/progress`.
The share path `/classes/join/{code}` has a signed-in preview (GET) and a CSRF-protected membership action (POST).
Use the link in the React invitation flow so the user can sign in and confirm membership.

## Plan comparison

`GET /plans` returns Free and Coming soon Premium with estimated monthly units, characters, and styles.
It also lists background, style, and character IDs. `GET /plans/me` returns the signed-in user's effective tier.
An admin can set or clear access for a verified pilot teacher with `PATCH /plans/pilot/{user_id}` and
`{"premium": true}` or `{"premium": false}`. This endpoint requires the admin token. Monthly quantities are
estimates. The waitlist accepts sign-ups at `POST /waitlist`.

## Local verification

Run `python -m unittest learning.test_refresh_integration -v` for the offline-provider walkthrough over
localhost. This checks the shared password is disabled, account restoration, class joining, private drafts,
publication, byte-range media, clip completion, and progress after reapproval. Run
`node --test web/test-vite-proxy.mjs` to check that Vite forwards the refresh API paths during development.

## React app wiring and gaps (Member B, 2 December 2026)

The React app (`/app.html`) now calls the endpoints above through `web/src/app/api/client.js`. The client adapts
responses for the screens, so the screens didn't need to know the backend's names. `web/src/app/api/mock.js`
implements the same paths, bodies, status codes and error messages, so the 151 Vitest tests exercise the client's
translation. `web/e2e/react-app.mjs` passes against the real server:

    (cd web && npm run build) && python3 learning/e2e_server.py      # real server, offline providers, local email
    APP=http://localhost:8766 MAIL_DIR=<printed folder> node web/e2e/react-app.mjs

Backend change made by B: `account_mail.py` verify and reset links now open `/app.html#/verify?token=…` and
`/app.html#/reset?token=…` (test-first in `test_account_mail.py`).

What the app needs from the backend and doesn't get yet. Each row is worked around in the client today:

| Gap | Client today | Ask |
|---|---|---|
| Resend a verification email | Calls `POST /accounts/verify/resend {email}` (404 today, error ignored) | Add it; answer `202` whether or not the account exists |
| Rename a class | Calls `PATCH /teacher/classes/{id} {name}` (404 today) | Add it |
| Walkthrough seen | Kept in this browser's localStorage; also calls `POST /accounts/me/tours {tour}` (404 today) | Store `tours_seen` on the account and return it from `GET /accounts/me` |
| Unconfirmed email at sign-in | `401 SIGNIN_FAILED` is the same as a wrong password, so the sign-in error always adds "Just signed up? Confirm your email first." plus a resend button | Optional: a distinct code only after the password matches |
| Teacher name and topic total on a student's class | Fetches each unit's player response to count topics; teacher name is hidden | Add `teacher_name` to `GET /classes/{id}` and `objectives_total` to each unit's `progress` |
| Topic total in the teacher's class report | Fetches `GET /teacher/courses/{id}` per unit | Add `objectives_total` per unit in `GET /teacher/classes/{id}/progress` |
| Unit status in a class's unit list | The list only says approved or not, so it shows "Published" or "Not published"; the unit page has the full status | Optional: add `status` per unit |
| Pending outline after a reload | The outline and the teacher's renames and per-topic picks are kept in localStorage until accepted | Return the open outline (ID, topics, reason) from `GET /teacher/courses/{id}` |
| Unit cap, instructions and look defaults | Kept in localStorage per unit and sent with the outline and generate requests | Optional: store them on the course |
| Dismiss a `version_update` notice | Hidden per version in localStorage | Add a dismiss call, or stop sending it after the student's next attempt |
| Original upload file names | Kept in localStorage (the server saves `source_<hex>.ext`) | Return the original name with each material |
| Delete account | No password check on the server, so the dialog asks the user to type their email | Optional: require the password in the `DELETE /accounts/me` body |
| Un-archive a unit | Archiving is `DELETE`, so the app asks for confirmation and says it can't be undone | Add a restore if teachers need it |
| Roster email | `GET /teacher/classes/{id}/members` has no email; the roster shows names only | Add `email` if teachers need to tell students apart |
