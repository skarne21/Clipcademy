// The API client and the mock server that stands in for Member A's endpoints
// (planning/FINAL_REFRESH_API_CONTRACT.md). These pin the contract the screens rely on.
import { describe, expect, it, vi } from 'vitest'
import { ApiError, createApi, fetchTransport, isUvaEmail } from '../api/client.js'
import { createMockServer, mockTransport } from '../api/mock.js'

const fresh = () => {
  const server = createMockServer({ persist: false, latency: 0 })
  return { server, api: createApi(mockTransport(server)) }
}

async function verifiedTeacher(server, api, email = 'pat@virginia.edu') {
  await api.signUp({ email, password: 'correct horse', display_name: 'Pat', role: 'teacher' })
  const { token } = server.outbox.at(-1)
  return api.verifyEmail(token)
}

describe('isUvaEmail', () => {
  it.each([
    ['pat@virginia.edu', true],
    ['Pat@Virginia.EDU', true],
    [' pat@virginia.edu ', true],
    ['x@virginia.edu.evil.com', false],
    ['virginia.edu@gmail.com', false],
    ['pat@cs.virginia.edu', false],
    ['@virginia.edu', false],
    ['pat@virginia_edu', false],
  ])('%s -> %s', (email, ok) => expect(isUvaEmail(email)).toBe(ok))
})

describe('fetch transport', () => {
  it('sends JSON with the CSRF token on mutations and turns error bodies into ApiError', async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify({ error: { code: 'EMAIL_DOMAIN', message: 'Use your UVA email.', field: 'email' } }), { status: 400 }))
    const api = createApi(fetchTransport(fetch))
    api.setCsrf('tok')
    const err = await api.createClass({ name: 'X' }).catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 400, code: 'EMAIL_DOMAIN', field: 'email', message: 'Use your UVA email.' })
    const [path, init] = fetch.mock.calls[0]
    expect(path).toBe('/classes')
    expect(init.method).toBe('POST')
    expect(init.credentials).toBe('same-origin')
    expect(init.headers['X-CSRF-Token']).toBe('tok')
    expect(init.headers['Content-Type']).toBe('application/json')
  })

  it('does not send the CSRF token on GET and handles 204', async () => {
    const fetch = vi.fn(async () => new Response(null, { status: 204 }))
    const api = createApi(fetchTransport(fetch))
    api.setCsrf('tok')
    await expect(api.me()).resolves.toBeNull()
    expect(fetch.mock.calls[0][1].headers['X-CSRF-Token']).toBeUndefined()
  })

  it('sends If-Match on review decisions', async () => {
    const fetch = vi.fn(async () => new Response('{}', { status: 200 }))
    const api = createApi(fetchTransport(fetch))
    await api.publishUnit('u1', 'hash1', { reviewer: 'P' })
    expect(fetch.mock.calls[0][1].headers['If-Match']).toBe('hash1')
  })
})

