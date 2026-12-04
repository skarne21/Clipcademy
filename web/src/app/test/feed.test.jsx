// US-85, US-86 and US-87: the student's clips play in a full-screen, TikTok-style vertical feed that swipes, scrolls
// or arrows one clip at a time, moves on by itself, and has sound, captions and transcript controls.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { seededServer, setup } from './helpers.jsx'
import { swipeTo } from './fakes.js'

// The second topic has two lesson clips; the first has one lesson clip and the follow-up clips.
function open(topic = 'obj_primer') {
  const w = seededServer()
  return { ...w, path: `/student/units/${w.unit.unit_id}?topic=${topic}` }
}

async function openFeed(user, { pick = true } = {}) {
  if (pick) {
    await user.click(await screen.findByRole('button', { name: /^B\b/ }))
    await user.click(screen.getByRole('button', { name: 'Unsure' }))
  }
  await user.click(await screen.findByRole('button', { name: /Watch the lesson clip/ }))
  return screen.findByRole('dialog', { name: /Lesson clips/ })
}

const slide = (feed, name) => within(feed).getByRole('region', { name })
const video = (feed, name) => within(slide(feed, name)).getByTestId('clip-video')
const counter = (feed) => within(feed).getByRole('status', { name: 'Clip position' })

describe('swipe feed (US-85)', () => {
  it('opens the lesson clips as a full-screen vertical feed with one slide per clip and an end card', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    expect(feed).toHaveAttribute('aria-modal', 'true')
    expect(feed).toHaveClass('feed')
    expect(within(feed).getAllByRole('region').map((r) => r.getAttribute('aria-label'))).toEqual(['Clip 1 of 2', 'Clip 2 of 2', 'Question'])
    expect(within(slide(feed, 'Clip 1 of 2')).getByRole('heading', { name: 'Polymerase can’t start from nothing' })).toBeInTheDocument()
    expect(within(slide(feed, 'Question')).getByText('Let’s see what you remember')).toBeInTheDocument()
    expect(counter(feed)).toHaveTextContent('Clip 1 of 2')
    expect(within(feed).getAllByTestId('clip-segment')).toHaveLength(2)
    // The page behind the feed doesn't scroll while it is open.
    expect(document.body.style.overflow).toBe('hidden')
  })

  it('moves one clip at a time by swipe, Next clip, arrow keys and Page Down, and hides the swipe hint after the first move', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    expect(within(feed).getByText(/Swipe up for the next clip/)).toBeVisible()

    swipeTo(slide(feed, 'Clip 2 of 2'))
    expect(counter(feed)).toHaveTextContent('Clip 2 of 2')
    expect(within(feed).queryByText(/Swipe up for the next clip/)).not.toBeInTheDocument()

    fireEvent.keyDown(within(feed).getByLabelText(/Clips\. Swipe up/), { key: 'ArrowUp' })
    expect(counter(feed)).toHaveTextContent('Clip 1 of 2')
    fireEvent.keyDown(within(feed).getByLabelText(/Clips\. Swipe up/), { key: 'PageDown' })
    expect(counter(feed)).toHaveTextContent('Clip 2 of 2')
    fireEvent.keyDown(within(feed).getByLabelText(/Clips\. Swipe up/), { key: 'ArrowUp' })
    await user.click(within(feed).getByRole('button', { name: 'Next clip' }))
    expect(counter(feed)).toHaveTextContent('Clip 2 of 2')
    // On the last clip "Next clip" goes on to the question.
    expect(within(feed).queryByRole('button', { name: 'Next clip' })).not.toBeInTheDocument()
  })

  it('fills the progress segments of watched clips', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    const v = video(feed, 'Clip 1 of 2')
    Object.defineProperty(v, 'duration', { configurable: true, value: 20 })
    v.currentTime = 5
    fireEvent.timeUpdate(v)
    const fills = within(feed).getAllByTestId('clip-segment').map((s) => s.firstChild.style.transform)
    expect(fills).toEqual(['scaleX(0.25)', 'scaleX(0)'])
    swipeTo(slide(feed, 'Clip 2 of 2'))
    expect(within(feed).getAllByTestId('clip-segment')[0].firstChild.style.transform).toBe('scaleX(1)')
  })

  it('goes back to the question with the answer kept, by button or Escape', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    let feed = await openFeed(user)
    await user.click(within(feed).getByRole('button', { name: 'Back to the question' }))
    expect(screen.queryByRole('dialog', { name: /Lesson clips/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^B\b/ })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Unsure' })).toHaveAttribute('aria-pressed', 'true')
    expect(document.body.style.overflow).toBe('')

    feed = await openFeed(user, { pick: false })
    fireEvent.keyDown(feed, { key: 'Escape' })
    expect(await screen.findByRole('heading', { name: 'Can DNA polymerase start a new strand from nothing?' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^B\b/ })).toHaveAttribute('aria-pressed', 'true')
  })

  it('reopens the same clip after a refresh', async () => {
    const { server, student, path } = open()
    const first = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(first.user)
    swipeTo(slide(feed, 'Clip 2 of 2'))
    first.unmount()
    setup({ path, server, signIn: student.user_id })
    const again = await screen.findByRole('dialog', { name: /Lesson clips/ })
    expect(counter(again)).toHaveTextContent('Clip 2 of 2')
  })

  it('records each clip that comes on screen as viewed, once', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    swipeTo(slide(feed, 'Clip 2 of 2'))
    swipeTo(slide(feed, 'Clip 1 of 2'))
    await waitFor(() => expect(Object.values(server.state.views).flat()).toEqual(['intro_1', 'intro_2']))
  })
})

