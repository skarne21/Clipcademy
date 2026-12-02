// In-browser stand-in for Member A's endpoints (planning/FINAL_REFRESH_API_CONTRACT.md).
// The React tests run against it, and `VITE_API_MODE=mock npm run dev` uses it so the screens work before the real
// API exists. It is a contract, not a security boundary: passwords and tokens are kept in plain memory here.
// Emails are not sent; they go to `outbox` (shown in the dev mail panel), the way the spec asks local dev to work.
import { BACKGROUNDS, CHARACTERS, STYLES, TOPIC_CAP_MAX, estimateFor } from '../sample/catalog.js'
import { SAMPLE_KEY, SAMPLE_OBJECTIVES, SAMPLE_OUTLINE_TOPICS } from '../sample/unit.js'

const STORAGE_KEY = 'clipcademy-mock-v1'
const UVA = /^[^\s@]+@virginia\.edu$/i
const PUBLIC = new Set(['POST /auth/signup', 'POST /auth/verify', 'POST /auth/verify/resend', 'POST /auth/signin',
  'POST /auth/signin/code', 'POST /auth/password/forgot', 'POST /auth/password/reset', 'POST /feedback', 'POST /waitlist'])

class Fail extends Error {
  constructor(status, code, message, field = null, extra = {}) {
    super(message)
    Object.assign(this, { status, code, field, extra })
  }
}
const fail = (...args) => { throw new Fail(...args) }
const clone = (x) => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)))
const now = () => new Date().toISOString()

function emptyState() {
  return { seq: 1, users: [], session: null, devices: [], tokens: [], challenges: [], classes: [], members: [], units: [],
    progress: {}, updates: {}, attempts: {}, feedback: [], waitlist: [], testimonials: [], pilot_results: null, paidCalls: 0 }
}