describe('accounts (US-62 to US-66)', () => {
  it('rejects non-UVA emails on the server too', async () => {
    const { api } = fresh()
    await expect(api.signUp({ email: 'x@virginia.edu.evil.com', password: 'correct horse', display_name: 'X', role: 'student' }))
      .rejects.toMatchObject({ status: 400, code: 'EMAIL_DOMAIN', field: 'email' })
  })

  it('requires 10-character passwords', async () => {
    const { api } = fresh()
    await expect(api.signUp({ email: 'a@virginia.edu', password: 'short', display_name: 'A', role: 'student' }))
      .rejects.toMatchObject({ code: 'WEAK_PASSWORD', field: 'password' })
  })

  it('answers sign-up the same way for a new and an existing email, and emails a verification link', async () => {
    const { server, api } = fresh()
    const first = await api.signUp({ email: 'a@virginia.edu', password: 'correct horse', display_name: 'A', role: 'student' })
    const again = await api.signUp({ email: 'a@virginia.edu', password: 'another one!', display_name: 'A', role: 'student' })
    expect(first).toEqual({ status: 'verification_sent' })
    expect(again).toEqual(first)
    expect(server.outbox.filter((m) => m.kind === 'verify')).toHaveLength(1)
  })

  it('blocks sign-in until the email is verified, then signs in by the link', async () => {
    const { server, api } = fresh()
    await api.signUp({ email: 'a@virginia.edu', password: 'correct horse', display_name: 'A', role: 'student' })
    await expect(api.signIn({ email: 'a@virginia.edu', password: 'correct horse', device_id: 'd1' }))
      .rejects.toMatchObject({ status: 403, code: 'EMAIL_UNVERIFIED' })
    const { token } = server.outbox.at(-1)
    const { user, csrf_token } = await api.verifyEmail(token)
    expect(user).toMatchObject({ email: 'a@virginia.edu', role: 'student', plan: 'free' })
    expect(csrf_token).toBeTruthy()
    await expect(api.verifyEmail(token)).rejects.toMatchObject({ code: 'TOKEN_INVALID' })
  })

  it('asks for an emailed code on a new device and remembers the device afterwards', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    await api.signOut()
    const first = await api.signIn({ email: 'pat@virginia.edu', password: 'correct horse', device_id: 'new-device' })
    expect(first).toMatchObject({ status: 'code_required' })
    await expect(api.signInCode({ challenge_id: first.challenge_id, code: '000000' })).rejects.toMatchObject({ code: 'CODE_INVALID' })
    const { code } = server.outbox.at(-1)
    const done = await api.signInCode({ challenge_id: first.challenge_id, code })
    expect(done.user.email).toBe('pat@virginia.edu')
    await api.signOut()
    const second = await api.signIn({ email: 'pat@virginia.edu', password: 'correct horse', device_id: 'new-device' })
    expect(second.user.email).toBe('pat@virginia.edu')
  })

  it('gives the same error for a wrong password and an unknown email', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const a = await api.signIn({ email: 'pat@virginia.edu', password: 'wrong password', device_id: 'd' }).catch((e) => e)
    const b = await api.signIn({ email: 'nobody@virginia.edu', password: 'wrong password', device_id: 'd' }).catch((e) => e)
    expect(a).toMatchObject({ status: 401, code: 'INVALID_CREDENTIALS' })
    expect(b.message).toBe(a.message)
  })

  it('resets a password with a single-use link and ends existing sessions', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    await expect(api.forgotPassword({ email: 'pat@virginia.edu' })).resolves.toEqual({ status: 'reset_sent' })
    await expect(api.forgotPassword({ email: 'nobody@virginia.edu' })).resolves.toEqual({ status: 'reset_sent' })
    const { token } = server.outbox.at(-1)
    await api.resetPassword({ token, password: 'brand new pass' })
    await expect(api.me()).rejects.toMatchObject({ status: 401 })
    await expect(api.resetPassword({ token, password: 'another new pass' })).rejects.toMatchObject({ code: 'TOKEN_INVALID' })
  })

  it('refuses mutations without the CSRF token', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    api.setCsrf(null)
    await expect(api.createClass({ name: 'X' })).rejects.toMatchObject({ status: 403, code: 'CSRF' })
  })

  it('deletes an account only with the password', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    await expect(api.deleteAccount({ password: 'nope nope nope' })).rejects.toMatchObject({ code: 'INVALID_CREDENTIALS' })
    await api.deleteAccount({ password: 'correct horse' })
    await expect(api.me()).rejects.toMatchObject({ status: 401 })
    expect(server.state.users).toHaveLength(0)
  })
})

describe('classes and units (US-67 to US-70)', () => {
  it('creates a class, joins it as a student by code, and keeps the code out of the student view', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'BIOL 2100' })
    expect(cls.join_code).toMatch(/^[A-Z0-9]{6}$/)
    const student = server.addUser({ email: 's@virginia.edu', display_name: 'S', role: 'student' })
    server.signInAs(student.user_id)
    api.setCsrf(server.state.session.csrf)
    await expect(api.joinClass({ code: 'ZZZZZZ' })).rejects.toMatchObject({ status: 404, code: 'CODE_UNKNOWN' })
    const joined = await api.joinClass({ code: cls.join_code.toLowerCase() })
    expect(joined.class).not.toHaveProperty('join_code')
    const { classes } = await api.classes()
    expect(classes).toHaveLength(1)
    expect(classes[0].role).toBe('student')
  })

  it('regenerating the code stops the old one', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'C' })
    const { join_code } = await api.newClassCode(cls.class_id)
    expect(join_code).not.toBe(cls.join_code)
    const student = server.addUser({ email: 's@virginia.edu', display_name: 'S', role: 'student' })
    server.signInAs(student.user_id)
    api.setCsrf(server.state.session.csrf)
    await expect(api.joinClass({ code: cls.join_code })).rejects.toMatchObject({ code: 'CODE_UNKNOWN' })
  })

  it('shows students only published, non-archived units', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'C' })
    await api.createUnit(cls.class_id, { title: 'Draft unit' })
    const pub = server.addPublishedUnit(cls.class_id, 'Live unit')
    const old = server.addPublishedUnit(cls.class_id, 'Old unit')
    await api.updateUnit(old.unit_id, { archived: true })
    const student = server.addUser({ email: 's@virginia.edu', display_name: 'S', role: 'student' })
    server.joinClass(student.user_id, server.state.classes[0].join_code)
    server.signInAs(student.user_id)
    const view = await api.classView(cls.class_id)
    expect(view.units.map((u) => u.title)).toEqual([pub.title])
    expect(view.roster).toBeUndefined()
  })

  it('keeps other teachers out of a class', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'C' })
    const other = server.addUser({ email: 'o@virginia.edu', display_name: 'O', role: 'teacher' })
    server.signInAs(other.user_id)
    await expect(api.classView(cls.class_id)).rejects.toMatchObject({ status: 404 })
  })
})

