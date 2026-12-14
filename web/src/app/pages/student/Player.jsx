// The student player (US-69, US-71), ported from web/src/platform/class.js to React and to account sessions.
// Clips play in the full-screen swipe feed (ClipFeed.jsx, US-85 to US-87).
// Each topic opens on its question (recall first). A wrong answer shows feedback, the follow-up clip for that mistake
// and a fresh question; the server grades and owns progress, so any device resumes in the same place.
// A teacher's re-approved edit shows a notice; an answer sent against the old version reloads cleanly.
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useApi } from '../../auth.jsx'
import { Alert, Button, ProgressBar, Spinner } from '../../components/ui.jsx'
import { plural } from '../../format.js'
import { ClipFeed } from './ClipFeed.jsx'

const STATUS_TEXT = { in_progress: 'In progress', complete: 'Complete', needs_review: 'Needs review' }
const uiKey = (unitId) => `clipcademy-player-${unitId}`

function statusOf(p) {
  const s = p?.remediation_state?.objective_status
  if (s) return s
  return p?.revision > 0 ? 'in_progress' : null
}
const finished = (p) => ['complete', 'needs_review'].includes(p?.remediation_state?.objective_status)

function UpdateNotice({ update, onDismiss }) {
  const parts = [
    update.added_clips && plural(update.added_clips, 'new clip'),
    update.changed_questions && plural(update.changed_questions, 'changed question'),
    update.removed_questions && plural(update.removed_questions, 'removed question'),
  ].filter(Boolean)
  return (
    <section className="alert alert-info" aria-labelledby="update-heading" style={{ display: 'block' }}>
      <h2 id="update-heading" style={{ fontSize: '1rem', marginBottom: 4 }}>Your teacher updated this unit</h2>
      <p style={{ margin: '0 0 8px' }}>{parts.length ? `${parts.join(', ')}.` : 'Small fixes.'} Your progress is kept.</p>
      <Button size="sm" variant="secondary" onClick={onDismiss}>Got it</Button>
    </section>
  )
}