export function createMockServer({ persist = false, latency = 0, autoFinish = false } = {}) {
  let state = emptyState()
  if (persist) {
    try { state = { ...state, ...JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') } } catch { /* start fresh */ }
  }
  const outbox = state.outbox ?? []
  const save = () => { if (persist) localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...state, outbox })) }
  const id = (prefix) => `${prefix}_${(state.seq++).toString(36)}${Math.random().toString(36).slice(2, 6)}`
  const code6 = () => {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    let c
    do c = Array.from({ length: 6 }, () => chars[Math.floor(Math.random() * chars.length)]).join('')
    while (state.classes.some((k) => k.join_code === c))
    return c
  }
  const digits6 = () => String(Math.floor(Math.random() * 1e6)).padStart(6, '0')

  // ---------- users and sessions ----------
  const userOut = (u) => ({ user_id: u.user_id, email: u.email, display_name: u.display_name, role: u.role,
    plan: u.plan, is_admin: !!u.is_admin, tours_seen: [...u.tours_seen] })
  function startSession(user) {
    state.session = { user_id: user.user_id, csrf: id('csrf') }
    return { user: userOut(user), csrf_token: state.session.csrf }
  }
  const current = () => state.users.find((u) => u.user_id === state.session?.user_id)
  const mail = (message) => outbox.push({ ...message, sent_at: now() })
  const takeToken = (token, kind) => {
    const t = state.tokens.find((x) => x.token === token && x.kind === kind && !x.used)
    if (!t) fail(400, 'TOKEN_INVALID', 'This link has expired or was already used.')
    t.used = true
    return t
  }

  function addUser({ email, display_name, role, password = 'correct horse', verified = true, plan = 'free', is_admin = false, tours_seen = [] }) {
    const user = { user_id: id('u'), email: email.toLowerCase(), display_name, role, password, verified, plan, is_admin, tours_seen: [...tours_seen], created_at: now() }
    state.users.push(user)
    save()
    return user
  }

  // ---------- classes and units ----------
  const classFor = (classId, user) => {
    const cls = state.classes.find((c) => c.class_id === classId)
    if (!cls || !(cls.owner_id === user.user_id || isMember(cls.class_id, user.user_id))) fail(404, 'NOT_FOUND', 'Class not found.')
    return cls
  }
  const ownClass = (classId, user) => {
    const cls = classFor(classId, user)
    if (cls.owner_id !== user.user_id) fail(403, 'FORBIDDEN', 'Only the class’s teacher can do that.')
    return cls
  }
  const isMember = (classId, userId) => state.members.some((m) => m.class_id === classId && m.user_id === userId)
  const unitsOf = (classId) => state.units.filter((u) => u.class_id === classId).sort((a, b) => a.position - b.position)
  const unitFor = (unitId, user, { owner = false } = {}) => {
    const unit = state.units.find((u) => u.unit_id === unitId)
    if (!unit) fail(404, 'NOT_FOUND', 'Unit not found.')
    const cls = classFor(unit.class_id, user)
    if (owner && cls.owner_id !== user.user_id) fail(403, 'FORBIDDEN', 'Only the class’s teacher can do that.')
    if (!owner && cls.owner_id !== user.user_id && (!unit.published || unit.archived)) fail(404, 'NOT_FOUND', 'Unit not found.')
    return unit
  }
  const objectiveDone = (st) => st?.remediation_state?.objective_status === 'complete'
  const objectiveDue = (st) => st?.remediation_state?.objective_status === 'needs_review'
  function progressSummary(unit, userId) {
    const total = unit.published?.objectives.length ?? 0
    const mine = state.progress[`${userId}:${unit.unit_id}`] ?? {}
    const states = Object.values(mine)
    const done = states.filter(objectiveDone).length
    const due = states.filter(objectiveDue).length
    const started = states.some((s) => s.revision > 0)
    return { done, total, due, status: done === total && total ? 'complete' : due ? 'needs_review' : started ? 'in_progress' : 'not_started' }
  }
  const unitOut = (u, viewer) => ({ unit_id: u.unit_id, class_id: u.class_id, title: u.title, position: u.position,
    archived: u.archived, status: u.status, published_version: u.published?.version ?? 0,
    ...(viewer?.role === 'student' ? { progress: progressSummary(u, viewer.user_id) } : {}) })
  const classOut = (c, viewer) => {
    const teacher = c.owner_id === viewer.user_id
    return { class_id: c.class_id, name: c.name, role: teacher ? 'teacher' : 'student', ...(teacher ? { join_code: c.join_code } : {}),
      unit_count: unitsOf(c.class_id).filter((u) => teacher || (u.published && !u.archived)).length,
      student_count: state.members.filter((m) => m.class_id === c.class_id).length,
      teacher_name: state.users.find((u) => u.user_id === c.owner_id)?.display_name ?? '' }
  }

  function addClass(ownerId, name) {
    const cls = { class_id: id('c'), owner_id: ownerId, name, join_code: code6(), created_at: now() }
    state.classes.push(cls)
    save()
    return cls
  }
  function newUnit(classId, title) {
    const unit = { unit_id: id('unit'), class_id: classId, title, position: unitsOf(classId).length, archived: false,
      status: 'empty', materials: [], settings: { topic_cap: 4, split_instructions: '', style: 'stick_figure', character: 'nerd', background: 'grass_sky' },
      outline: null, job: null, draft: null, published: null, review_events: [] }
    state.units.push(unit)
    return unit
  }
  function makeContent(unit, version) {
    const topics = unit.outline?.topics?.length ? unit.outline.topics : null
    const objectives = clone(SAMPLE_OBJECTIVES).map((o, i) => (topics?.[i] ? { ...o, label: topics[i].name } : o))
    return { version, version_id: `${unit.unit_id}-v${version}`, objectives }
  }
  function addPublishedUnit(classId, title) {
    const unit = newUnit(classId, title)
    unit.materials = [{ name: 'notes.pdf', size: 48213 }]
    unit.published = makeContent(unit, 1)
    unit.status = 'published'
    save()
    return unit
  }
  function joinClass(userId, code) {
    const cls = state.classes.find((c) => c.join_code === String(code).toUpperCase())
    if (!cls) fail(404, 'CODE_UNKNOWN', 'No class has that code. Check it with your teacher.', 'code')
    if (!isMember(cls.class_id, userId)) state.members.push({ class_id: cls.class_id, user_id: userId, joined_at: now() })
    save()
    return cls
  }

  // ---------- outline and generation ----------
  function finishOutline(unitId, { supported } = {}) {
    const unit = state.units.find((u) => u.unit_id === unitId)
    const cap = unit.settings.topic_cap
    const n = Math.min(cap, supported ?? Math.min(cap, 4))
    unit.outline = {
      status: 'ready', requested_cap: cap, split_instructions: unit.settings.split_instructions,
      reason: n < cap ? `Your notes only support ${n} distinct topic${n === 1 ? '' : 's'}; you asked for up to ${cap}.` : null,
      topics: SAMPLE_OUTLINE_TOPICS.slice(0, n).map((t, i) => ({ topic_id: `t${i + 1}`, ...t, style: null, character: null, background: null })),
    }
    unit.status = 'outline_ready'
    save()
  }
  function finishGeneration(unitId) {
    const unit = state.units.find((u) => u.unit_id === unitId)
    const content = makeContent(unit, (unit.published?.version ?? 0) + 1)
    const clips = content.objectives.flatMap((o) => o.clips.map((c) => ({ ...c, objective_id: o.objective_id, teaching_goal: c.transcript, source_refs: ['notes.pdf p. 2'] })))
    const questions = content.objectives.flatMap((o) => o.questions.map((q) => {
      const key = SAMPLE_KEY.questions[q.question_id]
      return { ...q, objective_id: o.objective_id, correct_choice_id: key.correct, source_refs: ['notes.pdf p. 3'],
        feedback: Object.fromEntries(q.choices.map((c) => [c.choice_id, c.choice_id === key.correct ? SAMPLE_KEY.feedback.right : SAMPLE_KEY.feedback[key.wrong[c.choice_id]]])) }
    }))
    unit.job = { status: 'done', stage: 'Ready for review', message: null }
    unit.draft = { manifest_hash: id('m'), created_at: now(), content, clips, questions,
      completeness: content.objectives.map((o) => ({ objective_id: o.objective_id, label: o.label, intro_clips: o.clips.length,
        required_questions: o.questions.length, retry_questions: Object.keys(o.retries).length,
        followup_clips: Object.keys(o.followups).length, misconceptions: 1, problems: [] })) }
    unit.status = 'in_review'
    save()
  }
  function publish(unit, reviewer, extra = {}) {
    const previous = unit.published
    unit.published = unit.draft.content
    unit.review_events.unshift({ decision: 'approved', version: unit.published.version, reviewer, decided_at: now(), ...extra })
    unit.draft = null
    unit.status = 'published'
    if (previous) noteUpdate(unit, previous)
  }
  // US-71: students who started an earlier version get a notice and keep the progress that still applies.
  function noteUpdate(unit, previous) {
    const questions = (content) => new Map(content.objectives.flatMap((o) => o.questions.map((q) => [q.question_id, q.prompt])))
    const oldQ = questions(previous)
    const newQ = questions(unit.published)
    const oldClips = new Set(previous.objectives.flatMap((o) => o.clips.map((c) => c.title)))
    const added_clips = unit.published.objectives.flatMap((o) => o.clips).filter((c) => !oldClips.has(c.title)).length
    const changed_questions = [...newQ].filter(([id, prompt]) => oldQ.get(id) !== prompt).length
    const removed_questions = [...oldQ.keys()].filter((id) => !newQ.has(id)).length
    for (const key of Object.keys(state.progress)) {
      if (!key.endsWith(`:${unit.unit_id}`)) continue
      state.updates[key] = { version: unit.published.version, added_clips, changed_questions, removed_questions }
      const ids = new Set(unit.published.objectives.map((o) => o.objective_id))
      for (const oid of Object.keys(state.progress[key])) if (!ids.has(oid)) delete state.progress[key][oid]
    }
  }
  // Test and demo hook: the teacher re-approves an edited version.
  function republishUnit(unitId, edit = (content) => content) {
    const unit = state.units.find((u) => u.unit_id === unitId)
    const next = edit(clone({ ...unit.published, version: unit.published.version + 1, version_id: `${unit.unit_id}-v${unit.published.version + 1}` }))
    unit.draft = { manifest_hash: id('m'), content: next }
    publish(unit, 'Teacher')
    save()
  }

  // ---------- grading (mirrors learning/grading.py) ----------
  function grade(unit, userId, body) {
    const key = `${userId}:${unit.unit_id}`
    if (body.attempt_id && state.attempts[body.attempt_id]) return clone(state.attempts[body.attempt_id])
    if (body.version != null && body.version !== unit.published.version) fail(409, 'VERSION_CHANGED', 'This unit was updated.', 'course_version')
    const obj = unit.published.objectives.find((o) => o.objective_id === body.objective_id)
    if (!obj) fail(400, 'INVALID', 'Unknown topic.', 'objective_id')
    const packet = SAMPLE_KEY.objectives[obj.objective_id]
    const mine = (state.progress[key] ??= {})
    const st = (mine[obj.objective_id] ??= { revision: 0, remediation_state: {} })
    if ((body.expected_revision ?? 0) !== st.revision) {
      fail(409, 'STATE_CONFLICT', 'This topic moved on in another tab.', 'expected_revision', { snapshot: clone(st) })
    }
    const s = { objective_status: 'in_progress', expected_question_id: packet.required[0], remediation_count: 0,
      satisfied_question_ids: [], asked_retry_ids: [], ...st.remediation_state }
    if (s.objective_status !== 'in_progress') fail(409, 'STATE_CONFLICT', 'Restart this topic first.', 'objective_status', { snapshot: clone(st) })
    if (body.question_id !== s.expected_question_id) fail(409, 'STATE_CONFLICT', 'That isn’t the current question.', 'question_id', { snapshot: clone(st) })
    if (!['sure', 'unsure', 'guessed'].includes(body.confidence)) fail(400, 'INVALID', 'Say how sure you are.', 'confidence')
    const qk = SAMPLE_KEY.questions[body.question_id]
    const correct = body.selected_choice_id === qk.correct
    const result = { attempt_id: body.attempt_id, question_id: body.question_id, correct, action: null, next_question_id: null,
      next_video_request: null, review_points: null, feedback: correct ? SAMPLE_KEY.feedback.right : SAMPLE_KEY.feedback[qk.wrong[body.selected_choice_id]] }
    if (correct) {
      if (!s.satisfied_question_ids.includes(qk.counts_for)) s.satisfied_question_ids.push(qk.counts_for)
      const remaining = packet.required.filter((q) => !s.satisfied_question_ids.includes(q))
      if (remaining.length) Object.assign(result, { action: 'continue_questions', next_question_id: remaining[0] })
      else { s.objective_status = 'complete'; result.action = 'complete' }
    } else {
      const mid = qk.wrong[body.selected_choice_id]
      const m = packet.misconceptions[mid]
      const seen = m.retry_question_ids.filter((r) => s.asked_retry_ids.includes(r)).length
      if (s.remediation_count >= 2 || seen === m.retry_question_ids.length) {
        s.objective_status = 'needs_review'
        Object.assign(result, { action: 'needs_review', review_points: packet.review_points })
      } else {
        s.remediation_count += 1
        s.asked_retry_ids.push(m.retry_question_ids[seen])
        Object.assign(result, { action: 'review_again', next_question_id: m.retry_question_ids[seen],
          next_video_request: { objective_id: obj.objective_id, variant_id: m.variant_ids[seen], teaching_goal: m.teaching_goal } })
      }
    }
    s.expected_question_id = result.next_question_id
    st.revision += 1
    st.remediation_state = s
    Object.assign(result, { revision: st.revision, remediation_state: clone(s) })
    if (body.attempt_id) state.attempts[body.attempt_id] = clone(result)
    save()
    return result
  }

  // ---------- routes ----------
  const routes = []
  const on = (method, pattern, handler) => routes.push({ method, re: new RegExp(`^${pattern.replace(/:(\w+)/g, '(?<$1>[^/?]+)')}(?:\\?.*)?$`), handler, pattern })
  const signedIn = () => current() ?? fail(401, 'SIGNED_OUT', 'Please sign in again.')
  const teacher = () => { const u = signedIn(); if (u.role !== 'teacher') fail(403, 'FORBIDDEN', 'Only teachers can do that.'); return u }
  const admin = () => { const u = signedIn(); if (!u.is_admin) fail(403, 'FORBIDDEN', 'Admins only.'); return u }
  const text = (v) => (typeof v === 'string' ? v.trim() : '')
  const catalogFor = (user) => {
    const premium = user?.plan === 'premium'
    const mark = (list) => list.map((x) => ({ ...x, available: x.plan === 'free' || premium }))
    return { plan: user?.plan ?? 'free', styles: mark(STYLES), characters: mark(CHARACTERS), backgrounds: mark(BACKGROUNDS) }
  }
  const checkPlan = (user, picks) => {
    const lists = { style: STYLES, character: CHARACTERS, background: BACKGROUNDS }
    for (const [field, value] of Object.entries(picks)) {
      if (value == null) continue
      const item = lists[field].find((x) => x.id === value)
      if (!item) fail(400, 'INVALID', `Unknown ${field}.`, field)
      if (item.plan === 'premium' && user.plan !== 'premium') fail(403, 'PLAN_REQUIRED', `${item.name} is part of Premium.`, field)
    }
  }
  const teacherView = (unit) => ({
    unit: unitOut(unit), materials: clone(unit.materials), settings: clone(unit.settings), outline: clone(unit.outline),
    estimate: estimateFor(unit.outline?.topics?.length ?? unit.settings.topic_cap), job: clone(unit.job),
    draft: unit.draft && { manifest_hash: unit.draft.manifest_hash, created_at: unit.draft.created_at, completeness: unit.draft.completeness,
      clips: unit.draft.clips, questions: unit.draft.questions },
    published: unit.published && { version: unit.published.version, objectives: unit.published.objectives.map((o) => ({ objective_id: o.objective_id, label: o.label, clips: o.clips.length, questions: o.questions.length })) },
    review_events: clone(unit.review_events),
  })

  // Accounts
  on('POST', '/auth/signup', ({ body }) => {
    const email = text(body.email).toLowerCase()
    if (!UVA.test(email)) fail(400, 'EMAIL_DOMAIN', 'Use your @virginia.edu email address.', 'email')
    if (typeof body.password !== 'string' || body.password.length < 10) fail(400, 'WEAK_PASSWORD', 'Use at least 10 characters.', 'password')
    if (!text(body.display_name)) fail(400, 'INVALID', 'Enter your name.', 'display_name')
    if (!['teacher', 'student'].includes(body.role)) fail(400, 'INVALID', 'Choose teacher or student.', 'role')
    if (!state.users.some((u) => u.email === email)) {
      const user = addUser({ email, display_name: text(body.display_name), role: body.role, password: body.password, verified: false })
      const token = id('verify')
      state.tokens.push({ token, kind: 'verify', user_id: user.user_id })
      mail({ kind: 'verify', to: email, token, link: `/verify?token=${token}` })
    }
    return [202, { status: 'verification_sent' }]
  })
  on('POST', '/auth/verify', ({ body }) => {
    const t = takeToken(body.token, 'verify')
    const user = state.users.find((u) => u.user_id === t.user_id) ?? fail(400, 'TOKEN_INVALID', 'This link has expired or was already used.')
    user.verified = true
    return [200, startSession(user)]
  })
  on('POST', '/auth/verify/resend', ({ body }) => {
    const user = state.users.find((u) => u.email === text(body.email).toLowerCase() && !u.verified)
    if (user) {
      const token = id('verify')
      state.tokens.push({ token, kind: 'verify', user_id: user.user_id })
      mail({ kind: 'verify', to: user.email, token, link: `/verify?token=${token}` })
    }
    return [202, { status: 'verification_sent' }]
  })
  on('POST', '/auth/signin', ({ body }) => {
    const user = state.users.find((u) => u.email === text(body.email).toLowerCase())
    if (!user || user.password !== body.password) fail(401, 'INVALID_CREDENTIALS', 'Email or password is not correct.')
    if (!user.verified) fail(403, 'EMAIL_UNVERIFIED', 'Confirm your email first. We can send the link again.')
    if (!state.devices.includes(`${user.user_id}:${body.device_id}`)) {
      const challenge_id = id('ch')
      const code = digits6()
      state.challenges.push({ challenge_id, code, user_id: user.user_id, device_id: body.device_id, tries: 0 })
      mail({ kind: 'code', to: user.email, code })
      return [202, { status: 'code_required', challenge_id }]
    }
    return [200, startSession(user)]
  })
  on('POST', '/auth/signin/code', ({ body }) => {
    const ch = state.challenges.find((c) => c.challenge_id === body.challenge_id)
    if (!ch || ch.tries >= 5) fail(400, 'CODE_EXPIRED', 'That code has expired. Sign in again for a new one.')
    if (ch.code !== String(body.code ?? '').trim()) {
      ch.tries += 1
      fail(400, ch.tries >= 5 ? 'CODE_EXPIRED' : 'CODE_INVALID', ch.tries >= 5 ? 'Too many tries. Sign in again for a new code.' : 'That code isn’t right.', 'code')
    }
    state.challenges = state.challenges.filter((c) => c !== ch)
    state.devices.push(`${ch.user_id}:${ch.device_id}`)
    return [200, startSession(state.users.find((u) => u.user_id === ch.user_id))]
  })
  on('POST', '/auth/password/forgot', ({ body }) => {
    const user = state.users.find((u) => u.email === text(body.email).toLowerCase())
    if (user) {
      const token = id('reset')
      state.tokens.push({ token, kind: 'reset', user_id: user.user_id })
      mail({ kind: 'reset', to: user.email, token, link: `/reset?token=${token}` })
    }
    return [202, { status: 'reset_sent' }]
  })
  on('POST', '/auth/password/reset', ({ body }) => {
    if (typeof body.password !== 'string' || body.password.length < 10) fail(400, 'WEAK_PASSWORD', 'Use at least 10 characters.', 'password')
    const t = takeToken(body.token, 'reset')
    const user = state.users.find((u) => u.user_id === t.user_id)
    user.password = body.password
    if (state.session?.user_id === user.user_id) state.session = null // every session ends
    return [200, { status: 'password_reset' }]
  })
  on('GET', '/auth/me', () => { const u = signedIn(); return [200, { user: userOut(u), csrf_token: state.session.csrf }] })
  on('POST', '/auth/signout', () => { state.session = null; return [204, null] })
  on('DELETE', '/auth/me', ({ body }) => {
    const u = signedIn()
    if (u.password !== body?.password) fail(401, 'INVALID_CREDENTIALS', 'That password isn’t right.', 'password')
    state.users = state.users.filter((x) => x !== u)
    state.members = state.members.filter((m) => m.user_id !== u.user_id)
    for (const key of Object.keys(state.progress)) if (key.startsWith(`${u.user_id}:`)) delete state.progress[key]
    state.session = null
    return [204, null]
  })
  on('POST', '/auth/me/tours', ({ body }) => {
    const u = signedIn()
    if (!['teacher', 'student'].includes(body.tour)) fail(400, 'INVALID', 'Unknown tour.', 'tour')
    if (!u.tours_seen.includes(body.tour)) u.tours_seen.push(body.tour)
    return [200, { user: userOut(u) }]
  })

  // Classes and units
  on('GET', '/classes', () => {
    const u = signedIn()
    const list = state.classes.filter((c) => c.owner_id === u.user_id || isMember(c.class_id, u.user_id))
    return [200, { classes: list.map((c) => classOut(c, u)) }]
  })
  on('POST', '/classes', ({ body }) => {
    const u = teacher()
    const name = text(body.name)
    if (!name || name.length > 120) fail(400, 'INVALID', 'Give the class a name (up to 120 characters).', 'name')
    return [201, { class: classOut(addClass(u.user_id, name), u) }]
  })
  on('POST', '/classes/join', ({ body }) => {
    const u = signedIn()
    if (u.role !== 'student') fail(403, 'FORBIDDEN', 'Teachers can’t join classes as students.')
    return [200, { class: classOut(joinClass(u.user_id, text(body.code)), u) }]
  })
  on('GET', '/classes/:id', ({ params }) => {
    const u = signedIn()
    const cls = classFor(params.id, u)
    const teacherView = cls.owner_id === u.user_id
    const units = unitsOf(cls.class_id).filter((x) => teacherView || (x.published && !x.archived)).map((x) => unitOut(x, u))
    const roster = teacherView ? state.members.filter((m) => m.class_id === cls.class_id).map((m) => {
      const s = state.users.find((x) => x.user_id === m.user_id)
      return { user_id: s.user_id, display_name: s.display_name, email: s.email, joined_at: m.joined_at }
    }) : undefined
    return [200, { class: classOut(cls, u), units, ...(roster ? { roster } : {}) }]
  })
  on('PATCH', '/classes/:id', ({ params, body }) => {
    const cls = ownClass(params.id, signedIn())
    const name = text(body.name)
    if (!name || name.length > 120) fail(400, 'INVALID', 'Give the class a name (up to 120 characters).', 'name')
    cls.name = name
    return [200, { class: classOut(cls, current()) }]
  })
  on('POST', '/classes/:id/code', ({ params }) => {
    const cls = ownClass(params.id, signedIn())
    cls.join_code = code6()
    return [200, { join_code: cls.join_code }]
  })
  on('DELETE', '/classes/:id/students/:uid', ({ params }) => {
    const cls = ownClass(params.id, signedIn())
    state.members = state.members.filter((m) => !(m.class_id === cls.class_id && m.user_id === params.uid))
    return [204, null]
  })
  on('GET', '/classes/:id/progress', ({ params }) => {
    const cls = ownClass(params.id, signedIn())
    const units = unitsOf(cls.class_id).filter((x) => x.published && !x.archived)
    const students = state.members.filter((m) => m.class_id === cls.class_id).map((m) => {
      const s = state.users.find((x) => x.user_id === m.user_id)
      return { user_id: s.user_id, display_name: s.display_name, units: Object.fromEntries(units.map((x) => [x.unit_id, progressSummary(x, s.user_id)])) }
    })
    return [200, { units: units.map((x) => ({ unit_id: x.unit_id, title: x.title })), students }]
  })
  on('POST', '/classes/:id/units', ({ params, body }) => {
    const cls = ownClass(params.id, signedIn())
    const title = text(body.title)
    if (!title || title.length > 120) fail(400, 'INVALID', 'Give the unit a title (up to 120 characters).', 'title')
    return [201, { unit: unitOut(newUnit(cls.class_id, title)) }]
  })
  on('POST', '/classes/:id/units/order', ({ params, body }) => {
    const cls = ownClass(params.id, signedIn())
    const ids = unitsOf(cls.class_id).map((x) => x.unit_id)
    if (!Array.isArray(body.unit_ids) || body.unit_ids.length !== ids.length || !ids.every((x) => body.unit_ids.includes(x))) {
      fail(400, 'INVALID', 'List every unit once.', 'unit_ids')
    }
    body.unit_ids.forEach((uid, i) => { state.units.find((x) => x.unit_id === uid).position = i })
    return [200, { units: unitsOf(cls.class_id).map((x) => unitOut(x)) }]
  })
  on('PATCH', '/units/:id', ({ params, body }) => {
    const unit = unitFor(params.id, signedIn(), { owner: true })
    if (body.title !== undefined) {
      const title = text(body.title)
      if (!title || title.length > 120) fail(400, 'INVALID', 'Give the unit a title (up to 120 characters).', 'title')
      unit.title = title
    }
    if (body.archived !== undefined) unit.archived = !!body.archived
    return [200, { unit: unitOut(unit) }]
  })

  // Teacher unit flow
  on('GET', '/units/:id/teacher', ({ params }) => [200, teacherView(unitFor(params.id, signedIn(), { owner: true }))])
  on('PUT', '/units/:id/materials/:name', ({ params, body }) => {
    const unit = unitFor(params.id, signedIn(), { owner: true })
    const name = decodeURIComponent(params.name)
    if (!/\.(pdf|txt|md)$/i.test(name)) fail(400, 'FILE_TYPE', 'Upload a PDF, .txt or .md file.', 'file')
    if (unit.materials.length >= 2 && !unit.materials.some((m) => m.name === name)) fail(400, 'FILE_COUNT', 'At most two files per unit.', 'file')
    if ((body?.size ?? 0) > 18 * 1024 * 1024) fail(413, 'FILE_TOO_LARGE', 'Files can be up to 18 MB.', 'file')
    unit.materials = [...unit.materials.filter((m) => m.name !== name), { name, size: body?.size ?? 0 }]
    return [200, { materials: clone(unit.materials) }]
  })
  on('PUT', '/units/:id/settings', ({ params, body }) => {
    const u = signedIn()
    const unit = unitFor(params.id, u, { owner: true })
    const next = { ...unit.settings, ...body }
    if (!Number.isInteger(next.topic_cap) || next.topic_cap < 1 || next.topic_cap > TOPIC_CAP_MAX) {
      fail(400, 'INVALID', `Choose from 1 to ${TOPIC_CAP_MAX} topics.`, 'topic_cap')
    }
    if (typeof next.split_instructions !== 'string' || next.split_instructions.length > 1000) fail(400, 'INVALID', 'Keep instructions under 1,000 characters.', 'split_instructions')
    checkPlan(u, { style: next.style, character: next.character, background: next.background })
    unit.settings = next
    return [200, { settings: clone(next), estimate: estimateFor(next.topic_cap) }]
  })
  on('POST', '/units/:id/outline', ({ params }) => {
    const unit = unitFor(params.id, signedIn(), { owner: true })
    if (!unit.materials.length) fail(400, 'NO_MATERIALS', 'Upload your notes first.')
    unit.outline = { status: 'running' }
    unit.status = 'outlining'
    if (autoFinish === 'immediate') finishOutline(unit.unit_id)
    else if (autoFinish) setTimeout(() => finishOutline(unit.unit_id), 1200)
    return [202, { outline: clone(unit.outline) }]
  })
  on('PATCH', '/units/:id/outline', ({ params, body }) => {
    const u = signedIn()
    const unit = unitFor(params.id, u, { owner: true })
    if (unit.outline?.status !== 'ready') fail(409, 'OUTLINE_NOT_READY', 'The outline isn’t ready yet.')
    for (const t of body.topics ?? []) {
      const topic = unit.outline.topics.find((x) => x.topic_id === t.topic_id) ?? fail(400, 'INVALID', 'Unknown topic.', 'topics')
      if (t.name !== undefined) {
        if (!text(t.name)) fail(400, 'INVALID', 'Topic names can’t be empty.', 'topics')
        topic.name = text(t.name)
      }
      checkPlan(u, { style: t.style, character: t.character, background: t.background })
      for (const k of ['style', 'character', 'background']) if (t[k] !== undefined) topic[k] = t[k]
    }
    return [200, { outline: clone(unit.outline) }]
  })
  on('POST', '/units/:id/outline/accept', ({ params }) => {
    const unit = unitFor(params.id, signedIn(), { owner: true })
    if (unit.outline?.status !== 'ready') fail(409, 'OUTLINE_NOT_READY', 'The outline isn’t ready yet.')
    state.paidCalls += 1
    unit.job = { status: 'running', stage: 'Writing scripts and questions', message: null }
    unit.status = 'generating'
    if (autoFinish === 'immediate') finishGeneration(unit.unit_id)
    else if (autoFinish) setTimeout(() => finishGeneration(unit.unit_id), 2500)
    return [202, { job: clone(unit.job) }]
  })
  on('POST', '/units/:id/outline/cancel', ({ params }) => {
    const unit = unitFor(params.id, signedIn(), { owner: true })
    unit.outline = null
    unit.status = unit.published ? 'published' : 'empty'
    return [200, { outline: null }]
  })
  on('POST', '/units/:id/publish', ({ params, body, headers }) => {
    const unit = unitFor(params.id, signedIn(), { owner: true })
    if (!unit.draft || headers['If-Match'] !== unit.draft.manifest_hash) fail(409, 'REVIEW_STALE', 'This draft changed after you opened it.')
    if (!body.checks || !['clips', 'questions', 'sources'].every((k) => body.checks[k])) fail(400, 'CHECKS_REQUIRED', 'Tick all three review checks first.', 'checks')
    if (!text(body.reviewer)) fail(400, 'INVALID', 'Enter your name as reviewer.', 'reviewer')
    publish(unit, text(body.reviewer), { corrections: text(body.corrections) || null, review_seconds: body.review_seconds ?? null })
    return [200, { unit: unitOut(unit) }]
  })
  on('POST', '/units/:id/reject', ({ params, body, headers }) => {
    const unit = unitFor(params.id, signedIn(), { owner: true })
    if (!unit.draft || headers['If-Match'] !== unit.draft.manifest_hash) fail(409, 'REVIEW_STALE', 'This draft changed after you opened it.')
    if (!text(body.reason)) fail(400, 'INVALID', 'Say why you’re rejecting it.', 'reason')
    unit.review_events.unshift({ decision: 'rejected', reviewer: text(body.reviewer) || 'Teacher', reason: text(body.reason), decided_at: now() })
    unit.draft = null
    unit.job = null
    unit.status = unit.published ? 'published' : 'outline_ready'
    return [200, { unit: unitOut(unit) }]
  })
  on('GET', '/catalog', () => [200, catalogFor(signedIn())])

  // Student player
  const playable = (params) => {
    const u = signedIn()
    const unit = unitFor(params.id, u)
    if (!unit.published) fail(404, 'NOT_FOUND', 'Unit not found.')
    return [u, unit]
  }
  on('GET', '/units/:id/play', ({ params }) => {
    const [u, unit] = playable(params)
    const key = `${u.user_id}:${unit.unit_id}`
    return [200, { unit_id: unit.unit_id, class_id: unit.class_id, title: unit.title, ...clone(unit.published),
      progress: clone(state.progress[key] ?? {}), update: clone(state.updates[key] ?? null) }]
  })
  on('POST', '/units/:id/attempts', ({ params, body }) => { const [u, unit] = playable(params); return [200, grade(unit, u.user_id, body)] })
  on('POST', '/units/:id/progress', ({ params }) => {
    const [u, unit] = playable(params)
    return [200, { objectives: clone(state.progress[`${u.user_id}:${unit.unit_id}`] ?? {}) }]
  })
  on('POST', '/units/:id/restart', ({ params, body }) => {
    const [u, unit] = playable(params)
    const mine = (state.progress[`${u.user_id}:${unit.unit_id}`] ??= {})
    const prev = mine[body.objective_id]?.revision ?? 0
    mine[body.objective_id] = { revision: prev + 1, remediation_state: {} }
    return [200, { revision: prev + 1 }]
  })
  on('POST', '/units/:id/update/seen', ({ params }) => {
    const [u, unit] = playable(params)
    delete state.updates[`${u.user_id}:${unit.unit_id}`]
    return [200, { update: null }]
  })

  // Feedback, waitlist, testimonials
  on('POST', '/feedback', ({ body }) => {
    if (!Number.isInteger(body.rating) || body.rating < 1 || body.rating > 5) fail(400, 'INVALID', 'Pick a rating from 1 to 5.', 'rating')
    const t = text(body.text)
    if (!t) fail(400, 'INVALID', 'Tell us what you think.', 'text')
    if (t.length > 2000) fail(400, 'INVALID', 'Keep it under 2,000 characters.', 'text')
    const email = text(body.email)
    if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) fail(400, 'INVALID', 'That email doesn’t look right.', 'email')
    state.feedback.unshift({ feedback_id: id('fb'), rating: body.rating, text: t, email: email || null, page: text(body.page) || null, created_at: now() })
    return [201, { status: 'received' }]
  })
  on('GET', '/admin/feedback', ({ query }) => {
    admin()
    const rating = Number(query.get('rating')) || null
    const since = query.get('since')
    return [200, { items: state.feedback.filter((f) => (!rating || f.rating === rating) && (!since || f.created_at >= since)) }]
  })
  on('POST', '/waitlist', ({ body }) => {
    const email = text(body.email).toLowerCase()
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) fail(400, 'INVALID', 'Enter a valid email.', 'email')
    if (!['teacher', 'student', 'other'].includes(body.role)) fail(400, 'INVALID', 'Choose a role.', 'role')
    if (!state.waitlist.some((w) => w.email === email)) state.waitlist.unshift({ email, role: body.role, school: text(body.school) || null, created_at: now() })
    return [201, { status: 'joined' }]
  })
  on('GET', '/admin/waitlist', () => { admin(); return [200, { items: clone(state.waitlist) }] })
  on('GET', '/testimonials', () => [200, {
    testimonials: state.testimonials.filter((t) => t.permission_date).map(({ quote, name, role }) => ({ quote, name, role })),
    pilot_results: clone(state.pilot_results) }])

  async function handle({ method, path, headers = {}, body }) {
    if (latency) await new Promise((r) => setTimeout(r, latency))
    const [pathname, search = ''] = path.split('?')
    for (const route of routes) {
      if (route.method !== method) continue
      const m = pathname.match(route.re)
      if (!m) continue
      try {
        const isPublic = PUBLIC.has(`${method} ${route.pattern}`)
        if (method !== 'GET' && !isPublic && state.session && headers['X-CSRF-Token'] !== state.session.csrf) {
          fail(403, 'CSRF', 'Your session expired. Reload the page.')
        }
        const [status, data] = route.handler({ params: m.groups ?? {}, body: body ?? {}, headers, query: new URLSearchParams(search) })
        save()
        return { status, data: clone(data) }
      } catch (err) {
        if (!(err instanceof Fail)) throw err
        save()
        return { status: err.status, data: { error: { code: err.code, message: err.message, field: err.field, ...err.extra } } }
      }
    }
    return { status: 404, data: { error: { code: 'NO_ROUTE', message: `No endpoint at ${method} ${pathname}` } } }
  }

  return {
    handle, outbox, addUser, addClass, addPublishedUnit, joinClass: (userId, code) => joinClass(userId, code),
    addUnit(classId, title, { materials = [] } = {}) { const u = newUnit(classId, title); u.materials = materials; save(); return u },
    finishOutline, finishGeneration, republishUnit,
    signInAs(userId) { const user = state.users.find((u) => u.user_id === userId); startSession(user); save() },
    reset() { state = emptyState(); outbox.length = 0; save() },
    get state() { return state },
  }
}

export const mockTransport = (server) => (req) => server.handle(req)
