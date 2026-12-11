// Students (US-34, US-42, US-43, B1): join with a class code and answer each topic's question from memory first.
// Lesson clips are optional from the question screen and return to the same question with the saved answer and
// confidence. A wrong answer shows feedback, the follow-up clip for that mistake and a fresh question; the server grades
// with the MVP's rules and owns the grading state, which this page re-reads on load and after a conflict.
// Member A's v2 contract (planning/V2_PILOT_API_CONTRACT.md): the page joins with POST /courses/<code>/sessions, keeps
// the session token in browser storage, sends it only in the X-Session-Token header, stays on the session's pinned
// course version, and sends each topic's expected revision with every answer.
import '../style.css'
import './platform.css'
import { api, h, mount, remember } from './dom.js'
import { uuid } from '../uuid.js'

const app = document.getElementById('app')
const KEY = 'clipcademy-class-code'
const BIOLOGY = 'BIO101' // the alpha study's biology class: client-held grading state, kept visibly separate
let course = null
let sessionId = null
let sessionToken = null
let saved = {} // objective_id -> { step, clip, revision, remediation_state, last_result, draft }

const codeFromHash = () => (location.hash.match(/^#\/?([A-Za-z0-9]{6})\b/) ?? [])[1]
const progressKey = () => `clipcademy-class-progress-${course.join_code}-${course.version ?? 0}`
const openKey = () => `clipcademy-class-open-${course.join_code}-${course.version ?? 0}`
const sessionKey = (code = course?.join_code) => `clipcademy-class-session-${code}`
const serverOwned = () => course.version != null && course.join_code !== BIOLOGY
const save = () => remember.set(progressKey(), JSON.stringify(saved))
const fresh = () => ({ step: 'question', clip: 0, revision: 0, remediation_state: {}, last_result: null, draft: null })
const progress = (obj) => (saved[obj.objective_id] ??= fresh())
const finished = (obj) => ['complete', 'needs_review'].includes(saved[obj.objective_id]?.remediation_state?.objective_status)
const status = (obj) => {
  const p = saved[obj.objective_id]
  return p?.remediation_state?.objective_status ?? (p && (p.last_result || p.draft) ? 'in_progress' : null)
}
const STATUS_TEXT = { in_progress: 'In progress', complete: 'Complete', needs_review: 'Needs review' }
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

function codeScreen(message) {
  let input
  const join = async (e) => {
    e.preventDefault()
    const code = input.value.trim().toUpperCase()
    if (!/^[A-Z0-9]{6}$/.test(code)) return codeScreen('Class codes are 6 letters and numbers.')
    location.hash = code
  }
  mount(app,
    h('h1', {}, 'Join your class'),
    h('p', { class: 'lede' }, 'Enter the 6-character code your teacher gave you.'),
    h('form', { class: 'stack', onsubmit: join },
      h('label', { for: 'code', class: 'field-label' }, 'Class code'),
      (input = h('input', { id: 'code', class: 'field code-input', autocomplete: 'off', autocapitalize: 'characters',
        maxlength: '6', value: remember.get(KEY) ?? '', 'aria-describedby': message ? 'code-error' : null })),
      message && h('p', { id: 'code-error', class: 'error-text', role: 'alert' }, message),
      h('button', { type: 'submit', class: 'primary' }, 'Join')))
  input.focus()
}

// The four grading fields the server and this page must agree on.
const sameState = (a = {}, b = {}) => ['objective_status', 'expected_question_id', 'remediation_count',
  'satisfied_question_ids', 'asked_retry_ids'].every((k) => JSON.stringify(a[k] ?? null) === JSON.stringify(b[k] ?? null))

// B1: the server's grading state wins. A topic this browser shows differently (another tab answered, the saved copy was
// lost or edited) resumes at the server's question, or its summary when the server says the topic is finished.
// objectives maps objective_id -> { revision, remediation_state }, the shape of Member A's progress snapshots.
function reconcile(objectives, only = null) {
  let changed = false
  for (const obj of course.objectives) {
    if (only && obj.objective_id !== only) continue
    const server = objectives[obj.objective_id]
    const p = saved[obj.objective_id]
    const state = server?.remediation_state ?? {}
    if (!server || (!Object.keys(state).length && !server.revision)) {
      if (p && (Object.keys(p.remediation_state ?? {}).length || p.revision)) { saved[obj.objective_id] = fresh(); changed = true }
      continue
    }
    if (p && p.revision === server.revision && sameState(p.remediation_state, state)) continue
    const done = Object.keys(state).length > 0 && state.objective_status !== 'in_progress'
    saved[obj.objective_id] = { ...fresh(), revision: server.revision, remediation_state: state,
      step: done ? 'summary' : 'question', last_result: done ? (p?.last_result ?? null) : null }
    changed = true
  }
  if (changed) save()
  return changed
}

async function syncWithServer(only = null) {
  if (!serverOwned()) return false
  const snap = await api('POST', `/courses/${course.join_code}/progress`, { body: {}, sessionToken })
  return reconcile(snap.objectives ?? {}, only)
}

// Join (or rejoin) the class on Member A's session contract. A stored token keeps the student on its pinned version.
async function joinCourse(code) {
  let session
  try { session = JSON.parse(remember.get(sessionKey(code)) ?? 'null') } catch { session = null }
  try {
    course = await api('GET', `/courses/${code}`, { sessionToken: session?.session_token })
  } catch (err) {
    if (!session || err.status !== 401) throw err
    session = null // expired or unknown session: start a new one on the current version
    remember.set(sessionKey(code), null)
    course = await api('GET', `/courses/${code}`)
  }
  if (!serverOwned()) { // BIO101 keeps its isolated legacy contract
    sessionId = crypto.randomUUID()
    sessionToken = null
    return
  }
  if (!session || session.version !== course.version || !session.session_id || !session.session_token) {
    session = await api('POST', `/courses/${code}/sessions`, { body: {} })
    remember.set(sessionKey(code), JSON.stringify(session))
  }
  sessionId = session.session_id
  sessionToken = session.session_token
}

async function load(code) {
  mount(app, h('p', { class: 'note' }, 'Loading your class…'))
  try {
    await joinCourse(code)
    remember.set(KEY, course.join_code)
    try { saved = JSON.parse(remember.get(progressKey()) ?? '{}') ?? {} } catch { saved = {} }
  } catch (err) {
    return codeScreen(err.status === 404 ? `No class has the code ${code}. Check it with your teacher.` : `Couldn't load the class. ${err.message}`)
  }
  try { await syncWithServer() } catch { /* offline: keep this browser's copy; the next answer re-checks */ }
  const reopen = course.objectives.findIndex((o) => o.objective_id === remember.get(openKey()))
  reopen >= 0 ? open(reopen) : homeScreen()
}

const nextTopic = (after = -1) => {
  const list = course.objectives
  for (let k = 1; k <= list.length; k++) {
    const i = (after + k) % list.length
    if (!finished(list[i])) return i
  }
  return -1
}

function homeScreen() {
  remember.set(openKey(), null)
  const list = course.objectives
  const done = list.filter(finished).length
  const next = nextTopic()
  const started = list.some((o) => status(o))
  mount(app,
    h('p', { class: 'eyebrow' }, course.join_code === BIOLOGY ? 'Biology study class (alpha) · separate from pilot classes' : `Class ${course.join_code}`),
    h('h1', {}, course.title),
    list.length
      ? [h('p', { class: 'lede' }, 'Answer each question from memory first. If you get stuck, a short clip explains it.'),
        h('p', { class: 'note', 'aria-live': 'polite' }, `${done} of ${plural(list.length, 'topic')} finished.`),
        next >= 0 && h('div', { class: 'bar-inline' },
          h('button', { type: 'button', class: 'primary', onclick: () => open(next) }, started ? 'Continue' : 'Start the first question')),
        h('ul', { class: 'cards' }, list.map((obj, i) =>
          h('li', {}, h('button', { type: 'button', class: 'card-button', onclick: () => open(i) },
            h('span', { class: 'row-title' }, obj.label),
            h('span', { class: 'row-sub' }, STATUS_TEXT[status(obj)] ?? plural(obj.questions.length, 'question'))))))]
      : h('p', { class: 'lede' }, 'Your teacher hasn’t published any topics yet. Check back soon.'),
    h('p', { class: 'note' }, 'Your progress is tied to this browser. If you clear its data, use a private window, or switch devices, your earlier answers can’t be recovered and you start again.'),
    h('p', {}, h('button', { type: 'button', class: 'link', onclick: () => { remember.set(KEY, null); location.hash = ''; codeScreen() } }, 'Use a different code')))
}

// Resume a topic at its saved step (US-43). A topic always opens on its question, never on a clip (B1).
function open(oi) {
  const obj = course.objectives[oi]
  const p = progress(obj)
  remember.set(openKey(), obj.objective_id) // a refresh reopens this topic
  const screens = { clips: () => clipScreen(oi), question: () => questionScreen(oi), feedback: () => feedbackScreen(oi),
    followup: () => followupScreen(oi), summary: () => summaryScreen(oi) }
  ;(screens[p.step] ?? screens.question)()
}

function setStep(oi, changes) {
  Object.assign(progress(course.objectives[oi]), changes)
  save()
  open(oi)
}

async function restart(oi, error) {
  const obj = course.objectives[oi]
  if (serverOwned()) {
    try {
      const result = await api('POST', `/courses/${course.join_code}/restart`, { body: { objective_id: obj.objective_id }, sessionToken })
      saved[obj.objective_id] = { ...fresh(), revision: result.revision }
    } catch (err) {
      return error?.replaceChildren(h('p', { class: 'error-text', role: 'alert' }, `Couldn't restart. ${err.message}`))
    }
  } else saved[obj.objective_id] = fresh()
  save()
  open(oi)
}

const back = () => h('button', { type: 'button', class: 'link back-link', onclick: homeScreen }, '← Topics')

// B1: a clip that fails to load never blocks the student; its transcript and the next step stay available.
function player(clip, eyebrow, buttons) {
  const transcript = h('details', { class: 'transcript' }, h('summary', {}, 'Transcript'), h('p', {}, clip.transcript))
  const notice = h('div', { 'aria-live': 'polite' })
  const video = h('video', { class: 'clip-video', src: clip.video_url, controls: true, playsinline: true, preload: 'auto', autoplay: true },
    h('track', { kind: 'captions', src: clip.captions_url, srclang: 'en', label: 'English' }))
  video.addEventListener('error', () => {
    notice.replaceChildren(h('p', { class: 'notice', role: 'status' }, 'Clip unavailable. Read the transcript below, then carry on.'))
    transcript.open = true
  })
  const [primary] = buttons
  video.addEventListener('ended', () => primary.focus())
  mount(app,
    back(),
    h('p', { class: 'eyebrow' }, eyebrow),
    h('h1', { class: 'prompt' }, clip.title),
    h('div', { class: 'clip-frame' }, video),
    notice,
    transcript,
    h('div', { class: 'bar' }, buttons.slice().reverse()))
}

// Lesson clips are only reached from a question, and always lead back to it.
function clipScreen(oi) {
  const obj = course.objectives[oi]
  if (!obj.clips.length) return setStep(oi, { step: 'question' })
  const p = progress(obj)
  const ci = Math.min(p.clip, obj.clips.length - 1)
  const buttons = [h('button', { type: 'button', class: 'primary', onclick: () => setStep(oi, { step: 'question' }) }, 'Back to the question')]
  if (ci < obj.clips.length - 1) buttons.push(h('button', { type: 'button', class: 'secondary', onclick: () => setStep(oi, { clip: ci + 1 }) }, 'Next clip'))
  player(obj.clips[ci], `${obj.label} · lesson clip ${ci + 1} of ${obj.clips.length}`, buttons)
}

function questionScreen(oi) {
  const obj = course.objectives[oi]
  const p = progress(obj)
  const qid = p.remediation_state.expected_question_id ?? obj.questions[0]?.question_id
  const q = obj.questions.find((x) => x.question_id === qid) ?? obj.retries?.[qid]
  if (!q) return restart(oi) // the teacher deleted it since; start the topic again
  const required = obj.questions.findIndex((x) => x.question_id === qid)
  // B1: a choice and confidence picked before opening a clip are still there when the student comes back.
  const draft = p.draft?.question_id === qid ? p.draft : { question_id: qid, picked: null, confidence: null }
  let { picked, confidence } = draft
  const keepDraft = () => { p.draft = { question_id: qid, picked, confidence }; save() }
  const submit = h('button', { type: 'button', class: 'primary', disabled: !(picked && confidence) }, 'Check answer')
  const error = h('div', { 'aria-live': 'polite' })
  const choices = q.choices.map((c) => h('button', {
    type: 'button', class: 'choice-button', 'aria-pressed': String(c.choice_id === picked),
    onclick: (e) => {
      picked = c.choice_id
      choices.forEach((b) => b.setAttribute('aria-pressed', String(b === e.currentTarget)))
      submit.disabled = !confidence
      keepDraft()
    },
  }, h('span', { class: 'letter' }, c.choice_id), h('span', {}, c.text)))
  const confidenceChoices = ['sure', 'unsure', 'guessed'].map((value) => h('button', {
    type: 'button', class: 'confidence-button', 'aria-pressed': String(value === confidence),
    onclick: (e) => {
      confidence = value
      confidenceChoices.forEach((b) => b.setAttribute('aria-pressed', String(b === e.currentTarget)))
      submit.disabled = !picked
      keepDraft()
    },
  }, { sure: 'Sure', unsure: 'Unsure', guessed: 'Guessed' }[value]))
  // One attempt ID per submission, so a re-sent request (flaky network) is graded once.
  const attemptId = uuid()
  submit.addEventListener('click', async () => {
    submit.disabled = true
    choices.forEach((b) => (b.disabled = true))
    try {
      const result = await api('POST', `/courses/${course.join_code}/attempts`, { body: {
        attempt_id: attemptId, objective_id: obj.objective_id, question_id: q.question_id,
        selected_choice_id: picked, remediation_state: p.remediation_state, version: course.version,
        version_id: course.version_id, session_id: sessionId, confidence, expected_revision: p.revision ?? 0 }, sessionToken })
      setStep(oi, { step: 'feedback', revision: result.revision ?? p.revision, remediation_state: result.remediation_state, draft: null,
        last_result: { ...result, confidence,
          answer: `${picked}. ${q.choices.find((c) => c.choice_id === picked).text}` } })
    } catch (err) {
      await recover(oi, err, error)
      submit.disabled = false
      choices.forEach((b) => (b.disabled = false))
    }
  })
  mount(app,
    back(),
    h('p', { class: 'eyebrow' }, required >= 0
      ? `${obj.label} · question ${required + 1} of ${obj.questions.length}`
      : `${obj.label} · new question`),
    h('h1', { class: 'prompt' }, q.prompt),
    h('div', { class: 'choices', role: 'group', 'aria-label': 'Choices' }, choices),
    h('fieldset', { class: 'confidence-field' },
      h('legend', {}, 'How sure are you?'),
      h('div', { class: 'confidence-options', role: 'group', 'aria-label': 'Answer confidence' }, confidenceChoices)),
    error,
    obj.clips.length > 0 && h('p', {}, h('button', { type: 'button', class: 'link', onclick: () => setStep(oi, { step: 'clips', clip: 0 }) },
      'Stuck? Watch the lesson clip, then come back to this question')),
    h('div', { class: 'bar' }, submit))
}

// B1: a refused answer explains itself and offers the way forward; it never silently resets progress.
async function recover(oi, err, error) {
  const say = (text, ...actions) => error.replaceChildren(h('p', { class: 'error-text', role: 'alert' }, text), ...actions)
  if (err.status === 409 && err.field === 'course_version') {
    return say('This class changed since this page opened.',
      h('button', { type: 'button', class: 'secondary', onclick: () => load(course.join_code) }, 'Reload the class'))
  }
  if (err.status === 401 && serverOwned()) {
    remember.set(sessionKey(), null)
    return say('Your class session expired, so earlier answers on this device can’t be recovered.',
      h('button', { type: 'button', class: 'secondary', onclick: () => load(course.join_code) }, 'Rejoin the class'))
  }
  if (err.status === 409 && serverOwned()) {
    const objectiveId = course.objectives[oi].objective_id
    try {
      // Member A's STATE_CONFLICT carries a safe snapshot; otherwise ask the server for this session's progress.
      if (err.snapshot) reconcile({ [objectiveId]: err.snapshot }, objectiveId)
      else await syncWithServer(objectiveId)
      return say('This topic moved on in another tab or window.',
        h('button', { type: 'button', class: 'secondary', onclick: () => open(oi) }, 'Continue where you left off'))
    } catch { /* fall through */ }
  }
  say(`Couldn't check your answer. ${err.message}`)
}

function feedbackScreen(oi) {
  const r = progress(course.objectives[oi]).last_result
  if (!r) return setStep(oi, { step: 'question' })
  const [label, next] = {
    continue_questions: ['Next question', () => setStep(oi, { step: 'question' })],
    review_again: ['Watch explanation', () => setStep(oi, { step: 'followup' })],
    complete: ['See summary', () => setStep(oi, { step: 'summary' })],
    needs_review: ['See summary', () => setStep(oi, { step: 'summary' })],
  }[r.action]
  mount(app,
    back(),
    h('h1', { class: r.correct ? 'verdict ok' : 'verdict no' }, r.correct ? 'Correct' : 'Not quite'),
    h('p', { class: 'note' }, `Your answer: ${r.answer}`),
    h('h2', {}, r.correct ? 'Why this is correct' : 'Why that answer doesn’t fit'),
    h('p', { class: 'feedback-explanation' }, r.feedback),
    h('div', { class: 'bar' }, h('button', { type: 'button', class: 'primary', onclick: next }, label)))
}

function followupScreen(oi) {
  const obj = course.objectives[oi]
  const r = progress(obj).last_result
  const clip = obj.followups?.[r?.next_video_request?.variant_id]
  const onward = h('button', { type: 'button', class: 'primary', onclick: () => setStep(oi, { step: 'question' }) }, 'Now a new question')
  if (clip) return player(clip, `${obj.label} · explanation`, [onward])
  // A follow-up the teacher deleted (or that failed to render): say so, keep the feedback, and keep the retry (B1).
  mount(app,
    back(),
    h('p', { class: 'eyebrow' }, `${obj.label} · explanation`),
    h('h1', {}, 'Clip unavailable'),
    h('p', { class: 'notice', role: 'status' }, 'The explanation clip for this mistake isn’t available. Here is the explanation in text.'),
    r?.feedback && h('p', { class: 'feedback-explanation' }, r.feedback),
    r?.next_video_request?.teaching_goal && h('p', {}, h('strong', {}, 'Key idea: '), r.next_video_request.teaching_goal),
    h('div', { class: 'bar' }, onward))
}

function summaryScreen(oi) {
  const obj = course.objectives[oi]
  const p = progress(obj)
  const r = p.last_result
  const complete = p.remediation_state.objective_status === 'complete'
  const error = h('div', { 'aria-live': 'polite' })
  const next = nextTopic(oi)
  mount(app,
    back(),
    h('p', { class: 'eyebrow' }, obj.label),
    complete
      ? h('h1', {}, 'Complete')
      : [h('h1', {}, 'Needs review'),
        h('p', { class: 'lede' }, 'That happens: go over these points, then try it again when you’re ready.'),
        r?.feedback && h('p', {}, r.feedback),
        r?.review_points?.length && [h('h2', {}, 'Go over these'), h('ul', { class: 'points' }, r.review_points.map((x) => h('li', {}, x)))]],
    error,
    h('div', { class: 'bar' },
      h('button', { type: 'button', class: 'secondary', onclick: () => restart(oi, error) }, 'Restart'),
      next >= 0 && next !== oi
        ? h('button', { type: 'button', class: 'primary', onclick: () => open(next) }, 'Next topic')
        : h('button', { type: 'button', class: 'primary', onclick: homeScreen }, 'Return home')))
}

function route() {
  const code = codeFromHash()
  if (code) return load(code.toUpperCase())
  const savedCode = remember.get(KEY)
  if (savedCode) return load(savedCode)
  codeScreen()
}

addEventListener('hashchange', route)
route()
