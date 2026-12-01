# Pilot 1 preregistration (DRAFT, not locked)

**Owner:** Team Member B (B5), with the learning-science lead. **Status:** draft. Lock it (date, commit SHA, and the
names of the people who agreed) **before the first student is recruited**. After locking, changes go in the deviations
log at the end, never in place.

Fields marked **Decision needed** cannot be filled in by code or by this draft.

## 1. Question

Does practising one lecture with ClipCademy (question first, short clip on a mistake, fresh retry, a due set 24 hours
later) lead to better recall of that lecture's concepts at least 48 hours later than studying the same material with a
general chatbot for the same amount of time?

## 2. Primary outcome

Proportion correct on **new** assessment items (not seen in either condition) for the lecture's objectives, taken at
least 48 hours after the study session. Items are written and locked before recruitment, checked by the instructor,
and are not in any ClipCademy question pool.

## 3. Secondary outcomes (reported, not tested for the main claim)

- Due-set return: unique students who answer at least one due-set question 24–72 hours after finishing the first set,
  reported separately as `unprompted`, `instructor_prompted` and `reminder_driven` (the last must be zero in pilot 1,
  which has no reminder channel). Opening the app or watching a clip is not a return.
- Instructor: review minutes per lecture, corrections, upload-to-approved time, a second assignment, and the answer to
  the priced ask (see BUSINESS_CASE.md).
- Confidence calibration (sure/unsure/guessed against correctness).
- Provider cost and render time per lecture.

## 4. Design

| Item | Plan |
| --- | --- |
| Comparison | A general chatbot with the same lecture material, a fixed normal-user prompt (section 5), equal study time |
| Assignment | Counterbalanced within student across two lectures (lecture A with ClipCademy and lecture B with the chatbot, or the reverse), order randomized. **Decision needed:** confirm the instructor can give two comparable lectures. |
| Study time | **Decision needed** (for example 20 minutes per condition) |
| Delay | Post-test at least 48 hours after the session; record the actual delay per student |
| Sample target | **Decision needed.** Pilot 1 is a feasibility pilot: state the target, and say plainly that it cannot establish a causal advantage |
| Stopping rule | Stop recruiting at the target or the instructor's term deadline, whichever comes first; no peeking at outcomes to decide when to stop |
| Population | Students aged 18 or older in one postsecondary course (spec §3.11) |

## 5. Chatbot condition

Fixed prompt, given to students verbatim: **Decision needed.** Write it as a normal student would ("Help me study this
lecture for my exam", plus the same notes), not an expert prompt. Record which chatbot and version were used.

## 6. Consent and ethics

- Consent text: **Decision needed** (must say what is collected, that answers are anonymous, who sees the export, and how
  to withdraw).
- Institutional IRB answer: **Decision needed** (exempt, approved, or not required, with the reference).
- Students under 18 are excluded.

## 7. Analysis

- Primary: mean difference in delayed proportion correct (ClipCademy minus chatbot), within student, with a 95%
  confidence interval. Report raw and any adjusted results separately.
- Missing data: a student without a delayed post-test is reported as missing for the primary outcome, not imputed.
  Report counts at each step (recruited, completed session, completed post-test).
- Report outside studying, instructor or reminder exposure, and every deviation.
- Publish the raw anonymized rows and the scoring rules alongside the aggregate results.

## 8. What this pilot cannot show

A small, single-course pilot can find major friction and estimate effect sizes for planning. It cannot establish a
durable causal advantage, product–market fit, or demand beyond this instructor.

## Locking

| Item | Value |
| --- | --- |
| Locked on | not locked |
| Commit SHA | |
| Agreed by | |

## Deviations log

| Date | Deviation | Reason | Effect on analysis |
| --- | --- | --- | --- |