export function Player() {
  const { unitId } = useParams()
  const api = useApi()
  const [params, setParams] = useSearchParams()
  const topicId = params.get('topic')
  const [unit, setUnit] = useState(null)
  const [progress, setProgress] = useState({})
  const [ui, setUiState] = useState({})
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const data = await api.playUnit(unitId)
      let saved = {}
      try { saved = JSON.parse(localStorage.getItem(uiKey(unitId)) ?? '{}') ?? {} } catch { saved = {} }
      // Keep this browser's screen only where it still matches the server's state (B1 rule: the server wins).
      const kept = Object.fromEntries(Object.entries(saved).filter(([oid, u]) =>
        u.version === data.version && (data.progress[oid]?.revision ?? 0) === (u.revision ?? 0)))
      setUnit(data)
      setProgress(data.progress ?? {})
      setUiState(kept)
    } catch (err) {
      setError(err)
    }
  }, [api, unitId])
  useEffect(() => { load() }, [load])

  const setUi = useCallback((oid, changes) => {
    setUiState((all) => {
      const next = { ...all, [oid]: { ...all[oid], ...changes } }
      try { localStorage.setItem(uiKey(unitId), JSON.stringify(next)) } catch { /* private window */ }
      return next
    })
  }, [unitId])

  if (error) return <div className="player"><Alert>{error.message}</Alert><Link to="/student">Back to your classes</Link></div>
  if (!unit) return <div className="player"><Spinner /></div>

  const objectives = unit.objectives
  const index = objectives.findIndex((o) => o.objective_id === topicId)
  const openTopic = (oid) => setParams(oid ? { topic: oid } : {})
  const nextTopic = (after = -1) => {
    for (let k = 1; k <= objectives.length; k++) {
      const i = (after + k) % objectives.length
      if (!finished(progress[objectives[i].objective_id])) return i
    }
    return -1
  }
  const ctx = { api, unit, progress, setProgress, ui, setUi, openTopic, nextTopic, reload: async () => { openTopic(null); await load() } }

  if (index < 0) {
    const done = objectives.filter((o) => finished(progress[o.objective_id])).length
    const next = nextTopic()
    const started = objectives.some((o) => statusOf(progress[o.objective_id]))
    return (
      <div className="player">
        <Link to={unit.class_id ? `/student/classes/${unit.class_id}` : '/student'} className="small">
          {unit.class_id ? '← Back to the class' : '← Back to your study sets'}
        </Link>
        <h1 style={{ marginTop: 8 }}>{unit.title}</h1>
        {unit.update && <UpdateNotice update={unit.update} onDismiss={async () => {
          setUnit((u) => ({ ...u, update: null }))
          try { await api.markUpdateSeen(unitId) } catch { /* shown again next time */ }
        }} />}
        <p className="lede">Answer each question from memory first. If you get stuck, a short clip explains it.</p>
        <ProgressBar value={done} max={objectives.length} label="Topics finished" showText={false} />
        <p className="muted" aria-live="polite">{done} of {plural(objectives.length, 'topic')} finished.</p>
        {next >= 0 && <Button onClick={() => openTopic(objectives[next].objective_id)}>{started ? 'Continue' : 'Start the first question'}</Button>}
        <ul className="stack" style={{ listStyle: 'none', padding: 0, marginTop: 24 }}>
          {objectives.map((o) => (
            <li key={o.objective_id}>
              <button type="button" className="answer-choice" onClick={() => openTopic(o.objective_id)}>
                <span className="grow"><strong>{o.label}</strong></span>
                <span className="muted small">{STATUS_TEXT[statusOf(progress[o.objective_id])] ?? plural(o.questions.length, 'question')}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    )
  }
  return <div className="player"><Topic key={`${topicId}-${unit.version}`} obj={objectives[index]} oi={index} ctx={ctx} /></div>
}

function Topic({ obj, oi, ctx }) {
  const { progress, ui } = ctx
  const p = progress[obj.objective_id] ?? { revision: 0, remediation_state: {} }
  const u = ui[obj.objective_id] ?? {}
  const step = u.step ?? (finished(p) ? 'summary' : 'question')
  const back = <button type="button" className="btn btn-secondary btn-sm" onClick={() => ctx.openTopic(null)}>← Back to topics</button>
  const go = (changes) => ctx.setUi(obj.objective_id, { version: ctx.unit.version, revision: p.revision, ...changes })
  const screens = { question: Question, clips: LessonClips, feedback: Feedback, followup: Followup, summary: Summary }
  const Screen = screens[step] ?? Question
  return <>{back}<div style={{ marginTop: 12 }}><Screen obj={obj} oi={oi} p={p} u={u} go={go} ctx={ctx} /></div></>
}

function Question({ obj, p, u, go, ctx }) {
  const qid = p.remediation_state?.expected_question_id ?? obj.questions[0]?.question_id
  const q = obj.questions.find((x) => x.question_id === qid) ?? obj.retries?.[qid]
  const required = obj.questions.findIndex((x) => x.question_id === qid)
  const draft = u.draft?.question_id === qid ? u.draft : { question_id: qid, picked: null, confidence: null }
  const attemptId = useMemo(() => crypto.randomUUID(), [qid, p.revision]) // one ID per submission: retries grade once
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState(null)
  if (!q) return <Alert>This question was removed. <Button size="sm" variant="secondary" onClick={() => ctx.reload()}>Back to topics</Button></Alert>
  const pick = (changes) => go({ step: 'question', draft: { ...draft, ...changes } })

  const submit = async () => {
    setBusy(true)
    setProblem(null)
    try {
      const firstAnswer = ctx.unit.class_id == null &&
        !Object.values(ctx.progress).some((state) => (state?.revision ?? 0) > 0)
      const result = await ctx.api.sendAttempt(ctx.unit.unit_id, {
        attempt_id: attemptId, objective_id: obj.objective_id, question_id: q.question_id, selected_choice_id: draft.picked,
        confidence: draft.confidence, version: ctx.unit.version, version_id: ctx.unit.version_id,
        expected_revision: p.revision ?? 0, remediation_state: p.remediation_state ?? {} })
      ctx.setProgress((all) => ({ ...all, [obj.objective_id]: { revision: result.revision, remediation_state: result.remediation_state } }))
      if (ctx.unit.class_id == null) {
        if (firstAnswer) ctx.api.trackStudyEvent('first_question_answered', ctx.unit.unit_id)
        if (result.action === 'complete') {
          ctx.api.trackStudyEvent('topic_completed', ctx.unit.unit_id)
          if (ctx.unit.objectives.every((objective) => objective.objective_id === obj.objective_id ||
              finished(ctx.progress[objective.objective_id]))) {
            ctx.api.trackStudyEvent('study_set_completed', ctx.unit.unit_id)
          }
        }
      }
      const chosen = q.choices.find((c) => c.choice_id === draft.picked)
      go({ step: 'feedback', revision: result.revision, draft: null, last_result: { ...result, answer: `${chosen.choice_id}. ${chosen.text}` } })
    } catch (err) {
      setBusy(false)
      if (err.status === 409 && err.field === 'course_version') {
        return setProblem({ text: 'Your teacher updated this unit since you opened it.', action: ['Load the update', ctx.reload] })
      }
      if (err.status === 409 && err.snapshot) {
        ctx.setProgress((all) => ({ ...all, [obj.objective_id]: err.snapshot }))
        return setProblem({ text: 'This topic moved on in another tab or window.', action: ['Continue where you left off', () => go({ step: undefined, revision: err.snapshot.revision })] })
      }
      setProblem({ text: `Couldn’t check your answer. ${err.message}` })
    }
  }

  return (
    <>
      <p className="eyebrow">{required >= 0 ? `${obj.label} · question ${required + 1} of ${obj.questions.length}` : `${obj.label} · new question`}</p>
      <h1>{q.prompt}</h1>
      {q.source_refs?.length > 0 && <p className="muted small">Source references: {q.source_refs.join(', ')}</p>}
      <div className="stack" role="group" aria-label="Choices" style={{ gap: 10 }}>
        {q.choices.map((c) => (
          <button key={c.choice_id} type="button" className="answer-choice" aria-pressed={String(draft.picked === c.choice_id)}
            disabled={busy} onClick={() => pick({ picked: c.choice_id })}>
            <span className="answer-letter">{c.choice_id}</span> <span>{c.text}</span>
          </button>
        ))}
      </div>
      <fieldset style={{ marginTop: 20 }}>
        <legend>How sure are you?</legend>
        <div className="choice-row" role="group" aria-label="Answer confidence">
          {[['sure', 'Sure'], ['unsure', 'Unsure'], ['guessed', 'Guessed']].map(([value, label]) => (
            <button key={value} type="button" className="btn btn-secondary btn-sm" aria-pressed={String(draft.confidence === value)}
              style={draft.confidence === value ? { borderColor: 'var(--accent)', background: 'var(--accent-soft)' } : undefined}
              onClick={() => pick({ confidence: value })}>{label}</button>
          ))}
        </div>
      </fieldset>
      {problem && <Alert action={problem.action && <Button size="sm" variant="secondary" onClick={problem.action[1]}>{problem.action[0]}</Button>}>{problem.text}</Alert>}
      {obj.clips.length > 0 && (
        <p style={{ marginTop: 16 }}>
          <button type="button" className="btn-link" onClick={() => go({ step: 'clips', clip: 0, draft })}>Stuck? Watch the lesson clip, then come back to this question</button>
        </p>
      )}
      <div className="sticky-actions">
        <Button loading={busy} disabled={!(draft.picked && draft.confidence)} onClick={submit}>Check answer</Button>
      </div>
    </>
  )
}

// Each clip that comes on screen counts as viewed for the teacher's progress table; failures don't interrupt watching.
const viewClip = (ctx) => (clip) => {
  const id = clip?.clip_id ?? clip?.variant_id
  if (id) ctx.api.markClipViewed(ctx.unit.unit_id, id)
}

function LessonClips({ obj, u, go, ctx }) {
  return (
    <ClipFeed clips={obj.clips} name={`Lesson clips · ${obj.label}`} start={u.clip ?? 0}
      endText="Let’s see what you remember" doneLabel="Back to the question"
      onDone={() => go({ step: 'question' })} onIndex={(i) => go({ clip: i })} onView={viewClip(ctx)} />
  )
}

function Feedback({ u, go }) {
  const r = u.last_result
  useEffect(() => { if (!r) go({ step: 'question' }) }, [r]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!r) return null
  const [label, step] = { continue_questions: ['Next question', 'question'], review_again: ['Watch explanation', 'followup'],
    complete: ['See summary', 'summary'], needs_review: ['See summary', 'summary'] }[r.action]
  return (
    <>
      <h1 className={r.correct ? 'verdict-ok' : 'verdict-no'}>{r.correct ? 'Correct' : 'Not quite'}</h1>
      <p className="muted">Your answer: {r.answer}</p>
      <h2>{r.correct ? 'Why this is correct' : 'Why that answer doesn’t fit'}</h2>
      <p>{r.feedback}</p>
      <div className="sticky-actions"><Button onClick={() => go({ step })}>{label}</Button></div>
    </>
  )
}

function Followup({ obj, u, go, ctx }) {
  const r = u.last_result
  const clip = obj.followups?.[r?.next_video_request?.variant_id]
  const onward = <Button onClick={() => go({ step: 'question' })}>Now a new question</Button>
  if (clip) {
    return (
      <ClipFeed clips={[clip]} kind="followup" name={`Explanation · ${obj.label}`} endText="Now a new question"
        doneLabel="Now a new question" onDone={() => go({ step: 'question' })} onView={viewClip(ctx)} />
    )
  }
  return (
    <>
      <p className="eyebrow">{obj.label} · explanation</p>
      <h1>Clip unavailable</h1>
      <p className="alert alert-warn" role="status">The explanation clip for this mistake isn’t available. Here is the explanation in text.</p>
      {r?.feedback && <p>{r.feedback}</p>}
      {r?.next_video_request?.teaching_goal && <p><strong>Key idea: </strong>{r.next_video_request.teaching_goal}</p>}
      <div className="sticky-actions">{onward}</div>
    </>
  )
}

function Summary({ obj, oi, p, u, go, ctx }) {
  const [problem, setProblem] = useState(null)
  const complete = p.remediation_state?.objective_status === 'complete'
  const points = u.last_result?.review_points
  const next = ctx.nextTopic(oi)
  const restart = async () => {
    try {
      const { revision } = await ctx.api.restartTopic(ctx.unit.unit_id, obj.objective_id)
      ctx.setProgress((all) => ({ ...all, [obj.objective_id]: { revision, remediation_state: {} } }))
      go({ step: 'question', revision, last_result: null, draft: null })
    } catch (err) {
      setProblem(`Couldn’t restart. ${err.message}`)
    }
  }
  return (
    <>
      <p className="eyebrow">{obj.label}</p>
      {complete ? <h1 className="verdict-ok">Complete</h1> : (
        <>
          <h1>Needs review</h1>
          <p className="lede">That happens. Go over these points, then try again when you’re ready.</p>
          <h2 id="review-points">Go over these</h2>
          <ul aria-labelledby="review-points">
            {(points?.length ? points : ['Watch the lesson clips for this topic again.']).map((x) => <li key={x}>{x}</li>)}
          </ul>
        </>
      )}
      <Alert>{problem}</Alert>
      <div className="sticky-actions">
        <Button variant="secondary" onClick={restart}>Restart</Button>
        {next >= 0 && next !== oi
          ? <Button onClick={() => ctx.openTopic(ctx.unit.objectives[next].objective_id)}>Next topic</Button>
          : <Button onClick={() => ctx.openTopic(null)}>Back to topics</Button>}
      </div>
    </>
  )
}
