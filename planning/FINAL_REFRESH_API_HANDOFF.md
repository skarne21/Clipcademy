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
