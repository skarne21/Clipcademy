// The React app's only door to the network. It speaks Member A's backend as merged on `final-refresh-0`
// (learning/courses.py, learning/accounts.py; summarised in planning/FINAL_REFRESH_API_HANDOFF.md) and hands the
// screens the shapes they were built for, so no screen knows a backend path.
//
// A transport answers ({method, path, headers, body}) with {status, data}. fetchTransport calls the real server;
// mockTransport (mock.js) answers in the browser with the same wire format.
//
// Some things the backend does not store yet are kept in this browser (see `local` below): a unit's topic cap,
// instructions and look before the outline is proposed, the proposed outline itself until it is accepted, uploaded
// files' original names, dismissed update notices, and the admin token.

export class ApiError extends Error {
  constructor(status, { code = null, message, field = null, snapshot = null } = {}) {
    super(message ?? `Request failed (${status})`)
    this.status = status
    this.code = code
    this.field = field
    this.snapshot = snapshot
  }
}

// Accounts work across schools; email ownership is confirmed with a verification link.
export const isValidEmail = (email) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/i.test(String(email ?? '').trim())

export function fetchTransport(fetchImpl = (...args) => fetch(...args)) {
  return async ({ method, path, headers, body }) => {
    const raw = body instanceof Blob
    const res = await fetchImpl(path, {
      method,
      credentials: 'same-origin',
      headers: { ...headers, ...(body !== undefined && !raw ? { 'Content-Type': 'application/json' } : {}),
        ...(raw ? { 'Content-Type': body.type || 'application/octet-stream' } : {}) },
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
    })
    const data = res.status === 204 ? null : await res.json().catch(() => null)
    return { status: res.status, data }
  }
}

const enc = encodeURIComponent
const sentence = (s) => {
  const t = String(s ?? '').trim()
  if (!t) return t
  const c = t[0].toUpperCase() + t.slice(1)
  return /[.!?]$/.test(c) ? c : `${c}.`
}

// Backend errors in the words and fields the screens use.
function screenError(status, raw = {}) {
  const { code = null, field = null, message, snapshot = null } = raw
  let out = { code, field, message: sentence(message), snapshot }
  const m = String(message ?? '').toLowerCase()
  if (code === 'SESSION_REQUIRED') out = { ...out, code: 'SIGNED_OUT', message: 'Please sign in again.' }
  else if (code === 'SIGNIN_FAILED') out = { ...out, code: 'INVALID_CREDENTIALS', field: null, message: 'Email or password is not correct.' }
  else if (code === 'SIGNIN_CODE_INVALID') out = { ...out, code: 'CODE_INVALID', field: 'code', message: 'That code isn’t right, or it expired. Sign in again for a new one.' }
  else if (code === 'TOKEN_INVALID' || code === 'RESET_INVALID') out = { ...out, field: m.includes('password is too short') ? null : out.field, message: 'This link has expired or was already used.' }
  else if (code === 'CSRF_INVALID') out = { ...out, code: 'CSRF', message: 'Your session expired. Reload the page.' }
  else if (code === 'INVALID_ACCOUNT') {
    const f = m.includes('email') ? 'email' : m.includes('password') ? 'password' : m.includes('display name') ? 'display_name' : m.includes('age') ? 'age' : m.includes('role') ? 'role' : null
    const words = { email: 'Enter a valid email address.', password: 'Use at least 10 characters.', display_name: 'Enter your name (up to 100 characters).', age: 'You must be at least 18 to create an account.', role: 'Choose teacher or student.' }
    out = { ...out, field: f, message: words[f] ?? out.message }
  } else if (code === 'STATE_CONFLICT' && field === 'course_version') out = { ...out, code: 'VERSION_CHANGED', snapshot: null }
  else if (code === 'PREMIUM_REQUIRED') out = { ...out, code: 'PLAN_REQUIRED', message: 'That choice is part of Premium.' }
  else if (field === 'join_code' && status === 404) out = { ...out, field: 'code', message: 'No class has that code. Check it with your teacher.' }
  else if (field === 'role' && status === 403) out = { ...out, code: 'FORBIDDEN' }
  else if (code === 'INVALID_TOPIC_CAP') out = { ...out, message: 'Choose from 1 to 10 topics.' }
  else if (out.field === 'materials' && m.includes('upload')) out = { ...out, field: null, message: 'Upload your notes first.' }
  return new ApiError(status, out)
}

