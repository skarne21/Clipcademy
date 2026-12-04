# Alpha Activity 2: requirement decomposition

**Commit metadata.** The requirements and user stories are recorded in planning commit `0e18096` on `member1`. Its commit date was changed from November 4, 2026, to October 29, 2026, at 10:00 AM Eastern. GitHub issue creation timestamps and commit ancestry are unchanged.

Generated from `planning/user_stories.py`; GitHub issues are created from the same file. It builds on, and does not
change, the MVP hypothesis and validation analysis in [validation-plan.md](../Context/validation-plan.md):

- **H1** Usability: ≥ 5 of 6 finish the core flow on Day 0 without help
- **H2** Recall gain: mean gain ≥ 2 scored questions and ≥ 4 of 6 improve
- **H3** Voluntary use: ≥ 3 of 6 answer a question on a later day with no reminder

## 1. Requirements that set Clipcademy apart

| ID | Requirement | Why it sets the product apart | Hypotheses | AI |
| --- | --- | --- | --- | --- |
| R1 | **Recall before explanation** | Students answer a question before seeing any explanation of it; no feedback appears before they commit. Study apps usually show content first; Clipcademy is built around retrieval practice. | H2 |  |
| R2 | **Misconception-targeted remediation by selection** | A wrong choice selects a pre-made follow-up clip aimed at that misconception, then a fresh retry question it has never shown. Missing the same idea again plays a second clip that explains it a different way (max 2 cycles). | H2 |  |
| R3 | **TikTok-style micro-lesson feed** | 4–5 vertical 15–30 s clips per topic, one idea each, in a full-screen swipe feed that auto-advances, with hooks, captions and a guide character so students want to keep watching. | H1, H3 |  |
| R4 | **Core AI: neural narration that drives captions and animation** | ElevenLabs text-to-speech narrates every reviewed script and returns when each character is spoken. That timing drives the burned-in word-by-word captions and triggers every on-screen action at the exact spoken word. | H1, H3 | **Yes** |
| R5 | **Reviewed, sourced content only** | Every clip and question cites the lecture excerpt it comes from and must be approved by a course-knowledgeable reviewer; the server refuses any clip whose approved fingerprint does not match. Nothing is generated live. | H2 |  |
| R6 | **Built-in measurement of the hypotheses** | Every action is logged with participant code and build ID so H1–H3 and the engagement metrics (completion, drop-off, auto vs. manual swipes, time on app) can be computed from events.csv. | H1, H2, H3 |  |
| R7 | **Proposed AI: LLM-assisted script and question drafting, human-approved** | An LLM drafts clip scripts and questions offline from the lecture excerpts; a reviewer edits and approves them before anything is rendered or shown. No LLM output ever reaches a student unreviewed. Team_Spec lists this as a later step ("automatic script writing … after the reviewed flow works"); it needs a team decision. | H2 | **Yes** |
| R8 | **Any course becomes stick-figure clips** | An instructor imports a class's material (lecture PDFs or notes) and Gemini breaks it into short, source-linked stick-figure clips drawn with general-purpose scenes, so ClipCademy is not limited to the four biology topics. Generated clips and questions go straight to the class (the teacher can delete any), and the existing 35 clips are never changed. | H2 | **Yes** |
| R9 | **Final refresh: UVA accounts, classes with units, and a React app** | Teachers and students sign in with verified @virginia.edu accounts. A teacher runs a class with one code and adds each upload as a unit; teachers choose topic counts, styles and characters, review an outline before paid generation, and students keep their progress on any device. The app is rebuilt in React, installable from Chrome, with feedback, Premium waitlist and walkthrough pages (planning/FINAL_REFRESH_SPEC.md). | H1, H3 | **Yes** |

### Core AI integration

- **Built (R4):** ElevenLabs neural text-to-speech narrates every reviewed script and returns per-character timing. That timing is the backbone of each clip: it places every burned-in caption word, triggers every animation beat and sound effect at the spoken word, and checks pacing (15–30 s, no still stretch over 3 s). Audio is cached, so a clip costs credits once.
- **Proposed (R7):** LLM-assisted drafting of scripts and questions from the lecture excerpts, always approved by a reviewer before use. The MVP deliberately keeps LLMs out of student sessions (Team_Spec: adapting means *selecting, not generating*), so this is offline authoring help, not live generation, and needs a team decision.

## 2. User stories and acceptance criteria

### US-01: Enter my participant code once

> As a study participant, I want to enter my anonymous participant code the first time I open the app, so that my activity is linked to my code without giving any personal information.