describe('feed moves on by itself (US-86)', () => {
  afterEach(() => { delete window.matchMedia })

  it('starts the next clip when one ends, then opens the question after the last', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    const scroll = vi.spyOn(within(feed).getByLabelText(/Clips\. Swipe up/), 'scrollTo')
    fireEvent.ended(video(feed, 'Clip 1 of 2'))
    await waitFor(() => expect(counter(feed)).toHaveTextContent('Clip 2 of 2'), { timeout: 2000 })
    expect(scroll).toHaveBeenLastCalledWith(expect.objectContaining({ behavior: 'smooth' }))
    fireEvent.ended(video(feed, 'Clip 2 of 2'))
    expect(await screen.findByRole('heading', { name: 'Can DNA polymerase start a new strand from nothing?' }, { timeout: 2000 })).toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: /Lesson clips/ })).not.toBeInTheDocument()
  })

  it('does not move on if the student already moved, and jumps without animation for reduced motion', async () => {
    window.matchMedia = vi.fn((q) => ({ matches: q.includes('reduce'), media: q, addEventListener() {}, removeEventListener() {} }))
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    const scroll = vi.spyOn(within(feed).getByLabelText(/Clips\. Swipe up/), 'scrollTo')
    fireEvent.ended(video(feed, 'Clip 1 of 2'))
    await waitFor(() => expect(counter(feed)).toHaveTextContent('Clip 2 of 2'), { timeout: 2000 })
    expect(scroll).toHaveBeenLastCalledWith(expect.objectContaining({ behavior: 'auto' }))

    // Clip 2 ends, but the student swipes back up during the beat: the feed stays put.
    fireEvent.ended(video(feed, 'Clip 2 of 2'))
    swipeTo(slide(feed, 'Clip 1 of 2'))
    await act(() => new Promise((r) => setTimeout(r, 900)))
    expect(counter(feed)).toHaveTextContent('Clip 1 of 2')
    expect(screen.getByRole('dialog', { name: /Lesson clips/ })).toBeInTheDocument()
  })

  it('opens the question when the student swipes onto the end card', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    swipeTo(slide(feed, 'Question'))
    expect(await screen.findByRole('heading', { name: 'Can DNA polymerase start a new strand from nothing?' })).toBeInTheDocument()
  })

  it('plays the follow-up clip after a mistake in the same feed, and passing it opens the new question', async () => {
    const { server, student, path } = open('obj_direction')
    const { user } = setup({ path, server, signIn: student.user_id })
    await user.click(await screen.findByRole('button', { name: /^B\b/ }))
    await user.click(screen.getByRole('button', { name: 'Sure' }))
    await user.click(screen.getByRole('button', { name: 'Check answer' }))
    await user.click(await screen.findByRole('button', { name: 'Watch explanation' }))
    const feed = await screen.findByRole('dialog', { name: /Explanation/ })
    expect(within(feed).getAllByRole('region').map((r) => r.getAttribute('aria-label'))).toEqual(['Explanation', 'Question'])
    expect(counter(feed)).toHaveTextContent('Explanation')
    expect(within(feed).queryByText(/Swipe up for the next clip/)).not.toBeInTheDocument()
    expect(within(slide(feed, 'Question')).getByText('Now a new question')).toBeInTheDocument()
    swipeTo(slide(feed, 'Question'))
    expect(await screen.findByText('Which way new DNA grows · new question')).toBeInTheDocument()
  })

  it('plays only the clip on screen and pauses it while the tab is hidden', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    const [one, two] = [video(feed, 'Clip 1 of 2'), video(feed, 'Clip 2 of 2')]
    await waitFor(() => expect(one.paused).toBe(false))
    expect(two.paused).toBe(true)
    swipeTo(slide(feed, 'Clip 2 of 2'))
    await waitFor(() => expect(two.paused).toBe(false))
    expect(one.paused).toBe(true)

    Object.defineProperty(document, 'hidden', { configurable: true, value: true })
    fireEvent(document, new Event('visibilitychange'))
    expect(two.paused).toBe(true)
    Object.defineProperty(document, 'hidden', { configurable: true, value: false })
    fireEvent(document, new Event('visibilitychange'))
    await waitFor(() => expect(two.paused).toBe(false))
    delete document.hidden
  })
})

