// The API client against Member A's backend contract (learning/courses.py and learning/accounts.py on
// final-refresh-0; planning/FINAL_REFRESH_API_HANDOFF.md). The mock server speaks the same wire format, so these pin
// both the paths and bodies the client sends and the shapes it hands the screens.
import { describe, expect, it, vi } from 'vitest'
import { ApiError, createApi, fetchTransport, isValidEmail } from '../api/client.js'
import { createMockServer, mockTransport } from '../api/mock.js'

// The client on a mock server, recording every request it sends.
const fresh = (opts) => {
  const server = createMockServer({ persist: false, latency: 0, ...opts })
  const sent = []
  const api = createApi((req) => { sent.push(req); return mockTransport(server)(req) })
  return { server, api, sent, paths: () => sent.map((r) => `${r.method} ${r.path}`) }
}

async function verifiedTeacher(server, api, email = 'pat@virginia.edu') {
  await api.signUp({ email, password: 'correct horse', display_name: 'Pat', role: 'teacher', age: 18 })
  await api.verifyEmail(server.outbox.at(-1).token)
  server.trustDevice(server.state.users.find((u) => u.email === email).user_id)
  return api.signIn({ email, password: 'correct horse' })
}

async function asStudent(server, api, code) {
  const s = server.addUser({ email: `s${server.state.users.length}@virginia.edu`, display_name: 'S', role: 'student' })
  server.trustDevice(s.user_id)
  await api.signIn({ email: s.email, password: 'correct horse' })
  if (code) await api.joinClass({ code })
  return s
}

describe('isValidEmail', () => {
  it.each([
    ['pat@virginia.edu', true],
    ['Pat@Example.EDU', true],
    [' person@gmail.com ', true],
    ['x@virginia.edu.evil.com', true],
    ['virginia.edu@gmail.com', true],
    ['pat@cs.virginia.edu', true],
    ['@virginia.edu', false],
    ['pat@virginia_edu', false],
    ['not-an-email', false],
  ])('%s -> %s', (email, ok) => expect(isValidEmail(email)).toBe(ok))
})

describe('fetch transport', () => {
  it('sends JSON with the CSRF token on mutations and turns the backend’s error body into ApiError', async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify({ error: { field: 'name', message: 'class name must contain 1 to 120 characters' } }), { status: 400 }))
    const api = createApi(fetchTransport(fetch))
    api.setCsrf('tok')
    const err = await api.createClass({ name: 'X' }).catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 400, field: 'name', message: 'Class name must contain 1 to 120 characters.' })
    const [path, init] = fetch.mock.calls[0]
    expect(path).toBe('/teacher/classes')
    expect(init.method).toBe('POST')
    expect(init.credentials).toBe('same-origin')
    expect(init.headers['X-CSRF-Token']).toBe('tok')
    expect(init.headers['Content-Type']).toBe('application/json')
  })

  it('does not send the CSRF token on GET, and maps a missing session to SIGNED_OUT', async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify({ error: { field: 'session', message: 'sign in to continue', code: 'SESSION_REQUIRED' } }), { status: 401 }))
    const api = createApi(fetchTransport(fetch))
    api.setCsrf('tok')
    const signedOut = vi.fn()
    api.onSignedOut(signedOut)
    await expect(api.me()).rejects.toMatchObject({ status: 401, code: 'SIGNED_OUT' })
    expect(fetch.mock.calls[0][0]).toBe('/accounts/me')
    expect(fetch.mock.calls[0][1].headers['X-CSRF-Token']).toBeUndefined()
    expect(signedOut).toHaveBeenCalledOnce()
  })

  it('sends If-Match on review decisions', async () => {
    const fetch = vi.fn(async () => new Response('{}', { status: 200 }))
    const api = createApi(fetchTransport(fetch))
    await api.publishUnit('u1', 'hash1', { reviewer: 'P' })
    expect(fetch.mock.calls[0][0]).toBe('/teacher/courses/u1/publish')
    expect(fetch.mock.calls[0][1].headers['If-Match']).toBe('hash1')
  })
})