Requirement R6 · Hypotheses H1 · Owner Member 3 · Status **built** · GitHub issue [#9](https://github.com/skarne21/Clipcademy/issues/9)

Acceptance criteria:

1. The first open shows a participant-code screen; later opens skip it.
2. Codes are trimmed and upper-cased (`  p01 ` becomes `P01`); an empty code shows an inline error and does not continue.
3. The code is stored in the browser and sent with every event.
4. Reset demo keeps the code.

Evidence: web/e2e/run.mjs case 1

### US-02: Choose the topics on my exam

> As a student, I want to pick which of the four lecture topics are on my exam, so that my review only covers what I need.

Requirement R3 · Hypotheses H1 · Owner Member 3 · Status **built** · GitHub issue [#10](https://github.com/skarne21/Clipcademy/issues/10)

Acceptance criteria:

1. Four topic cards appear, one per lecture (19–22), without implying confirmed exam coverage.
2. Topics not yet approved show "Coming soon": they can be selected but never started.
3. Selections are saved and survive a refresh.

Evidence: web/e2e/run.mjs case 2

### US-03: See my progress on the home screen

> As a student, I want to see each topic as not started, in progress, complete, needs review or coming soon, so that I know where to pick up.

Requirement R1 · Hypotheses H1, H3 · Owner Member 3 · Status **built** · GitHub issue [#11](https://github.com/skarne21/Clipcademy/issues/11)

Acceptance criteria:

1. Each selected topic shows exactly one state: Not started, In progress, Complete, Needs review or Coming soon.
2. In progress offers Resume at the saved step; Complete offers the summary and Restart.
3. States match what the server returned for each attempt.

Evidence: web/e2e/run.mjs cases 3–6

### US-04: Swipe through short intro clips

> As a student, I want to swipe through 4–5 short vertical clips before the quiz, so that I learn one idea at a time in a format I already use.

Requirement R3 · Hypotheses H1, H3 · Owner Member 3 · Status **built** · GitHub issue [#12](https://github.com/skarne21/Clipcademy/issues/12)

Acceptance criteria:

1. The lesson plays the topic's `intro_video_requests` in order, full screen at 9:16.
2. Swiping up shows the next clip and swiping down the previous one; a "Clip n of N" progress bar is always visible.
3. Clips autoplay muted; one tap turns sound on for the rest of the feed.
4. The next clip preloads, so no spinner appears between clips.
5. A "Swipe up" hint shows on the first clip only.
6. Swiping past the last clip opens the first question.

Evidence: web/e2e/run.mjs case 17

### US-05: Clips move on by themselves

> As a student, I want the feed to move to the next clip when one finishes, so that I can keep learning hands-free and still swipe whenever I want.

Requirement R3 · Hypotheses H1, H3 · Owner Member 3 · Status **built** · GitHub issue [#13](https://github.com/skarne21/Clipcademy/issues/13)

Acceptance criteria:

1. About 0.6 s after a clip ends, the feed scrolls to the next slide (instantly with reduced motion).
2. It does not advance if the student already swiped, paused the clip, or has the transcript open.
3. After the last intro clip the question opens; after a follow-up clip the retry question opens.
4. Manual swipes up and down keep working at any time.
5. The move is logged as `clip_swiped` with `direction: "auto"`, separate from real swipes.

Evidence: web/e2e/run.mjs playback case; web/e2e/video-flow.mjs (1280 px and 390 px)

### US-06: Read along with captions and a transcript

> As a student, I want large captions that follow the narration and a transcript I can open, so that I can follow without sound and review the exact words.

Requirement R4 · Hypotheses H1 · Owner Member 1 + Member 3 · Status **built** · GitHub issue [#14](https://github.com/skarne21/Clipcademy/issues/14)

Acceptance criteria:

1. Every clip has burned-in captions of 1–3 words with the word being spoken highlighted, timed from the narration.
2. Each clip also ships a `.vtt` track and a `.txt` transcript identical to the narration.
3. A Captions button toggles the track; a Transcript button pauses the clip and shows the full text.
4. Captions stay inside y = 760–1000 and clear of the app's top, right and bottom safe zones.

Evidence: video/check_assets.py; web/e2e/run.mjs playback case

### US-07: Answer before I see the explanation

> As a student, I want to answer each question before any explanation is shown, so that I practise recalling the idea instead of recognising it.

Requirement R1 · Hypotheses H2 · Owner Member 2 + Member 3 · Status **built** · GitHub issue [#15](https://github.com/skarne21/Clipcademy/issues/15)

Acceptance criteria:

1. The question response contains no correct answer, feedback or misconception; nothing explanatory shows before Submit.
2. Submit is disabled until a choice is picked and while the attempt is being sent.
3. A double tap sends exactly one attempt.
4. Feedback appears only after the server grades the attempt.

Evidence: web/e2e/run.mjs cases 8 and 14; learning/test_app.py

### US-08: Get a clip aimed at my mistake

> As a student, I want a wrong answer to play a short clip about the exact idea I missed, then a new question, so that I fix the misconception right away.

Requirement R2 · Hypotheses H2 · Owner Member 2 + Member 1 · Status **built** · GitHub issue [#16](https://github.com/skarne21/Clipcademy/issues/16)

Acceptance criteria:

1. A wrong choice shows feedback for that choice and maps to a misconception (e.g. `growth_direction`, `primer_requirement`).
2. The app then plays that misconception's v1 follow-up clip in the same feed player.
3. After the clip, a retry question the student has never seen is shown; no retry question is ever shown twice.
4. Every follow-up clip exists for all four topics (16 follow-ups) and returns `ready`.

Evidence: video/test_integration.py; learning/test_grading.py

### US-09: Get a different explanation if I miss it again

> As a student, I want a second, differently explained clip if I miss the same idea twice, so that a new angle can work where the first one did not.

Requirement R2 · Hypotheses H2 · Owner Member 2 + Member 1 · Status **built** · GitHub issue [#17](https://github.com/skarne21/Clipcademy/issues/17)

Acceptance criteria:

1. A second miss on the same misconception plays its v2 clip (`<misconception>_followup_2`), which uses a different diagram or approach from v1, then another fresh retry.
2. After two follow-up cycles the reviewed explanation shows, the objective is marked Needs review, and another topic or Restart is offered.

Evidence: learning/test_grading.py; video/scripts/*_followup_2.json

### US-10: Prove I remember the required questions

> As a student, I want a required question I missed to come back after its follow-up, so that the topic only counts as complete once I can recall it.

Requirement R1 · Hypotheses H2 · Owner Member 2 · Status **built** · GitHub issue [#18](https://github.com/skarne21/Clipcademy/issues/18)

Acceptance criteria:

1. A missed required question returns once after its follow-up; it is the only question that ever repeats.
2. The objective is Complete only when every required question has been answered correctly.

Evidence: learning/test_grading.py

### US-11: Pick up where I left off

> As a student, I want a refresh or reopen to bring me back to the same step and clip, so that I never lose progress.

Requirement R3 · Hypotheses H1, H3 · Owner Member 3 · Status **built** · GitHub issue [#19](https://github.com/skarne21/Clipcademy/issues/19)

Acceptance criteria:

1. A refresh on a clip, question, feedback or summary returns to the same screen.
2. A refresh mid-feed returns to the same clip and sends no extra swipe event.
3. A video job in progress keeps polling the saved job instead of starting a new one.

Evidence: web/e2e/run.mjs cases 6 and 17

### US-12: Retry a clip that fails to load

> As a student, I want a clear message and a Retry button when a clip cannot load, so that a network problem never loses my answer.

Requirement R3 · Hypotheses H1 · Owner Member 3 + Member 1 · Status **built** · GitHub issue [#20](https://github.com/skarne21/Clipcademy/issues/20)

Acceptance criteria:

1. A failed or missing clip shows "The clip couldn't load." with Retry; a follow-up adds "Your answer is saved."
2. Retry starts a new video job; the saved answer and progress are unchanged.
3. A failed job response has a plain `error` and no playable URL.

Evidence: web/e2e/run.mjs case 9; video/test_jobs.py; video/samples/failed.json

### US-13: Narrate every script with an AI voice that reports its timing

> As a content creator, I want each reviewed script narrated by ElevenLabs with per-character timestamps, so that clips sound natural and every caption and animation lands on the spoken word.

Requirement R4 · Hypotheses H1, H3 · Owner Member 1 · Status **built** · GitHub issue [#21](https://github.com/skarne21/Clipcademy/issues/21)

Acceptance criteria:

1. `video/tts.py` calls the ElevenLabs with-timestamps endpoint for the exact narration text and maps the character timings onto words.
2. Audio is cached by text, voice and settings, so re-rendering spends no credits unless the narration changes.
3. The API key is read from git-ignored `video/.env`, needs only Text to Speech and Voices read, and is never logged.
4. Each manifest records the synthetic voice used.
5. Narration runs at about 150–170 words a minute (open, deferred: measured 138–189 wpm; not enforced by a test, see planning/TDD_LOG.md).
6. An offline draft voice gets a different fingerprint, so a draft can never pass as an approved clip.

Evidence: video/tts.py; video/media/*.json (narration field)

### US-14: Time every animation to the narration

> As a content creator, I want on-screen actions triggered by the words they illustrate, with a hook from the first frame, so that clips keep attention and stay clear.

Requirement R4 · Hypotheses H1, H3 · Owner Member 1 · Status **built** · GitHub issue [#22](https://github.com/skarne21/Clipcademy/issues/22)

Acceptance criteria:

1. Each script lists beats (spoken cue → actions); `video/beats.py` resolves each cue to the time the word is spoken.
2. The hook text is on screen from frame 1 and the first on-screen change happens within 2 s.
3. A render fails if a clip is outside 15–30 s or has more than 3 s with no on-screen change.
4. Sound effects (pop, click, whoosh) fire on the same beats; every clip opens with the same 1-second sting.

Evidence: video/test_beats.py; video/render.py guards

### US-15: Show each process as an animated diagram

> As a student, I want a stick-figure guide and animated diagrams of each process, so that I can see how the biology works, not just hear it.

Requirement R3 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#23](https://github.com/skarne21/Clipcademy/issues/23)

Acceptance criteria:

1. The same guide character appears in every clip and points at what the narration names.
2. Replication, repair, transcription, translation and timeline diagrams animate the step being explained (e.g. pieces joining the 3′ end, UV bond and bulge, RNA built on the template strand, tRNA from A to P to E).
3. All 35 clips are 720×1280 H.264 + AAC and keep the app's safe zones clear.

Evidence: video/check_assets.py; video/remotion/src/scenes/

### US-16: Write every script from the lecture sources

> As a content creator, I want every clip script built from the packet's source excerpts with its hook claim and analogy listed, so that a reviewer can check each claim quickly.

Requirement R5 · Hypotheses H2 · Owner Member 1 + Member 2 · Status **built** · GitHub issue [#24](https://github.com/skarne21/Clipcademy/issues/24)

Acceptance criteria:

1. Every script cites its packet `source_refs`; its teaching goal is read from the packet, not retyped.
2. Intro clips end on the teaching goal sentence plus a swipe teaser; the last intro ends with "Let's see what you remember."
3. Each script records `hook_claim`, `analogy` and `new_term` for the reviewer.
4. `video/SCRIPTS_FOR_REVIEW.md` lists every narration with those notes.

Evidence: video/write_scripts.py; video/SCRIPTS_FOR_REVIEW.md

### US-17: Serve only approved, pre-rendered clips

> As a student, I want every clip to come from an approved, pre-rendered file, so that I only see checked content and it loads fast on the free host.

Requirement R5 · Hypotheses H1, H2 · Owner Member 1 · Status **built** · GitHub issue [#25](https://github.com/skarne21/Clipcademy/issues/25)

Acceptance criteria:

1. `POST /video-jobs` accepts only catalog variants and returns `ready` with `video_url`, `captions_url`, transcript, duration, `width` and `height`.
2. Without preview mode, a clip plays only if its audit row is approved with a matching fingerprint; otherwise `403`.
3. The host never renders video; repeated requests reuse the same job (`cache_hit`).

Evidence: video/test_jobs.py; video/test_integration.py

### US-18: Approve content before release

> As a content reviewer, I want a checklist row for every clip, question, feedback line and test item, with source, analogy and hook checks, so that nothing wrong or unsourced reaches students.

Requirement R5 · Hypotheses H2 · Owner Member 2 · Status **built** · GitHub issue [#26](https://github.com/skarne21/Clipcademy/issues/26)

Acceptance criteria:

1. `Context/content-audit.csv` has one row per item, including all 35 clips with `analogy_ok` and `hook_in_sources`.
2. `python learning/check_content.py --freeze` fails while any available item is unapproved or a clip fingerprint does not match.
3. A topic that is not fully approved stays Coming soon in the frozen build.

Evidence: learning/test_check_content.py

### US-19: Log every action for the study

> As a study researcher, I want every student action stored with participant code, build ID and device time, so that H1–H3 can be computed from real use.

Requirement R6 · Hypotheses H1, H2, H3 · Owner Member 2 + Member 3 · Status **built** · GitHub issue [#27](https://github.com/skarne21/Clipcademy/issues/27)

Acceptance criteria:

1. Every action in Team_Spec's activity events sends one event to `POST /events`; failed sends retry with the same `event_id` and never block the student.
2. `GET /events.csv` with the admin token exports every event with `build_id_status` (ok, missing or unknown).
3. A duplicate `event_id` is stored once.

Evidence: learning/test_app.py; web/e2e/run.mjs

### US-20: Measure engagement with the feed

> As a study researcher, I want per-clip starts, completions, swipes (manual or automatic) and visible time on app, so that we can see where students drop off and whether they come back.

Requirement R6 · Hypotheses H1, H3 · Owner Member 3 + Member 2 · Status **built** · GitHub issue [#28](https://github.com/skarne21/Clipcademy/issues/28)

Acceptance criteria:

1. `video_started` and `video_completed` are sent once per time a clip is on screen.
2. `clip_swiped` records `variant_id`, `direction` (up, down or auto) and `seconds_watched`.
3. A `heartbeat` is sent every 30 s only while the app is visible, carrying leftover seconds across a refresh.

Evidence: web/e2e/heartbeat.mjs; learning/test_app.py test_clip_swiped

### US-21: Use the app on my phone from one link

> As a study participant, I want to open the study build on my own phone from one web address, so that I can use it whenever I choose during Days 0–2.

Requirement R3 · Hypotheses H1, H3 · Owner Member 2 · Status **in progress** · GitHub issue [#29](https://github.com/skarne21/Clipcademy/issues/29)

Acceptance criteria:

1. https://clipcademy.pythonanywhere.com serves the app at `/`, the API, and clips at `/media/` from one origin.
2. The frozen build ID (`study-4`) is in the app and on the server; preview mode is off for participants.
3. The full flow is checked on iOS Safari and Android Chrome: inline playback, captions, nothing overlapping.
4. The web app is extended to run through Day 2.

Evidence: Member2_SPEC.md Deploying; web/e2e/video-flow.mjs at 390 px

### US-22: Reset the demo between sessions

> As a study moderator, I want a Reset demo control that clears progress but keeps the participant code, so that each observed session starts clean.

Requirement R6 · Hypotheses H1 · Owner Member 3 · Status **built** · GitHub issue [#30](https://github.com/skarne21/Clipcademy/issues/30)

Acceptance criteria:

1. Reset demo needs a second tap ("Tap again to clear all progress") so it can't be hit by accident.
2. It clears selected topics and every objective's attempts, remediation state, step and video jobs.
3. It keeps the participant code and any events not yet sent, and logs a `demo_reset` event.

Evidence: web/src/store.js resetDemo; web/src/main.js

### US-23: Draft scripts and questions with an LLM, then review them

> As a content creator, I want an LLM to draft clip scripts and practice questions from the lecture excerpts, so that we can cover more topics faster while every item is still human-approved.

Requirement R7 · Hypotheses H2 · Owner Member 1 + Member 2 · Status **proposed** · GitHub issue [#31](https://github.com/skarne21/Clipcademy/issues/31)

Acceptance criteria:

1. Drafting runs offline from the packet's `source_excerpts` only; every claim in a draft names the excerpt it came from.
2. Drafts are saved as `review_status: pending` and cannot be rendered for students or served until a reviewer approves them.
3. No LLM call happens during a student session; the app still only selects pre-approved items.
4. The reviewer can see which parts were LLM-drafted and what they changed.
5. Team decision recorded before work starts, since Team_Spec defers LLM generation to after the reviewed flow works.

Evidence: Team_Spec.md (Member 1 section) and Scope

### US-24: Import a class's material

> As a teacher, I want to import my class's lecture PDFs, slides exported as PDF, or notes for a new course, so that ClipCademy can turn any of my classes into review clips.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#64](https://github.com/skarne21/Clipcademy/issues/64)

Acceptance criteria:

1. `python video/course/generate.py --course <id> --material <file> ...` accepts PDF, .txt and .md files.
2. A course ID is lowercase letters, digits and underscores; anything else is rejected before any API call.
3. Imported files are copied to `video/courses/<course>/material/`, and nothing is written outside `video/courses/<course>/`.
4. A missing `GEMINI_API_KEY` (environment or `video/.env`) stops the run with a clear message before any upload.

Evidence: video/course/test_generate.py

### US-25: Gemini breaks the material into clip plans

> As a teacher, I want Gemini to break my material into learning objectives and a plan of short clips with source quotes, so that each clip teaches one idea that is traceable to my material.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#65](https://github.com/skarne21/Clipcademy/issues/65)

Acceptance criteria:

1. The material is sent to Gemini as file data (PDF) or text, with JSON output requested.
2. The breakdown returns objectives, each with verbatim source excerpts, 3–6 clips and a one-sentence teaching goal per clip.
3. For text material, every excerpt must appear verbatim in the material; a clip whose excerpts don't is dropped and reported.
4. The breakdown is saved as `video/courses/<course>/breakdown.json`.

Evidence: video/course/test_generate.py

### US-26: Gemini storyboards each clip for the stick figure

> As a teacher, I want Gemini to write each clip's narration and animation cues using only the general-purpose stick-figure scenes, so that the renderer can draw a clip for any subject.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#66](https://github.com/skarne21/Clipcademy/issues/66)

Acceptance criteria:

1. Each clip is one scene that uses one template from the course scene catalog, with its props and beats.
2. The prompt includes the writing rules (hook, one idea, one analogy, 45–70 words, ending line) and the full catalog.
3. The saved script records `course_id`, `teaching_goal` and `source_refs`.

Evidence: video/course/test_generate.py

### US-27: General-purpose stick-figure scenes for any subject

> As a student, I want clips in any course to look and move like the biology clips, so that every class gets the same friendly, readable format.

Requirement R8 · Hypotheses H1, H2 · Owner Member 1 · Status **built** · GitHub issue [#67](https://github.com/skarne21/Clipcademy/issues/67)

Acceptance criteria:

1. Five templates exist: `steps`, `compare`, `flow`, `term` and `myth_fact`, each with typed props and its own actions.
2. They reuse the existing guide, board, captions, cards and theme, at 720×1280 with the same safe zones.
3. Prop text has length limits so nothing overflows the board; over-limit text is rejected, not shrunk.
4. A rendered frame of every template shows the board content inside the board.

Evidence: video/course/test_templates.py; video/course/test_course_layout.py

### US-28: Check every generated clip before it is voiced

> As a teacher, I want every generated clip checked before any voice credits are spent, so that broken clips are fixed or dropped automatically instead of failing at render time.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#68](https://github.com/skarne21/Clipcademy/issues/68)

Acceptance criteria:

1. A clip is rejected if its template, a prop, an action or a target is unknown, or prop text is over its limit.
2. A clip is rejected if a beat cue is missing from the narration or out of order, or the first beat is not "^".
3. A clip is rejected if the narration is outside 45–70 words or doesn't end with the required last line.
4. A rejected clip is sent back to Gemini once with the exact errors; if it still fails, it is skipped and reported.

Evidence: video/course/test_templates.py; video/course/test_generate.py

### US-29: New course clips stay separate from the biology clips

> As a team member, I want generated course clips kept apart from the existing clips, so that the 35 biology clips never change.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#69](https://github.com/skarne21/Clipcademy/issues/69)

Acceptance criteria:

1. Every generated script is saved under `video/courses/<course>/scripts/`.
2. Rendered course clips go to `video/courses/<course>/media/` with a manifest and their own fingerprint.
3. The existing 35 clips keep their fingerprints: no file counted in `render._code_files()` is changed.
4. No Gemini call happens during a student session; generation is an offline command.

Evidence: video/course/test_isolation.py

### US-30: Create a course and upload my notes

> As a teacher, I want to create a course and upload my notes from a web page, so that I don't need the command line to get clips.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#70](https://github.com/skarne21/Clipcademy/issues/70)

Acceptance criteria:

1. `teach.html` asks for the teacher password once (`CLIPCADEMY_TEACHER_TOKEN`); every teacher request without it gets 401.
2. Creating a course needs only a title; the server makes the course ID and a 6-character class code.
3. Uploads accept PDF, .txt and .md files up to 18 MB each; other types and larger files are refused with a clear message.
4. File names are reduced to a safe name, so an upload can never be written outside its course folder.

Evidence: learning/test_courses.py

### US-31: Clips are made in the background

> As a teacher, I want clip generation to run in the background after I press Generate, so that I can leave the page while Gemini, ElevenLabs and Remotion work.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#71](https://github.com/skarne21/Clipcademy/issues/71)

Acceptance criteria:

1. Generate queues one job per course (409 if one is already queued or running) and returns at once.
2. A worker thread runs the job: Gemini clip scripts, quiz questions, then one render per clip.
3. The job shows its stage and progress (e.g. "rendering 2 of 5"), then done or failed with a plain message.
4. A missing Gemini or ElevenLabs key fails the job with a message naming the key, without crashing the server.
5. Regenerating replaces the course's clips and questions.

Evidence: learning/test_courses.py

### US-32: Quiz questions for any course

> As a student, I want practice questions for each part of my course, so that I recall the idea instead of only watching.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#72](https://github.com/skarne21/Clipcademy/issues/72)

Acceptance criteria:

1. Gemini writes 2 multiple-choice questions per objective from that objective's source excerpts.
2. Each question has 2–4 choices, exactly one correct answer, feedback for every choice and source refs.
3. A question that fails the checks is sent back once with the errors, then skipped.
4. Questions are saved with the course and go to the class with its clips.

Evidence: video/course/test_questions.py

### US-33: See every clip and question my class gets

> As a teacher, I want to watch every generated clip and read every question, so that I know what my students will see.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#73](https://github.com/skarne21/Clipcademy/issues/73)

Acceptance criteria:

1. The course page lists every clip with its video, narration and source refs, and every question with its answer and feedback.
2. Clips are grouped by objective.

Evidence: learning/test_courses.py

### US-34: Join a class and practise

> As a student, I want to join my class with a code, watch its clips and answer its questions, so that I can review my course on my phone.

Requirement R8 · Hypotheses H1, H2 · Owner Member 3 · Status **built** · GitHub issue [#74](https://github.com/skarne21/Clipcademy/issues/74)

Acceptance criteria:

1. `class.html` takes a class code (or reads it from the share link) and lists the course's topics.
2. Each topic plays its clips in a vertical feed, then asks its questions one at a time.
3. An answer is graded on the server and shows that choice's feedback; an unknown code shows a clear message.
4. Clip files are served with byte ranges so videos can seek on phones.

Evidence: learning/test_courses.py; browser check

### US-35: Run the whole app from one container

> As a team member, I want one Docker image that serves the pages, the API, the worker and the videos, so that deploying means setting the keys and nothing else.

Requirement R8 · Hypotheses H1 · Owner Member 1 · Status **built** · GitHub issue [#75](https://github.com/skarne21/Clipcademy/issues/75)

Acceptance criteria:

1. `learning/server.py` serves the built web pages, the existing biology API and video, and the course API from one port.
2. The Dockerfile installs Python, Node, Remotion's browser and the built web app; data lives under `CLIPCADEMY_DATA` (a mounted disk).
3. Configuration is environment variables only: GEMINI_API_KEY, ELEVENLABS_API_KEY, CLIPCADEMY_TEACHER_TOKEN (and optional GEMINI_MODEL, PORT).
4. DEPLOY.md gives the exact commands to run it locally and on a container host.

Evidence: learning/test_server.py; docker build

### US-36: Clip generation uses a Gemini model that still exists

> As a teacher, I want generation to keep working when Google retires a Gemini model, so that my uploaded notes still become clips and questions.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#76](https://github.com/skarne21/Clipcademy/issues/76)

Acceptance criteria:

1. With no `GEMINI_MODEL` set, the pipeline calls `gemini-pro-latest`, Google's alias for its newest Pro model (the old default `gemini-2.5-pro` is refused for new keys).
2. Setting `GEMINI_MODEL` still picks a specific model.
3. DEPLOY.md and video/course/README.md name the new default.
4. A live call through `video/course/gemini.py` with the default model returns JSON.

Evidence: video/course/test_generate.py GeminiClient; live call

### US-37: Keys from a .env file work in Docker

> As a team member, I want to pass `video/.env` to the container with `--env-file`, even when its values are in quotes, so that the keys I already use locally work in the container without editing them.

Requirement R8 · Hypotheses H1 · Owner Member 1 · Status **built** · GitHub issue [#77](https://github.com/skarne21/Clipcademy/issues/77)

Acceptance criteria:

1. A quoted value in the environment (`KEY="..."`, as `docker run --env-file` passes it) is used without its quotes for GEMINI_API_KEY, ELEVENLABS_API_KEY and CLIPCADEMY_TEACHER_TOKEN.
2. DEPLOY.md's local run uses `--env-file video/.env`, with CLIPCADEMY_TEACHER_TOKEN in that file.

Evidence: video/course/test_generate.py; video/test_tts.py; learning/test_server.py

### US-38: Approved clips stay approved on a Windows checkout

> As a content reviewer, I want the 35 approved clips to keep matching their fingerprints on any operating system, so that a Windows checkout or a Docker image built from one doesn't treat every clip as unreviewed.

Requirement R5 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#78](https://github.com/skarne21/Clipcademy/issues/78)

Acceptance criteria:

1. Every file the clip fingerprints hash (video/*.py, video/course/*.py, video/remotion/src, video/remotion/course, video/remotion/package.json) is checked out with LF line endings on every OS.
2. In the Docker image built from a `core.autocrlf=true` Windows checkout, all 35 existing clips still match their rendered files. (Native Windows still differs: `sorted()` orders paths case-insensitively there, and fixing that means editing render.py, which is itself fingerprinted, so every approval would be lost.)

Evidence: .gitattributes; video/course/test_isolation.py run inside the container

### US-39: Run the course platform on localhost

> As a teacher, I want to run the whole course platform on my own computer, so that we can use it before paying for a host.

Requirement R8 · Hypotheses H1 · Owner Member 1 · Status **built** · GitHub issue [#79](https://github.com/skarne21/Clipcademy/issues/79)

Acceptance criteria:

1. `docker build` succeeds and `docker run` with `--env-file video/.env` serves http://localhost:8000.
2. /teach.html accepts the teacher password from `video/.env`.
3. Uploading a short notes file makes pending clips and questions with the real Gemini and ElevenLabs keys.
4. /class.html with the class code plays a clip and grades an answer.

Evidence: live run on localhost (see the issue comment)

### US-40: Follow-up clips for each common mistake

> As a student, I want every topic in my class to come with short clips aimed at the two mistakes students make most, so that a wrong answer shows me what I got wrong, as in the biology app.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#80](https://github.com/skarne21/Clipcademy/issues/80)

Acceptance criteria:

1. Gemini names exactly 2 misconceptions per objective, each backed by the objective's source excerpts.
2. Each misconception gets a `<misconception>_followup` clip and a `<misconception>_followup_2` clip that explains the same idea a different way (another template or analogy); both end with "Now try the question again."
3. Follow-up clips are checked, retried once and rendered like the intro clips.

Evidence: video/course/test_generate.py

### US-41: Retry questions tied to each mistake

> As a student, I want every wrong choice to point at the mistake behind it, and a fresh question for each mistake, so that I prove I recalled the idea instead of guessing the same question again.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#81](https://github.com/skarne21/Clipcademy/issues/81)

Acceptance criteria:

1. Every wrong choice of a required question names one of the objective's 2 misconceptions.
2. Each misconception gets 2 retry questions that are not the required questions, so a retry is never shown twice.
3. Each retry counts for the required question whose wrong choice leads to its misconception, as in the MVP's answer key.

Evidence: video/course/test_questions.py

### US-42: A wrong answer leads to a follow-up clip and a new question

> As a student, I want a wrong answer to play the follow-up clip for my mistake and then a new question, with a differently explained clip if I miss it again, so that my class works like the biology app.

Requirement R8 · Hypotheses H1, H2 · Owner Member 1 · Status **built** · GitHub issue [#82](https://github.com/skarne21/Clipcademy/issues/82)

Acceptance criteria:

1. Answers are graded by the MVP's rules (learning/grading.py): continue, review again, complete or needs review.
2. Wrong once on a mistake plays its v1 clip, then its first retry; wrong again plays its v2 clip, then the second retry.
3. At most 2 follow-up cycles per objective; then the summary shows the feedback and the intro clips' teaching goals as "Go over these" points.
4. A follow-up clip that is missing (deleted or failed to render) is skipped and the retry question still follows.

Evidence: learning/test_courses.py; learning/test_grading.py

### US-43: My class progress survives a refresh

> As a student, I want my place in each topic saved in this browser, so that a refresh or closed tab doesn't make me start over.

Requirement R8 · Hypotheses H1 · Owner Member 1 · Status **built** · GitHub issue [#83](https://github.com/skarne21/Clipcademy/issues/83)

Acceptance criteria:

1. Each objective's step, follow-up cycles and answered questions are saved in localStorage per class code.
2. Reopening the class resumes at the saved step; a finished topic offers Restart.

Evidence: web/src/platform/class.js; browser check

### US-44: Clips reach students without a review step

> As a teacher, I want generated clips and questions to go straight to my class, with a way to delete a bad one, so that students can start as soon as generation finishes.

Requirement R8 · Hypotheses H1 · Owner Member 1 · Status **built** · GitHub issue [#84](https://github.com/skarne21/Clipcademy/issues/84)

Acceptance criteria:

1. Generated clips and questions are live for the class as soon as the job finishes; there is no approve/reject step or preview link on the course platform.
2. The teacher page lists every clip and question, and Delete removes one from the class.
3. Generating again replaces the course's clips and questions.
4. The course platform's docs and user stories no longer describe a review step (the biology study's content audit is unchanged).

Evidence: learning/test_courses.py; web/src/platform/teach.js

### US-45: Objectives in the same topic keep their own clips

> As a student, I want every objective in my class to have its own clips, even when two objectives share a topic, so that no topic shows another topic's clips twice.

Requirement R8 · Hypotheses H1 · Owner Member 1 · Status **built** · GitHub issue [#85](https://github.com/skarne21/Clipcademy/issues/85)

Acceptance criteria:

1. Clip scripts are saved per objective (`<topic>.<objective>.<variant>.json`), so two objectives with the same topic_id and variant_id never overwrite each other.
2. Each generated clip is listed once, under its own objective.

Evidence: video/course/test_generate.py; live run on localhost (osmosis notes made 7 clips for one objective and none for the other)

### US-46: Clips are made faster and show their progress

> As a teacher, I want clip generation to finish in minutes and show what it is doing, so that I can tell it is working and do not wait half an hour.

Requirement R8 · Hypotheses H1 · Owner Member 1 · Status **built** · GitHub issue [#86](https://github.com/skarne21/Clipcademy/issues/86)

Acceptance criteria:

1. Clip scripts are written up to 4 at a time; a v2 follow-up still waits for its v1 so it can explain it differently.
2. Quiz questions are written for up to 4 topics at a time.
3. The job stage shows "Writing clip N of M" while scripts are written and "Writing questions for topic N of M" after.
4. The saved scripts and report list clips in the same order as before, whatever order they finish in.

Evidence: video/course/test_generate.py; video/course/test_questions.py; learning/test_courses.py; live run (2 PDFs took 22 min to script before)

### US-47: See how my notes were broken into topics

> As a teacher, I want to see the topics Gemini found in my notes, with the quotes, planned clips and common mistakes for each, so that I can check the breakdown while the clips are made.

Requirement R8 · Hypotheses H2 · Owner Member 1 · Status **built** · GitHub issue [#87](https://github.com/skarne21/Clipcademy/issues/87)

Acceptance criteria:

1. The breakdown is saved as soon as Gemini returns it, before any clip script is written.
2. The teacher course API returns each topic with its label, source quotes, planned intro clips (teaching goals) and 2 mistakes.
3. The teacher page shows these topics while clips are being made and after.

Evidence: video/course/test_generate.py; learning/test_courses.py; browser check on localhost

### US-48: One home page to join a class or sign in as a teacher

> As a student or teacher, I want the home page to let me type a class code or the teacher password, so that I get to my class or the teacher page without knowing its address.

Requirement R8 · Hypotheses H1 · Owner Member 1 · Status **built** · GitHub issue [#88](https://github.com/skarne21/Clipcademy/issues/88)

Acceptance criteria:

1. `/` shows two short forms: Join a class (6-character class code) and Teacher sign in (teacher password).
2. A class code that exists opens that class (`/class.html#CODE`); an unknown one shows a clear message and stays put.
3. A correct teacher password opens the teacher page already signed in; a wrong one shows a clear message.
4. The biology study app moves to `/index.html`, linked from the home page; the PythonAnywhere study build is unchanged.

Evidence: learning/test_server.py; web/e2e/home.mjs

### US-49: The biology lessons as a class

> As a student, I want to join the biology lessons with the class code BIO101, so that I get the same hand-made clips and questions as the study app, from the same home page.

Requirement R8 · Hypotheses H1 · Owner Member 1 · Status **built** · GitHub issue [#89](https://github.com/skarne21/Clipcademy/issues/89)

Acceptance criteria:

1. `/courses/BIO101` (any case) returns DNA replication and DNA repair, the topics the study app marks available, with their intro clips, follow-up clips, required questions and retries from the MVP lesson packets.
2. Answers are graded by learning/grading.py with the biology answer key, so wrong answers loop exactly as in the study app.
3. Clips play from the rendered biology files at `/media/`, with no review gate (the study app keeps its gate).
4. The participant-code study app and its data are unchanged.

Evidence: learning/test_biology_class.py; live check on localhost

### US-55: Recall first, confidence, and explanatory feedback

> As a student, I want to try a course question before watching the lesson, record how sure I was, and understand why my answer was or was not correct, so that I can practise recalling the idea and notice when I am guessing.

Requirement R1 · Hypotheses H2 · Owner Member 3 · Status **built** · GitHub issue [#96](https://github.com/skarne21/Clipcademy/issues/96)

Acceptance criteria:

1. A fresh objective opens on its first required question before any intro clip.
2. Intro clips remain available from the question screen and return me to the same question.
3. I select Sure, Unsure, or Guessed before checking; confidence is submitted with the attempt and survives refresh.
4. The course API returns structured JSON 400 for missing or unsupported confidence; BIO101 legacy grading remains compatible.
5. Feedback shows my selected answer and explains why it is correct or why it does not fit.
6. Wrong answers still play the mapped follow-up and lead to a fresh retry; progress resumes at the saved step.

Evidence: learning/test_course_loop.py; web/e2e/class-loop.mjs; npm run build

### US-56: Question-first practice that recovers from refreshes, other tabs and missing clips

> As a student, I want every topic to start on its question, to come back from a lesson clip to the same question with my choices kept, and to carry on when my saved progress is lost, another tab moved on, or a clip will not play, so that I always practise recall first and never lose my place or get stuck.

Requirement R1 · Hypotheses H1, H2 · Owner Team Member B · Status **in progress** · GitHub issue [#102](https://github.com/skarne21/Clipcademy/issues/102)

Acceptance criteria:

1. A topic opens on its question, never on a clip; the home page offers Start or Continue and shows topics finished; the question screen shows question n of N.
2. Opening the lesson clip from a question and coming back keeps the chosen answer and confidence selected, also after a refresh.
3. A missing follow-up clip, or a clip that fails to load, shows "Clip unavailable" with the explanation as text, and the retry question stays available.
4. On load and after a refused answer the page reads the server's grading state (`POST /courses/<code>/progress` with the session token, or the STATE_CONFLICT snapshot) and resumes where grading is, with a plain message; it never silently resets progress.
5. Restart clears the topic on the server too (`POST /courses/<code>/restart`) and moves its revision on, so a finished topic can be practised again and a stale tab gets a conflict.
6. The page says progress is tied to this browser and cannot be recovered after clearing data or switching device; the BIO101 alpha class is labelled as separate from pilot classes.
7. (open, needs Member A grading state A2) Reaching needs_review does not drop the topic's remaining required questions.
8. (open, needs Member A generation A4) Exactly three required questions per lecture.

Evidence: learning/test_pilot_review_and_progress.py (Progress); web/e2e/class-loop.mjs

### US-57: Approve or reject a draft, with stale reviews refused and review effort recorded

> As a teacher, I want to see what a draft contains and what is missing, to approve or reject it, and to be stopped if the draft changed while I was reviewing, so that only the content I actually checked reaches students, and review time is measured.

Requirement R5 · Hypotheses H2 · Owner Team Member B · Status **built** · GitHub issue [#103](https://github.com/skarne21/Clipcademy/issues/103)

Acceptance criteria:

1. The draft shows, per topic, intro clips, required and retry questions, follow-up clips per mistake, and gaps (missing follow-up clips, captions, transcripts, sources).
2. Approve and reject send the reviewed manifest hash in `If-Match` (Member A, A1); a review of a replaced draft returns 409 `REVIEW_STALE` and the page asks the teacher to reload; nothing is published.
3. Reject needs a reviewer name and a reason, discards the draft, and leaves the published class unchanged.
4. Each decision records reviewer, checklist, corrections, reason, review time measured in the tab, and time from first upload to decision, shown as review history.
5. The page says PDF quotes need a manual check against the cited page and that automated checks do not prove correctness.

Evidence: learning/test_pilot_review_and_progress.py (Review); web/e2e/teacher-review.mjs

### US-58: A showcase class that resets in one command and passes a preflight

> As a presenter, I want a sample class with a fixed code that I can reset between visitors without any AI calls, and one command that checks the server, every clip and the disk, so that guests can try ClipCademy at the showcase and I know it works before they arrive.

Requirement R8 · Hypotheses H1 · Owner Team Member B · Status **built** · GitHub issue [#104](https://github.com/skarne21/Clipcademy/issues/104)

Acceptance criteria:

1. `learning/demo.py reset` seeds class `TRYME2` as a versioned, hash-checked course from the rendered biology clips with no Gemini or ElevenLabs call, removes and re-seeds only the demo course, and refuses to run without a named reviewer or with a code another class uses.
2. The demo goes through the same draft, hash and publish path as a teacher's class, so its review record names the reviewer.
3. `learning/preflight.py` checks the pages, that teacher routes need the password, the class route, byte-range playback of every clip, every caption file, and the data folder; each failure says what to do and no secret is printed.
4. `web/e2e/showcase.mjs` walks the visitor path on a real server at 320 px with reduced motion: question first, wrong answer, feedback, follow-up clip loads, fresh retry, next question.
5. README.md and DEPLOY.md describe private drafts, teacher approval and the showcase steps the same way.
6. (open, needs a deployment) The visitor path passes on the deployed showcase build.

Evidence: learning/test_showcase.py; web/e2e/showcase.mjs (CI showcase step); manual run on localhost:8010

### US-59: A release record, restore rehearsal and transition table for every build

> As a maintainer, I want every build to produce a release record, a tested backup and restore, and a table of grading transitions, so that a release is reproducible, a bad deploy can be undone, and no gate is silently skipped.

Requirement R8 · Hypotheses H1 · Owner Team Member B · Status **in progress** · GitHub issue [#105](https://github.com/skarne21/Clipcademy/issues/105)

Acceptance criteria:

1. CI runs the showcase gate and writes `release-evidence/record.json` and `record.md` with commit, build ID, each gate's pass/fail/skip and the smoke result.
2. Gates only a person can do (real phones, provider canary, restore on a pilot copy, on-call owner, deployed teacher flow) are listed as "needs a person" and keep the build from being marked releasable.
3. `learning/backup.py` backs up databases and media together, restores only into an empty folder, and verifies hashes and SQLite integrity; a rehearsal restores and serves the same class and progress.
4. A table test covers each grading (state, event) pair, including exhausted retry pools and two objectives in remediation.
5. (open, needs Member A) Load check under concurrency limits, provider failure canary, migration tests, due-set rows.
6. (open, needs a person) Real-device checks, restore rehearsal on pilot data, on-call owner.

Evidence: learning/test_release.py; learning/release_record.py; planning/RELEASE_RUNBOOK.md

### US-60: Pilot protocol, review packet, data inventory and business case drafted

> As a team, I want the pilot's preregistration, content review packet, data inventory, business case and readout drafted from the spec, so that recruitment waits until every human gate is decided and the pilot ends with evidence, not impressions.

Requirement R6 · Hypotheses H2, H3 · Owner Team Member B · Status **in progress** · GitHub issue [#106](https://github.com/skarne21/Clipcademy/issues/106)

Acceptance criteria:

1. `planning/pilot/` holds a preregistration draft, content review packet, data inventory of the current build, business case template and readout template; every decision a person must make is marked "Decision needed".
2. The data inventory states what the current code stores and sends, including gaps against the spec.
3. (open, needs people) Preregistration locked, content reviewed, vendor terms confirmed, consent/IRB answer, business case filled in, priced ask recorded.

Evidence: planning/pilot/*.md

### US-61: See how my class is doing

> As a teacher, I want to see, for the published class, how many students joined and answered, how each topic is going, which mistakes come up most, how sure students were, and where each anonymous student is, so that I know which ideas to revisit in class and who is stuck, without collecting student names.

Requirement R6 · Hypotheses H2, H3 · Owner Team Member B · Status **built**

Acceptance criteria:

1. `GET /teacher/courses/<id>/progress` (teacher sign-in required) reports the active published version: students joined, students who answered at least one question, and students still on an older version.
2. For each topic it reports how many students have not started, are in progress, are complete or need review, the number of answers, the first-try correct rate, and how often each mistake was chosen.
3. It reports answers by confidence (sure, unsure, guessed) split into right and wrong, so "sure but wrong" is visible.
4. It lists each student as "Student 1", "Student 2", … in join order, with each topic's status, answers given and last activity; it never returns session tokens, token hashes, session IDs or IP data.
5. The teacher page shows these as a class summary table, a mistakes list, and a per-student table, with a refresh button; before anything is published it says there is nothing to show yet.

Evidence: learning/test_teacher_progress.py; web/e2e/teacher-progress.mjs

### US-62: Sign up with a UVA email

> As a teacher or student, I want to create an account with my @virginia.edu email, a password, my name and my role, so that my classes and progress follow me across devices.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#107](https://github.com/skarne21/Clipcademy/issues/107)

Acceptance criteria:

1. The sign-up form takes email, password (at least 10 characters), display name and role, with labelled fields.
2. Before sending, the form rejects addresses that do not end in exactly "@virginia.edu" (ignoring case), including "x@virginia.edu.evil.com" and "virginia.edu@gmail.com"; the server enforces the same rule (A1).
3. After sending, the page always says "Check your UVA email", whether or not the address already has an account.
4. Server errors are shown next to the field they name.

Evidence: web/src/app/test/auth.test.jsx

### US-63: Verify my email at sign-up and on a new device

> As a user, I want to confirm my email with a link, and enter an emailed 6-digit code when I sign in on a new device, so that only real UVA people get in.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#108](https://github.com/skarne21/Clipcademy/issues/108)

Acceptance criteria:

1. Opening the verification link signs the user in and goes to their dashboard; an expired or used link says so and offers to resend it.
2. When sign-in answers "code required", the page asks for the 6-digit code, accepts digits only, and shows wrong or expired code errors.
3. The browser keeps a random device ID so the server can remember the device for 30 days.

Evidence: web/src/app/test/auth.test.jsx

### US-64: Sign in, sign out and reset my password

> As a user, I want to sign in, sign out and reset a forgotten password, so that I can always get back into my account.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#109](https://github.com/skarne21/Clipcademy/issues/109)

Acceptance criteria:

1. Sign-in shows "Email or password is not correct" for bad credentials and a resend link for unverified accounts.
2. "Forgot password" always answers "If that account exists, we sent a reset link"; the reset page sets a new password and sends the user to sign in.
3. Signing out returns to the landing page; any 401 from the API sends the user to sign-in.

Evidence: web/src/app/test/auth.test.jsx

### US-65: Retire the shared teacher password

> As a teacher, I want the shared teacher password replaced by my own account, so that nobody else can act as me.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#110](https://github.com/skarne21/Clipcademy/issues/110)

Acceptance criteria:

1. (A1/A2) Existing courses move into a named teacher's class as units; the shared password is removed after the React app and migration are accepted.
2. The React app has no shared-password screen; the legacy pages stay until the ported browser checks pass.

Evidence: planning/FINAL_REFRESH_API_CONTRACT.md

### US-66: Delete my account and read the privacy notice

> As a user, I want to see what is stored about me and to delete my account, so that I control my data under FERPA.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#111](https://github.com/skarne21/Clipcademy/issues/111)

Acceptance criteria:

1. Sign-up links a privacy notice that says what is stored, who can see it and how to ask for deletion.
2. Account settings delete the account only after the password is typed again; afterwards the user is signed out.

Evidence: web/src/app/test/auth.test.jsx

### US-67: Create a class and invite students

> As a teacher, I want to create a class, share one code or link, see and remove students, and regenerate the code, so that I never send a new code for each upload.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#112](https://github.com/skarne21/Clipcademy/issues/112)

Acceptance criteria:

1. The teacher dashboard lists classes and creates a class from a name.
2. The class page shows the 6-character code and a copyable share link, the roster, a remove button per student, and a "New code" button that warns the old code will stop working.

Evidence: web/src/app/test/classes.test.jsx

### US-68: Add units to a class

> As a teacher, I want to add each upload as a unit inside the class and rename, reorder or archive units, so that my class stays organised.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#113](https://github.com/skarne21/Clipcademy/issues/113)

Acceptance criteria:

1. The class page lists units in order with their status, adds a unit from a title, renames it, moves it up or down, and archives it.
2. Each unit opens its own upload, outline, review and publish flow.

Evidence: web/src/app/test/classes.test.jsx

### US-69: See my classes and units as a student

> As a student, I want to join a class once with its code or link and then see its units and my progress, so that I can pick up on any device.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#114](https://github.com/skarne21/Clipcademy/issues/114)

Acceptance criteria:

1. A signed-in student joins with a 6-character code or opens /join/<code>; an unknown code says so.
2. The student dashboard lists classes; each class lists its published units with "done of total" and due counts.

Evidence: web/src/app/test/classes.test.jsx

### US-70: See how my class is doing across units

> As a teacher, I want to see each student's progress in each unit by name, so that I know who is stuck.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#115](https://github.com/skarne21/Clipcademy/issues/115)

Acceptance criteria:

1. The class page has a progress table with a row per student and a column per unit, showing done of total and "needs review" clearly.

Evidence: web/src/app/test/classes.test.jsx

### US-71: Get my teacher's edits without losing progress

> As a student, I want to see a notice when my teacher updated a unit I started, and keep my progress, so that I always study the current material.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#116](https://github.com/skarne21/Clipcademy/issues/116)

Acceptance criteria:

1. When /play returns an update, the unit page shows "Your teacher updated this unit" with the counts of new clips and changed questions, and dismissing it tells the server.
2. A "course_version" conflict while answering reloads the unit and keeps the answers the server kept.

Evidence: web/src/app/test/player.test.jsx

### US-72: Set a topic cap and splitting instructions

> As a teacher, I want to set the most topics I want (1 to 10) and say how to split my notes, so that the clips follow how I teach.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#117](https://github.com/skarne21/Clipcademy/issues/117)

Acceptance criteria:

1. The upload step has a topic cap from 1 to 10 and an optional instructions box (up to 1,000 characters).
2. It shows the estimated clips, minutes and cost before anything is generated.

Evidence: web/src/app/test/unit.test.jsx

### US-73: Review the topic outline before generating

> As a teacher, I want to see the proposed topics, with the reason when there are fewer than I asked for, and accept, edit or cancel, so that no credits are spent on the wrong topics.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#118](https://github.com/skarne21/Clipcademy/issues/118)

Acceptance criteria:

1. Every generation first shows the outline; the reason is shown when the notes support fewer topics than the cap.
2. The teacher can rename topics, change the instructions and re-run, accept, or cancel; the page says clip and voice generation starts only after accepting.

Evidence: web/src/app/test/unit.test.jsx

### US-74: Pick a visual style per topic

> As a teacher, I want to pick stick figure, whiteboard or props for each topic, defaulting to the unit style, so that each topic looks right.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#119](https://github.com/skarne21/Clipcademy/issues/119)

Acceptance criteria:

1. The outline lets each topic override the unit's style; Premium-only styles are marked and cannot be chosen on Free.

Evidence: web/src/app/test/unit.test.jsx

### US-75: Pick a background per topic

> As a teacher, I want to choose the scenery behind the character, so that clips feel varied.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#120](https://github.com/skarne21/Clipcademy/issues/120)

Acceptance criteria:

1. Backgrounds come from the catalog API; Free shows grass and sky as available and the rest as Premium.

Evidence: web/src/app/test/unit.test.jsx

### US-76: Pick a character per topic

> As a teacher, I want to choose a character with its own look, voice and writing style for each topic, so that students stay engaged.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#121](https://github.com/skarne21/Clipcademy/issues/121)

Acceptance criteria:

1. The character picker shows each character's name and description and marks Premium ones; the choice is saved per topic.

Evidence: web/src/app/test/unit.test.jsx

### US-77: Use a fast, calm React app

> As a user, I want one React app with clear navigation, shared components and a polished landing page, so that the product feels trustworthy.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress**

Acceptance criteria:

1. React and React Router run inside the existing Vite setup; every screen uses the shared Button, Input, Card, Modal, Toast, Nav, ProgressBar and EmptyState components.
2. Pages work at phone width, every control is reachable by keyboard with a visible focus ring, and motion respects "reduce motion".
3. Signed-out visitors see the landing page; teachers and students land on their own dashboards.

Evidence: web/src/app/test/shell.test.jsx; web/src/app/test/components.test.jsx

### US-78: Port the browser checks to the React app

> As a team, I want browser checks for the React flows before the old pages are removed, so that the rewrite does not break what works.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress**

Acceptance criteria:

1. web/e2e/react-app.mjs drives sign-up, verification, class creation, joining, the outline and the student loop in Chrome against the mock API.
2. (open) The legacy checks are ported against the real API once Member A's endpoints exist; old pages stay until then.

Evidence: web/e2e/react-app.mjs

### US-79: Join the Premium waitlist

> As a teacher, I want to compare Free and Premium and join a waitlist, so that I hear when Premium launches.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#122](https://github.com/skarne21/Clipcademy/issues/122)

Acceptance criteria:

1. The Premium page shows the Free vs Premium table and "Coming soon" for the price; no payment form.
2. The waitlist form takes email, role and optional school, and confirms; admins can list sign-ups.

Evidence: web/src/app/test/pages.test.jsx

### US-80: Send feedback

> As a user, I want to send a 1–5 rating, a comment and optionally my email from any page, so that the team hears what to fix.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#123](https://github.com/skarne21/Clipcademy/issues/123)

Acceptance criteria:

1. Anyone can send feedback; a signed-in user's email is filled in; text is required and limited to 2,000 characters.
2. Admins see feedback with rating and date filters, shown as plain text.

Evidence: web/src/app/test/pages.test.jsx

### US-81: Take an interactive walkthrough

> As a teacher or student, I want a tour of the app using pre-made content, so that I learn the app without waiting on AI or spending credits.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress**

Acceptance criteria:

1. Teachers tour upload, topic cap, outline, pickers, generation and review, then the student side; students tour only the student side: clips, answering, a wrong answer's follow-up and new question, and due reviews.
2. The tour starts on first sign-in, can be skipped, can be replayed from Help, and makes no API calls except saving that it was seen.

Evidence: web/src/app/test/walkthrough.test.jsx

### US-82: See real testimonials

> As a visitor, I want to read quotes from real users who agreed to be quoted, so that I can trust the product.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#124](https://github.com/skarne21/Clipcademy/issues/124)

Acceptance criteria:

1. The landing page hides the testimonials section when there are no permitted quotes, and shows pilot results only when the API sends them. No quotes are made up.

Evidence: web/src/app/test/pages.test.jsx

### US-83: Install ClipCademy from Chrome

> As a user, I want to install the app from Chrome and get a clear offline screen, so that it opens like an app.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress**

Acceptance criteria:

1. A web app manifest (name, icons, theme colour, standalone) and a service worker that caches only the app shell; API calls and clips always use the network, and navigation shows an offline page with no connection.

Evidence: web/src/app/test/pwa.test.js

### US-84: Fix what is confusing for real users

> As a team, I want a walkthrough of the teacher and student flows written up with screenshots, so that we fix confusion before launch.

Requirement R9 · Hypotheses H1, H3 · Owner Team Member B (screens); Team Member A (API) · Status **in progress** · GitHub issue [#125](https://github.com/skarne21/Clipcademy/issues/125)

Acceptance criteria:

1. planning/UX_REVIEW.md lists findings from walking both flows, each with a fix or an issue.

Evidence: planning/UX_REVIEW.md

### US-85: Watch lesson clips in a full-screen swipe feed

> As a student, I want the lesson clips to fill my phone or laptop screen as a vertical feed I swipe, scroll or arrow through, one clip at a time, so that watching feels like the short videos I already watch, not a video stuck in a web page.

Requirement R3 · Hypotheses H1, H3 · Owner Team Member B (screens) · Status **in progress** · GitHub issue [#155](https://github.com/skarne21/Clipcademy/issues/155)

Acceptance criteria:

1. "Stuck? Watch the lesson clip" opens a full-screen black feed with one 9:16 clip per screen; on a laptop the clip fills the screen height, centred.
2. Swiping or scrolling snaps exactly one clip at a time; the Down arrow, Page Down and a "Next clip" button do the same on a laptop, and Up goes back.
3. The top shows a progress segment per clip and "Clip n of N"; the first clip shows a swipe hint until the student moves.
4. "Back to the question" and Escape return to the question with the chosen answer and confidence kept, and a refresh reopens the same clip.
5. Each clip that comes on screen is recorded as viewed once, so the teacher's progress counts it.

Evidence: web/src/app/test/feed.test.jsx

### US-86: Have the feed move on by itself

> As a student, I want the next clip to start when one ends, and the question to open when I pass the last clip, so that I can watch hands-free and land back on the question.

Requirement R3 · Hypotheses H1, H3 · Owner Team Member B (screens) · Status **in progress** · GitHub issue [#156](https://github.com/skarne21/Clipcademy/issues/156)

Acceptance criteria:

1. When a clip ends, the feed moves to the next clip after a short beat unless the student already moved; with reduced motion it jumps without animating.
2. After the last lesson clip an end card says "Let's see what you remember"; reaching it (by swiping or by itself) opens the question.
3. The follow-up clip after a mistake plays in the same feed, and passing it opens the new question.
4. Only the clip on screen plays; the others pause, and the clip pauses while the tab is hidden.

Evidence: web/src/app/test/feed.test.jsx

### US-87: Control sound, captions and transcript in the feed

> As a student, I want clips to start muted with one tap for sound, tap to pause, and side buttons for replay, captions and the transcript, so that I can watch in class or on the bus and still follow every word.

Requirement R3 · Hypotheses H1, H3 · Owner Team Member B (screens) · Status **in progress** · GitHub issue [#157](https://github.com/skarne21/Clipcademy/issues/157)

Acceptance criteria:

1. Clips autoplay muted with a "Tap for sound" button; once sound is on it stays on for later clips in this browser session.
2. Tapping the clip pauses or resumes it; Replay restarts it from the beginning.
3. Clips have burned-in word captions, so the caption track is off by default; the Captions button turns it on or off above the bottom bar, shows its state, and the choice is remembered.
4. The Transcript button opens the clip's transcript over the feed and pauses it; closing resumes playback.
5. A clip that fails to load says "Clip unavailable. Read the transcript below, then carry on.", shows the transcript and a Retry button, and the rest of the feed still works.

Evidence: web/src/app/test/feed.test.jsx

## 3. Coverage of planned Alpha functionality

| Alpha functionality (Team_Spec, notes.md) | Stories |
| --- | --- |
| Participant code, topic picker, review home | US-01, US-02, US-03 |
| Vertical swipe feed of 4–5 intro clips, auto-advance, manual swipe | US-04, US-05 |
| Captions, transcript, accessibility | US-06 |
| Question before explanation, double-submit safety | US-07 |
| Wrong answer → targeted follow-up → fresh retry | US-08 |
| Second, different follow-up; two-cycle limit; needs review | US-09 |
| Required questions and objective completion | US-10 |
| Progress persistence and refresh | US-11 |
| Clip failure and retry | US-12 |
| AI narration and word-synced captions/animation (core AI) | US-13, US-14 |
| Animated stick-figure diagrams for all four topics (35 clips) | US-15 |
| Sourced scripts and reviewer text | US-16 |
| Prerendered clip API with review gate | US-17 |
| Content audit and freeze gate | US-18 |
| Activity events and export for H1–H3 | US-19, US-20 |
| Hosting and phone check | US-21 |
| Reset demo | US-22 |
| LLM-assisted authoring (proposed) | US-23 |
| Course import: any class material to stick-figure clips via Gemini | US-24, US-25, US-26, US-27, US-28, US-29 |
| Course platform: teacher upload, background jobs, quiz questions, clip list, class code, one-container deploy | US-30, US-31, US-32, US-33, US-34, US-35 |
| Running the course platform locally: current Gemini model, .env keys in Docker, LF fingerprints | US-36, US-37, US-38, US-39 |
| Course platform wrong-answer loop: follow-up clips, retry questions, MVP grading, saved progress, no review step | US-40, US-41, US-42, US-43, US-44 |
| Objectives sharing a topic keep separate clip scripts | US-45 |
| Faster generation with progress | US-46 |
| Topic breakdown on the teacher page | US-47 |
| Home page: class code or teacher sign-in | US-48 |
| Biology lessons under class code BIO101 | US-49 |
| Recall-first course flow, confidence and explanatory feedback | US-55 |
| Member B: recovery and clip-unavailable fallback, draft review, showcase, release gate, pilot documents | US-56, US-57, US-58, US-59, US-60 |
| Teacher view of class progress, mistakes, confidence and anonymous students | US-61 |
| Final refresh, Member B: React app, accounts, classes and units, outline, pickers, player, walkthrough, feedback, Premium, PWA | US-62, US-63, US-64, US-65, US-66, US-67, US-68, US-69, US-70, US-71, US-72, US-73, US-74, US-75, US-76, US-77, US-78, US-79, US-80, US-81, US-82, US-83, US-84 |
| Final refresh: TikTok-style swipe feed in the React player (ported from the Alpha feed) | US-85, US-86, US-87 |

Totals: 9 requirements, 82 user stories (51 built, 30 in progress, 1 proposed), 272 acceptance criteria. One GitHub issue per story, labelled `user-story`, its area, its status, and its requirement.