describe('feed controls (US-87)', () => {
  it('autoplays muted with one tap for sound, which stays on for later clips', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    const one = video(feed, 'Clip 1 of 2')
    await waitFor(() => expect(one.paused).toBe(false))
    expect(one.muted).toBe(true)
    await user.click(within(feed).getByRole('button', { name: 'Tap for sound' }))
    expect(one.muted).toBe(false)
    expect(within(feed).queryByRole('button', { name: 'Tap for sound' })).not.toBeInTheDocument()
    swipeTo(slide(feed, 'Clip 2 of 2'))
    await waitFor(() => expect(video(feed, 'Clip 2 of 2').paused).toBe(false))
    expect(video(feed, 'Clip 2 of 2').muted).toBe(false)
  })

  it('plays muted when the browser refuses sound without a tap', async () => {
    sessionStorage.setItem('clipcademy-sound', 'on')
    HTMLMediaElement.prototype.play.mockImplementation(function play() {
      if (!this.muted) return Promise.reject(new DOMException('needs a tap', 'NotAllowedError'))
      this._paused = false
      return Promise.resolve()
    })
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    const one = video(feed, 'Clip 1 of 2')
    await waitFor(() => expect(one.paused).toBe(false))
    expect(one.muted).toBe(true)
    expect(within(feed).getByRole('button', { name: 'Tap for sound' })).toBeInTheDocument()
  })

  it('pauses and resumes on a tap, and Replay restarts the clip', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    const one = video(feed, 'Clip 1 of 2')
    await user.click(within(feed).getByRole('button', { name: 'Tap for sound' }))
    await waitFor(() => expect(one.paused).toBe(false))
    await user.click(one)
    expect(one.paused).toBe(true)
    await user.click(one)
    expect(one.paused).toBe(false)
    one.currentTime = 12
    await user.click(within(feed).getByRole('button', { name: 'Replay' }))
    expect(one.currentTime).toBe(0)
    expect(one.paused).toBe(false)
  })

  it('keeps the caption track off by default (clips have burned-in captions), and remembers turning it on', async () => {
    const { server, student, path } = open()
    const first = setup({ path, server, signIn: student.user_id })
    let feed = await openFeed(first.user)
    expect(video(feed, 'Clip 1 of 2').querySelector('track[kind="captions"]')).not.toBeNull()
    const cc = within(feed).getByRole('button', { name: 'Captions' })
    expect(cc).toHaveAttribute('aria-pressed', 'false')
    await first.user.click(cc)
    expect(cc).toHaveAttribute('aria-pressed', 'true')
    first.unmount()
    setup({ path, server, signIn: student.user_id })
    feed = await screen.findByRole('dialog', { name: /Lesson clips/ })
    expect(within(feed).getByRole('button', { name: 'Captions' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('shows the transcript over the feed, pausing the clip until it closes', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    const one = video(feed, 'Clip 1 of 2')
    await waitFor(() => expect(one.paused).toBe(false))
    await user.click(within(feed).getByRole('button', { name: 'Transcript' }))
    const sheet = within(feed).getByRole('dialog', { name: 'Transcript' })
    expect(sheet).toHaveTextContent(/\w{5,}/)
    expect(one.paused).toBe(true)
    await user.click(within(sheet).getByRole('button', { name: 'Close' }))
    expect(within(feed).queryByRole('dialog', { name: 'Transcript' })).not.toBeInTheDocument()
    await waitFor(() => expect(one.paused).toBe(false))
  })

  it('shows the transcript and a retry when a clip fails, and the rest of the feed still works', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    const feed = await openFeed(user)
    fireEvent.error(video(feed, 'Clip 1 of 2'))
    const failed = slide(feed, 'Clip 1 of 2')
    expect(within(failed).getByRole('alert')).toHaveTextContent('Clip unavailable. Read the transcript below, then carry on.')
    expect(within(failed).queryByTestId('clip-video')).not.toBeInTheDocument()
    expect(within(failed).getByTestId('clip-transcript')).toHaveTextContent(/\w{5,}/)
    await user.click(within(failed).getByRole('button', { name: 'Retry' }))
    expect(within(failed).getByTestId('clip-video')).toBeInTheDocument()
    await user.click(within(feed).getByRole('button', { name: 'Next clip' }))
    expect(counter(feed)).toHaveTextContent('Clip 2 of 2')
  })
})