describe('accounts (US-62 to US-66)', () => {
  it('rejects malformed emails, underage signup, and short passwords on the right field', async () => {
    const { api, paths } = fresh()
    await expect(api.signUp({ email: 'not-an-email', password: 'correct horse', display_name: 'X', role: 'student', age: 18 }))
      .rejects.toMatchObject({ status: 400, field: 'email', message: 'Enter a valid email address.' })
    await expect(api.signUp({ email: 'a@example.edu', password: 'correct horse', display_name: 'A', role: 'student', age: 17 }))
      .rejects.toMatchObject({ status: 400, field: 'age', message: 'You must be at least 18 to create an account.' })
    await expect(api.signUp({ email: 'a@example.edu', password: 'short', display_name: 'A', role: 'student', age: 18 }))
      .rejects.toMatchObject({ field: 'password', message: 'Use at least 10 characters.' })
    expect(paths()).toEqual(['POST /accounts', 'POST /accounts', 'POST /accounts'])
  })

  it('answers sign-up the same way for a new and an existing email, and emails one verification link', async () => {
    const { server, api } = fresh()
    const first = await api.signUp({ email: 'a@example.edu', password: 'correct horse', display_name: 'A', role: 'student', age: 18 })
    const again = await api.signUp({ email: 'a@example.edu', password: 'another one!', display_name: 'A', role: 'student', age: 18 })
    expect(first).toEqual({ accepted: true })
    expect(again).toEqual(first)
    expect(server.outbox.filter((m) => m.purpose === 'verify')).toHaveLength(1)
  })

  it('blocks sign-in until the email is verified; the link confirms it, again if reopened, and does not sign in', async () => {
    const { server, api } = fresh()
    await api.signUp({ email: 'a@example.edu', password: 'correct horse', display_name: 'A', role: 'student', age: 18 })
    await expect(api.signIn({ email: 'a@example.edu', password: 'correct horse' })).rejects.toMatchObject({ status: 401, code: 'INVALID_CREDENTIALS' })
    const { token } = server.outbox.at(-1)
    await expect(api.verifyEmail(token)).resolves.toEqual({ verified: true })
    await expect(api.me()).rejects.toMatchObject({ status: 401 })
    // A mail scanner may open the link first; the person's own click still confirms.
    await expect(api.verifyEmail(token)).resolves.toEqual({ verified: true })
    await expect(api.verifyEmail('bogus')).rejects.toMatchObject({ code: 'TOKEN_INVALID', message: 'This link has expired or was already used.' })
  })

  it('asks for an emailed code on a new device and remembers the device afterwards', async () => {
    const { server, api, paths } = fresh()
    await api.signUp({ email: 'pat@virginia.edu', password: 'correct horse', display_name: 'Pat', role: 'teacher', age: 18 })
    await api.verifyEmail(server.outbox.at(-1).token)
    const first = await api.signIn({ email: 'pat@virginia.edu', password: 'correct horse' })
    expect(first).toEqual({ status: 'code_required', challenge_id: 'pat@virginia.edu' })
    await expect(api.signInCode({ challenge_id: first.challenge_id, code: '000000' })).rejects.toMatchObject({ code: 'CODE_INVALID', field: 'code' })
    const { token: code } = server.outbox.at(-1)
    const done = await api.signInCode({ challenge_id: first.challenge_id, code })
    expect(done.user).toMatchObject({ email: 'pat@virginia.edu', role: 'teacher', plan: 'free', tours_seen: [] })
    expect(paths()).toContain('POST /accounts/session/verify')
    expect(server.state.trusted).toHaveLength(1)
    await api.signOut()
    const second = await api.signIn({ email: 'pat@virginia.edu', password: 'correct horse' })
    expect(second.user.email).toBe('pat@virginia.edu')
  })

  it('gives the same error for a wrong password and an unknown email', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const a = await api.signIn({ email: 'pat@virginia.edu', password: 'wrong password' }).catch((e) => e)
    const b = await api.signIn({ email: 'nobody@virginia.edu', password: 'wrong password' }).catch((e) => e)
    expect(a).toMatchObject({ status: 401, code: 'INVALID_CREDENTIALS' })
    expect(b.message).toBe(a.message)
  })

  it('resets a password with a single-use link and ends existing sessions', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    await expect(api.forgotPassword({ email: 'pat@virginia.edu' })).resolves.toEqual({ accepted: true })
    await expect(api.forgotPassword({ email: 'nobody@virginia.edu' })).resolves.toEqual({ accepted: true })
    const { token } = server.outbox.at(-1)
    await api.resetPassword({ token, password: 'brand new pass' })
    await expect(api.me()).rejects.toMatchObject({ status: 401 })
    await expect(api.resetPassword({ token, password: 'another new pass' })).rejects.toMatchObject({ code: 'RESET_INVALID' })
  })

  it('refuses mutations without the CSRF token', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    api.setCsrf(null)
    await expect(api.createClass({ name: 'X' })).rejects.toMatchObject({ status: 403, code: 'CSRF' })
  })

  it('deletes the account and signs out', async () => {
    const { server, api, paths } = fresh()
    await verifiedTeacher(server, api)
    await api.deleteAccount()
    expect(paths()).toContain('DELETE /accounts/me')
    await expect(api.me()).rejects.toMatchObject({ status: 401 })
    expect(server.state.users).toHaveLength(0)
  })

  it('remembers a seen walkthrough in this browser, since the backend has no field for it', async () => {
    const { server, api } = fresh()
    const { user } = await verifiedTeacher(server, api)
    expect(user.tours_seen).toEqual([])
    await api.markTourSeen('teacher')
    expect((await api.me()).user.tours_seen).toEqual(['teacher'])
  })
})

