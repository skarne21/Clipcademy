// The React app's only door to the network (planning/FINAL_REFRESH_API_CONTRACT.md).
// A transport answers ({method, path, headers, body}) with {status, data}; fetchTransport calls the real server,
// mockTransport (mock.js) answers in the browser. Screens call the named methods below, never fetch directly.

export class ApiError extends Error {
  constructor(status, { code = null, message, field = null, snapshot = null } = {}) {
    super(message ?? `Request failed (${status})`)
    this.status = status
    this.code = code
    this.field = field
    this.snapshot = snapshot
  }
}

// US-62: exactly "<something>@virginia.edu", ignoring case and surrounding spaces. Subdomains are not accepted.
export const isUvaEmail = (email) => /^[^\s@]+@virginia\.edu$/i.test(String(email ?? '').trim())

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

export function createApi(transport) {
  let csrf = null
  const listeners = new Set()

  async function request(method, path, { body, ifMatch } = {}) {
    const headers = {}
    if (method !== 'GET' && csrf) headers['X-CSRF-Token'] = csrf
    if (ifMatch) headers['If-Match'] = ifMatch
    let res
    try {
      res = await transport({ method, path, headers, body })
    } catch {
      throw new ApiError(0, { code: 'NETWORK', message: 'Couldn’t reach ClipCademy. Check your connection and try again.' })
    }
    if (res.status >= 400) {
      const error = new ApiError(res.status, res.data?.error ?? {})
      // Only a lost session signs the app out; a wrong password (401 INVALID_CREDENTIALS) must not.
      if (res.status === 401 && error.code === 'SIGNED_OUT') listeners.forEach((fn) => fn(error))
      throw error
    }
    if (res.data?.csrf_token) csrf = res.data.csrf_token
    return res.data ?? null
  }

  const get = (path) => request('GET', path)
  const post = (path, body = {}, opts) => request('POST', path, { body, ...opts })
  const put = (path, body) => request('PUT', path, { body })
  const patch = (path, body) => request('PATCH', path, { body })
  const del = (path, body) => request('DELETE', path, { body })

  return {
    setCsrf: (token) => { csrf = token },
    onSignedOut: (fn) => { listeners.add(fn); return () => listeners.delete(fn) },

    // Accounts (US-62 to US-66)
    signUp: (body) => post('/auth/signup', body),
    verifyEmail: (token) => post('/auth/verify', { token }),
    resendVerification: (email) => post('/auth/verify/resend', { email }),
    signIn: (body) => post('/auth/signin', body),
    signInCode: (body) => post('/auth/signin/code', body),
    forgotPassword: (body) => post('/auth/password/forgot', body),
    resetPassword: (body) => post('/auth/password/reset', body),
    me: () => get('/auth/me'),
    signOut: async () => { await post('/auth/signout'); csrf = null },
    deleteAccount: async (body) => { await del('/auth/me', body); csrf = null },
    markTourSeen: (tour) => post('/auth/me/tours', { tour }),

    // Classes and units (US-67 to US-70)
    classes: () => get('/classes'),
    createClass: (body) => post('/classes', body),
    classView: (id) => get(`/classes/${enc(id)}`),
    renameClass: (id, name) => patch(`/classes/${enc(id)}`, { name }),
    newClassCode: (id) => post(`/classes/${enc(id)}/code`),
    removeStudent: (id, userId) => del(`/classes/${enc(id)}/students/${enc(userId)}`),
    joinClass: ({ code }) => post('/classes/join', { code: String(code).trim().toUpperCase() }),
    classProgress: (id) => get(`/classes/${enc(id)}/progress`),
    createUnit: (classId, body) => post(`/classes/${enc(classId)}/units`, body),
    updateUnit: (unitId, body) => patch(`/units/${enc(unitId)}`, body),
    reorderUnits: (classId, unitIds) => post(`/classes/${enc(classId)}/units/order`, { unit_ids: unitIds }),

    // Teacher unit flow (US-72 to US-76)
    teacherUnit: (unitId) => get(`/units/${enc(unitId)}/teacher`),
    uploadMaterial: (unitId, file) => request('PUT', `/units/${enc(unitId)}/materials/${enc(file.name)}`, { body: file }),
    saveSettings: (unitId, body) => put(`/units/${enc(unitId)}/settings`, body),
    startOutline: (unitId) => post(`/units/${enc(unitId)}/outline`),
    editOutline: (unitId, topics) => patch(`/units/${enc(unitId)}/outline`, { topics }),
    acceptOutline: (unitId) => post(`/units/${enc(unitId)}/outline/accept`),
    cancelOutline: (unitId) => post(`/units/${enc(unitId)}/outline/cancel`),
    publishUnit: (unitId, hash, body) => post(`/units/${enc(unitId)}/publish`, body, { ifMatch: hash }),
    rejectUnit: (unitId, hash, body) => post(`/units/${enc(unitId)}/reject`, body, { ifMatch: hash }),
    catalog: () => get('/catalog'),

    // Student player (US-69, US-71)
    playUnit: (unitId) => get(`/units/${enc(unitId)}/play`),
    sendAttempt: (unitId, body) => post(`/units/${enc(unitId)}/attempts`, body),
    restartTopic: (unitId, objectiveId) => post(`/units/${enc(unitId)}/restart`, { objective_id: objectiveId }),
    unitProgress: (unitId) => post(`/units/${enc(unitId)}/progress`),
    markUpdateSeen: (unitId) => post(`/units/${enc(unitId)}/update/seen`),

    // Feedback, waitlist, testimonials (US-79, US-80, US-82)
    sendFeedback: (body) => post('/feedback', body),
    adminFeedback: ({ rating, since } = {}) => {
      const qs = new URLSearchParams(Object.entries({ rating, since }).filter(([, v]) => v))
      return get(`/admin/feedback${qs.size ? `?${qs}` : ''}`)
    },
    joinWaitlist: (body) => post('/waitlist', body),
    adminWaitlist: () => get('/admin/waitlist'),
    testimonials: () => get('/testimonials'),
  }
}
