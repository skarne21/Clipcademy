// US-81: interactive walkthrough. Every control works, but on pre-made content from src/app/sample/ — no AI calls,
// no credits, no waiting. The only request is POST /auth/me/tours to remember the tour was seen.
// Teachers get the teacher side, then the student side; students get the student side only.
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { homeFor, useAuth } from '../auth.jsx'
import { Alert, Badge, Button, Field, Modal, ProgressBar } from '../components/ui.jsx'
import { BACKGROUNDS, CHARACTERS, STYLES, TOPIC_CAP_MAX, estimateFor } from '../sample/catalog.js'
import { SAMPLE_KEY, SAMPLE_OBJECTIVES, SAMPLE_OUTLINE_TOPICS } from '../sample/unit.js'
import { money, plural } from '../format.js'

const FREE = (list) => list.map((x) => ({ ...x, available: x.plan === 'free' }))
const SUPPORTED = 4 // the sample notes support four topics
const QUESTION = SAMPLE_OBJECTIVES[0].questions[0]
const RETRY = SAMPLE_OBJECTIVES[0].retries.dir_r1
const FOLLOWUP = SAMPLE_OBJECTIVES[0].followups.direction_v1

function TourSelect({ label, items, value, onChange }) {
  return (
    <Field as="select" label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {items.map((x) => <option key={x.id} value={x.id} disabled={!x.available}>{x.name}{x.available ? '' : ' (Premium)'}</option>)}
    </Field>
  )
}

function SampleQuestion({ question, onAnswered }) {
  const [picked, setPicked] = useState(null)
  const [confidence, setConfidence] = useState(null)
  const [result, setResult] = useState(null)
  const key = SAMPLE_KEY.questions[question.question_id]
  const check = () => {
    const correct = picked === key.correct
    setResult({ correct, feedback: correct ? SAMPLE_KEY.feedback.right : SAMPLE_KEY.feedback[key.wrong[picked]] })
    onAnswered?.(correct)
  }
  return (
    <div className="tour-stage">
      <p style={{ fontFamily: 'var(--serif)', fontSize: '1.2rem' }}>{question.prompt}</p>
      <div className="stack" style={{ gap: 8 }}>
        {question.choices.map((c) => (
          <button key={c.choice_id} type="button" className="answer-choice" aria-pressed={String(picked === c.choice_id)} disabled={!!result}
            onClick={() => setPicked(c.choice_id)}><span className="answer-letter">{c.choice_id}</span> <span>{c.text}</span></button>
        ))}
      </div>
      <div className="choice-row" role="group" aria-label="Answer confidence" style={{ marginTop: 12 }}>
        {['Sure', 'Unsure', 'Guessed'].map((c) => (
          <button key={c} type="button" className="btn btn-secondary btn-sm" aria-pressed={String(confidence === c)} disabled={!!result}
            onClick={() => setConfidence(c)}>{c}</button>
        ))}
      </div>
      {result ? (
        <div style={{ marginTop: 12 }}>
          <p className={result.correct ? 'verdict-ok' : 'verdict-no'} style={{ fontWeight: 700, margin: 0 }}>{result.correct ? 'Correct' : 'Not quite'}</p>
          <p className="small" style={{ margin: 0 }}>{result.feedback}</p>
        </div>
      ) : (
        <div className="sticky-actions"><Button disabled={!picked || !confidence} onClick={check}>Check answer</Button></div>
      )}
    </div>
  )
}

