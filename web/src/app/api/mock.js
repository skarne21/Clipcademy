// In-browser stand-in for Member A's backend, speaking its wire format: the same paths, bodies, status codes, error
// codes and response shapes as learning/courses.py and learning/accounts.py on `final-refresh-0`. The React tests run
// against it (so they exercise client.js's translation), and `VITE_API_MODE=mock npm run dev` uses it to try the
// screens without a server. It is a stand-in, not a security boundary: passwords are kept in plain memory.
//
// Emails are not sent. They land in `outbox` as the backend's local mail files do ({to, purpose, token}), and the dev
// mail panel shows them.
//
// PROPOSED endpoints are not on the backend yet; the screens use them and planning/FINAL_REFRESH_API_HANDOFF.md asks
// for them. On the real server they answer 404 until added.
import { BACKGROUNDS, CHARACTERS, STYLES } from '../sample/catalog.js'
import { SAMPLE_KEY, SAMPLE_OBJECTIVES, SAMPLE_OUTLINE_TOPICS } from '../sample/unit.js'

const STORAGE_KEY = 'clipcademy-mock-v2'
export const PROPOSED = ['PATCH /teacher/classes/:id']
const PUBLIC = new Set(['POST /accounts', 'POST /accounts/verify', 'POST /accounts/verify/resend', 'POST /accounts/session',
  'POST /accounts/session/verify', 'POST /accounts/password-reset', 'POST /accounts/password-reset/confirm',
  'POST /feedback', 'POST /waitlist'])

