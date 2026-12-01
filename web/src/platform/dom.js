// Tiny DOM helpers shared by teach.js and class.js. Text is always set as text, never as HTML.
const nodes = (children) => children.flat(Infinity).filter((c) => c != null && c !== false)

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v)
    else if (k === 'value') el.value = v
    else el.setAttribute(k, v === true ? '' : v)
  }
  el.append(...nodes(children))
  return el
}

export function mount(root, ...children) {
  root.replaceChildren(...nodes(children))
}

export class ApiError extends Error {
  constructor(status, message, code = null, snapshot = null, field = null) {
    super(message)
    this.status = status
    this.code = code
    this.snapshot = snapshot
    this.field = field
  }
}

export async function api(method, path, { body, token, csrfToken, sessionToken, ifMatch, raw, contentType } = {}) {
  const headers = {}
  // `token` remains for the isolated legacy study API; teacher pages use server cookies.
  if (token) headers.Authorization = `Bearer ${token}`
  if (csrfToken) headers['X-CSRF-Token'] = csrfToken
  if (sessionToken) headers['X-Session-Token'] = sessionToken
  if (ifMatch) headers['If-Match'] = ifMatch
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (raw !== undefined) headers['Content-Type'] = contentType || 'application/octet-stream'
  const res = await fetch(path, { method, headers, credentials: 'same-origin',
    body: raw ?? (body !== undefined ? JSON.stringify(body) : undefined) })
  const data = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(res.status, data?.error?.message ?? `Request failed (${res.status})`,
    data?.error?.code ?? null, data?.error?.snapshot ?? null, data?.error?.field ?? null)
  return data
}

export const remember = {
  get(key) {
    try { return localStorage.getItem(key) } catch { return null }
  },
  set(key, value) {
    try { value == null ? localStorage.removeItem(key) : localStorage.setItem(key, value) } catch { /* private window */ }
  },
}

// Teacher sign-in lasts only for this tab. Student progress uses the separate localStorage helper above.
export const session = {
  get(key) {
    try { return sessionStorage.getItem(key) } catch { return null }
  },
  set(key, value) {
    try { value == null ? sessionStorage.removeItem(key) : sessionStorage.setItem(key, value) } catch { /* private window */ }
  },
}