describe('classes and units (US-67 to US-70)', () => {
  it('creates a class, joins it as a student by code, and keeps the code out of the student view', async () => {
    const { server, api, paths } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'BIOL 2100' })
    expect(cls.join_code).toMatch(/^[A-Z0-9]{6}$/)
    await asStudent(server, api)
    await expect(api.joinClass({ code: 'ZZZZZZ' })).rejects.toMatchObject({ status: 404, field: 'code', message: 'No class has that code. Check it with your teacher.' })
    const joined = await api.joinClass({ code: cls.join_code.toLowerCase() })
    expect(joined.class).not.toHaveProperty('join_code')
    const { classes } = await api.classes()
    expect(classes).toHaveLength(1)
    expect(classes[0]).toMatchObject({ role: 'student', name: 'BIOL 2100', unit_count: 0 })
    expect(paths()).toEqual(expect.arrayContaining(['POST /teacher/classes', 'POST /classes/join', 'GET /classes']))
  })

  it('regenerating the code stops the old one', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'C' })
    const { join_code } = await api.newClassCode(cls.class_id)
    expect(join_code).not.toBe(cls.join_code)
    await asStudent(server, api)
    await expect(api.joinClass({ code: cls.join_code })).rejects.toMatchObject({ status: 404 })
  })

  it('shows students only published, non-archived units, with each unit’s topic count', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'C' })
    await api.createUnit(cls.class_id, { title: 'Draft unit' })
    const pub = server.addPublishedUnit(cls.class_id, 'Live unit')
    const old = server.addPublishedUnit(cls.class_id, 'Old unit')
    await api.updateUnit(cls.class_id, old.unit_id, { archived: true })
    await asStudent(server, api, cls.join_code)
    const view = await api.classView(cls.class_id)
    expect(view.units.map((u) => u.title)).toEqual([pub.title])
    expect(view.units[0].progress).toMatchObject({ done: 0, total: 2, status: 'not_started' })
    expect(view.roster).toBeUndefined()
  })

  it('keeps other teachers out of a class', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'C' })
    await api.signOut()
    await verifiedTeacher(server, api, 'other@virginia.edu')
    await expect(api.classView(cls.class_id)).rejects.toMatchObject({ status: 404 })
  })

  it('reorders only active units, and archives through DELETE', async () => {
    const { server, api, paths } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'C' })
    const a = (await api.createUnit(cls.class_id, { title: 'A' })).unit
    const b = (await api.createUnit(cls.class_id, { title: 'B' })).unit
    await api.reorderUnits(cls.class_id, [b.unit_id, a.unit_id])
    await api.updateUnit(cls.class_id, a.unit_id, { title: 'A2' })
    await api.updateUnit(cls.class_id, b.unit_id, { archived: true })
    const view = await api.classView(cls.class_id)
    expect(view.units.map((u) => [u.title, u.archived])).toEqual([['B', true], ['A2', false]])
    expect(paths()).toEqual(expect.arrayContaining([`POST /teacher/classes/${cls.class_id}/units/reorder`,
      `PATCH /teacher/classes/${cls.class_id}/units/${a.unit_id}`, `DELETE /teacher/classes/${cls.class_id}/units/${b.unit_id}`]))
  })
})

