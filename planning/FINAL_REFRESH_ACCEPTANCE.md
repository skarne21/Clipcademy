# Final refresh: story-to-check matrix (B8)

Each story US-62–US-84 is mapped to the checks that show it works on the screen side. Team Member B keeps this file
up to date; see [`FINAL_REFRESH_WORK_SPLIT.md`](FINAL_REFRESH_WORK_SPLIT.md) B8.

How to read the columns:
- **Unit and screen tests**: Vitest files in `web/src/app/test/`, run with `npm test` in `web/`.
- **Browser e2e**: `web/e2e/react-app.mjs`, run with `npm run e2e:app` against a dev server started with `VITE_API_MODE=mock`.
- **Real API**: checks still needed on the real server. Gaps the client works around are listed in [`FINAL_REFRESH_API_HANDOFF.md`](FINAL_REFRESH_API_HANDOFF.md), "React app wiring and gaps".

Status as of 2 December 2026:
- Tests: 151 Vitest tests pass against a mock that speaks Member A's wire format.
- The e2e passes against the real server with offline providers (`learning/e2e_server.py`) and against the mock.
- **No story is signed off yet.** Each one still needs its Real API check and A's acceptance.

| Story | Unit and screen tests | Browser e2e (mock) | Still needed (real API / sign-off) |
|---|---|---|---|
| US-62 Sign up with a UVA email | `auth.test.jsx` › sign up (US-62); `api.test.js` › accounts | teacher and student sign up | Server enforces the `@virginia.edu` rule and the 10-character password |
| US-63 Verify email, new-device code | `auth.test.jsx` › verify email, sign in (new-device code) | confirm via emailed link | Real email delivery; codes expire |
| US-64 Sign in, out, reset | `auth.test.jsx` › sign in, password reset; `shell.test.jsx` › signs out | teacher signs out | Reset ends other sessions on the server |
| US-65 Retire the shared teacher password | none on the screen side | — | **A-owned**: remove the shared password and keep the legacy pages working until cutover |
| US-66 Delete account, privacy | `auth.test.jsx` › account (US-66), privacy link | — | Server-side deletion of the user's progress |
| US-67 Class and invite | `classes.test.jsx` › teacher classes (US-67) | class created, share link read | Join codes unique across the database |
| US-68 Units in a class, review and publish | `classes.test.jsx` › units (US-68); `unit.test.jsx` › draft review | unit added, reviewed, published | If-Match on the real manifest hash |
| US-69 Student classes and units | `classes.test.jsx` › students (US-69); `player.test.jsx` › player | join from share link, play, reload | Progress stored on the server across devices |
| US-70 Class progress | `classes.test.jsx` › class progress (US-70) | — | Real progress aggregation |
| US-71 Edits without losing progress | `player.test.jsx` › teacher updates (US-71) | — | Version conflict returned by the real `/attempts` |
| US-72 Topic cap and instructions | `unit.test.jsx` › upload, topic cap and instructions | upload, cap set to 3 | Real PDF/text limits; cap enforced by the outline job |
| US-73 Outline before generating | `unit.test.jsx` › outline review (US-73); `api.test.js` › outline before generation | propose and accept | No paid call before accept (A's job metrics) |
| US-74 Style per topic | `unit.test.jsx` › pickers (US-74 to US-76) | — | Renderer honours per-topic style |
| US-75 Background per topic | as above | — | Renderer honours background |
| US-76 Character per topic | as above | — | Renderer honours character voice and art |
| US-77 Fast, calm React app | `shell.test.jsx`; `components.test.jsx` | whole run; no console errors | Lighthouse or load check on the deployed build |
| US-78 Port browser checks | — | `e2e/react-app.mjs` passes (real server, offline providers; and mock) | Run it with real providers on the deployed host; port the legacy `e2e/*.mjs` checks before removing the old pages |
| US-79 Premium waitlist | `pages.test.jsx` › Premium, admin | — | Real `/waitlist` storage |
| US-80 Feedback | `pages.test.jsx` › feedback, admin | — | Real `/feedback`, admin-only on the server |
| US-81 Walkthrough | `walkthrough.test.jsx` (includes the shared-tab fix from UX review F1) | welcome dialog skipped for each new user | `tours_seen` stored on the server (client uses localStorage until then) |
| US-82 Real testimonials | `pages.test.jsx` › testimonials (US-82); `api.test.js` | — | Permitted quotes only, supplied by the team |
| US-83 Install from Chrome | `pwa.test.js` | — | Install on a real phone; Lighthouse installability on the deployed HTTPS host |
| US-84 Fix what confuses users | regression tests for F1, F2 and F5 | screenshots in [`ux-review/`](ux-review/) | Second review pass on the integrated app ([`UX_REVIEW.md`](UX_REVIEW.md)); open findings F6 and F7 |

## Release order (B and A)

1. Done: A shipped auth, classes and units endpoints. B rewired the client and the e2e passes on the real server. The remaining gaps are listed in the handoff.
2. A ships outline and generation. B runs the review flow on real clips and does the second UX pass.
3. Port the legacy e2e checks and confirm parity. Only then remove the old pages (US-78).
4. Deploy over HTTPS, run the US-83 install check, and sign off each row with A.