// Small per-browser store for what the backend doesn't keep (see the header). Falls back to memory.
function makeLocal() {
  const mem = new Map()
  const read = (k) => {
    try { const v = localStorage.getItem(k); if (v != null) return JSON.parse(v) } catch { /* private window */ }
    return mem.has(k) ? mem.get(k) : null
  }
  const write = (k, v) => {
    mem.set(k, v)
    try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)) } catch { /* private window */ }
  }
  return { read, write }
}

export const DEFAULT_SETTINGS = { topic_cap: 4, split_instructions: '', style: 'stick_figure', character: 'nerd', background: 'meadow' }

// Words the backend's catalog doesn't carry. Unknown IDs just have no description.
const DESCRIPTIONS = {
  nerd: 'Over-excited about details. “Okay but here’s the cool part…”',
  strict_teacher: 'Precise and measured. Asks you to recall the exact detail.',
  chill_brother: 'Relaxed and encouraging. Plain speech, no jargon.',
  jock: 'High energy, like a coach’s pep talk.',
  caring_uncle: 'Steady and direct, then encouraging.',
  commentator: 'Play-by-play, step by step.',
  storyteller: 'A calm little story that sticks to the facts.',
  trailer: 'Dramatic pauses and a big reveal.',
  detective: 'Lays out the clues in order, then concludes.',
}