describe('outline before generation (US-72, US-73)', () => {
  it('validates the topic cap and only starts paid generation after the outline is accepted', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'C' })
    const { unit } = await api.createUnit(cls.class_id, { title: 'U' })
    await expect(api.saveSettings(unit.unit_id, { topic_cap: 11 })).rejects.toMatchObject({ field: 'topic_cap' })
    await expect(api.saveSettings(unit.unit_id, { topic_cap: 0 })).rejects.toMatchObject({ field: 'topic_cap' })
    await expect(api.startOutline(unit.unit_id)).rejects.toMatchObject({ code: 'NO_MATERIALS' })
    await api.uploadMaterial(unit.unit_id, new File(['a. b. c.'], 'notes.txt', { type: 'text/plain' }))
    const { estimate } = await api.saveSettings(unit.unit_id, { topic_cap: 6, split_instructions: 'one per lecture' })
    expect(estimate).toMatchObject({ topics: 6, clips: expect.any(Number), minutes: expect.any(Number), cost_usd: expect.any(Number) })
    await api.startOutline(unit.unit_id)
    server.finishOutline(unit.unit_id, { supported: 3 })
    const view = await api.teacherUnit(unit.unit_id)
    expect(view.outline).toMatchObject({ status: 'ready', requested_cap: 6 })
    expect(view.outline.topics).toHaveLength(3)
    expect(view.outline.reason).toMatch(/only support 3/)
    expect(server.state.paidCalls).toBe(0)
    await api.acceptOutline(unit.unit_id)
    expect(server.state.paidCalls).toBe(1)
  })

  it('refuses Premium styles on the Free plan', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    const { class: cls } = await api.createClass({ name: 'C' })
    const { unit } = await api.createUnit(cls.class_id, { title: 'U' })
    await expect(api.saveSettings(unit.unit_id, { style: 'props' })).rejects.toMatchObject({ status: 403, code: 'PLAN_REQUIRED', field: 'style' })
    const catalog = await api.catalog()
    expect(catalog.styles.find((s) => s.id === 'props')).toMatchObject({ plan: 'premium', available: false })
    expect(catalog.characters.filter((c) => c.available).map((c) => c.id)).toEqual(['nerd', 'strict_teacher', 'older_brother'])
  })
})

describe('feedback, waitlist, testimonials (US-79, US-80, US-82)', () => {
  it('takes feedback from anyone and validates it', async () => {
    const { server, api } = fresh()
    await expect(api.sendFeedback({ rating: 6, text: 'x' })).rejects.toMatchObject({ field: 'rating' })
    await expect(api.sendFeedback({ rating: 4, text: '   ' })).rejects.toMatchObject({ field: 'text' })
    await expect(api.sendFeedback({ rating: 4, text: 'x'.repeat(2001) })).rejects.toMatchObject({ field: 'text' })
    await expect(api.sendFeedback({ rating: 4, text: 'Great', email: '' })).resolves.toEqual({ status: 'received' })
    expect(server.state.feedback).toHaveLength(1)
  })

  it('keeps admin lists for admins only', async () => {
    const { server, api } = fresh()
    await verifiedTeacher(server, api)
    await expect(api.adminFeedback()).rejects.toMatchObject({ status: 403 })
    server.state.users[0].is_admin = true
    await expect(api.adminFeedback()).resolves.toEqual({ items: [] })
  })

  it('returns no testimonials until real, permitted quotes exist', async () => {
    const { api } = fresh()
    await expect(api.testimonials()).resolves.toEqual({ testimonials: [], pilot_results: null })
  })
})