function teacherSteps(state, set) {
  const cap = state.cap
  const n = Math.min(cap, SUPPORTED)
  const e = estimateFor(cap)
  return [
    ['Upload your notes', <>
      <p>Each upload becomes a <strong>unit</strong> in your class. PDFs (including exported slides), .txt and .md files work.</p>
      <div className="tour-stage">
        {state.uploaded
          ? <ul className="list"><li className="list-item"><span>dna-replication-lecture.pdf</span><span className="small muted">2.1 MB</span></li></ul>
          : <Button variant="secondary" onClick={() => set({ uploaded: true })}>Use the sample notes</Button>}
      </div>
    </>],
    ['Choose how many topics', <>
      <p>Set the most topics you want, and tell ClipCademy how to split your notes. You see the cost before anything is made.</p>
      <div className="tour-stage stack">
        <Field as="select" label="Most topics" value={String(cap)} onChange={(ev) => set({ cap: Number(ev.target.value) })}>
          {Array.from({ length: TOPIC_CAP_MAX }, (_, i) => <option key={i + 1} value={String(i + 1)}>{i + 1}</option>)}
        </Field>
        <Field as="textarea" label="How should we split this up?" maxLength={1000} value={state.instructions}
          onChange={(ev) => set({ instructions: ev.target.value })} hint="For example: one topic per lecture." />
        <p style={{ margin: 0 }}><strong>Up to {plural(cap, 'topic')}: about {e.clips} clips, {e.minutes} minutes, {money(e.cost_usd)}.</strong></p>
      </div>
    </>],
    ['Check the outline', <>
      <p>ClipCademy proposes topics first. Nothing is generated, and no credits are spent, until you accept.</p>
      <div className="tour-stage stack">
        {n < cap && <Alert tone="warn">Your notes only support {SUPPORTED} distinct topics; you asked for up to {cap}.</Alert>}
        {state.topics.slice(0, n).map((t, i) => (
          <Field key={i} label={`Topic ${i + 1} name`} value={t} hint={SAMPLE_OUTLINE_TOPICS[i].summary}
            onChange={(ev) => set({ topics: state.topics.map((x, j) => (j === i ? ev.target.value : x)) })} />
        ))}
      </div>
    </>],
    ['Pick a style, character and background', <>
      <p>Choose the look for the unit, then change it for any topic. Each character has its own look, voice and way of talking; the facts always come from your notes.</p>
      <div className="tour-stage stack">
        <TourSelect label="Style" items={FREE(STYLES)} value={state.style} onChange={(v) => set({ style: v })} />
        <TourSelect label="Character" items={FREE(CHARACTERS)} value={state.character} onChange={(v) => set({ character: v })} />
        <TourSelect label="Background" items={FREE(BACKGROUNDS)} value={state.background} onChange={(v) => set({ background: v })} />
        <p className="small muted" style={{ margin: 0 }}>{CHARACTERS.find((c) => c.id === state.character)?.description} Premium options are marked.</p>
      </div>
    </>],
    ['Clips are made', <>
      <p>After you accept, ClipCademy writes scripts and questions, voices them, and animates the clips. In the real app this takes a few minutes.</p>
      <div className="tour-stage stack">
        <ProgressBar value={1} max={1} label="Generation" showText={false} />
        <p style={{ margin: 0 }}>Pre-made for this tour: no waiting and no credits used.</p>
      </div>
    </>],
    ['Review before students see anything', <>
      <p>Drafts are private. Watch each clip, check each question and its sources, then publish.</p>
      <div className="tour-stage stack">
        <video src={FOLLOWUP.video_url} controls playsInline muted style={{ width: 160, borderRadius: 8, background: '#000' }} />
        <p style={{ margin: 0 }}><strong>{QUESTION.prompt}</strong> <span className="verdict-ok small">A. {QUESTION.choices[0].text} (correct)</span></p>
        <fieldset>
          <legend>Before you publish</legend>
          {['I watched every clip.', 'I checked every question and answer.', 'I checked every source against my notes.'].map((label, i) => (
            <label key={label} className="check"><input type="checkbox" checked={state.checks[i]}
              onChange={(ev) => set({ checks: state.checks.map((c, j) => (j === i ? ev.target.checked : c)) })} /> {label}</label>
          ))}
        </fieldset>
        <div className="row">
          <Button disabled={!state.checks.every(Boolean)} onClick={() => set({ published: true })}>Publish (tour)</Button>
          {state.published && <Badge tone="ok">Published — in the real app, students now see this unit.</Badge>}
        </div>
      </div>
    </>],
    ['Share one code', <>
      <p>Students join your class once with its code or link. Every unit you publish later shows up for them automatically, and edits you publish reach students without losing their progress.</p>
      <div className="tour-stage row"><span className="muted">Class code</span><span className="code-chip">TOUR42</span></div>
    </>],
  ]
}

function studentSteps(state, set) {
  return [
    ['Answer from memory first', <>
      <p>Each topic starts with a question, before any explanation. Pick an answer and say how sure you are. Try a wrong one to see what happens.</p>
      <SampleQuestion question={QUESTION} onAnswered={(correct) => set({ answered: correct ? 'right' : 'wrong' })} />
    </>],
    ['A wrong answer gets a short clip', <>
      <p>The clip explains the exact mistake you made. Captions and a transcript are always there.</p>
      <div className="tour-stage stack">
        <strong>{FOLLOWUP.title}</strong>
        <video src={FOLLOWUP.video_url} controls playsInline style={{ width: 200, borderRadius: 8, background: '#000' }}>
          <track kind="captions" src={FOLLOWUP.captions_url} srcLang="en" label="English" />
        </video>
        <p className="small muted" style={{ margin: 0 }}>{FOLLOWUP.transcript}</p>
      </div>
    </>],
    ['Then a new question', <>
      <p>After the clip you get a fresh question on the same idea, not the one you missed.</p>
      <div className="tour-stage"><p style={{ margin: 0 }}>{RETRY.prompt}</p></div>
    </>],
    ['Reviews come back when they’re due', <>
      <p>Topics you finish show as complete. Topics you struggled with are marked <strong>Needs review</strong> and come back, so you practise them again before the exam. Your progress follows your account on any device.</p>
      <div className="tour-stage">
        <ul className="list">
          <li className="list-item"><span>Which way new DNA grows</span><Badge tone="ok">Complete</Badge></li>
          <li className="list-item"><span>How a new strand gets started</span><Badge tone="warn">Needs review</Badge></li>
        </ul>
      </div>
    </>],
  ]
}

