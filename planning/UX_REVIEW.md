# UX review: final refresh React app (US-84)

**Status:** first pass, by Team Member B, against the **mock API** (`VITE_API_MODE=mock`), 2 December 2026.
US-84 also needs a second pass against the integrated app once Member A's endpoints are in, because the work split
says the review has to run on the real app and not on prototypes. Until then this pass covers layout, wording and
flow. It cannot speak for real latency, real email delivery or real generated clips.

## How it was run

- **Automated walk:** `web/e2e/react-app.mjs` in headless Chrome at 1200 × 900. It takes the teacher through sign-up, the email link, a new class, a new unit, upload, outline, accept, review and publish. It then takes the student through the share link, sign-up, joining, playing and a reload. Screenshots were taken with `SHOTS=../planning/ux-review node e2e/react-app.mjs` and are in [`ux-review/`](ux-review/).
- **By hand:** the same flows in the in-app browser, using the demo student account on the seeded data. This covered the new-device code step, the player, the topic list and the walkthrough welcome.
- **Mobile:** the student dashboard and a player question at 375 × 812.

| Step | Screenshot |
|---|---|
| Landing | [01-landing-page.png](ux-review/01-landing-page.png) |
| Teacher dashboard after confirming the email | [02-teacher-signed-up.png](ux-review/02-teacher-signed-up.png) |
| New class with code and share link | [03-class-created.png](ux-review/03-class-created.png) |
| Unit after upload: topic cap, pickers and estimate | [04-notes-uploaded.png](ux-review/04-notes-uploaded.png) |
| Proposed topics with per-topic pickers | [05-outline-accepted.png](ux-review/05-outline-accepted.png) |
| Published unit | [06-published.png](ux-review/06-published.png) |
| Student lands in the class from the share link | [08-student-joined.png](ux-review/08-student-joined.png) |
| Student result screen | [09-student-answered.png](ux-review/09-student-answered.png) |
| Topic list after a reload | [10-after-reload.png](ux-review/10-after-reload.png) |

In the full-page screenshots the sticky header sometimes appears halfway down the image. That comes from how a full-page capture works and does not happen in the real page.

## Findings

| # | Where | Finding | Severity | Status |
|---|---|---|---|---|
| F1 | Walkthrough welcome | If one person skipped the welcome and someone else then signed in **on the same tab** (a shared lab computer, or a teacher signing out and a student signing up), the second person was never offered the tour. The dismissal lived in component state for the whole tab. | Bug | **Fixed.** Dismissal is now remembered per user. Test: `walkthrough.test.jsx` › "is offered to the next person who signs in on the same tab…" (red, then green). |
| F2 | Published unit | After publishing, the page still opened with the full upload and settings form, with "Propose topics" as the main button. That reads as if work is still unfinished. | Confusing | **Fixed.** On a published unit the edit steps sit behind a closed "Update this unit" section, and the published card says where to find it. Test: `unit.test.jsx` › "publishes only after the three checks…". |
| F3 | Unit settings | The "Most topics" select was shorter than the Style, Character and Background selects next to it. The hint below it made the grid row taller, and every field stretched to fill that height. | Visual | **Fixed.** `.field` uses `align-content: start`. Checked in [04](ux-review/04-notes-uploaded.png). |
| F4 | Outline | Each topic's three pickers were stacked one under another in a narrow column, so three topics took about 900 px. The cause was `.list-item`'s `justify-content: space-between`, which shrank the grid track to fit its content. | Visual | **Fixed.** The topic grid now has an explicit `minmax(0, 1fr)` column, and the pickers sit in one row. Checked in [05](ux-review/05-outline-accepted.png). |
| F5 | Student class page | The unit progress read "0 of 2" with no unit, so it wasn't clear what was being counted. | Wording | **Fixed.** It now reads "0 of 2 topics". Test: `classes.test.jsx` › "lists classes and each class's published units with progress". |
| F6 | Player | After a reload the player resumes on the same screen, which is correct. The "← Topics" button is small, though, and is the only way back to the list on the result screen. | Minor | Open. Consider also adding "Back to topics" next to "Next question". |
| F7 | Student join | When a student lands in the class from a share link, nothing confirms they joined. The class page just appears. | Minor | Open. A toast such as "You joined BIOL 2100" would close the loop. |
| F8 | Outline vs. draft (mock only) | The outline proposed 3 topics, but the published draft has 2. The mock builds the draft from the 2-topic sample unit. | Mock gap | Not a product bug. Check again against Member A's generator in the integrated pass. |
| F9 | Dev mail badge | In mock mode the "Dev mail" badge covers the footer's left edge. | Dev only | Leave as is. It is not in production builds; `dist` was checked for mock strings. |

## Still to review in the integrated pass

- Real email links and codes, including how long they take and the wording of the messages.
- Outline and generation timing with real jobs: whether the spinner text and "you can leave this page" are enough while it takes minutes.
- Real generated clips in the review screen: whether they play and their captions load.
- Installing the PWA on a phone (US-83), and what happens offline after a deploy.
- Keyboard-only and screen-reader passes on the review and player screens. The component tests cover roles and names; this pass would cover the real experience.