export function createApi(transport) {
  let csrf = null
  let me = null // the signed-in user, as the screens see it
  const listeners = new Set()
  const local = makeLocal()
  const players = new Map() // unit (course) id → { path, class_id, session_id, version_id }

  async function request(method, path, { body, ifMatch, admin, extraHeaders } = {}) {
    const headers = {}
    if (method !== 'GET' && csrf) headers['X-CSRF-Token'] = csrf
    if (ifMatch) headers['If-Match'] = ifMatch
    if (admin) headers['X-Admin-Token'] = local.read('clipcademy-admin-token') ?? ''
    Object.assign(headers, extraHeaders ?? {})
    let res
    try {
      res = await transport({ method, path, headers, body })
    } catch {
      throw new ApiError(0, { code: 'NETWORK', message: 'Couldn’t reach ClipCademy. Check your connection and try again.' })
    }
    if (res.status >= 400) {
      const error = screenError(res.status, res.data?.error ?? {})
      // Only a lost session signs the app out; a wrong password must not.
      if (res.status === 401 && error.code === 'SIGNED_OUT') { me = null; listeners.forEach((fn) => fn(error)) }
      throw error
    }
    if (res.data?.csrf_token) csrf = res.data.csrf_token
    return res.data ?? null
  }
  const get = (path, opts) => request('GET', path, opts)
  const post = (path, body = {}, opts) => request('POST', path, { body, ...opts })
  const patch = (path, body) => request('PATCH', path, { body })
  const del = (path, body) => request('DELETE', path, { body })
  const analyticsId = () => globalThis.crypto?.randomUUID?.() ??
    `00000000-0000-4000-8000-${Array.from({ length: 12 }, () => Math.floor(Math.random() * 16).toString(16)).join('')}`

  // ---------- accounts ----------
  const toursKey = (uid) => `clipcademy-tours-${uid}`
  async function account(view) {
    const u = view.user
    const plan = await get('/plans/me').then((p) => p.tier).catch(() => 'free')
    const tours = [...new Set([...(u.tours_seen ?? []), ...(local.read(toursKey(u.user_id)) ?? [])])]
    me = { user_id: u.user_id, email: u.email, display_name: u.display_name, role: u.role, plan, is_admin: false, tours_seen: tours,
      profile_complete: u.profile_complete !== false, needs_age_confirmation: u.needs_age_confirmation === true }
    return { user: me }
  }
  const signedOut = () => { csrf = null; me = null; players.clear() }

  // ---------- teacher units ----------
  const unitKey = (id, what) => `clipcademy-unit-${id}-${what}`
  const settingsOf = (id) => ({ ...DEFAULT_SETTINGS, ...(local.read(unitKey(id, 'settings')) ?? {}) })
  function unitStatus(course, materials, job, draft, review) {
    if (draft) return 'in_review'
    if (job && ['queued', 'running'].includes(job.status)) return 'generating'
    if (local.read(unitKey(course.course_id, 'outline'))) return 'outline_ready'
    if (review?.decision === 'approved') return 'published'
    if (job?.status === 'failed') return 'failed'
    return materials.length ? 'draft' : 'empty'
  }
  const count = (x) => (Array.isArray(x) ? x.length : Number(x) || 0)

  async function teacherClass(classId) {
    const [{ classes }, { units }, { members }] = await Promise.all([
      get('/teacher/classes'), get(`/teacher/classes/${enc(classId)}/units`), get(`/teacher/classes/${enc(classId)}/members`)])
    const cls = classes.find((c) => c.class_id === classId)
    if (!cls) throw new ApiError(404, { code: 'NOT_FOUND', message: 'Class not found.' })
    return {
      class: { class_id: cls.class_id, name: cls.name, role: 'teacher', join_code: cls.join_code,
        unit_count: units.filter((u) => !u.archived_at).length, student_count: members.length },
      units: units.map((u, i) => ({ unit_id: u.course_id, class_id: u.class_id, title: u.title, position: u.unit_order ?? i,
        archived: !!u.archived_at, status: u.approved ? 'published' : 'draft' })),
      roster: members.map((m) => ({ user_id: m.user_id, display_name: m.display_name, joined_at: m.joined_at })),
    }
  }

  // ---------- students ----------
  const progressOf = (p, total) => {
    const done = p?.objectives_complete ?? 0
    const due = p?.objectives_need_review ?? 0
    return { done, total, due, status: total && done >= total ? 'complete' : due ? 'needs_review' : p?.started ? 'in_progress' : 'not_started' }
  }
  async function objectiveTotal(unit) {
    if (unit.progress?.objectives_total != null) return unit.progress.objectives_total
    const course = await get(unit.player_api_path).catch(() => null)
    return course?.objectives?.length ?? 0
  }
  async function studentClass(classId) {
    const cls = await get(`/classes/${enc(classId)}`)
    const units = await Promise.all(cls.units.map(async (u, i) => {
      players.set(u.course_id, { ...(players.get(u.course_id) ?? {}), path: u.player_api_path, class_id: cls.class_id })
      return { unit_id: u.course_id, class_id: cls.class_id, title: u.title, position: u.unit_order ?? i, archived: false,
        status: 'published', progress: progressOf(u.progress, await objectiveTotal(u)) }
    }))
    return { class: { class_id: cls.class_id, name: cls.name, role: 'student', teacher_name: cls.teacher_name ?? '', unit_count: units.length }, units }
  }
  async function playerFor(unitId) {
    if (players.get(unitId)?.path) return players.get(unitId)
    const { classes } = await get('/classes')
    for (const c of classes) {
      await studentClass(c.class_id)
      if (players.get(unitId)?.path) return players.get(unitId)
    }
    const { study_sets: sets = [] } = await get('/student/study-sets')
    for (const set of sets) {
      if (set.status === 'ready') players.set(set.study_set_id, {
        path: `/student/study-sets/${enc(set.study_set_id)}/course`, class_id: null,
      })
      if (set.study_set_id === unitId && players.get(unitId)?.path) return players.get(unitId)
    }
    throw new ApiError(404, { code: 'NOT_FOUND', message: 'Unit not found.' })
  }
  const updateOut = (u) => u && ({ version: u.version ?? null, previous_version: u.previous_version,
    added_clips: u.new_clips ?? 0, added_questions: u.new_questions ?? 0, changed_questions: u.changed_questions ?? 0,
    removed_questions: u.removed_questions ?? 0 })

  return {
    setCsrf: (token) => { csrf = token },
    onSignedOut: (fn) => { listeners.add(fn); return () => listeners.delete(fn) },

    // Accounts (US-62 to US-66)
    signUp: ({ email, password, display_name, role, age }) => post('/accounts', { email, password, display_name, role, age }),
    // The backend confirms the address but does not sign in; the screen then asks the person to sign in.
    verifyEmail: (token) => post('/accounts/verify', { token }),
    resendVerification: (email) => post('/accounts/verify/resend', { email }),
    async signIn({ email, password }) {
      const res = await post('/accounts/session', { email, password })
      if (res?.verification_required) return { status: 'code_required', challenge_id: email }
      return account(res)
    },
    signInCode: async ({ challenge_id, code }) =>
      account(await post('/accounts/session/verify', { email: challenge_id, code: String(code).trim(), remember_device: true })),
    forgotPassword: ({ email }) => post('/accounts/password-reset', { email }),
    resetPassword: ({ token, password }) => post('/accounts/password-reset/confirm', { token, password }),
    me: async () => account(await get('/accounts/me')),
    async updateProfile(profile) { return account(await request('PUT', '/accounts/profile', { body: profile })) },
    signOut: async () => { await del('/accounts/session').catch(() => {}); signedOut() },
    deleteAccount: async () => { await del('/accounts/me'); signedOut() },
    // Remembered on the server when it supports it, and always in this browser.
    async markTourSeen(tour) {
      if (me) local.write(toursKey(me.user_id), [...new Set([...(local.read(toursKey(me.user_id)) ?? []), tour])])
      await post('/accounts/me/tours', { tour }).catch(() => null)
      if (me && !me.tours_seen.includes(tour)) me = { ...me, tours_seen: [...me.tours_seen, tour] }
      return { user: me }
    },

    // Classes and units (US-67 to US-70)
    async classes() {
      if (me?.role === 'teacher') {
        const { classes } = await get('/teacher/classes')
        return { classes: await Promise.all(classes.map(async (c) => {
          const [{ units }, { members }] = await Promise.all([get(`/teacher/classes/${enc(c.class_id)}/units`), get(`/teacher/classes/${enc(c.class_id)}/members`)])
          return { class_id: c.class_id, name: c.name, role: 'teacher', join_code: c.join_code,
            unit_count: units.filter((u) => !u.archived_at).length, student_count: members.length }
        })) }
      }
      const { classes } = await get('/classes')
      return { classes: await Promise.all(classes.map(async (c) => {
        const view = await studentClass(c.class_id).catch(() => null)
        return { class_id: c.class_id, name: c.name, role: 'student', teacher_name: view?.class.teacher_name ?? '', unit_count: view?.units.length ?? 0 }
      })) }
    },
    async studySets() {
      const response = await get('/student/study-sets')
      for (const set of response.study_sets ?? []) if (set.status === 'ready') {
        players.set(set.study_set_id, { path: `/student/study-sets/${enc(set.study_set_id)}/course`, class_id: null })
      }
      return response
    },
    createStudySet: (body) => post('/student/study-sets', body),
    async studySet(id) {
      const set = await get(`/student/study-sets/${enc(id)}`)
      if (set.status === 'ready') players.set(id, { path: `/student/study-sets/${enc(id)}/course`, class_id: null })
      return set
    },
    updateStudySet: (id, body) => patch(`/student/study-sets/${enc(id)}`, body),
    deleteStudySet: (id) => del(`/student/study-sets/${enc(id)}`),
    uploadStudyMaterial: (id, file, idempotencyKey) => request('PUT',
      `/student/study-sets/${enc(id)}/materials/${enc(file.name)}`, {
        body: file, extraHeaders: { 'X-Notes-Rights-Confirmed': 'true', 'Idempotency-Key': idempotencyKey },
      }),
    proposeStudyOutline: (id, body, idempotencyKey) => request('POST',
      `/student/study-sets/${enc(id)}/outline`, { body, extraHeaders: { 'Idempotency-Key': idempotencyKey } }),
    editStudyOutline: (id, body) => patch(`/student/study-sets/${enc(id)}/outline`, body),
    generateStudySet: (id, body, idempotencyKey) => request('POST',
      `/student/study-sets/${enc(id)}/generate`, { body, extraHeaders: { 'Idempotency-Key': idempotencyKey } }),
    studyJob: (id) => get(`/student/study-jobs/${enc(id)}`),
    retryStudyJob: (id, idempotencyKey) => request('POST', `/student/study-jobs/${enc(id)}/retry`, {
      body: {}, extraHeaders: { 'Idempotency-Key': idempotencyKey },
    }),
    reportStudySet: (id, body) => post(`/student/study-sets/${enc(id)}/reports`, body),
    trackStudyEvent(event_name, study_set_id = null) {
      return post('/student/analytics', { event_id: analyticsId(), event_name, study_set_id }).catch(() => null)
    },
    createClass: async ({ name }) => {
      const c = await post('/teacher/classes', { name })
      return { class: { class_id: c.class_id, name: c.name, role: 'teacher', join_code: c.join_code, unit_count: 0, student_count: 0 } }
    },
    classView: (id) => (me?.role === 'teacher' ? teacherClass(id) : studentClass(id)),
    renameClass: (id, name) => patch(`/teacher/classes/${enc(id)}`, { name }),
    newClassCode: async (id) => ({ join_code: (await post(`/teacher/classes/${enc(id)}/join-code`)).join_code }),
    removeStudent: (id, userId) => del(`/teacher/classes/${enc(id)}/members/${enc(userId)}`),
    joinClass: async ({ code }) => {
      const c = await post('/classes/join', { join_code: String(code).trim().toUpperCase() })
      return { class: { class_id: c.class_id, name: c.name, role: 'student' } }
    },
    async classProgress(id) {
      const p = await get(`/teacher/classes/${enc(id)}/progress`)
      // The report has no topic count per unit, so it comes from each unit's published topics.
      const totals = Object.fromEntries(await Promise.all(p.units.map(async (u) =>
        [u.course_id, (await get(`/teacher/courses/${enc(u.course_id)}`).catch(() => null))?.topics?.length ?? 0])))
      return {
        units: p.units.map((u) => ({ unit_id: u.course_id, title: u.title })),
        students: p.students.map((s) => ({ user_id: s.user_id, display_name: s.display_name,
          units: Object.fromEntries(Object.entries(s.units).map(([uid, x]) => [uid, progressOf(x, x.objectives_total ?? totals[uid] ?? 0)])) })),
      }
    },
    createUnit: async (classId, { title }) => {
      const u = await post(`/teacher/classes/${enc(classId)}/units`, { title })
      return { unit: { unit_id: u.course_id, class_id: classId, title: u.title, archived: false, status: 'empty' } }
    },
    // Only a rename or archiving is possible on the backend; it can't un-archive.
    async updateUnit(classId, unitId, body) {
      if (body.archived) await del(`/teacher/classes/${enc(classId)}/units/${enc(unitId)}`)
      if (body.title !== undefined) await patch(`/teacher/classes/${enc(classId)}/units/${enc(unitId)}`, { title: body.title })
      return { unit: { unit_id: unitId } }
    },
    reorderUnits: (classId, unitIds) => post(`/teacher/classes/${enc(classId)}/units/reorder`, { unit_ids: unitIds }),

    // Teacher unit flow (US-72 to US-76)
    async teacherUnit(unitId) {
      const t = await get(`/teacher/courses/${enc(unitId)}`)
      const names = local.read(unitKey(unitId, 'files')) ?? {}
      const materials = t.materials.map((m) => ({ name: names[m.name] ?? m.name, size: m.size }))
      const status = unitStatus(t.course, t.materials, t.job, t.draft, t.review)
      const approved = (t.review_events ?? []).filter((e) => e.decision === 'approved')
      const draft = t.draft && {
        manifest_hash: t.draft.manifest_hash, created_at: t.draft.created_at,
        clips: t.draft.clips.map((c) => ({ ...c, source_refs: c.source_refs ?? [] })),
        questions: t.draft.questions.map((q) => ({ ...q, source_refs: q.source_refs ?? [] })),
        completeness: Object.values(t.draft.completeness ?? {}).map((r) => ({ ...r,
          followup_clips: count(r.followup_clips), misconceptions: count(r.misconceptions), problems: r.problems ?? [] })),
      }
      return {
        unit: { unit_id: unitId, class_id: t.course.class_id, title: t.course.title, status },
        materials, settings: settingsOf(unitId), outline: local.read(unitKey(unitId, 'outline')),
        job: t.job && { status: t.job.status === 'done' ? 'done' : t.job.status, stage: t.job.stage, message: t.job.message },
        draft,
        published: approved.length ? { version: approved[0].version, objectives: (t.topics ?? []).map((o) => ({ objective_id: o.objective_id, label: o.label })) } : null,
        review_events: t.review_events ?? [],
      }
    },
    async uploadMaterial(unitId, file) {
      const saved = await request('PUT', `/teacher/courses/${enc(unitId)}/materials/${enc(file.name)}`, { body: file })
      local.write(unitKey(unitId, 'files'), { ...(local.read(unitKey(unitId, 'files')) ?? {}), [saved.name]: file.name })
      return saved
    },
    async saveSettings(unitId, body) {
      const next = { ...settingsOf(unitId), ...body }
      if (!Number.isInteger(next.topic_cap) || next.topic_cap < 1 || next.topic_cap > 10) throw new ApiError(400, { code: 'INVALID', field: 'topic_cap', message: 'Choose from 1 to 10 topics.' })
      if (typeof next.split_instructions !== 'string' || next.split_instructions.length > 1000) throw new ApiError(400, { code: 'INVALID', field: 'split_instructions', message: 'Keep instructions under 1,000 characters.' })
      local.write(unitKey(unitId, 'settings'), next)
      return { settings: next }
    },
    // The backend answers with the outline straight away (it only calls the text model).
    async startOutline(unitId) {
      const s = settingsOf(unitId)
      const o = await post(`/teacher/courses/${enc(unitId)}/outline`, { topic_cap: s.topic_cap, splitting_instructions: s.split_instructions })
      const outline = { status: 'ready', outline_id: o.outline_id, requested_cap: s.topic_cap, reason: o.reason || null, estimate: o.estimate,
        topics: o.topics.map((t, i) => ({ topic_id: `t${i + 1}`, name: t.title, summary: t.rationale, style: null, character: null, background: null })) }
      local.write(unitKey(unitId, 'outline'), outline)
      return { outline }
    },
    async editOutline(unitId, topics) {
      const outline = local.read(unitKey(unitId, 'outline'))
      if (!outline) throw new ApiError(409, { code: 'OUTLINE_NOT_READY', message: 'The outline isn’t ready yet. Propose topics again.' })
      const byId = new Map(topics.map((t) => [t.topic_id, t]))
      outline.topics = outline.topics.map((t) => ({ ...t, ...(byId.get(t.topic_id) ?? {}) }))
      local.write(unitKey(unitId, 'outline'), outline)
      return { outline }
    },
    async acceptOutline(unitId) {
      const outline = local.read(unitKey(unitId, 'outline'))
      if (!outline) throw new ApiError(409, { code: 'OUTLINE_NOT_READY', message: 'The outline isn’t ready yet. Propose topics again.' })
      const s = settingsOf(unitId)
      const job = await post(`/teacher/courses/${enc(unitId)}/generate`, {
        outline_id: outline.outline_id,
        topic_titles: outline.topics.map((t) => t.name),
        unit_style: s.style, unit_character: s.character,
        topic_styles: outline.topics.map((t) => t.style ?? null),
        topic_characters: outline.topics.map((t) => t.character ?? null),
        topic_backgrounds: outline.topics.map((t) => t.background ?? s.background),
      }).catch((err) => {
        if (['OUTLINE_REQUIRED', 'OUTLINE_STALE'].includes(err.code)) local.write(unitKey(unitId, 'outline'), null)
        throw err
      })
      local.write(unitKey(unitId, 'outline'), null)
      return { job }
    },
    async cancelOutline(unitId) {
      await del(`/teacher/courses/${enc(unitId)}/outline`)
      local.write(unitKey(unitId, 'outline'), null)
      return { outline: null }
    },
    publishUnit: (unitId, hash, body) => post(`/teacher/courses/${enc(unitId)}/publish`, body, { ifMatch: hash }),
    rejectUnit: (unitId, hash, body) => post(`/teacher/courses/${enc(unitId)}/reject`, body, { ifMatch: hash }),
    async catalog() {
      const p = await get('/plans')
      const plan = me?.plan ?? 'free'
      const item = (x, tier = x.tier ?? 'free') => ({ id: x.id, name: x.label, plan: tier, available: tier === 'free' || plan === 'premium', description: DESCRIPTIONS[x.id] ?? '' })
      return { plan, styles: p.styles.map((x) => item(x)), characters: p.characters.map((x) => item(x)), backgrounds: p.backgrounds.map((x) => item(x, 'free')) }
    },

    // Student player (US-69, US-71)
    async playUnit(unitId) {
      const p = await playerFor(unitId)
      await post(`${p.path}/sessions`)
      const [course, progress] = await Promise.all([get(p.path), post(`${p.path}/progress`)])
      players.set(unitId, { ...p, session_id: progress.session_id, version_id: progress.version_id })
      const update = progress.version_update ?? course.version_update
      const seen = local.read(`clipcademy-update-seen-${unitId}`)
      return { unit_id: unitId, class_id: p.class_id, title: course.title, version: progress.version ?? course.version,
        version_id: progress.version_id ?? course.version_id, objectives: course.objectives, progress: progress.objectives ?? {},
        update: update && seen !== (progress.version_id ?? course.version_id) ? updateOut(update) : null }
    },
    async sendAttempt(unitId, body) {
      const p = await playerFor(unitId)
      const { remediation_state, ...rest } = body // eslint-disable-line no-unused-vars -- the server holds grading state
      return post(`${p.path}/attempts`, { ...rest, session_id: p.session_id })
    },
    restartTopic: async (unitId, objectiveId) => post(`${(await playerFor(unitId)).path}/restart`, { objective_id: objectiveId }),
    unitProgress: async (unitId) => post(`${(await playerFor(unitId)).path}/progress`),
    markClipViewed: async (unitId, clipId) => {
      const p = await playerFor(unitId)
      return post(`${p.path}/views`, { version_id: p.version_id, clip_id: clipId }).catch(() => null)
    },
    // The backend has no "seen" endpoint; this browser remembers which version's notice was dismissed.
    markUpdateSeen: async (unitId) => {
      local.write(`clipcademy-update-seen-${unitId}`, players.get(unitId)?.version_id ?? true)
      return { update: null }
    },

    // Feedback, waitlist, testimonials (US-79, US-80, US-82). Admin lists use the admin token.
    sendFeedback: ({ rating, text, email }) => post('/feedback', { rating, text, ...(email ? { email } : {}) }),
    setAdminToken: (token) => local.write('clipcademy-admin-token', token || null),
    hasAdminToken: () => !!local.read('clipcademy-admin-token'),
    adminFeedback: async ({ rating, since } = {}) => {
      const qs = new URLSearchParams(Object.entries({ rating, date_from: since }).filter(([, v]) => v))
      const { feedback } = await get(`/feedback/admin${qs.size ? `?${qs}` : ''}`, { admin: true })
      return { items: feedback.map((f) => ({ ...f, created_at: f.created_at ?? f.submitted_at })) }
    },
    joinWaitlist: (body) => post('/waitlist', body),
    adminWaitlist: async () => ({ items: (await get('/waitlist/admin', { admin: true })).waitlist }),
    adminStudentAnalytics: () => get('/admin/student-analytics', { admin: true }),
    testimonials: async () => {
      const t = await get('/testimonials')
      return { testimonials: t.testimonials.map(({ quote, name, role }) => ({ quote, name, role })), pilot_results: t.pilot_results ?? null }
    },
  }
}
