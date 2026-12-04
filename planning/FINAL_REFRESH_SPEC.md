# ClipCademy final refresh: product and engineering spec

**Source:** the answers in [CHANGE_REQUEST_QUESTIONS.md](CHANGE_REQUEST_QUESTIONS.md). Each section below maps to a question number there.

**How to read this:** every feature has a user story, acceptance criteria and an owner. Some questions were left blank or partly answered. For those this spec writes in a **Default** marked `(confirm)`. Work goes ahead on the default unless someone changes it before the feature starts. All open items are listed together in [section 12](#12-open-decisions).

**Process:** each user story becomes one GitHub issue. Build it test first: write a failing test, make it pass, then record the evidence in [TDD_LOG.md](TDD_LOG.md), as for US-1 to US-61. Story numbers continue from US-61.

---

## 1. Where the app is today

| Area | Today | After this refresh |
| --- | --- | --- |
| Frontend | Plain JS + Vite (`web/src/platform/home.js`, `teach.js`, `class.js`) | React + Vite, all pages rewritten |
| Teacher auth | One shared password (`teacher_sessions` cookie) | Personal accounts: `@virginia.edu` email + password, email verified |
| Student auth | 6-character class code, progress tied to the browser | Personal accounts, progress tied to the student |
| Structure | One upload = one `course` with its own `join_code` | **Class → Units**: one class code per class; each upload is a unit inside it |
| Topics | Gemini picks up to 4 | The teacher sets a cap and writes instructions for splitting the notes |
| Video | One stick-figure style, one voice | 3 styles, several characters (each with its own look, voice and writing style), more backgrounds |
| Other pages | Home, teach, class | + Feedback, Premium (coming soon), interactive walkthrough, testimonials (later) |
| Install | Website only | Installable web app (PWA) in Chrome |

---

## 2. Accounts and UVA login (Q1.1, 1.2, 1.4, 1.5)

**Decision:** email + password sign-in, limited to `@virginia.edu` addresses, with email verification. Teachers and students both have accounts. UVA only. Progress is tied to named students, and FERPA applies (accepted in Q1.5).

### US-62: Sign up with a UVA email

As a teacher or student, I want to create an account with my `@virginia.edu` email so my classes and progress follow me across devices.

- Signup takes email, password, display name and role (teacher or student).
- Any address that doesn't end in `@virginia.edu` is rejected on the server, not just in the form. Matching ignores case and rejects tricks such as `x@virginia.edu.evil.com` or `virginia.edu@gmail.com`.
- Passwords are at least 10 characters. They are hashed with `hashlib.scrypt` and a per-user salt, and never stored or logged in plain text.
- A new account stays **unverified** until the emailed link is clicked. Unverified accounts cannot sign in.
- Signing up again with an email that already exists does not reveal that the account exists.

### US-63: Verify email at signup and on sign-in

As a user, I want a verification email so only real UVA people get in.

- Signup sends a one-time link that expires after 24 hours. The server stores only the token's hash.
- Q1.1 asks for verification "for signup and login". **Default (confirm):** sign-in also needs a 6-digit emailed code when the browser is new or hasn't been used in 30 days. Code-free sign-in is remembered for 30 days on each device.
- Verification links and codes are single-use. After 5 wrong codes the user must request a new one.
- **Dependency:** a transactional email provider. **Default (confirm):** Resend or AWS SES, with the key held in an environment variable. Local development and tests write emails to a file and send nothing.

### US-64: Sign in, sign out and reset password

- Signing in creates a server-side session cookie (`HttpOnly`, `Secure`, `SameSite=Lax`) and a CSRF token, reusing the current `teacher_sessions` mechanism, which is generalised to all users.
- The existing failed-sign-in limits apply per account and per IP.
- "Forgot password" emails a single-use reset link that expires in 1 hour. Resetting the password ends all of that user's sessions.
- Signing out ends the server session.

### US-65: Retire the shared teacher password

- Once US-62 to US-64 are live, the shared teacher password is removed.
- A migration script turns each existing course into a unit inside a class owned by a named teacher account, chosen by email when the script runs.
- Old student progress stays tied to the browser and is not merged into accounts. Students start fresh when they sign in.

### Privacy (Q1.5)

- Store only email, name, role, class membership, attempts and events. Don't add anything else without a reason.
- A teacher sees only students in their own classes. A student sees only their own data.
- Add a short privacy notice at signup that covers what is stored, who can see it, and how to ask for deletion.
- **US-66:** a user can delete their own account. This removes their personal data and keeps anonymised attempt counts.

**Owner:** Member A (backend), Member B (React screens).

---

## 3. Classes and units (Q1.3)

**Decision:** a teacher creates a **class** and students join it once. Each teacher upload becomes a **unit** inside that class, so the teacher never has to send a new code for each new upload.

### US-67: Create a class and invite students

- A teacher creates a class with a name, for example "BIOL 2100 Fall 2026", and gets one 6-character class code plus a share link.
- **Default (confirm):** a signed-in student joins by entering the class code once, or by opening the share link. After that the class appears on their dashboard. The code is only how a student joins. It never replaces signing in.
- The teacher can regenerate the code (the old one stops working), remove a student, and see the class roster.
- A student can be in many classes. A teacher can own many classes.

### US-68: Add units to a class

- Each upload (notes or PDFs, topic settings, style and character choices) creates a **unit** inside a class. The current `courses` table becomes units, and a new `classes` table holds `class_id`, `owner_id`, `name`, `join_code` and `created_at`.
- Units have their own review and approval flow, exactly as courses have today. Students see only approved units.
- The teacher can reorder, rename and archive units.
- Students who already joined the class see a new unit as soon as the teacher approves it. They don't need a new code.

### US-69: Student dashboard

- After signing in, a student sees their classes. Inside each class they see its units with progress, for example "12 / 30 clips, 3 due for review".
- Progress is saved on the server against the student's account, so it is the same on any device.

### US-70: Teacher class view

- This extends US-61 ("see how my class is doing") to the class level: progress per unit and per student, with names now that students have accounts.

**Owner:** Member A (data model, migration, API), Member B (dashboard and class screens).

---

## 4. Teacher edits reach students who already started (Q7.2)

**Decision:** when a teacher changes a unit after students have started it, those students get the change.

### US-71: Push approved edits to students mid-unit

- When a teacher edits and re-approves a unit, every student session moves to the new approved version the next time it loads. This replaces today's pinning to the old version.
- Progress carries over by objective and question ID. Answers to questions that still exist are kept. Questions that were removed are dropped from the due set. New questions are added as unseen.
- Students who already started see a small notice: "Your teacher updated this unit: 2 new clips, 1 question changed".
- An attempt sent against the old version while the switch happens returns the existing `409` snapshot, and the client reloads cleanly. No progress is lost.
- Superseded media is still served until no session references it, which keeps the existing 30-day retention rule.

**Owner:** Member A.

---

## 5. Teacher topic controls (Q5.1 to 5.4)

### US-72: Set a topic cap and splitting instructions

- On the upload screen the teacher sets a **maximum number of topics** and fills in an optional **"How should we split this up?"** text box, for example "one topic per lecture" or "group by chapter".
- The instructions are passed to Gemini as **free-text guidance** (Q5.3). The prompt treats them as the teacher's preference, not as system instructions, and the existing rule that uploaded content stays inert still applies.
- **Default (confirm):** the cap can be set from 1 to **10** topics. Q5.1 didn't give a hard maximum. At about $0.40 and about 1.5 minutes per topic, 10 topics comes to roughly $4 and 15 minutes.
- The same limit applies to Free and Premium (Q5.2).
- Before generating, the upload screen shows the estimated clips, time and cost.

### US-73: Ask the teacher when the notes don't fit the cap

- Generation runs in two steps. First, Gemini proposes a topic outline: topic names plus one line each. This is cheap and doesn't use paid voice credits.
- If the outline has fewer topics than the cap, or the teacher's instructions can't be followed, the teacher sees the proposed outline with the reason. For example: "Your notes only support 3 distinct topics; you asked for up to 6."
- The teacher can **accept**, **edit the topic names or instructions and re-run the outline**, or **cancel**. Clip and voice generation only starts after the teacher accepts (Q5.4).
- The outline review is shown every time, not only when there's a mismatch, so teachers always confirm what's about to be generated.

**Owner:** Member A (pipeline, prompt, API), Member B (upload and outline screens).

---

## 6. Video styles, characters and backgrounds (Q6a to 6d)

### US-74: Pick a visual style per topic

The teacher picks one of three styles (Q6b):

| Style | What it looks like | Build notes |
| --- | --- | --- |
| **Stick figure** (current) | Character and teaching board on grass and sky | Existing Remotion template |
| **Stick figure + whiteboard drawing** | Character beside a whiteboard where diagrams and key terms are drawn stroke by stroke as they're spoken | New scene type: SVG path animation timed by the ElevenLabs character timings |
| **Stick figure + props** | Character interacts with topic props, such as a beaker or a DNA strand, placed in the scene | Prop library in `video/remotion` plus a Gemini-chosen prop per beat from a fixed list |

- The style is chosen **per topic** (Q6c). It defaults to the unit's style and can be changed for each topic.
- Every style keeps today's rules for captions, pacing (15 to 30 seconds, no still stretch over 3 seconds) and source checks.

### US-75: Richer backgrounds (Q6a)

- Keep the grass and blue sky, but add **scenery items behind the character and board**, such as trees, clouds, a school building, a lab bench or a city skyline. They are chosen per topic, or at random from a set that matches the topic.
- **Source:** everything is drawn in-house as SVG or Remotion components, or taken from CC0 asset packs such as Kenney.nl. No game footage and no copyrighted images. Record each asset's license in `video/media/ASSETS.md`.

### US-76: Characters with their own look, voice and writing style (Q6c, 6d)

- Each character has its own **look** (outfit or accessory on the stick figure), **ElevenLabs voice** and **writing style** (a style card added to the script prompt).
- The **teacher** picks the character **per topic**.
- The script rules still apply to every character: facts come from the notes, the source check passes, and nothing offensive gets through. Personality changes *how* something is said, never *what* is true.
- **Free plan:** 3 characters (Nerd, Strict teacher, Chill older brother). **Premium:** all characters (see [section 8](#8-premium-plan-page-q3b)).

**Default character roster (confirm).** The last two from the original list are recast without accents or ethnic coding, as decided in Q6d. The extra characters are based on formats that are popular in short-form education videos.

| Character | Personality | Voice / catchphrases | Plan |
| --- | --- | --- | --- |
| **Nerd** | Over-excited about details, loves fun facts | Fast, bright voice. "Okay but here's the cool part…" | Free |
| **Strict teacher** | No-nonsense, precise, quizzes you | Crisp, measured voice. "Write this down." / "This *will* be on the exam." | Free |
| **Chill older brother** (recast of "teen gangster") | Relaxed, explains things like he's helping you cram | Laid-back, warm voice. "Alright, real talk…" / "You got this." | Free |
| **Jock** | Hypes every idea up like a big play | Loud, energetic voice. "Let's GO, mitochondria!" | Premium |
| **Strict but caring uncle** (recast of "Indian uncle") | Tough love, life lessons, proud when you get it | Deep, steady voice. "Listen carefully, I'll say it once." / "See? Not so hard." | Premium |
| **Sports commentator** | Narrates the process as live play-by-play | Broadcast voice. "AND THE ENZYME BINDS — what a move!" | Premium |
| **Storytime narrator** | Turns each concept into a short story | Calm storyteller voice. "So there I was, a lonely electron…" | Premium |
| **Dramatic movie trailer** | Treats every fact as an epic reveal | Deep trailer voice. "In a world… where cells must divide…" | Premium |
| **Detective** | Solves the concept like a case, clue by clue | Low, curious voice. "The evidence points to one thing…" | Premium |

- Voices are picked from ElevenLabs' licensed voice library, and every character uses a different voice. No voice clones of real people.
- Characters must never mimic a real person, an ethnicity, an accent or a dialect.

**Owner:** Member A (Remotion styles, props, backgrounds, voices, style cards), Member B (pickers in the upload flow).

---

## 7. React frontend (Q2.1 to 2.3)

**Decision:** rewrite all of it in React (Q2.1). Design inspiration is Harvey's website and similar AI startups (Q2.2): a calm, premium, typography-led look.

### US-77: React app shell and design system

- Use React + Vite + React Router inside `web/`, and keep the existing Vite setup and API client (`web/src/api.js`).
- Pages: Landing (`/`), Sign in / Sign up / Verify, Teacher dashboard, Class, Unit upload and review, Student dashboard, Student player, Feedback, Premium, Walkthrough.
- **Design direction:** a neutral, high-contrast palette with one accent colour; large serif or clean sans headings and generous whitespace; quiet motion; product screenshots and short looping clips on the landing page in place of illustrations. This is inspired by Harvey's site, not copied: no logos, copy or assets from it.
- Build a small set of components (Button, Input, Card, Modal, Toast, Nav, ProgressBar, EmptyState) and use them on every page.
- Every page works on phones. The student player stays full-screen and vertical.

### US-78: Port the browser tests

- Port the 9 checks in `web/e2e/` (`home`, `class-loop`, `teacher-progress`, `teacher-review`, `video-flow` and the others) so they run against the React app before the old pages are removed.
- **Default (confirm) for Q2.3:** porting is OK. The deadline is "asap", following 8.2, and the target dates are in [section 11](#11-order-of-work-and-split).
- The old pages are only deleted once every ported check passes.

**Owner:** Member B.

---

## 8. Premium plan page (Q3b)

### US-79: "Coming soon" Premium page with a waitlist

- The page shows Free vs Premium and a **"Join the waitlist"** form (email, role, optional school). No payments.
- Waitlist sign-ups are stored in the database (`waitlist` table) and appear in an admin view.
- Price shows as **"Coming soon"**.

**Default plan table (confirm).** Q3b said Premium has more characters, more styles and more upload credits. The numbers below are proposals.

| Feature | Free | Premium |
| --- | --- | --- |
| Characters | 3 (Nerd, Strict teacher, Chill older brother) | All 9, plus new ones as they're added |
| Video styles | Stick figure | Stick figure, whiteboard, props |
| Backgrounds | Grass and sky | Every scene set |
| Upload credits | 3 units per month | 20 units per month |
| Topic cap per unit | 1 to 10 | 1 to 10 (same, per Q5.2) |
| Classes and students | Unlimited | Unlimited |
| Price | Free | Coming soon |

- Plan limits are enforced on the server, so a Free teacher can't pick a Premium character or style through the API. Until payments exist, every account is Free and an admin flag can grant Premium for pilots.

**Owner:** Member B (page), Member A (plan limits and waitlist table).

---

## 9. Feedback, walkthrough and testimonials

### US-80: Feedback page (Q3a)

- Anyone can send feedback, signed in or not.
- Fields: **rating** (1 to 5), **text** (required, up to 2,000 characters), **email** (optional, filled in automatically when signed in).
- Feedback is saved in the database (`feedback` table) and shown in an admin view in the app, with filters by rating and date.
- Rate limited per IP. Text is stored as plain text and shown escaped.

### US-81: Interactive walkthrough (Q3c)

- **Teachers** get an interactive tour of the **teacher side**: upload, topic cap and instructions, outline review, style, character and background pickers, generation progress, and review and approval. Every option can be clicked. All results are **pre-generated** (sample outline, sample clips, sample questions), so the tour makes no AI calls, uses no credits and has no waiting.
- After the teacher side, teachers also get the **student side** tour.
- **Students** get only the **student side** tour: how clips play, how answering a question works, what happens when they get one wrong (follow-up clip and new question), and how due reviews come back.
- The tour starts automatically the first time each role signs in, can be skipped, and can be replayed from the help menu.
- Sample content lives in `web/public/walkthrough/` and is built once by a script from an existing approved demo unit.

### US-82: Testimonials section (Q3d)

- Add a testimonials section to the landing page that stays hidden until real quotes are supplied. Each quote is stored with name, role and permission date.
- No made-up reviews. Until quotes arrive, the section can show **pilot results** (for example completion and recall numbers from the validation study) if the team agrees.
- **Waiting on:** the quotes, which will be sent once everything else is finished.

**Owner:** Member B (all three), Member A (feedback API and admin view).

---

## 10. Installable web app and app review (Q4.1, Q7.1)

### US-83: Installable in Chrome (PWA)

Q4.1 asked for "a full-fledged website for Chrome and web app", which this spec takes to mean an installable web app.

- Add a web app manifest (name, icons, theme colour, `display: standalone`) and a service worker, so Chrome shows **Install** and the app opens in its own window.
- Cache the app shell for fast loads. Clips and API calls always go to the network, so students never see stale content. A clear offline screen shows when there's no connection.
- Lighthouse PWA "installable" check passes.
- Basic accessibility comes with the React rewrite: keyboard navigation, focus states, alt text, captions on every clip (already burned in) and colour contrast at WCAG AA.

### US-84: Walk through the app as a user and fix what's confusing (Q7.1)

- Once the React rewrite and accounts are in, Claude walks through the full teacher flow and the full student flow in the browser and writes a report in `planning/UX_REVIEW.md`, covering what's confusing, slow or broken, with screenshots.
- Each finding becomes a GitHub issue, and the fixes are applied to both the teacher and student sides.

---

## 11. Order of work and split

Two people (Q8.3), working test first, with each story as a GitHub issue. The deadline is "asap" (Q8.2). **Default (confirm) priority order** for Q8.1, which was left unranked:

| Rank | Item | Stories | Why this order |
| --- | --- | --- | --- |
| 1 | UVA login + classes and units | US-62 to US-70 | Everything else depends on accounts and the new class structure |
| 2 | React frontend | US-77, US-78 | Every new page is built on it |
| 3 | Teacher topic controls | US-72, US-73 | Small, and teachers see the difference right away |
| 4 | Teacher edits reach students | US-71 | Depends on the units model |
| 5 | Video styles and characters | US-74 to US-76 | Largest piece of video work; can run alongside 2 and 3 |
| 6 | Walkthrough | US-81 | Needs the final screens and sample content |
| 7 | Feedback page | US-80 | Small |
| 8 | Premium page | US-79 | Small; plan limits depend on 5 |
| 9 | Installable web app | US-83 | Small once React is done |
| 10 | User-point-of-view review | US-84 | Runs last, on the finished app |
| 11 | Testimonials | US-82 | Waiting on quotes |

**Split, balanced by estimated effort:**

| Member A: backend, data, video (≈ 13 days) | Member B: frontend, pages, tests (≈ 13 days) |
| --- | --- |
| US-62 to 66: accounts, email verification, sessions, password reset, account deletion (4 d) | US-77: React shell, design system, routing (3 d) |
| US-65, 67, 68: classes and units data model + migration (2 d) | US-62 to 64, 69, 70 screens: auth, dashboards, class views (3 d) |
| US-71: edits reach students mid-unit (1.5 d) | US-78: port the browser tests (1.5 d) |
| US-72, 73 backend: topic cap, instructions, outline step (1.5 d) | US-72, 73 screens: upload and outline review (1 d) |
| US-74 to 76: styles, props, backgrounds, characters, voices (3.5 d) | US-74 to 76 pickers + US-81 walkthrough with sample content (2.5 d) |
| US-79, 80 backend: plan limits, waitlist, feedback, admin views (0.5 d) | US-79, 80, 82 pages + US-83 PWA (1.5 d) |
| | US-84 review (shared, last) (0.5 d) |

Estimates include writing tests first. They're rough and should be revisited when the issues are created.

---

## 12. Open decisions

Everything below has a default in this spec. Change it here before the feature starts if the default is wrong.

| # | Question | Default used | Section |
| --- | --- | --- | --- |
| 1 | Q2.3: OK to port the browser tests, and what's the deadline? | Yes; "asap", following the order of work | 7 |
| 2 | Q8.1: priority ranking | Order in section 11 | 11 |
| 3 | Q1.1: does every sign-in need an emailed code? | Only on a new device or after 30 days | 2 |
| 4 | Which email provider? | Resend or AWS SES | 2 |
| 5 | Q1.3: how do students join a class? | Class code or share link, once, while signed in | 3 |
| 6 | Can any `@virginia.edu` user pick the teacher role? | Yes, during the pilot | 2 |
| 7 | Q5.1: hard maximum on topics | 10 | 5 |
| 8 | Q3b: Free vs Premium numbers | Table in section 8 | 8 |
| 9 | Q6c: character roster, voices and plans | Table in section 6 | 6 |
| 10 | Q6a: source for background art | In-house SVG or CC0 packs | 6 |
| 11 | Q3d: show pilot results until testimonials arrive? | Yes, if the team agrees | 9 |
| 12 | Q4.1: meaning of "accessibility from Chrome" | Installable web app + basic accessibility | 10 |
