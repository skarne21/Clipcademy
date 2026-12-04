// jsdom has no IntersectionObserver and cannot play media. These stand-ins let the clip feed tests (US-85 to US-87)
// "swipe" a slide on screen and see which clips are playing, muted or paused.
import { act } from '@testing-library/react'
import { vi } from 'vitest'

const observers = new Set()

export class FakeIntersectionObserver {
  constructor(callback, options = {}) {
    this.callback = callback
    this.options = options
    this.targets = new Set()
    observers.add(this)
  }
  observe(el) { this.targets.add(el) }
  unobserve(el) { this.targets.delete(el) }
  disconnect() { this.targets.clear(); observers.delete(this) }
  takeRecords() { return [] }
}

// What scroll snapping does when the student swipes: the slide fills the screen and the one before leaves it.
export function swipeTo(slide) {
  act(() => {
    for (const o of [...observers]) {
      if (!o.targets.has(slide)) continue
      const others = [...o.targets].filter((t) => t !== slide).map((target) => ({ target, isIntersecting: false, intersectionRatio: 0 }))
      o.callback([...others, { target: slide, isIntersecting: true, intersectionRatio: 1 }], o)
    }
  })
}

export function installFakes() {
  globalThis.IntersectionObserver = FakeIntersectionObserver
  // jsdom has no element scrolling API; the feed scrolls its slides into place with it.
  if (!Element.prototype.scrollTo) Element.prototype.scrollTo = function scrollTo() {}
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(function play() { this._paused = false; return Promise.resolve() })
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(function pause() { this._paused = true })
  vi.spyOn(HTMLMediaElement.prototype, 'load').mockImplementation(function load() {})
  vi.spyOn(HTMLMediaElement.prototype, 'paused', 'get').mockImplementation(function paused() { return this._paused ?? true })
}

export function resetFakes() {
  for (const o of observers) o.disconnect()
  observers.clear()
}