class Fail extends Error {
  constructor(status, field, message, code = null, details = {}) {
    super(message)
    Object.assign(this, { status, field, code, details })
  }
}
const fail = (...args) => { throw new Fail(...args) }
const clone = (x) => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)))
const now = () => new Date().toISOString().replace(/\.\d+Z$/, 'Z')
const uuid = () => (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`)

function emptyState() {
  return { seq: 1, users: [], session: null, trusted: [], tokens: [], codes: [], classes: [], members: [], units: [], studySets: [],
    sessions: {}, progress: {}, updates: {}, views: {}, attempts: {}, feedback: [], waitlist: [], testimonials: [],
    pilot_results: null, paidCalls: 0, analyticsEvents: [],
    generationCosts: { jobs: 0, ready_jobs: 0, failed_jobs: 0, estimated_provider_cost_usd: 0,
      gemini_estimated_cost_usd: 0, tts_estimated_cost_usd: 0, tts_provider_calls: 0,
      tts_provider_characters: 0, render_seconds: 0, jobs_with_cost_estimate: 0 } }
}

export function createMockServer({ persist = false, latency = 0, autoFinish = false, adminToken = 'admin-token', outlineSupports = 4,
  studentGenerationEnabled = false } = {}) {
  let state = emptyState()
  if (persist) {
    try { state = { ...state, ...JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') } } catch { /* start fresh */ }
  }
  const outbox = state.outbox ?? []
  const save = () => { if (persist) localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...state, outbox })) }
  const id = (prefix) => `${prefix}_${(state.seq++).toString(36)}${Math.random().toString(36).slice(2, 6)}`
  const code6 = (taken) => {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    let c
    do c = Array.from({ length: 6 }, () => chars[Math.floor(Math.random() * chars.length)]).join('')
    while (taken(c))
    return c
  }
  const codeTaken = (c) => state.classes.some((k) => k.join_code === c) || state.units.some((u) => u.join_code === c)
  const mail = (to, purpose, token) => outbox.push({ to, purpose, token, sent_at: now() })
  const settings = { outlineSupports }

  // ---------- accounts ----------
  const accountView = (u) => ({ csrf_token: state.session.csrf, expires_at: state.session.expires_at,
    user: { user_id: u.user_id, email: u.email, display_name: u.display_name, role: u.role,
      profile_complete: !!u.display_name?.trim() && !!u.age_confirmed_at,
      needs_age_confirmation: !u.age_confirmed_at }, signed_in: true })
  function startSession(user) {
    state.session = { user_id: user.user_id, csrf: id('csrf'), expires_at: new Date(Date.now() + 8 * 3600e3).toISOString() }
    return accountView(user)
  }
  const current = () => state.users.find((u) => u.user_id === state.session?.user_id)
  const signedIn = () => current() ?? fail(401, 'session', 'sign in to continue', 'SESSION_REQUIRED')
  const teacher = () => { const u = signedIn(); if (u.role !== 'teacher') fail(403, 'role', 'teacher account required'); return u }
  const student = () => { const u = signedIn(); if (u.role !== 'student') fail(403, 'role', 'student account required'); return u }
  const normalizeEmail = (email) => {
    const e = String(email ?? '').trim().toLowerCase()
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e)) fail(400, 'account', 'email address is invalid', 'INVALID_ACCOUNT')
    return e
  }
  const issue = (user, purpose) => {
    const token = id(purpose)
    state.tokens.push({ token, purpose, user_id: user.user_id, used: false })
    mail(user.email, purpose, token)
  }

  function addUser({ email, display_name, role, password = 'correct horse', verified = true, plan = 'free', age_confirmed_at = now() }) {
    const user = { user_id: uuid(), email: email.toLowerCase(), display_name, role, password, verified, plan, age_confirmed_at, created_at: now() }
    state.users.push(user)
    save()
    return user
  }

  // ---------- classes and units ----------
  const classRow = (c) => ({ class_id: c.class_id, owner_id: c.owner_id, name: c.name, join_code: c.join_code, created_at: c.created_at })
  const ownClass = (classId, user) => {
    const cls = state.classes.find((c) => c.class_id === classId && c.owner_id === user.user_id)
    return cls ?? fail(404, 'class_id', 'no such class')
  }
  const isMember = (classId, userId) => state.members.some((m) => m.class_id === classId && m.user_id === userId)
  const unitsOf = (classId) => state.units.filter((u) => u.class_id === classId).sort((a, b) => a.position - b.position)
  const unitRow = (u) => ({ course_id: u.unit_id, class_id: u.class_id, title: u.title, join_code: u.join_code,
    created_at: u.created_at, unit_order: u.position, archived_at: u.archived ? u.archived_at : null, approved: u.published ? 1 : 0 })
  const ownUnit = (unitId, user) => {
    const unit = state.units.find((u) => u.unit_id === unitId)
    if (!unit || state.classes.find((c) => c.class_id === unit.class_id)?.owner_id !== user.user_id) fail(404, 'course_id', 'no such course')
    return unit
  }

  function addClass(ownerId, name) {
    const cls = { class_id: uuid(), owner_id: ownerId, name, join_code: code6(codeTaken), created_at: now() }
    state.classes.push(cls)
    save()
    return cls
  }
  function newUnit(classId, title) {
    const unit = { unit_id: id('unit'), class_id: classId, title, join_code: code6(codeTaken), created_at: now(),
      position: unitsOf(classId).filter((u) => !u.archived).length, archived: false, archived_at: null, materials: [],
      outline: null, job: null, draft: null, published: null, review_events: [] }
    state.units.push(unit)
    return unit
  }
  function makeContent(unit, version, labels) {
    const objectives = clone(SAMPLE_OBJECTIVES).map((o, i) => (labels?.[i] ? { ...o, label: labels[i] } : o))
    return { version, version_id: uuid(), objectives }
  }
  function addPublishedUnit(classId, title) {
    const unit = newUnit(classId, title)
    unit.materials = [{ name: 'source_seed.pdf', size: 48213, uploaded_at: now() }]
    unit.published = makeContent(unit, 1)
    unit.review_events.unshift({ decision: 'approved', reviewer: 'Seed', version: 1, decided_at: now(), checks: {}, corrections: '', reason: '' })
    save()
    return unit
  }
  function joinClass(userId, code) {
    const cls = state.classes.find((c) => c.join_code === String(code ?? '').toUpperCase())
    if (!cls) fail(404, 'join_code', 'no class uses that code')
    if (!isMember(cls.class_id, userId)) state.members.push({ class_id: cls.class_id, user_id: userId, joined_at: now() })
    save()
    return cls
  }

  // ---------- generation and review ----------
  function finishGeneration(unitId) {
    const unit = state.units.find((u) => u.unit_id === unitId)
    const content = makeContent(unit, (unit.published?.version ?? 0) + 1, unit.job?.labels)
    const clips = content.objectives.flatMap((o) => [...o.clips, ...Object.values(o.followups)].map((c) => ({ ...c,
      objective_id: o.objective_id, topic_id: o.topic_id, template: 'board', kind: 'lesson', teaching_goal: c.transcript, source_refs: ['notes.pdf p. 2'] })))
    const questions = content.objectives.flatMap((o) => o.questions.map((q) => {
      const key = SAMPLE_KEY.questions[q.question_id]
      return { ...q, objective_id: o.objective_id, objective_label: o.label, correct_choice_id: key.correct, source_refs: ['notes.pdf p. 3'],
        feedback: Object.fromEntries(q.choices.map((c) => [c.choice_id, c.choice_id === key.correct ? SAMPLE_KEY.feedback.right : SAMPLE_KEY.feedback[key.wrong[c.choice_id]]])) }
    }))
    unit.job = { ...unit.job, status: 'done', stage: 'Ready for review', finished_at: now() }
    unit.draft = { manifest_hash: id('m'), created_at: now(), version_id: content.version_id, content, clips, questions,
      completeness: content.objectives.map((o) => ({ objective_id: o.objective_id, label: o.label, intro_clips: o.clips.length,
        required_questions: o.questions.length, retry_questions: Object.keys(o.retries).length,
        followup_clips: Object.keys(o.followups).length, misconceptions: 1, problems: [] })) }
    save()
  }
  function publish(unit, reviewer, extra = {}) {
    const previous = unit.published
    unit.published = unit.draft.content
    unit.review_events.unshift({ decision: 'approved', version: unit.published.version, reviewer, decided_at: now(),
      checks: extra.checks ?? {}, corrections: extra.corrections ?? '', reason: '', review_seconds: extra.review_seconds ?? null })
    unit.draft = null
    if (previous) noteUpdate(unit, previous)
  }
  // US-71, as the backend does on reapproval: each started session moves to the new version with a notice, and
  // progress on questions that still exist is kept.
  function noteUpdate(unit, previous) {
    const questions = (content) => new Map(content.objectives.flatMap((o) => o.questions.map((q) => [q.question_id, q.prompt])))
    const oldQ = questions(previous)
    const newQ = questions(unit.published)
    const oldClips = new Set(previous.objectives.flatMap((o) => o.clips.map((c) => c.title)))
    const notice = { previous_version: previous.version,
      new_clips: unit.published.objectives.flatMap((o) => o.clips).filter((c) => !oldClips.has(c.title)).length,
      new_questions: [...newQ.keys()].filter((q) => !oldQ.has(q)).length,
      removed_questions: [...oldQ.keys()].filter((q) => !newQ.has(q)).length,
      changed_questions: [...newQ].filter(([q, prompt]) => oldQ.has(q) && oldQ.get(q) !== prompt).length }
    const keys = new Set([...Object.keys(state.progress), ...Object.keys(state.sessions)].filter((k) => k.endsWith(`:${unit.unit_id}`)))
    for (const key of keys) {
      state.updates[key] = notice
      const ids = new Set(unit.published.objectives.map((o) => o.objective_id))
      for (const oid of Object.keys(state.progress[key] ?? {})) {
        if (!ids.has(oid)) delete state.progress[key][oid]
        else state.progress[key][oid].revision += 1
      }
    }
  }
  // Test and demo hook: the teacher re-approves an edited version.
  function republishUnit(unitId, edit = (content) => content) {
    const unit = state.units.find((u) => u.unit_id === unitId)
    const next = edit(clone({ ...unit.published, version: unit.published.version + 1, version_id: uuid() }))
    unit.draft = { manifest_hash: id('m'), content: next }
    publish(unit, 'Teacher')
    save()
  }

  // ---------- grading (mirrors learning/grading.py) ----------
  function grade(unit, key, body) {
    if (body.attempt_id && state.attempts[body.attempt_id]) return clone(state.attempts[body.attempt_id])
    const obj = unit.published.objectives.find((o) => o.objective_id === body.objective_id)
    if (!obj) fail(400, 'objective_id', 'unknown objective in this class')
    const packet = SAMPLE_KEY.objectives[obj.objective_id]
    const mine = (state.progress[key] ??= {})
    const st = (mine[obj.objective_id] ??= { revision: 0, remediation_state: {} })
    const snapshot = () => ({ ...clone(st), version: unit.published.version, version_id: unit.published.version_id, objective_id: obj.objective_id })
    if (!['sure', 'unsure', 'guessed'].includes(body.confidence)) fail(400, 'confidence', 'must be sure, unsure, or guessed')
    if (!Number.isInteger(body.expected_revision)) fail(400, 'expected_revision', 'must be the current integer revision')
    if (body.expected_revision !== st.revision) fail(409, 'expected_revision', 'progress changed; resume from the latest snapshot', 'STATE_CONFLICT', { snapshot: snapshot() })
    const s = { objective_status: 'in_progress', expected_question_id: packet.required[0], remediation_count: 0,
      satisfied_question_ids: [], asked_retry_ids: [], ...st.remediation_state }
    if (s.objective_status !== 'in_progress') fail(409, 'remediation_state.objective_status', `objective is already ${s.objective_status}; restart first`, 'STATE_CONFLICT', { snapshot: snapshot() })
    if (body.question_id !== s.expected_question_id) fail(409, 'question_id', `expected ${s.expected_question_id}`, 'STATE_CONFLICT', { snapshot: snapshot() })
    const qk = SAMPLE_KEY.questions[body.question_id]
    const correct = body.selected_choice_id === qk.correct
    const result = { attempt_id: body.attempt_id, question_id: body.question_id, correct, action: null, next_question_id: null,
      next_video_request: null, review_points: null, misconception_id: null, source_refs: [],
      feedback: correct ? SAMPLE_KEY.feedback.right : SAMPLE_KEY.feedback[qk.wrong[body.selected_choice_id]] }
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
        Object.assign(result, { action: 'review_again', misconception_id: mid, next_question_id: m.retry_question_ids[seen],
          next_video_request: { topic_id: obj.topic_id, objective_id: obj.objective_id, variant_id: m.variant_ids[seen], teaching_goal: m.teaching_goal } })
      }
    }
    s.expected_question_id = result.next_question_id
    st.revision += 1
    st.remediation_state = s
    Object.assign(result, { revision: st.revision, remediation_state: clone(s), version_id: unit.published.version_id })
    if (body.attempt_id) state.attempts[body.attempt_id] = clone(result)
    return result
  }
  function unitProgress(unit, userId) {
    const key = `${userId}:${unit.unit_id}`
    const states = Object.values(state.progress[key] ?? {})
    const statuses = states.map((p) => p.remediation_state?.objective_status)
    const clips = unit.published ? unit.published.objectives.flatMap((o) => [...o.clips, ...Object.values(o.followups)]).length : 0
    return { started: !!state.sessions[key] || states.some((p) => p.revision > 0),
      answers: states.reduce((n, p) => n + (p.remediation_state?.satisfied_question_ids?.length ?? 0), 0),
      objectives_complete: statuses.filter((x) => x === 'complete').length,
      objectives_need_review: statuses.filter((x) => x === 'needs_review').length,
      clips_viewed: (state.views[key] ?? []).length, clips_total: clips }
  }

  // ---------- routes ----------
  const routes = []
  const on = (method, pattern, handler) => routes.push({ method, re: new RegExp(`^${pattern.replace(/:(\w+)/g, '(?<$1>[^/?]+)')}$`), handler, pattern })
  const text = (v) => (typeof v === 'string' ? v.trim() : '')
  const requireAdmin = (headers) => { if (headers['X-Admin-Token'] !== adminToken) fail(401, 'admin', 'admin authorization required') }
  const premiumUser = (u) => u.plan === 'premium'
  const catalogIds = { styles: STYLES, characters: CHARACTERS }

  // Accounts
  on('POST', '/accounts', ({ body }) => {
    const email = normalizeEmail(body.email)
    if (typeof body.password !== 'string' || body.password.length < 10) fail(400, 'account', 'password must be at least 10 characters', 'INVALID_ACCOUNT')
    if (!text(body.display_name) || text(body.display_name).length > 100) fail(400, 'account', 'display name must contain 1 to 100 characters', 'INVALID_ACCOUNT')
    if (!Number.isInteger(Number(body.age)) || Number(body.age) < 18 || Number(body.age) > 120) fail(400, 'account', 'age must be 18 or older', 'INVALID_ACCOUNT')
    if (!['teacher', 'student'].includes(body.role)) fail(400, 'account', 'role must be teacher or student', 'INVALID_ACCOUNT')
    if (!state.users.some((u) => u.email === email)) {
      const user = addUser({ email, display_name: text(body.display_name), role: body.role, password: body.password, verified: false })
      user.age_confirmed_at = now()
      issue(user, 'verify')
    }
    return [202, { accepted: true }]
  })
  on('POST', '/accounts/verify', ({ body }) => {
    // Like the backend, an unexpired link confirms again (mail scanners open links before the person does).
    const t = state.tokens.find((x) => x.token === body.token && x.purpose === 'verify')
    const user = t && state.users.find((u) => u.user_id === t.user_id)
    if (!user) fail(400, 'token', 'verification link is invalid or expired', 'TOKEN_INVALID')
    t.used = true
    user.verified = true
    return [200, { verified: true }]
  })
  on('POST', '/accounts/verify/resend', ({ body }) => {
    const user = state.users.find((u) => u.email === text(body.email).toLowerCase() && !u.verified)
    if (user) issue(user, 'verify')
    return [202, { accepted: true }]
  })
  on('POST', '/accounts/session', ({ body }) => {
    const user = state.users.find((u) => u.email === text(body.email).toLowerCase() && u.verified)
    if (!user || user.password !== body.password) fail(401, 'credentials', 'email or password is incorrect', 'SIGNIN_FAILED')
    if (!state.trusted.includes(user.user_id)) {
      const code = String(Math.floor(Math.random() * 1e6)).padStart(6, '0')
      state.codes = state.codes.filter((c) => c.user_id !== user.user_id).concat({ user_id: user.user_id, code })
      mail(user.email, 'signin', code)
      return [202, { verification_required: true, delivery: 'email' }]
    }
    return [200, startSession(user)]
  })
  on('POST', '/accounts/session/verify', ({ body }) => {
    const user = state.users.find((u) => u.email === text(body.email).toLowerCase())
    const c = user && state.codes.find((x) => x.user_id === user.user_id && x.code === String(body.code ?? ''))
    if (!c) fail(401, 'code', 'code is invalid, expired, or already used', 'SIGNIN_CODE_INVALID')
    state.codes = state.codes.filter((x) => x !== c)
    if (body.remember_device === true && !state.trusted.includes(user.user_id)) state.trusted.push(user.user_id)
    return [200, startSession(user)]
  })
  on('POST', '/accounts/password-reset', ({ body }) => {
    const user = state.users.find((u) => u.email === text(body.email).toLowerCase() && u.verified)
    if (user) issue(user, 'reset')
    return [202, { accepted: true }]
  })
  on('POST', '/accounts/password-reset/confirm', ({ body }) => {
    const t = state.tokens.find((x) => x.token === body.token && x.purpose === 'reset' && !x.used)
    if (!t || typeof body.password !== 'string' || body.password.length < 10) fail(400, 'token', 'reset link is invalid or expired, or password is too short', 'RESET_INVALID')
    t.used = true
    state.users.find((u) => u.user_id === t.user_id).password = body.password
    if (state.session?.user_id === t.user_id) state.session = null // every session ends
    return [200, { password_reset: true }]
  })
  on('GET', '/accounts/me', () => [200, accountView(signedIn())])
  on('PUT', '/accounts/profile', ({ body }) => {
    const user = signedIn()
    const displayName = text(body.display_name)
    if (!displayName || displayName.length > 100) fail(400, 'display_name', 'Enter a name up to 100 characters.', 'INVALID_PROFILE')
    if (!user.age_confirmed_at) {
      if (!Number.isInteger(Number(body.age)) || Number(body.age) < 18 || Number(body.age) > 120) fail(400, 'age', 'You must be at least 18 to continue.', 'INVALID_PROFILE')
      user.age_confirmed_at = now()
    }
    user.display_name = displayName
    save()
    return [200, accountView(user)]
  })
  on('DELETE', '/accounts/session', () => { signedIn(); state.session = null; return [200, { signed_out: true }] })
  on('DELETE', '/accounts/me', () => {
    const u = signedIn()
    state.users = state.users.filter((x) => x !== u)
    state.members = state.members.filter((m) => m.user_id !== u.user_id)
    for (const key of Object.keys(state.progress)) if (key.startsWith(`${u.user_id}:`)) delete state.progress[key]
    state.analyticsEvents = state.analyticsEvents.filter((event) => event.owner_user_id !== u.user_id)
    state.session = null
    return [200, { deleted: true }]
  })

  // Plans
  on('GET', '/plans', () => [200, {
    plans: [{ id: 'free', price_label: 'Free', estimated_units_per_month: 3, estimated_characters: 3, estimated_styles: 1 },
      { id: 'premium', price_label: 'Coming soon', estimated_units_per_month: 20, estimated_characters: 9, estimated_styles: 3, waitlist_path: '/waitlist' }],
    limits_are_estimates: true,
    backgrounds: BACKGROUNDS.map((b) => ({ id: b.id, label: b.name })),
    styles: STYLES.map((x) => ({ id: x.id, label: x.name, tier: x.plan })),
    characters: CHARACTERS.map((x) => ({ id: x.id, label: x.name, tier: x.plan })),
  }])
  on('GET', '/plans/me', () => [200, { tier: premiumUser(signedIn()) ? 'premium' : 'free' }])

  // Teacher classes and units
  on('GET', '/teacher/classes', () => {
    const u = teacher()
    return [200, { classes: state.classes.filter((c) => c.owner_id === u.user_id).map(classRow) }]
  })
  on('POST', '/teacher/classes', ({ body }) => {
    const u = teacher()
    const name = text(body.name)
    if (!name || name.length > 120) fail(400, 'name', 'class name must contain 1 to 120 characters')
    const cls = addClass(u.user_id, name)
    return [201, { ...classRow(cls), share_link: `/classes/join/${cls.join_code}` }]
  })
  on('PATCH', '/teacher/classes/:id', ({ params, body }) => { // PROPOSED
    const cls = ownClass(params.id, teacher())
    const name = text(body.name)
    if (!name || name.length > 120) fail(400, 'name', 'class name must contain 1 to 120 characters')
    cls.name = name
    return [200, classRow(cls)]
  })
  on('GET', '/teacher/classes/:id/units', ({ params }) => [200, { units: unitsOf(ownClass(params.id, teacher()).class_id).map(unitRow) }])
  on('POST', '/teacher/classes/:id/units', ({ params, body }) => {
    const cls = ownClass(params.id, teacher())
    const title = text(body.title)
    if (!title || title.length > 120) fail(400, 'title', 'unit title must contain 1 to 120 characters')
    return [201, unitRow(newUnit(cls.class_id, title))]
  })
  on('POST', '/teacher/classes/:id/units/reorder', ({ params, body }) => {
    const cls = ownClass(params.id, teacher())
    const active = unitsOf(cls.class_id).filter((x) => !x.archived).map((x) => x.unit_id)
    const ids = body.unit_ids
    if (!Array.isArray(ids) || ids.length !== active.length || new Set(ids).size !== ids.length || !active.every((x) => ids.includes(x))) {
      fail(400, 'unit_ids', 'send every active unit ID exactly once')
    }
    ids.forEach((uid, i) => { state.units.find((x) => x.unit_id === uid).position = i })
    return [200, { units: unitsOf(cls.class_id).map(unitRow) }]
  })
  on('PATCH', '/teacher/classes/:id/units/:uid', ({ params, body }) => {
    const cls = ownClass(params.id, teacher())
    const unit = state.units.find((x) => x.unit_id === params.uid && x.class_id === cls.class_id && !x.archived) ?? fail(404, 'course_id', 'no such active unit')
    const title = text(body.title)
    if (!title || title.length > 120) fail(400, 'title', 'unit title must contain 1 to 120 characters')
    unit.title = title
    return [200, unitRow(unit)]
  })
  on('DELETE', '/teacher/classes/:id/units/:uid', ({ params }) => {
    const cls = ownClass(params.id, teacher())
    const unit = state.units.find((x) => x.unit_id === params.uid && x.class_id === cls.class_id && !x.archived) ?? fail(404, 'course_id', 'no such active unit')
    Object.assign(unit, { archived: true, archived_at: now() })
    return [200, { archived: true }]
  })
  on('GET', '/teacher/classes/:id/members', ({ params }) => {
    const cls = ownClass(params.id, teacher())
    return [200, { members: state.members.filter((m) => m.class_id === cls.class_id).map((m) => {
      const s = state.users.find((x) => x.user_id === m.user_id)
      return { user_id: s.user_id, display_name: s.display_name, joined_at: m.joined_at }
    }) }]
  })
  on('DELETE', '/teacher/classes/:id/members/:uid', ({ params }) => {
    const cls = ownClass(params.id, teacher())
    const before = state.members.length
    state.members = state.members.filter((m) => !(m.class_id === cls.class_id && m.user_id === params.uid))
    return [200, { removed: state.members.length < before }]
  })
  on('POST', '/teacher/classes/:id/join-code', ({ params }) => {
    const cls = ownClass(params.id, teacher())
    cls.join_code = code6(codeTaken)
    return [200, { ...classRow(cls), share_link: `/classes/join/${cls.join_code}` }]
  })
  on('GET', '/teacher/classes/:id/progress', ({ params }) => {
    const cls = ownClass(params.id, teacher())
    const units = unitsOf(cls.class_id).filter((x) => x.published && !x.archived)
    const students = state.members.filter((m) => m.class_id === cls.class_id).map((m) => {
      const s = state.users.find((x) => x.user_id === m.user_id)
      return { user_id: s.user_id, display_name: s.display_name, units: Object.fromEntries(units.map((x) => [x.unit_id, unitProgress(x, s.user_id)])) }
    })
    return [200, { students, units: units.map((x) => ({ course_id: x.unit_id, title: x.title,
      students_started: students.filter((s) => s.units[x.unit_id].started).length,
      answers: students.reduce((n, s) => n + s.units[x.unit_id].answers, 0) })) }]
  })

  // Teacher unit (course) flow
  const jobView = (job) => job && { job_id: job.job_id, status: job.status, stage: job.stage, message: job.message ?? null,
    created_at: job.created_at, finished_at: job.finished_at ?? null, error_code: null, report: null, preflight: {} }
  const teacherView = (unit) => {
    const content = unit.published ?? null
    return {
      course: { course_id: unit.unit_id, title: unit.title, join_code: unit.join_code, created_at: unit.created_at,
        class_id: unit.class_id, owner_id: state.classes.find((c) => c.class_id === unit.class_id)?.owner_id, unit_order: unit.position, archived_at: unit.archived_at },
      share_path: `/class.html#${unit.join_code}`,
      draft: unit.draft && unit.draft.clips && { created_at: unit.draft.created_at, manifest_hash: unit.draft.manifest_hash, version_id: unit.draft.version_id,
        completeness: unit.draft.completeness, metadata: {}, clips: unit.draft.clips, questions: unit.draft.questions },
      review: unit.review_events[0] ?? null, review_events: clone(unit.review_events),
      materials: clone(unit.materials), job: jobView(unit.job),
      topics: (content?.objectives ?? []).map((o) => ({ objective_id: o.objective_id, label: o.label, excerpts_verified: true, excerpts: [], clips: [], misconceptions: [] })),
      clips: [], questions: [],
    }
  }
  on('GET', '/teacher/courses/:id', ({ params }) => [200, teacherView(ownUnit(params.id, teacher()))])
  on('PUT', '/teacher/courses/:id/materials/:name', ({ params, body }) => {
    const unit = ownUnit(params.id, teacher())
    const name = decodeURIComponent(params.name)
    const suffix = (name.match(/\.[^.]+$/)?.[0] ?? '').toLowerCase()
    if (!['.pdf', '.txt', '.md'].includes(suffix)) fail(400, 'file', 'only PDF, .txt and .md files are supported (export slides as PDF)')
    const size = body?.size ?? 0
    if (size > 18 * 1024 * 1024) fail(413, 'file', 'files must be at most 18 MB')
    if (size <= 0) fail(400, 'file', 'the file is empty')
    if (unit.materials.length >= 2) fail(413, 'file', 'a draft can contain at most two source files', 'UPLOAD_COUNT_LIMIT')
    const saved = { name: `source_${Math.random().toString(16).slice(2, 18)}${suffix}`, size, uploaded_at: now() }
    unit.materials.push(saved)
    return [201, { name: saved.name, size }]
  })
  on('POST', '/teacher/courses/:id/outline', ({ params, body }) => {
    const unit = ownUnit(params.id, teacher())
    const cap = body.topic_cap ?? 4
    if (!Number.isInteger(cap) || cap < 1 || cap > 10) fail(400, 'topic_cap', 'topic cap must be a whole number from 1 to 10', 'INVALID_TOPIC_CAP')
    const splitting = body.splitting_instructions ?? ''
    if (typeof splitting !== 'string' || splitting.length > 1000) fail(400, 'splitting_instructions', 'splitting instructions must be text up to 1000 characters', 'INVALID_SPLITTING_INSTRUCTIONS')
    if (!unit.materials.length) fail(400, 'materials', 'upload at least one file first')
    const n = Math.min(cap, settings.outlineSupports)
    const topics = SAMPLE_OUTLINE_TOPICS.slice(0, n).map((t) => ({ title: t.name, rationale: t.summary }))
    unit.outline = { outline_id: uuid().replace(/-/g, ''), topic_cap: cap, splitting_instructions: splitting.trim(), topics, materials: unit.materials.length }
    return [200, { outline_id: unit.outline.outline_id, topics,
      reason: n < cap ? `The notes supported ${n} topics out of the requested maximum of ${cap}.` : '',
      estimate: { max_clips: n * 9, approx_seconds: n * 90, approx_usd: Math.round(n * 40) / 100 } }]
  })
  on('DELETE', '/teacher/courses/:id/outline', ({ params }) => { ownUnit(params.id, teacher()).outline = null; return [200, { cancelled: true }] })
  on('POST', '/teacher/courses/:id/generate', ({ params, body }) => {
    const u = teacher()
    const unit = ownUnit(params.id, u)
    if (!unit.outline || body.outline_id !== unit.outline.outline_id) fail(409, 'outline_id', 'review and accept the current outline', 'OUTLINE_REQUIRED')
    if (unit.outline.materials !== unit.materials.length) fail(409, 'outline_id', 'uploads changed, prepare a new outline', 'OUTLINE_STALE')
    const n = unit.outline.topics.length
    for (const [kind, unitKey, topicKey] of [['styles', 'unit_style', 'topic_styles'], ['characters', 'unit_character', 'topic_characters']]) {
      const picks = body[topicKey] ?? Array(n).fill(null)
      if (!Array.isArray(picks) || picks.length !== n) fail(400, topicKey, 'send one selection per topic')
      for (const v of [body[unitKey], ...picks].filter((x) => x != null)) {
        const item = catalogIds[kind].find((x) => x.id === v) ?? fail(400, topicKey, 'use a catalog ID')
        if (item.plan === 'premium' && !premiumUser(u)) fail(403, topicKey, 'this choice requires pilot Premium access', 'PREMIUM_REQUIRED')
      }
    }
    if ('topic_backgrounds' in body && (!Array.isArray(body.topic_backgrounds) || body.topic_backgrounds.length !== n
      || body.topic_backgrounds.some((b) => !BACKGROUNDS.some((x) => x.id === b)))) fail(400, 'topic_backgrounds', 'send one background catalog ID per topic')
    const titles = body.topic_titles ?? unit.outline.topics.map((t) => t.title)
    if (!Array.isArray(titles) || titles.length !== n || titles.some((t) => typeof t !== 'string' || !t.trim() || t.trim().length > 120)) {
      fail(400, 'topic_titles', 'send one title of up to 120 characters per topic')
    }
    state.paidCalls += 1
    unit.job = { job_id: uuid(), status: 'running', stage: 'Writing scripts and questions', created_at: now(), labels: titles.map((t) => t.trim()),
      request: clone(body) }
    unit.outline = null
    if (autoFinish === 'immediate') finishGeneration(unit.unit_id)
    else if (autoFinish) setTimeout(() => finishGeneration(unit.unit_id), 2500)
    return [202, jobView(unit.job)]
  })
  on('POST', '/teacher/courses/:id/publish', ({ params, body, headers }) => {
    const unit = ownUnit(params.id, teacher())
    if (!text(body.reviewer)) fail(400, 'reviewer', 'enter the name of the person who reviewed this class')
    if (!body.checks || !['clips', 'questions', 'sources'].every((k) => body.checks[k] === true)) fail(400, 'checks', 'review every clip, question, and source quote before publishing')
    if (!unit.draft) fail(409, 'draft', 'there is no complete draft to publish')
    if (String(headers['If-Match'] ?? '').replace(/"/g, '') !== unit.draft.manifest_hash) fail(409, 'review', 'the draft changed after this review page opened; review it again', 'REVIEW_STALE')
    publish(unit, text(body.reviewer), { checks: body.checks, corrections: text(body.corrections), review_seconds: body.review_seconds ?? null })
    return [200, teacherView(unit)]
  })
  on('POST', '/teacher/courses/:id/reject', ({ params, body, headers }) => {
    const unit = ownUnit(params.id, teacher())
    if (!text(body.reviewer)) fail(400, 'reviewer', 'enter the name of the person who reviewed this class')
    if (!text(body.reason)) fail(400, 'reason', 'say why the draft is rejected')
    if (!unit.draft) fail(409, 'draft', 'there is no complete draft to reject')
    if (String(headers['If-Match'] ?? '').replace(/"/g, '') !== unit.draft.manifest_hash) fail(409, 'review', 'the draft changed after this review page opened; review it again', 'REVIEW_STALE')
    unit.review_events.unshift({ decision: 'rejected', reviewer: text(body.reviewer), reason: text(body.reason), decided_at: now(), checks: {}, corrections: '' })
    unit.draft = null
    unit.job = null
    return [200, teacherView(unit)]
  })

  // Students
  const ownedSet = (id, u) => state.studySets.find((item) => item.study_set_id === id && item.owner_user_id === u.user_id)
    ?? fail(404, 'study_set_id', 'no such study set')
  on('GET', '/student/study-sets', () => {
    const u = student()
    return [200, { study_sets: state.studySets.filter((item) => item.owner_user_id === u.user_id).sort((a, b) => b.updated_at.localeCompare(a.updated_at)) }]
  })
  on('POST', '/student/analytics', ({ body }) => {
    const u = student()
    const allowed = new Set(['sample_opened', 'sample_completed', 'study_set_create_started', 'study_set_created', 'material_upload_completed', 'outline_ready',
      'outline_accepted', 'generation_started', 'generation_ready', 'generation_failed', 'first_question_answered',
      'topic_completed', 'study_set_completed', 'return_session_started', 'content_issue_reported', 'study_set_deleted'])
    if (typeof body.event_name !== 'string' || !allowed.has(body.event_name)) fail(400, 'event_name', 'event name is not allowed', 'INVALID_ANALYTICS_EVENT')
    if (typeof body.event_id !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(body.event_id)) {
      fail(400, 'event_id', 'event ID must be a UUID', 'INVALID_ANALYTICS_EVENT')
    }
    if (body.study_set_id && !state.studySets.some((set) => set.study_set_id === body.study_set_id && set.owner_user_id === u.user_id)) {
      fail(404, 'study_set_id', 'no such study set')
    }
    const duplicate = state.analyticsEvents.some((event) => event.event_id === body.event_id)
    const lastStudy = state.analyticsEvents.filter((event) => event.owner_user_id === u.user_id &&
      ['first_question_answered', 'topic_completed', 'study_set_completed'].includes(event.event_name))
      .sort((a, b) => b.occurred_at.localeCompare(a.occurred_at))[0]
    const days_since_prior = body.event_name === 'return_session_started' && lastStudy
      ? Math.max(0, Math.floor((Date.now() - Date.parse(lastStudy.occurred_at)) / 86400000)) : null
    if (!duplicate) state.analyticsEvents.push({ event_id: body.event_id, owner_user_id: u.user_id,
      event_name: body.event_name, study_set_id: body.study_set_id ?? null, days_since_prior,
      occurred_at: now() })
    return [duplicate ? 200 : 201, { event_id: body.event_id, duplicate }]
  })
  on('POST', '/student/study-sets', ({ body }) => {
    const u = student()
    const title = text(body.title).trim()
    if (!title || title.length > 120) fail(400, 'title', 'title is required and must be at most 120 characters')
    const item = { study_set_id: id('set'), owner_user_id: u.user_id, title, subject: text(body.subject).trim() || null,
      exam_date: body.exam_date ?? null, visibility: 'private', status: 'draft', materials: [], outline: null,
      created_at: now(), updated_at: now() }
    state.studySets.push(item)
    save()
    return [201, item]
  })
  on('GET', '/student/study-sets/:id', ({ params }) => {
    const u = student()
    const item = ownedSet(params.id, u)
    return [200, { ...item, generation_enabled: studentGenerationEnabled,
      privacy_notice: studentGenerationEnabled ? 'Test mode: use synthetic notes only.' : '', quota_remaining: 1,
      outline: item.outline ?? null, job: item.job ?? null }]
  })
  on('PATCH', '/student/study-sets/:id', ({ params, body }) => {
    const u = student()
    const item = ownedSet(params.id, u)
    if ('title' in body) {
      const title = text(body.title).trim()
      if (!title || title.length > 120) fail(400, 'title', 'title is required and must be at most 120 characters')
      item.title = title
    }
    if ('subject' in body) item.subject = body.subject == null ? null : text(body.subject).trim() || null
    if ('exam_date' in body) item.exam_date = body.exam_date
    if ('archived' in body) item.status = body.archived ? 'archived' : 'draft'
    item.updated_at = now()
    save()
    return [200, item]
  })
  on('DELETE', '/student/study-sets/:id', ({ params }) => {
    const u = student()
    ownedSet(params.id, u)
    state.studySets = state.studySets.filter((item) => item.study_set_id !== params.id)
    save()
    return [200, { deleted: true }]
  })
  on('POST', '/student/study-sets/:id/reports', ({ params, body }) => {
    const item = ownedSet(params.id, student())
    if (item.status !== 'ready') fail(409, 'study_set_id', 'only ready study sets can be reported', 'REPORT_NOT_AVAILABLE')
    if (!['incorrect', 'unsafe', 'source_mismatch', 'other'].includes(body.category)) fail(400, 'category', 'choose a report category')
    item.status = 'review_pending'
    item.report = { report_id: id('report'), category: body.category, state: 'pending' }
    return [201, { report_id: item.report.report_id, state: 'pending' }]
  })
  on('GET', '/student/study-sets/:id/materials', ({ params }) => {
    const item = ownedSet(params.id, student())
    return [200, { materials: clone(item.materials), generation_enabled: studentGenerationEnabled,
      privacy_notice: studentGenerationEnabled ? 'Test mode: use synthetic notes only.' : '', quota_remaining: 1 }]
  })
  on('PUT', '/student/study-sets/:id/materials/:filename', ({ params, body, headers }) => {
    const item = ownedSet(params.id, student())
    if (!studentGenerationEnabled) fail(503, 'generation', 'student note processing is not enabled', 'STUDENT_GENERATION_DISABLED')
    if (headers['X-Notes-Rights-Confirmed'] !== 'true') fail(400, 'notes_rights', 'confirm that you have permission', 'NOTES_RIGHTS_REQUIRED')
    const key = headers['Idempotency-Key']
    const prior = item.materials.find((m) => m.idempotency_key === key)
    if (prior) return [201, prior]
    const file = body
    if (!file?.name || !Number.isFinite(file.size)) fail(400, 'file', 'choose a file')
    const material = { material_id: id('material'), filename: params.filename, media_type: file.type || 'text/plain',
      byte_size: file.size, uploaded_at: now(), idempotency_key: key }
    item.materials.push(material)
    return [201, material]
  })
  on('POST', '/student/study-sets/:id/outline', ({ params, body, headers }) => {
    const item = ownedSet(params.id, student())
    if (!studentGenerationEnabled) fail(503, 'generation', 'student note processing is not enabled', 'STUDENT_GENERATION_DISABLED')
    if (!item.materials.length) fail(400, 'materials', 'upload notes first')
    item.outline_requests ??= {}
    if (item.outline_requests[headers['Idempotency-Key']]) return [202, item.outline_requests[headers['Idempotency-Key']]]
    const topics = [{ topic_id: 'topic_a', title: 'Key idea one', rationale: 'From the uploaded notes.' },
      { topic_id: 'topic_b', title: 'Key idea two', rationale: 'From the uploaded notes.' }].slice(0, Math.min(2, body.topic_cap || 4))
    item.outline = { outline_id: id('outline'), topics, estimate: { max_clips: topics.length * 9, approx_seconds: 180, approx_usd: 0.8 } }
    const job = { job_id: id('job'), status: 'outline_ready', stage: 'Outline ready', created_at: now(),
      finished_at: now(), message: 'Your topics are ready to review.', report: { outline: item.outline }, preflight: {} }
    item.job = job
    item.outline_requests[headers['Idempotency-Key']] = job
    return [202, job]
  })
  on('PATCH', '/student/study-sets/:id/outline', ({ params, body }) => {
    const item = ownedSet(params.id, student())
    if (!item.outline || item.outline.outline_id !== body.outline_id) fail(409, 'outline_id', 'review a current outline first', 'OUTLINE_REQUIRED')
    item.outline.topics = body.topics
    return [200, item.outline]
  })
  on('POST', '/student/study-sets/:id/generate', ({ params, body, headers }) => {
    const item = ownedSet(params.id, student())
    if (!studentGenerationEnabled) fail(503, 'generation', 'student generation is not enabled', 'STUDENT_GENERATION_DISABLED')
    const prior = item.job_requests?.[headers['Idempotency-Key']]
    if (prior) return [202, prior]
    if (item.job?.status === 'queued' || item.job?.status === 'running') fail(409, 'job', 'generation already running', 'GENERATION_BUSY')
    if (!item.outline || item.outline.outline_id !== body.outline_id) fail(409, 'outline_id', 'review a current outline first', 'OUTLINE_REQUIRED')
    const job = { job_id: id('job'), status: 'queued', stage: 'Waiting to start', created_at: now(),
      finished_at: null, message: null, report: null, preflight: {} }
    item.job = job
    item.job_requests ??= {}
    item.job_requests[headers['Idempotency-Key']] = job
    item.status = 'processing'
    return [202, job]
  })
  on('GET', '/student/study-jobs/:id', ({ params }) => {
    const u = student()
    const item = state.studySets.find((set) => set.owner_user_id === u.user_id && set.job?.job_id === params.id)
    return item ? [200, item.job] : fail(404, 'job_id', 'no such study job')
  })
  on('POST', '/student/study-jobs/:id/retry', ({ params, headers }) => {
    const u = student()
    const item = state.studySets.find((set) => set.owner_user_id === u.user_id && set.job?.job_id === params.id)
    if (!item) fail(404, 'job_id', 'no such study job')
    if (item.job.status !== 'failed') fail(409, 'job_id', 'only a failed job can be retried', 'RETRY_NOT_ALLOWED')
    item.job_requests ??= {}
    if (item.job_requests[headers['Idempotency-Key']]) return [202, item.job_requests[headers['Idempotency-Key']] ]
    const job = { job_id: id('job'), status: 'queued', stage: 'Waiting to start', created_at: now(), preflight: {} }
    item.job = job
    item.job_requests[headers['Idempotency-Key']] = job
    item.status = 'processing'
    return [202, job]
  })
  const memberUnit = (code, u) => {
    const unit = state.units.find((x) => x.join_code === code)
    if (!unit) fail(404, 'code', 'no class with that code')
    if (unit.archived || u.role !== 'student' || !isMember(unit.class_id, u.user_id)) fail(404, 'course_id', 'no such active unit')
    if (!unit.published) fail(409, 'course', 'this class is not ready yet; ask your teacher to publish it')
    return unit
  }
  on('POST', '/classes/join', ({ body }) => {
    const u = student()
    const cls = joinClass(u.user_id, text(body.join_code))
    return [200, { class_id: cls.class_id, name: cls.name, joined: true }]
  })
  on('GET', '/classes', () => {
    const u = student()
    return [200, { classes: state.members.filter((m) => m.user_id === u.user_id).map((m) => {
      const c = state.classes.find((x) => x.class_id === m.class_id)
      return { class_id: c.class_id, name: c.name, created_at: c.created_at, joined_at: m.joined_at }
    }) }]
  })
  on('GET', '/classes/:id', ({ params }) => {
    const u = student()
    const cls = state.classes.find((c) => c.class_id === params.id && isMember(c.class_id, u.user_id)) ?? fail(404, 'class_id', 'no such class')
    return [200, { class_id: cls.class_id, name: cls.name, units: unitsOf(cls.class_id).filter((x) => x.published && !x.archived).map((x) => ({
      course_id: x.unit_id, title: x.title, unit_order: x.position, player_api_path: `/courses/${x.join_code}`, progress: unitProgress(x, u.user_id) })) }]
  })

  // Player (account sessions)
  const session = (unit, u) => {
    const key = `${u.user_id}:${unit.unit_id}`
    return [key, (state.sessions[key] ??= { session_id: uuid(), created_at: now() })]
  }
  on('GET', '/courses/:code', ({ params }) => {
    const u = signedIn()
    const unit = memberUnit(params.code, u)
    const key = `${u.user_id}:${unit.unit_id}`
    return [200, { title: unit.title, join_code: unit.join_code, version: unit.published.version, version_id: unit.published.version_id,
      objectives: clone(unit.published.objectives), ...(state.updates[key] ? { version_update: clone(state.updates[key]) } : {}) }]
  })
  on('POST', '/courses/:code/sessions', ({ params }) => {
    const u = signedIn()
    const unit = memberUnit(params.code, u)
    const [, s] = session(unit, u)
    return [200, { session_id: s.session_id, course_id: unit.unit_id, version: unit.published.version, version_id: unit.published.version_id, created_at: s.created_at }]
  })
  on('POST', '/courses/:code/progress', ({ params }) => {
    const u = signedIn()
    const unit = memberUnit(params.code, u)
    const [key, s] = session(unit, u)
    return [200, { session_id: s.session_id, version: unit.published.version, version_id: unit.published.version_id,
      answers: [], ...(state.updates[key] ? { version_update: clone(state.updates[key]) } : {}), objectives: clone(state.progress[key] ?? {}) }]
  })
  on('POST', '/courses/:code/attempts', ({ params, body }) => {
    const u = signedIn()
    const unit = memberUnit(params.code, u)
    const [key, s] = session(unit, u)
    if (body.session_id !== s.session_id) fail(401, 'session_token', 'this student session is invalid; rejoin the class')
    if (body.version !== unit.published.version || body.version_id !== unit.published.version_id) {
      fail(409, 'course_version', 'this unit was updated', 'STATE_CONFLICT', { snapshot: { session_id: s.session_id, objective_id: String(body.objective_id ?? ''),
        version: unit.published.version, version_id: unit.published.version_id, ...clone(state.progress[key]?.[body.objective_id] ?? { revision: 0, remediation_state: {} }) } })
    }
    return [200, grade(unit, key, body)]
  })
  on('POST', '/courses/:code/restart', ({ params, body }) => {
    const u = signedIn()
    const unit = memberUnit(params.code, u)
    const [key] = session(unit, u)
    if (!unit.published.objectives.some((o) => o.objective_id === body.objective_id)) fail(400, 'objective_id', 'unknown objective in this class')
    const mine = (state.progress[key] ??= {})
    const revision = (mine[body.objective_id]?.revision ?? 0) + 1
    mine[body.objective_id] = { revision, remediation_state: {} }
    return [200, { objective_id: body.objective_id, revision, remediation_state: {} }]
  })
  on('POST', '/courses/:code/views', ({ params, body }) => {
    const u = signedIn()
    const unit = memberUnit(params.code, u)
    const [key] = session(unit, u)
    if (body.version_id !== unit.published.version_id) fail(409, 'course_version', 'this unit was updated', 'STATE_CONFLICT')
    const views = (state.views[key] ??= [])
    if (!views.includes(body.clip_id)) views.push(body.clip_id)
    return [200, { viewed: true }]
  })

  // Feedback, waitlist, testimonials
  const email = (v) => {
    const e = text(v).toLowerCase()
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e)) fail(400, 'email', 'email must be a valid address')
    return e
  }
  on('POST', '/feedback', ({ body }) => {
    if (!Number.isInteger(body.rating) || body.rating < 1 || body.rating > 5) fail(400, 'rating', 'rating must be a whole number from 1 to 5')
    if (typeof body.text !== 'string' || !body.text.trim() || body.text.length > 2000) fail(400, 'text', 'feedback text is required and must be at most 2000 characters')
    const given = body.email != null ? email(body.email) : null
    state.feedback.unshift({ feedback_id: state.feedback.length + 1, rating: body.rating, text: body.text.trim(),
      email: given ?? current()?.email ?? null, user_id: current()?.user_id ?? null, submitted_at: now() })
    return [201, { accepted: true, feedback_id: state.feedback.length }]
  })
  on('GET', '/feedback/admin', ({ headers, query }) => {
    requireAdmin(headers)
    const rating = query.get('rating') ? Number(query.get('rating')) : null
    const from = query.get('date_from')
    return [200, { feedback: state.feedback.filter((f) => (!rating || f.rating === rating) && (!from || f.submitted_at.slice(0, 10) >= from)) }]
  })
  on('POST', '/waitlist', ({ body }) => {
    const e = email(body.email)
    if (!['teacher', 'student'].includes(body.role)) fail(400, 'role', 'role must be teacher or student')
    if (body.school != null && (typeof body.school !== 'string' || body.school.length > 150)) fail(400, 'school', 'school must be text of at most 150 characters')
    state.waitlist.unshift({ email: e, role: body.role, school: text(body.school) || null, created_at: now() })
    return [201, { accepted: true }]
  })
  on('GET', '/waitlist/admin', ({ headers }) => { requireAdmin(headers); return [200, { waitlist: clone(state.waitlist) }] })
  on('GET', '/admin/student-analytics', ({ headers }) => {
    requireAdmin(headers)
    const events = new Map()
    for (const item of state.analyticsEvents) {
      const row = events.get(item.event_name) ?? { event_name: item.event_name, count: 0, users: new Set() }
      row.count += 1
      row.users.add(item.owner_user_id)
      events.set(item.event_name, row)
    }
    const summary = [...events.values()].map(({ users, ...row }) => ({ ...row, users: users.size }))
    const activated = new Set(state.analyticsEvents.filter((item) => item.event_name === 'first_question_answered').map((item) => item.owner_user_id)).size
    const retained = (days) => new Set(state.analyticsEvents.filter((item) => item.event_name === 'return_session_started' &&
      item.days_since_prior >= 1 && item.days_since_prior <= days).map((item) => item.owner_user_id)).size
    const retained7 = retained(7)
    const retained30 = retained(30)
    return [200, { events: summary, retention: { activated_users: activated, retained_7_day_users: retained7,
      retained_30_day_users: retained30, retained_7_day_rate: activated ? retained7 / activated : null,
      retained_30_day_rate: activated ? retained30 / activated : null }, generation_costs: clone(state.generationCosts) }]
  })
  on('GET', '/testimonials', () => [200, {
    testimonials: state.testimonials.filter((t) => t.permission_date && t.published !== false)
      .map(({ name, role, quote, permission_date }, i) => ({ testimonial_id: i + 1, name, role, quote, permission_date })),
    // Not sent by the backend yet; the testimonials section shows pilot results only when this is present.
    ...(state.pilot_results ? { pilot_results: clone(state.pilot_results) } : {}) }])

  async function handle({ method, path, headers = {}, body }) {
    if (latency) await new Promise((r) => setTimeout(r, latency))
    const [pathname, search = ''] = path.split('?')
    for (const route of routes) {
      if (route.method !== method) continue
      const m = pathname.match(route.re)
      if (!m) continue
      try {
        const isPublic = PUBLIC.has(`${method} ${route.pattern}`)
        if (method !== 'GET' && !isPublic && current() && headers['X-CSRF-Token'] !== state.session.csrf
          && !['/feedback', '/waitlist'].includes(route.pattern)) {
          fail(403, 'csrf_token', 'refresh the page before making this change', 'CSRF_INVALID')
        }
        const [status, data] = route.handler({ params: m.groups ?? {}, body: body ?? {}, headers, query: new URLSearchParams(search) })
        save()
        return { status, data: clone(data) }
      } catch (err) {
        if (!(err instanceof Fail)) throw err
        save()
        return { status: err.status, data: { error: { field: err.field, message: err.message, ...(err.code ? { code: err.code } : {}), ...err.details } } }
      }
    }
    return { status: 404, data: { error: { field: 'path', message: `no endpoint at ${method} ${pathname}` } } }
  }

  return {
    handle, outbox, addUser, addClass, addPublishedUnit, joinClass: (userId, code) => joinClass(userId, code),
    addUnit(classId, title, { materials = [] } = {}) {
      const u = newUnit(classId, title)
      u.materials = materials.map((m) => ({ uploaded_at: now(), ...m }))
      save()
      return u
    },
    finishGeneration, republishUnit,
    // The backend remembers a trusted device with a cookie; here one browser trusts listed users.
    trustDevice(userId) { if (!state.trusted.includes(userId)) state.trusted.push(userId); save() },
    setOutlineSupports(n) { settings.outlineSupports = n },
    signInAs(userId) { const user = state.users.find((u) => u.user_id === userId); startSession(user); save() },
    reset() { state = emptyState(); outbox.length = 0; save() },
    get state() { return state },
  }
}

export const mockTransport = (server) => (req) => server.handle(req)