describe('outline before generation (US-72 to US-76)', () => {
  async function unitWithNotes(opts) {
    const w = fresh(opts)
    await verifiedTeacher(w.server, w.api)
    const { class: cls } = await w.api.createClass({ name: 'C' })
    const { unit } = await w.api.createUnit(cls.class_id, { title: 'U' })
    return { ...w, cls, unit }
  }

  it('keeps the cap and instructions until it proposes, then sends them with the outline request', async () => {
    const { server, api, unit, sent } = await unitWithNotes()
    await expect(api.saveSettings(unit.unit_id, { topic_cap: 11 })).rejects.toMatchObject({ field: 'topic_cap' })
    await expect(api.saveSettings(unit.unit_id, { topic_cap: 0 })).rejects.toMatchObject({ field: 'topic_cap' })
    await expect(api.startOutline(unit.unit_id)).rejects.toMatchObject({ status: 400, message: 'Upload your notes first.' })
    await api.uploadMaterial(unit.unit_id, new File(['a. b. c.'], 'notes.txt', { type: 'text/plain' }))
    await api.saveSettings(unit.unit_id, { topic_cap: 6, split_instructions: 'one per lecture' })
    server.setOutlineSupports(3)
    await api.startOutline(unit.unit_id)
    expect(sent.at(-1)).toMatchObject({ method: 'POST', path: `/teacher/courses/${unit.unit_id}/outline`, body: { topic_cap: 6, splitting_instructions: 'one per lecture' } })
    const view = await api.teacherUnit(unit.unit_id)
    expect(view.unit.status).toBe('outline_ready')
    expect(view.materials).toEqual([{ name: 'notes.txt', size: 8 }])
    expect(view.outline).toMatchObject({ status: 'ready', requested_cap: 6 })
    expect(view.outline.topics).toHaveLength(3)
    expect(view.outline.reason).toBe('The notes supported 3 topics out of the requested maximum of 6.')
    expect(server.state.paidCalls).toBe(0)
  })

  it('accepts with the outline ID, renamed topics and per-topic looks, which starts paid generation', async () => {
    const { server, api, unit, sent } = await unitWithNotes({ autoFinish: 'immediate' })
    await api.uploadMaterial(unit.unit_id, new File(['notes'], 'notes.txt'))
    await api.saveSettings(unit.unit_id, { topic_cap: 2, style: 'stick_figure', character: 'strict_teacher', background: 'campus' })
    const { outline } = await api.startOutline(unit.unit_id)
    await api.editOutline(unit.unit_id, [{ topic_id: 't1', name: 'Unzipping DNA', character: 'nerd' }])
    await api.acceptOutline(unit.unit_id)
    expect(sent.at(-1)).toMatchObject({ method: 'POST', path: `/teacher/courses/${unit.unit_id}/generate`, body: {
      outline_id: outline.outline_id, topic_titles: ['Unzipping DNA', 'How a new strand gets started'],
      unit_style: 'stick_figure', unit_character: 'strict_teacher', topic_styles: [null, null],
      topic_characters: ['nerd', null], topic_backgrounds: ['campus', 'campus'] } })
    expect(server.state.paidCalls).toBe(1)
    const view = await api.teacherUnit(unit.unit_id)
    expect(view.unit.status).toBe('in_review')
    expect(view.outline).toBeNull()
    expect(view.draft.completeness[0]).toMatchObject({ label: 'Unzipping DNA', followup_clips: expect.any(Number) })
  })

  it('refuses Premium choices on the Free plan when generating, and marks them in the catalog', async () => {
    const { api, unit } = await unitWithNotes()
    const catalog = await api.catalog()
    expect(catalog.styles.find((s) => s.id === 'props')).toMatchObject({ plan: 'premium', available: false })
    expect(catalog.characters.filter((c) => c.available).map((c) => c.id)).toEqual(['nerd', 'strict_teacher', 'chill_brother'])
    expect(catalog.backgrounds.every((b) => b.available)).toBe(true)
    await api.uploadMaterial(unit.unit_id, new File(['notes'], 'notes.txt'))
    await api.saveSettings(unit.unit_id, { style: 'props' })
    await api.startOutline(unit.unit_id)
    await expect(api.acceptOutline(unit.unit_id)).rejects.toMatchObject({ status: 403, code: 'PLAN_REQUIRED' })
  })
})

