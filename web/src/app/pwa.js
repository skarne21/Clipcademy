// US-83: register the service worker in production builds only (in dev it would cache Vite's modules).
export async function registerServiceWorker(nav = globalThis.navigator, env = import.meta.env) {
  if (!env.PROD || !nav?.serviceWorker) return false
  try {
    await nav.serviceWorker.register('/sw.js', { scope: '/' })
    return true
  } catch {
    return false
  }
}
