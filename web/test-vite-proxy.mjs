import test from 'node:test'
import assert from 'node:assert/strict'
import config from './vite.config.js'

test('development proxies Member A API paths without grabbing similar page names', () => {
  const matches = (path) => Object.keys(config.server.proxy)
    .some((route) => route.startsWith('^') ? new RegExp(route).test(path) : path.startsWith(route))
  for (const path of ['/accounts', '/accounts/me', '/classes', '/classes/join/CODE',
    '/plans/me', '/feedback/admin?rating=5', '/waitlist', '/testimonials/admin']) {
    assert.ok(matches(path), path)
  }
  for (const path of ['/accounts.html', '/classes-overview', '/plans.html', '/feedback-form']) {
    assert.equal(matches(path), false, path)
  }
})