describe('student player (US-69, US-71)', () => {
  async function playing() {
    const w = fresh()
    await verifiedTeacher(w.server, w.api)
    const { class: cls } = await w.api.createClass({ name: 'C' })
    const unit = w.server.addPublishedUnit(cls.class_id, 'DNA replication')
    await w.api.signOut()
    await asStudent(w.server, w.api, cls.join_code)
    return { ...w, unit }
  }

  it('finds the unit’s player path, opens a session and reads progress', async () => {
    const { api, unit, paths } = await playing()
    const play = await api.playUnit(unit.unit_id)
    expect(play).toMatchObject({ unit_id: unit.unit_id, title: 'DNA replication', version: 1, progress: {}, update: null })
    expect(play.objectives).toHaveLength(2)
    expect(paths()).toEqual(expect.arrayContaining([`POST /courses/${unit.join_code}/sessions`, `GET /courses/${unit.join_code}`, `POST /courses/${unit.join_code}/progress`]))
  })

  it('sends attempts with the session ID and lets the server hold grading state', async () => {
    const { api, unit, sent } = await playing()
    const play = await api.playUnit(unit.unit_id)
    const result = await api.sendAttempt(unit.unit_id, { attempt_id: crypto.randomUUID(), objective_id: 'obj_direction', question_id: 'dir_q1',
      selected_choice_id: 'A', confidence: 'sure', version: play.version, version_id: play.version_id, expected_revision: 0, remediation_state: {} })
    expect(result).toMatchObject({ correct: true, action: 'continue_questions', revision: 1 })
    expect(sent.at(-1).body).toMatchObject({ session_id: expect.any(String), version_id: play.version_id })
    expect(sent.at(-1).body).not.toHaveProperty('remediation_state')
  })

  it('reports a teacher’s update as VERSION_CHANGED, then shows the notice until dismissed in this browser', async () => {
    const { server, api, unit } = await playing()
    const play = await api.playUnit(unit.unit_id)
    server.republishUnit(unit.unit_id, (c) => { c.objectives[0].questions[1].prompt = 'Changed?'; return c })
    await expect(api.sendAttempt(unit.unit_id, { attempt_id: crypto.randomUUID(), objective_id: 'obj_direction', question_id: 'dir_q1',
      selected_choice_id: 'A', confidence: 'sure', version: play.version, version_id: play.version_id, expected_revision: 0 }))
      .rejects.toMatchObject({ status: 409, code: 'VERSION_CHANGED' })
    const again = await api.playUnit(unit.unit_id)
    expect(again.update).toMatchObject({ changed_questions: 1, removed_questions: 0 })
    await api.markUpdateSeen(unit.unit_id)
    expect((await api.playUnit(unit.unit_id)).update).toBeNull()
  })
})

describe('feedback, waitlist, testimonials (US-79, US-80, US-82)', () => {
  it('takes feedback from anyone and validates it', async () => {
    const { server, api } = fresh()
    await expect(api.sendFeedback({ rating: 6, text: 'x' })).rejects.toMatchObject({ field: 'rating' })
    await expect(api.sendFeedback({ rating: 4, text: '   ' })).rejects.toMatchObject({ field: 'text' })
    await expect(api.sendFeedback({ rating: 4, text: 'x'.repeat(2001) })).rejects.toMatchObject({ field: 'text' })
    await expect(api.sendFeedback({ rating: 4, text: 'Great', email: '' })).resolves.toMatchObject({ accepted: true })
    expect(server.state.feedback).toHaveLength(1)
  })

  it('reads admin lists only with the admin token', async () => {
    const { api, sent } = fresh({ adminToken: 'secret' })
    await expect(api.adminFeedback()).rejects.toMatchObject({ status: 401 })
    api.setAdminToken('secret')
    await expect(api.adminFeedback({ rating: 5 })).resolves.toEqual({ items: [] })
    expect(sent.at(-1)).toMatchObject({ path: '/feedback/admin?rating=5', headers: { 'X-Admin-Token': 'secret' } })
    await expect(api.adminWaitlist()).resolves.toEqual({ items: [] })
  })

  it('returns no testimonials until real, permitted quotes exist', async () => {
    const { api } = fresh()
    await expect(api.testimonials()).resolves.toEqual({ testimonials: [], pilot_results: null })
  })
})
