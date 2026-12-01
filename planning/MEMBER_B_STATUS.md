# Team Member B: status of work packages B1–B6

Status against [IMPLEMENTATION_WORK_SPLIT.md](IMPLEMENTATION_WORK_SPLIT.md), as of 2026-11-30. Member A's API contract
(versioned courses, server-owned sessions and sets) does not exist yet, so this round covers only the Member B work
that does not depend on it. Items that need a person (review, vendor terms, consent/IRB, real phones, the priced ask)
are templates or checklists, not completed work.

User stories: US-56 (B1), US-57 (B3), US-58 (B6), US-59 (B4), US-60 (B5) in `planning/user_stories.py`,
`planning/USER_STORIES.md` and `planning/redteam_issues/`. TDD evidence, including that these tests were written after
the code and re-run red against `89897a6`, is in `planning/TDD_LOG.md` under "Member B packages".

## B1. Question-first student experience: mostly done

Done (`web/src/platform/class.js`, `learning/courses.py`; tests `web/e2e/class-loop.mjs`,
`learning/test_pilot_review_and_progress.py`):
- A topic always opens on its question; "Start the first question" / "Continue" on the home page; question *n* of *N*.
- Optional lesson clip from the question screen returns to the same question with the chosen answer and confidence still
  selected (saved, so it survives a refresh).
- Confidence required before submit (from US-55); feedback names the chosen answer and why it fits or doesn't.
- **Clip unavailable** notice for a missing follow-up clip or a clip that fails to load; the text explanation and the
  retry stay available.
- The page re-reads the server's grading state on load (`POST /courses/<code>/progress`) and after a refused answer, so a
  refresh, a lost local copy or a second tab resumes where grading is, with a plain message.
- Restart now clears the topic on the server too (`POST /courses/<code>/restart`). Before this, Restart after Complete
  or Needs review was refused by the server.
- The page says progress is tied to this browser and can't be recovered after clearing data or switching device.
- The biology alpha class (`BIO101`) is labelled as separate from pilot classes.

Waiting on Member A: exactly three questions per lecture (generation, A4), a set-level flow across lectures, and the
two-cycle `needs_review` rule not dropping remaining required questions (grading state, A2).

## B2. Due set and teacher prompt: not started

Needs Member A's sets and sessions (`set_instances`, due times, unused-retry tracking). Product requirements to hand
to Member A are in the spec (§3.2, lines on due-set priority and notice).

## B3. Teacher review workflow: done for the current draft model

Done (`web/src/platform/teach.js`, `learning/courses.py`; tests `web/e2e/teacher-review.mjs`,
`learning/test_pilot_review_and_progress.py`):
- Draft completeness table per topic, with gaps (missing follow-up clips, missing captions/transcripts/sources).
- Approve **and reject** bound to the draft's hash; a review of a replaced draft gets `409 REVIEW_STALE` and a reload
  message.
- Each decision records reviewer, checklist, corrections, reject reason, review time (measured in the tab), and
  upload-to-decision time; shown as review history.
- PDF quotes are marked as needing a manual check against the page; the page says automated checks don't prove
  correctness.

Waiting on Member A: version states and the manifest hash (A1) will replace the draft hash; founder time for unit
economics is not captured by the app.

## B4. Release gate and recovery: automated parts done

Done: CI showcase gate (demo seed, preflight, real-server visitor path), release record (`learning/release_record.py`)
that lists human gates as "needs a person", backup/restore/verify (`learning/backup.py`) with a restore rehearsal test,
table-driven grading transitions (`learning/test_release.py`), runbook (`planning/RELEASE_RUNBOOK.md`).

Needs a person: real iPhone and Android checks, restore rehearsal on a pilot-data copy, on-call owner and alerts,
deployed teacher flow. Needs Member A: provider failure canary, load check under concurrency limits, migration tests.

## B5. Pilot protocol, content review, commercial evidence: drafts only

`planning/pilot/`: preregistration draft, content review packet, data inventory of the current build, business case
template, readout template. Every "Decision needed" field is for a person. Notable facts in the data inventory: Gemini
currently receives whole uploaded files, not short excerpts, and student answers/confidence are not stored durably.
`Context/content-audit.csv` still has 148 rows pending review.

## B6. Showcase code readiness: done

`learning/demo.py` (isolated sample class `TRYME2` from the already-rendered biology clips, no provider calls, resets
only itself, requires a named reviewer), `learning/preflight.py` (pages, teacher lock, class, byte-range playback of
every clip, captions, storage; never prints secrets), `web/e2e/showcase.mjs` (visitor path at 320 px, reduced motion),
README/DEPLOY reconciled. Before the showcase: a person must review the sample content and run the steps in
`DEPLOY.md` → *Showcase demo* on the station's build.
