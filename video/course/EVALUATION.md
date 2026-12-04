# Source-check evaluation

`eval_source.py` measures deterministic exact-quote source matching. It does not independently determine whether a
claim is factually correct. The current biology set has 32 claim, question, and feedback examples from Lectures 19–22.
At the user's request, the assistant supplied provisional teacher-role verdicts based on those PDFs; the dataset
records that provenance. They are not an independent sign-off by the course instructor. The runner rejects fewer than
30 or more than 50 golden cases and never invents labels at run time.

Each golden case uses this shape (the dataset also includes lecture/page, candidate item text, and the teacher's
rationale):

```json
{
  "case_id": "lecture3-claim-01",
  "source": "The source passage copied from the pilot lecture.",
  "excerpt": "The exact quoted passage used to support the generated item.",
  "teacher_verdict": "supported"
}
```

`teacher_verdict` is `supported` or `unsupported`. If `seeded_errors` is omitted, `seeded_errors()` supplies the
versioned 20-case biology corpus from the same four lectures. The evaluator records disagreements instead of
discarding a failing result. These seeded cases exercise exact-quote rejection; they do not measure semantic detection
of a valid citation attached to a false claim. A release record can point at that result:

```sh
python video/course/eval_source.py path/to/pilot-evaluation.json \
  --db /data/courses.db --model-id gemini-3.8-flash \
  --prompt-version v2.1-2026-11-19+v2.1-2026-11-19 --release-id pilot-readout-01 \
  --commit-sha <commit> --build-id <build>
```

Results are stored in `eval_runs`; when `--release-id` is present, the same result and run ID are attached to
`release_records`. Course-generation preflight requires a recorded run for its exact model and combined clip/question
prompt versions. A run passes when it catches at least 80% of seeded errors and does not regress on the same golden
set from its preceding run. The saved biology run reflects this simulated teacher exercise against the local lecture
PDFs. Obtain the instructor's independent review before treating it as formal pilot or course-expert sign-off.

The latest result is summarized in `eval/biology-lectures-19-22-result-v1.json` and stored locally under release ID
`biology-L19-L22-source-check-v1`. The evaluator makes no provider calls; the result only certifies the deterministic
quote-matching checks and the simulated teacher labels.