export function TourPage() {
  const { which } = useParams()
  const tour = which === 'student' ? 'student' : 'teacher'
  const { api, user, setUser } = useAuth()
  const navigate = useNavigate()
  const [step, setStep] = useState(0)
  const [state, setState] = useState({ uploaded: false, cap: 4, instructions: '', topics: SAMPLE_OUTLINE_TOPICS.map((t) => t.name),
    style: 'stick_figure', character: 'nerd', background: 'meadow', checks: [false, false, false], published: false })
  const sampleOpened = useRef(false)
  const sampleCompleted = useRef(false)
  const set = (changes) => setState((s) => ({ ...s, ...changes }))
  const steps = tour === 'teacher' ? teacherSteps(state, set) : studentSteps(state, set)
  const [title, body] = steps[step]
  const last = step === steps.length - 1

  useEffect(() => {
    if (tour !== 'student' || user?.role !== 'student' || sampleOpened.current) return
    sampleOpened.current = true
    api.trackStudyEvent('sample_opened')
  }, [api, tour, user?.role])

  const remember = async (name) => {
    if (!user || user.tours_seen.includes(name)) return
    try { const r = await api.markTourSeen(name); setUser(r.user) } catch { /* not critical */ }
  }
  const leave = async (name = tour, completed = false) => {
    if (completed && tour === 'student' && user?.role === 'student' && !sampleCompleted.current) {
      sampleCompleted.current = true
      await api.trackStudyEvent('sample_completed')
    }
    await remember(name)
    navigate(user ? homeFor(user) : '/')
  }
  const toStudentSide = async () => {
    await remember('teacher')
    setStep(0)
    navigate('/tour/student')
  }

  return (
    <div className="container page" style={{ maxWidth: 760 }}>
      <div className="page-head">
        <div>
          <p className="eyebrow">Walkthrough · sample content</p>
          <h1>{tour === 'teacher' ? 'Teacher walkthrough' : 'Student walkthrough'}</h1>
        </div>
        <Button variant="ghost" onClick={() => leave()}>Skip tour</Button>
      </div>
      <section className="card" aria-labelledby="tour-step">
        <p className="eyebrow" aria-live="polite">Step {step + 1} of {steps.length}</p>
        <h2 id="tour-step">{title}</h2>
        {body}
        <div className="row-between" style={{ marginTop: 20 }}>
          <Button variant="secondary" disabled={step === 0} onClick={() => setStep(step - 1)}>Back</Button>
          {!last && <Button onClick={() => setStep(step + 1)}>Next</Button>}
          {last && tour === 'teacher' && <Button onClick={toStudentSide}>Continue to the student side</Button>}
          {last && tour === 'student' && <Button onClick={() => leave('student', true)}>Finish</Button>}
        </div>
      </section>
      {!user && <p className="muted" style={{ marginTop: 16 }}>Like what you see? <Link to="/signup">Create your account</Link>.</p>}
    </div>
  )
}

// First sign-in welcome: offered once per role, until the tour is finished or skipped.
export function TourHost() {
  const { api, user, setUser } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  // Remembered per user, so the next person to sign in on this tab is still offered the tour.
  const [dismissedFor, setDismissedFor] = useState(null)
  if (!user || dismissedFor === user.user_id || user.tours_seen.includes(user.role) || location.pathname.startsWith('/tour')) return null
  const skip = async () => {
    setDismissedFor(user.user_id)
    try { const r = await api.markTourSeen(user.role); setUser(r.user) } catch { /* offered again next time */ }
  }
  const start = () => {
    setDismissedFor(user.user_id)
    navigate(`/tour/${user.role}`)
  }
  return (
    <Modal open title="Welcome to ClipCademy" onClose={skip}
      footer={<><Button variant="secondary" onClick={skip}>Skip for now</Button><Button onClick={start}>Start the tour</Button></>}>
      <p>
        {user.role === 'teacher'
          ? 'Take a two-minute tour of uploading notes, approving topics, choosing characters and reviewing clips, then see what your students see.'
          : 'Take a one-minute tour of how clips, questions and reviews work.'}
      </p>
      <p className="muted small">It uses sample content, so nothing is generated and no credits are used. You can replay it from Help.</p>
    </Modal>
  )
}
