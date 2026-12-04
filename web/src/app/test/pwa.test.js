// US-83: installable from Chrome. Manifest, a service worker that caches only the app shell (never API calls or
// clips), an offline page for navigation, and registration only in production builds.
import { describe, expect, it, vi } from 'vitest'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { registerServiceWorker } from '../pwa.js'

const file = (p) => resolve(process.cwd(), p)
const read = (p) => readFileSync(file(p), 'utf8')

describe('manifest', () => {
  const manifest = JSON.parse(read('public/manifest.webmanifest'))
  it('describes a standalone app that opens the React app', () => {
    expect(manifest).toMatchObject({ name: 'ClipCademy', short_name: 'ClipCademy', start_url: '/app.html', scope: '/', display: 'standalone' })
    expect(manifest.theme_color).toMatch(/^#[0-9a-f]{6}$/i)
    expect(manifest.background_color).toMatch(/^#[0-9a-f]{6}$/i)
  })
  it('has 192 and 512 pixel PNG icons that exist, including a maskable one', () => {
    const sizes = manifest.icons.filter((i) => i.type === 'image/png').map((i) => i.sizes)
    expect(sizes).toEqual(expect.arrayContaining(['192x192', '512x512']))
    expect(manifest.icons.some((i) => i.purpose?.includes('maskable'))).toBe(true)
    for (const icon of manifest.icons) {
      expect(existsSync(file(`public${icon.src}`))).toBe(true)
      if (icon.type === 'image/png') expect(readFileSync(file(`public${icon.src}`)).subarray(1, 4).toString()).toBe('PNG')
    }
  })
  it('is linked from app.html with a theme colour', () => {
    const html = read('app.html')
    expect(html).toContain('<link rel="manifest" href="/manifest.webmanifest" />')
    expect(html).toMatch(/<meta name="theme-color" content="#[0-9a-f]{6}"/i)
  })
})

// Run public/sw.js against fake service-worker globals and record what it does with each request.
function loadWorker() {
  const listeners = {}
  const store = new Map()
  const cache = {
    addAll: vi.fn(async (urls) => urls.forEach((u) => store.set(u, new Response(`cached ${u}`)))),
    put: vi.fn(async (req, res) => store.set(typeof req === 'string' ? req : new URL(req.url).pathname, res)),
    match: vi.fn(async (req) => store.get(typeof req === 'string' ? req : new URL(req.url).pathname)),
  }
  const caches = { open: vi.fn(async () => cache), keys: vi.fn(async () => ['clipcademy-shell-old']), delete: vi.fn(async () => true),
    match: (req) => cache.match(req) }
  const fetch = vi.fn(async () => new Response('network'))
  const self = { addEventListener: (type, fn) => { listeners[type] = fn }, skipWaiting: vi.fn(), clients: { claim: vi.fn() }, location: { origin: 'https://clipcademy.test' } }
  new Function('self', 'caches', 'fetch', 'URL', 'Response', read('public/sw.js'))(self, caches, fetch, URL, Response)
  const send = async (path, { mode = 'no-cors', method = 'GET', destination = '' } = {}) => {
    const request = { url: `https://clipcademy.test${path}`, method, mode, destination }
    let responded = null
    listeners.fetch({ request, respondWith: (p) => { responded = p } })
    return responded ? await responded : null
  }
  return { listeners, cache, caches, fetch, store, send }
}

describe('service worker', () => {
  it('precaches the app shell and the offline page on install', async () => {
    const w = loadWorker()
    let done
    w.listeners.install({ waitUntil: (p) => { done = p } })
    await done
    expect(w.cache.addAll).toHaveBeenCalledWith(expect.arrayContaining(['/app.html', '/offline.html', '/manifest.webmanifest']))
  })

  it('removes old caches on activate', async () => {
    const w = loadWorker()
    let done
    w.listeners.activate({ waitUntil: (p) => { done = p } })
    await done
    expect(w.caches.delete).toHaveBeenCalledWith('clipcademy-shell-old')
  })

  it.each(['/auth/me', '/classes', '/units/u1/play', '/catalog', '/feedback', '/waitlist', '/admin/feedback', '/testimonials',
    '/courses/ABC123', '/teacher/courses', '/course-media/x.mp4', '/media/clip.mp4', '/walkthrough/clip.mp4', '/walkthrough/clip.vtt'])(
    'leaves %s to the network', async (path) => {
      const w = loadWorker()
      expect(await w.send(path)).toBeNull()
    })

  it('never touches non-GET requests', async () => {
    const w = loadWorker()
    expect(await w.send('/app.html', { method: 'POST', mode: 'navigate' })).toBeNull()
  })

  it('serves navigation from the network, and the offline page when there is no connection', async () => {
    const w = loadWorker()
    expect(await (await w.send('/app.html', { mode: 'navigate' })).text()).toBe('network')
    w.store.set('/offline.html', new Response('offline page'))
    w.fetch.mockRejectedValueOnce(new TypeError('offline'))
    expect(await (await w.send('/app.html', { mode: 'navigate' })).text()).toBe('offline page')
  })

  it('serves built assets from the cache first, then caches what it fetches', async () => {
    const w = loadWorker()
    const res = await w.send('/assets/app-abc123.js')
    expect(await res.text()).toBe('network')
    expect(w.cache.put).toHaveBeenCalled()
    w.fetch.mockClear()
    await w.send('/assets/app-abc123.js')
    expect(w.fetch).not.toHaveBeenCalled()
  })
})

describe('offline page', () => {
  it('says the app is offline and offers to retry', () => {
    const html = read('public/offline.html')
    expect(html).toContain('You’re offline')
    expect(html).toContain('Try again')
  })
})

describe('registration', () => {
  it('registers /sw.js in production only', async () => {
    const register = vi.fn(async () => ({}))
    const nav = { serviceWorker: { register } }
    await registerServiceWorker(nav, { PROD: false })
    expect(register).not.toHaveBeenCalled()
    await registerServiceWorker(nav, { PROD: true })
    expect(register).toHaveBeenCalledWith('/sw.js', { scope: '/' })
  })

  it('does nothing where service workers are unsupported', async () => {
    await expect(registerServiceWorker({}, { PROD: true })).resolves.toBe(false)
  })
})
