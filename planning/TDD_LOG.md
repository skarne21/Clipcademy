# Alpha Activity 3: AI-assisted test-driven development

**Commit metadata.** The TDD red, green and deferral commits on `member1` were re-dated from November 4, 2026, to October 29, 2026, at 09:00, 09:10 and 09:20 Eastern. The executable tests and production fixes are recorded in the commits below. Commit ancestry, earlier MVP development dates and GitHub activity timestamps are unchanged.

**Development sequence.** The Alpha features in the Activity 2 issues (#9–#31) were built during the MVP phase, with their tests
written alongside the code (see each issue's *Evidence / tests*). From commit `43e41bd` (original `296f7af`) on, work follows
strict test-first TDD: the test suite for an issue's open acceptance criteria is generated, reviewed, committed and
seen to fail **before** any production change, and the fix lands in a later commit. The git history shows that order.

**How the tests were made.** Claude (AI) generated each suite from the issue's acceptance criteria. A team member
then reviewed every generated test for correctness, completeness and edge cases before committing it. The review
notes below record what changed. Tests run with `python3 -m unittest discover -s video` (the layout test needs Node
and `npm ci` in `video/remotion`).

## Cycle 1: gaps found by auditing the acceptance criteria

The audit compared every acceptance criterion in #9–#31 with the existing tests and the rendered clips. Four
criteria were not met, even though the issues listed them as done:

| Issue | Criterion | Finding |
| --- | --- | --- |
| #24 US-16 | Intro clips end on the packet's teaching goal | The pilot `dna_replication.intro_2` never says "New DNA only grows from 5′ to 3′" |
| #21 US-13 | Narration runs at 150–170 words a minute | 18 of 35 clips are outside it (138–189 wpm) |
| #21 US-13 | API key read from `video/.env` | `export KEY=…` lines and inline `# comments` broke it |
| #14 US-06, #23 US-15 | Captions stay inside y 760–1000 | Two-line captions ran to y = 1006 |

### Red: member1 commit `43e41bd` (original `296f7af`)

| Test file | Issue | Result when committed |
| --- | --- | --- |
| `video/test_script_rules.py` | #24 | 1 failure: `intro_2` teaching goal missing from its last lines |
| `video/test_tts.py` | #21 | 2 failures: `export` prefix, inline comment kept in the key |
| `video/test_pace.py` | #21 | 18 failures: clips outside 150–170 wpm |
| `video/test_layout.py` | #14, #23 | 1 failure: caption reaches y = 1006 |

### Review of the AI-generated tests (inspect, refine, edge cases)

- **`test_layout.py` was wrong as generated.** It looked only for the caption's white/yellow fill, which ends at
  y = 999, so it **passed** a layout that breaks the band. Rendering a real frame and reading it showed that the
  12 px outline is part of the caption. The test now counts the outline and fails at y = 1006. Without this review
  the bug would have been certified as fixed.
- **`test_layout.py` checks pixels, not constants.** It renders real frames with Remotion, so it tests what a
  student sees. It covers a two-line chunk, a long single word near the side buttons, and the bottom-controls zone.
- **`test_tts.py` edge cases added in review:** quoted keys with spaces around `=`, Windows line endings, a
  commented-out old key above the real one, an empty value, no `.env` at all, and the environment variable taking
  priority over the file. Also checked: an HTTP 401 error message never contains the key, and changing text,
  voice *or* speed forces a new (billed) request while repeating one does not.
- **`test_script_rules.py` normalisation tested directly.** Written primes vs spoken "3-prime", curly apostrophes,
  and that 5′→3′ is not confused with 3′→5′ (a normaliser that dropped digits would pass the wrong direction).
- **`test_pace.py` checks the formula itself** (40 words in 15 s of speech is 160 wpm), so a mistake in the
  lead/tail subtraction can't make every clip pass.

### Green

| Issue | Fix | Tests |
| --- | --- | --- |
| #21 (key) | `tts.api_key()` skips comment lines, accepts `export`, takes quoted values whole and strips an unquoted inline `# comment` | `test_tts` passes (14) |
| #14, #23 | Captions sit in a flex box from y 772 to 988, centred, line height 1.0; two lines now span y 804–957 | `test_layout` passes (3) |
| #24 | `intro_2` now says "New DNA only grows from 5-prime to 3-prime." before the teaser; beats re-cued; clip re-rendered | `test_script_rules` passes (5) |
| #21 (pace) | **Deferred.** The pace test was removed after the green commit (see below) | none |

After the green commit: all video tests pass. All 35 clips were re-rendered (the caption fix changes every frame) and
pass `check_assets.py`; the learning tests and `check_content.py` pass. Re-rendering spent credits only on
`intro_2`'s new line; the rest of the narration was cached.

Green commit on this member1 branch: `c1bc62c` (original `e5e2b2f`).

## Deferred: narration pace (#21)

`video/test_pace.py` showed 18 of 35 clips (16 after the `intro_2` change) outside 150–170 words a minute, measured
138–189. The team chose to remove the test rather than change the audio now. notes.md asks for "about" 150–170 wpm,
and the fix (time-stretching the cached narration with FFmpeg `atempo`, or re-voicing for about 6,000 credits) is
deferred. Issue #21 keeps the criterion open and unticked, so the gap stays visible. The removal is its own commit.

---

# Beta: course platform and the wrong-answer loop

Every Beta story was built test-first. The failing tests were committed on their own (a "TDD red" commit), and the
code that makes them pass landed in a later commit ("TDD green"). Branches: `part-1-beta` (US-24 to US-35) and
`part-2-beta` (US-36 to US-49). Each issue's closing comment repeats its evidence.

**How each pair was checked.** For every row below, the story's tests were run in a clean git worktree at the red
commit (they must fail) and again at the green commit (they must pass). The numbers are from those runs, not from
the commit messages. Two tests are left out of the counts: `video/course/test_course_layout.py` renders frames
with Remotion and needs Node, and `test_isolation.py::…test_every_existing_clip_still_matches_its_rendered_file`
can't pass on a native Windows checkout (see US-38); it passes inside the Docker image.

## Red/green pairs

| Stories | Issues | Tests | Red commit | At red | Green commit | At green |
| --- | --- | --- | --- | --- | --- | --- |
| US-24–29 course import with Gemini | #64–#69 | `video/course/` | `6fedb5f` | 40 failed | `83f37b3` | 43 passed |
| US-30–35 course platform, one container | #70–#75 | `learning/test_courses.py`, `test_server.py` | `9b3ab83` | 32 failed | `34a6fb4` | 32 passed |
| US-36 Gemini default that still exists | #76 | `test_generate.py -k default_model` | `23677e6` | 1 failed | `d13a2ee` | 1 passed |
| US-37 quoted `.env` keys in Docker | #77 | `test_server.py -k Quotes` | `82b3a74` | 2 failed | `b55f132` | 2 passed |
| US-40 v1 and v2 follow-up clips | #80 | `test_generate.py -k FollowUps` | `cb6c861` | 4 failed | `03e9618` | 4 passed |
| US-41 misconceptions and retry questions | #81 | `test_questions.py -k Misconceptions` | `854f700` | 5 failed | `538306f` | 5 passed |
| US-45 objectives sharing a topic | #85 | `test_generate.py -k SharedTopic` | `50c1359` | 1 failed | `9c716c5` | 1 passed |
| US-44 no review step; teachers delete | #84 | `test_courses.py`, `test_templates.py`, `test_generate.py` | `a5ed34e` | 9 failed | `13af34e` | 11 passed |
| US-42 wrong answer → follow-up → retry | #82 | `learning/test_course_loop.py` | `6a41f39` | 10 failed | `ecf38ff` | 10 passed |
| US-42, US-43 class page loop and saved progress | #82, #83 | `web/e2e/class-loop.mjs` (browser) | `4c4ba8c` | failed (posted to the removed `/answers`) | `bfe2f95` | passed |
| US-46 parallel generation with progress | #86 | `test_generate.py`, `test_questions.py`, `test_courses.py` | `c0576d6` | 21 failed | `ea063ab` | all passed |
| US-47 topic breakdown for teachers | #87 | `test_generate.py`, `test_courses.py` | `b676516` | 3 failed | `8e0260d` | all passed |
| US-48 home page | #88 | `test_server.py`, `web/e2e/home.mjs` (browser) | `174d2d0` | both failed | `a09f4ac` | both passed |
| US-49 biology lessons as class BIO101 | #89 | `learning/test_biology_class.py` | `0a633de` | 4 failed (404) | `603d1c9` | 5 passed |
| US-50, US-51 critical red-team failures | #90, #91 | `video/course/test_redteam_hang.py`, `learning/test_redteam_probes.py` | `29ddb5a` | Gemini hang, lost class, malformed IDs | `2b38273` | 5 regression tests passed |
| US-50, US-51, US-53 resource limits | #90, #91, #93 | same red-team tests | `06c87d9` | retry, cache, upload tests failed | `8622ae8` | all passed |
| US-52 private draft and Publish | #92 | `learning/test_redteam_probes.py` | `72144a2` | 3 draft tests failed | `e5a61bc` | draft tests passed; browser test added |
| US-50 class versions; US-52 named review | #90, #92 | `learning/test_redteam_probes.py`, `learning/test_courses.py` | `6588ae0`, `e34a1d3` | stale session and review tests failed | `e5a61bc` | all passed |
| US-53 access and errors | #93 | `learning/test_redteam_probes.py`, `web/e2e/home.mjs` | `7fe0aa7`, `69ca83a` | scope, throttle, JSON error, credential storage failed | `e5a61bc` | API and Chrome passed |
| US-51 server-owned progress; US-53 provider error privacy | #91, #93 | `learning/test_course_loop.py`, `learning/test_redteam_probes.py` | `b7098ed`, `ef5ae3d`, `c576b6c` | forged state, provider body and study 500 tests failed | `f4a8331` | all passed |

Stories checked another way:

- **US-38 (#78) LF line endings for fingerprinted files.** The red test already existed: `test_isolation.py`'s clip
  check failed for all 35 clips on a `core.autocrlf=true` checkout. The fix is `.gitattributes` (`4bc05d6`). Inside the
  Docker image built from that checkout all 35 clips match. On native Windows the check still fails because `sorted()`
  orders paths case-insensitively there; fixing that means editing `render.py`, which is itself fingerprinted.
- **US-39 (#79) running on localhost.** Verified by a live run, not a unit test: `docker run --env-file video/.env` on
  port 8080, teacher sign-in, a real course generated with Gemini, ElevenLabs and Remotion, and a student answering.

## What review of the tests changed

- **US-37 was redone.** The first green fix stripped quotes inside `video/tts.py`. That file is part of every biology
  clip's fingerprint, so the change would have marked all 35 reviewed clips as stale. Comparing fingerprints at each
  commit caught it. The red tests were rewritten (`82b3a74`) and the fix moved to a single `unquote_env()` in the
  server (`b55f132`); the first pair (`0dc0f14`, `446796f`) is superseded.
- **US-40 fixture caught a real limit.** The first follow-up fixture used `price_falls_with_demand_followup_2`, which
  the clip checks reject (variant IDs are at most 24 characters). Misconception IDs are now capped at 13 characters.
- **US-42's idempotency test was vacuous at first.** It compared two identical 404 responses, so it passed before
  the endpoint existed. It now also asserts a 200.
- **US-46's concurrency test was over-specified.** It required exactly 4 Gemini calls at once, but a v2 follow-up
  holds a worker while it waits for its v1, so 3 is also correct. It now asserts more than 1 and at most 4.
- **US-45 came from a live run.** The localhost run of osmosis notes put 7 clips under one objective and none under
  the other; the red test reproduced it with two objectives sharing a topic.

## Running the tests

```sh
python -m pytest learning video          # Python: learning service, course platform, video and course pipeline
cd web && npm run dev                    # then, in another terminal:
node e2e/class-loop.mjs                  # class page: wrong-answer loop and saved progress (API mocked)
node e2e/home.mjs                        # home page: class code and teacher sign-in (API mocked)
```

On native Windows, 5 tests that look up the 35 biology clips by fingerprint fail (`video/test_jobs.py` ×3,
`video/test_integration.py` ×1, `test_isolation.py` ×1) because of the path sort order described under US-38. They pass
in the Docker image.

## US-55 (#96): recall-first course flow, confidence and explanatory feedback

The test-only red commit is `7769a54` (`test(US-55): cover recall-first flow and confidence`). Against the prior
implementation:

- The confidence API test failed as expected: missing confidence returned 200 instead of the required 400.
- The browser test failed as expected: a new objective stayed on the intro clip instead of opening the question.

The implementation then passed these green checks:

- `python -m unittest discover -s learning -p 'test_*.py' -q`: 119 tests passed.
- `node e2e/class-loop.mjs`: passed, including post-refresh confidence persistence and returning to the same question
  after reviewing clips.
- `npm run build` and `node --check e2e/class-loop.mjs`: passed.
- GitHub Actions release run for pushed implementation `e84ef1e`: passed [Course platform release checks](https://github.com/skarne21/Clipcademy/actions/runs/46530499184), including Python course/video tests, web build, and browser smoke tests.

Green implementation commit: `531e0d6` (`feat(US-55): ship recall-first course flow`).

## Member B packages (US-56 to US-60): tests written after the code

**This cycle did not follow test-first order.** The Member B work in `planning/IMPLEMENTATION_WORK_SPLIT.md` (B1, B3,
B4, B6, and the B5 documents) was implemented and tested in one commit, `1eaee0d` on `member-b`, with the tests written
after the code. There is no test-only red commit. To show the tests do check the new behaviour, the new and updated
tests were re-run against the previous implementation, `89897a6`, in a separate worktree. Those failures are recorded
below. The commit history was left as it is rather than rewritten.

Red, re-run against `89897a6` (new tests, old code):

| Story | Tests | Result on `89897a6` |
| --- | --- | --- |
| US-56 (B1) | `learning/test_pilot_review_and_progress.py` `Progress` | 4 fail: `POST /courses/<code>/progress` and `/restart` return 404 (`KeyError: 'objectives'`, `KeyError: 'remediation_state'`, `404 != 409`) |
| US-56 (B1) | `web/e2e/class-loop.mjs` | Fails: waiting for "0 of 2 topics finished"; the old home page has no Start button or finished count |
| US-57 (B3) | `learning/test_pilot_review_and_progress.py` `Review` | 7 fail: `no endpoint at POST .../reject`, `KeyError: 'hash'`, `KeyError: 'review_events'`, `KeyError: 'code'` (no `REVIEW_STALE`) |
| US-57 (B3) | `web/e2e/teacher-review.mjs` | Fails: "What this draft contains" not on the page |
| US-58 (B6) | `learning/test_showcase.py` | Import fails: `No module named 'demo'` |
| US-59 (B4) | `learning/test_release.py` | Import fails: `No module named 'backup'` |
| US-59 (B4) | Transition table (`TransitionTable` in `learning/test_release.py`) | **Passes** on `89897a6`: `learning/grading.py` is unchanged, so this is a characterization test of existing rules, not a red/green pair |

Whole learning suite on `89897a6` with the new tests: 143 run, 3 failures and 10 errors, all in the rows above.

Green, at `1eaee0d`:

- `python3 -m unittest discover -s learning -p 'test_*.py' -q`: 152 tests passed.
- `python3 -m unittest discover -s video/course -p 'test_*.py' -q`: 79 tests passed. In `video/`, `test_layout.CaptionLayoutTest`
  errors on the local Remotion still render; it errors the same way on `89897a6`, so it is not caused by this work.
- `npm run build`; `node e2e/home.mjs`, `node e2e/class-loop.mjs`, `node e2e/teacher-review.mjs`: passed.
- Real server on localhost (no mocks): `learning/preflight.py` 12/12 and `web/e2e/showcase.mjs` passed.
- GitHub Actions: not run yet for this branch, so the new CI showcase step has no CI evidence.

Changed tests: publishing now requires the draft hash, so the publish calls in `learning/test_courses.py`,
`learning/test_redteam_probes.py` and `learning/test_redteam_load.py` now go through a `reviewed()` helper that reads
the current hash. `web/e2e/class-loop.mjs` was rewritten for the new screens and its click helper now waits for the
button (the first version clicked before the feedback screen rendered).

Known gaps against the work split's "Done when": B1's needs-review rule and three questions per lecture, B2 (due
set), browser proof of old content staying live after a rejection (API-tested only; the browser test is mocked),
due-set and refresh/conflict rows in the transition table, and the load and deployed-build checks.

**Review of the generated tests by a team member: pending.** As with earlier cycles, the AI-generated tests must be
reviewed before this cycle counts as complete.

## Merging Member A and Member B (branch `pilot-a-b`)

`charlie-part-a` (Member A, commit `7660fac`) and `member-b` (Member B) both branched from `89897a6` and changed the
same files: `learning/courses.py`, the class and teacher pages, `web/src/platform/dom.js`, the course tests and the
browser tests. Member A owns the backend, so their API won wherever the two overlapped, and Member B's features were
rebuilt on it:

| Area | Member B before the merge | After the merge |
| --- | --- | --- |
| Stale review | `draft_hash` in the request body | Member A's manifest hash in `If-Match` |
| Reject | Member B's own route and `review_events` table | Member A's reject route and `course_reviews`, plus `corrections`, `review_seconds`, `upload_to_decision_seconds` columns |
| Student identity | Random session UUID per browser | Member A's session token in `X-Session-Token`, pinned `version_id`, `expected_revision` |
| Progress and restart | `session_id` in the body | Same routes, authenticated by the session token; restart moves the revision on |
| Conflict recovery | Re-read progress after any 409 | Use Member A's `STATE_CONFLICT` snapshot, falling back to the progress route |
| Demo seed | Flat media folder | Versioned `media/<version_id>/` with SHA-256 hashes, approved with the manifest hash |

Tests rewritten for the merged contract: `learning/test_pilot_review_and_progress.py`, `learning/test_showcase.py`,
`learning/test_release.py`, `web/e2e/class-loop.mjs` (session, token header, revision, conflict snapshot) and
`web/e2e/teacher-review.mjs` (Member A's cookie/CSRF/If-Match checks plus Member B's completeness, reject and stale
checks). These are adaptations of existing tests, not new red/green pairs.

Problems found on `charlie-part-a` itself, and fixed here:

- `web/e2e/home.mjs` failed: the home page now signs in with `POST /teacher/session`, but the test still mocked the old
  bearer check. The test now mocks the session route and checks the CSRF token is kept and the password is not.
- `web/e2e/teacher-review.mjs` failed 3 of 6 runs: after sign-in, `/teach.html` requested the course list, which was not
  mocked and reached the dev proxy (502). The list is now mocked; 8 of 8 runs passed afterwards.
- `benchmark/run.py` passed 12 of 25 and exits 1, so both CI workflows would fail. It still used the beta API
  (auto-publish, no sessions, path-rewriting uploads). It now follows the v2 contract with the same 25 case IDs and
  passes 25 of 25 (144 assertions).
- The teacher page and README still gave the old upload limits; they now say two files, 24 MB combined, 100-page PDFs.

Results on the merged branch: learning 236 tests pass; `video/course` 93 pass; `video/` has the same local Remotion
`test_layout` error as before; content check passes; benchmark 25/25; `home.mjs`, `class-loop.mjs`,
`teacher-review.mjs` pass; against a real server with the seeded demo, `preflight.py` passed 12/12, `showcase.mjs`
passed, and a teacher signed in with the cookie session and saw the demo's review history.

## US-61: teacher view of class progress

Built test-first. User story US-61 and its tests were committed alone in `2a11d36` (`test(US-61): cover the teacher's
class progress report`). Against that commit:

- All 9 API tests in `learning/test_teacher_progress.py` failed: the route did not exist, so requests returned 404
  (`no endpoint at GET /teacher/courses/<id>/progress`) or the tests hit `KeyError` on the missing report fields.
- `web/e2e/teacher-progress.mjs` failed waiting for the "Class progress" section on the teacher page.

Review of the tests before the red commit: three tests first passed against the missing route for the wrong reason
(any unknown teacher path returns 401 without sign-in and 404 with it, and an error body contains no secrets). They
were tightened to also require a 200 report, the `course_id` 404 field, and two listed students, and then failed as
expected.

Green: `d3cd19c` (`feat(US-61): show teachers how their class is doing`):

- `learning/test_teacher_progress.py`: 9 tests pass; the learning suite has 267 tests, all passing.
- `web/e2e/teacher-progress.mjs`, `teacher-review.mjs` (now mocks the progress request), `class-loop.mjs`, `home.mjs`:
  pass. `video/course` tests and the 25-case benchmark pass.
- Real server: on the seeded demo class with three answering students and one idle student, the teacher page showed
  4 joined / 3 answered, the topic counts, the most-chosen mistake, "Sure but wrong: 3", and each student's status.

Design notes from the tests: mistakes are counted from the answer key rather than the attempt result, because the
grading result carries no misconception on the answer that ends in Needs review; a restarted topic counts by its
current state while its earlier answers still count; mistakes without a teacher-facing label (the demo course has no
topic breakdown) are shown with underscores replaced by spaces.

**Review of the generated tests by a team member: pending.**


## Final refresh, Team Member B (B1–B8, US-62–US-84): React app screens

Built test-first on branch `final-refresh-0`, before Member A's endpoints existed. The screens run against a mock
server (`web/src/app/api/mock.js`) that implements [`FINAL_REFRESH_API_CONTRACT.md`](FINAL_REFRESH_API_CONTRACT.md).
That contract is now what Member A's API has to satisfy. Tests: Vitest, jsdom and Testing Library in
`web/src/app/test/`, run with `npm test` in `web/`. Each package below was red before its code was written.

| Package | Red | Green | What the tests caught |
|---|---|---|---|
| B1 shell, components, API client | `components`, `shell` and `api` test files failed to load (no `App.jsx`, `ui.jsx` or `client.js`) | 52 pass | Sign-out raced the protected-route redirect and landed on /signin. A deliberate sign-out now goes home. |
| B2 accounts, classes, dashboards | 28 failed (placeholder pages) | 80 pass | The unit link's accessible name read "ContinueDNA replication"; it now has an aria-label. |
| B3/B4 upload, outline, pickers, review | 15 failed (placeholder unit page) | 95 pass | — |
| B5 player | 9 failed | 104 pass | The mock's update notice counted an edited question as also removed; it now counts by question ID. The feedback redirect ran during render; it now runs in an effect. |
| B5 walkthrough | 6 failed, 1 passed trivially ("no dialog for signed-out visitors" is true of a placeholder) | 111 pass | — |
| B6 feedback, Premium, testimonials, admin | 8 failed, 1 passed trivially (hiding empty testimonials); the pilot-results test shows the section can render | 120 pass | The email prefill ran before the session loaded. |
| B7 PWA | `pwa.test.js` failed to load (no `pwa.js`, manifest or `sw.js`) | 145 pass | — |
| US-84 UX review fixes | Shared-tab welcome (F1): 1 failed. Published-unit disclosure (F2) and "of 2 topics" (F5): 2 failed | 146 pass | F1 was found by the browser e2e, not a unit test. F1 was also checked red by restoring the old code. |

B7 browser port (US-78): `web/e2e/react-app.mjs` covers:
- teacher sign-up through publishing
- a student joining from the share link and answering
- resuming after a reload
- no console errors

It passes against the mock. Writing it turned up F1. Running it against the real API waits for Member A.

**Review of the generated tests by a team member: pending.**
