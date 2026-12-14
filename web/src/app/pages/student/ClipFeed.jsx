// The student's clip feed (US-85, US-86, US-87), ported from the Alpha study feed (web/src/main.js) to React.
// Full-screen 9:16 clips, swiped, scrolled or arrowed one at a time like a short-video feed. Native scroll snapping
// does the swiping; an IntersectionObserver says which slide is on screen. When a clip ends the feed moves on by
// itself; reaching the end card after the last clip calls onDone. Clips autoplay muted with one tap for sound.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

const BEAT_MS = 600 // a short pause after a clip ends before the feed moves on
const SOUND_KEY = 'clipcademy-sound' // this browser session: once sound is on, it stays on
// Remembered: the caption track is off by default because every clip already has burned-in word captions.
const CAPTIONS_KEY = 'clipcademy-captions'

const read = (store, key) => { try { return store.getItem(key) } catch { return null } }
const write = (store, key, value) => { try { value == null ? store.removeItem(key) : store.setItem(key, value) } catch { /* private window */ } }
// Caption cues end at 70% of the frame, clear of the clip title and the bottom bar that cover the usual spot.
const liftCues = (e) => {
  for (const cue of e.currentTarget.track?.cues ?? []) Object.assign(cue, { snapToLines: false, line: 70, lineAlign: 'end' })
}
const reducedMotion = () => !!window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches

const ICONS = {
  replay: 'M4 12a8 8 0 1 0 2.4-5.7M4 4v4.5h4.5',
  captions: 'M3 6h18v12H3zM7 11h4M7 14h3M13 11h4M13 14h3',
  transcript: 'M6 4h12v16H6zM9 8h6M9 11h6M9 14h4',
  muted: 'M4 10v4h4l5 4V6L8 10zM16 10l4 4M20 10l-4 4',
  up: 'M6 15l6-6 6 6',
  down: 'M6 9l6 6 6-6',
}
const Icon = ({ name }) => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d={ICONS[name]} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)
function SideButton({ icon, label, ...rest }) {
  return <button type="button" className="feed-side" {...rest}><Icon name={icon} /><span>{label}</span></button>
}

export function ClipFeed({ clips, name, kind = 'lesson', start = 0, endText, doneLabel, onDone, onIndex, onView }) {
  const total = clips.length
  const first = Math.max(0, Math.min(start, total - 1))
  const slideName = (i) => (kind === 'followup' && total === 1 ? 'Explanation' : `Clip ${i + 1} of ${total}`)

  const [active, setActive] = useState(first)
  const [moved, setMoved] = useState(false)
  const [fraction, setFraction] = useState(0)
  const [sound, setSoundState] = useState(() => read(sessionStorage, SOUND_KEY) === 'on')
  const [captions, setCaptionsState] = useState(() => read(localStorage, CAPTIONS_KEY) === 'on')
  const [failed, setFailed] = useState({})
  const [attempt, setAttempt] = useState({})
  const [transcript, setTranscript] = useState(false)

  const scroller = useRef(null)
  const slides = useRef([])
  const videos = useRef([])
  const viewed = useRef(new Set())
  // Event handlers and the observer read the latest values from here rather than from stale closures.
  const live = useRef({})
  live.current = { active, sound, transcript, onDone, onIndex, onView, total }

  const setSound = (on) => { setSoundState(on); write(sessionStorage, SOUND_KEY, on ? 'on' : null) }
  const setCaptions = (on) => { setCaptionsState(on); write(localStorage, CAPTIONS_KEY, on ? 'on' : 'off') }

  // A slide came on screen (by swipe, key, button or by itself).
  const activate = useCallback((i) => {
    const { active: now, total: n } = live.current
    if (i === now) return
    if (i >= n) return live.current.onDone()
    live.current.active = i
    setActive(i)
    setMoved(true)
    setFraction(0)
    live.current.onIndex?.(i)
  }, [])

  const goTo = useCallback((i, behavior = reducedMotion() ? 'auto' : 'smooth') => {
    const target = Math.max(0, Math.min(i, live.current.total))
    const el = slides.current[target]
    if (el) scroller.current?.scrollTo?.({ top: el.offsetTop, behavior })
    activate(target)
  }, [activate])

  // Open on the saved clip, then let the observer follow the swipes.
  useLayoutEffect(() => {
    const el = scroller.current
    if (el && slides.current[first]) el.scrollTop = slides.current[first].offsetTop
    el?.focus({ preventScroll: true }) // arrow keys and Page Down move between clips
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return undefined
    const io = new IntersectionObserver((entries) => {
      const seen = entries.find((e) => e.isIntersecting)
      if (seen) activate(slides.current.indexOf(seen.target))
    }, { root: scroller.current, threshold: 0.6 })
    for (const s of slides.current) if (s) io.observe(s)
    return () => io.disconnect()
  }, [activate])

  // The page behind the feed doesn't scroll while it is open.
  useEffect(() => {
    const before = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = before }
  }, [])

  const play = useCallback((v) => {
    if (!v) return
    v.muted = !live.current.sound
    v.play()?.catch?.(() => {
      if (v.muted) return // no autoplay at all here; a tap on the clip starts it
      setSound(false) // sound was refused without a tap: play muted and offer the button
      v.muted = true
      v.play()?.catch?.(() => {})
    })
  }, [])

  // Only the clip on screen plays; it restarts each time it comes back on screen.
  useEffect(() => {
    const v = videos.current[active]
    if (v) v.currentTime = 0
  }, [active, attempt])
  useEffect(() => {
    videos.current.forEach((v, j) => {
      if (!v) return
      if (j === active && !transcript && !document.hidden) play(v)
      else v.pause()
    })
  }, [active, sound, transcript, failed, attempt, play])

  // Pause while the tab is hidden; carry on when it comes back.
  useEffect(() => {
    const onVisibility = () => {
      const v = videos.current[live.current.active]
      if (!v) return
      if (document.hidden) v.pause()
      else if (!live.current.transcript) play(v)
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => document.removeEventListener('visibilitychange', onVisibility)
  }, [play])

  // Each clip that comes on screen counts as viewed once.
  useEffect(() => {
    if (viewed.current.has(active)) return
    viewed.current.add(active)
    live.current.onView?.(clips[active])
  }, [active, clips])

  useEffect(() => {
    for (const v of videos.current) {
      const t = v?.textTracks?.[0]
      if (t) t.mode = captions ? 'showing' : 'hidden'
    }
  }, [captions, active, attempt])

  const ended = (j) => {
    if (live.current.active !== j) return
    setFraction(1)
    setTimeout(() => {
      if (live.current.active === j && !live.current.transcript) goTo(j + 1)
    }, BEAT_MS)
  }

  const tap = (v) => {
    if (v.muted) return setSound(true)
    if (v.paused) play(v)
    else v.pause()
  }

  const onKeyDown = (e) => {
    if (e.key === 'Escape') {
      e.preventDefault()
      return transcript ? setTranscript(false) : onDone()
    }
    if (transcript || e.target !== scroller.current) return
    if (e.key === 'ArrowDown' || e.key === 'PageDown') { e.preventDefault(); goTo(active + 1) }
    if (e.key === 'ArrowUp' || e.key === 'PageUp') { e.preventDefault(); goTo(active - 1) }
  }

  const clip = clips[active]
  const fill = (j) => (j < active ? 1 : j > active ? 0 : fraction)
  const showHint = kind === 'lesson' && total > 1 && active === 0 && !moved

  return createPortal(
    <div className="feed" role="dialog" aria-modal="true" aria-label={name} onKeyDown={onKeyDown}>
      <div className="feed-scroll" ref={scroller} tabIndex={0} aria-label="Clips. Swipe up for the next one, or use the arrow keys.">
        {clips.map((c, j) => (
          <section key={j} className="feed-slide" aria-label={slideName(j)} ref={(el) => { slides.current[j] = el }}>
            <div className="feed-frame">
              {failed[j] ? (
                <div className="feed-failed">
                  <p role="alert">Clip unavailable. Read the transcript below, then carry on.</p>
                  <p className="feed-failed-text" data-testid="clip-transcript">{c.transcript || 'No transcript for this clip.'}</p>
                  <button type="button" className="btn btn-secondary btn-sm"
                    onClick={() => { setFailed((f) => ({ ...f, [j]: false })); setAttempt((a) => ({ ...a, [j]: (a[j] ?? 0) + 1 })) }}>Retry</button>
                </div>
              ) : (
                <video key={attempt[j] ?? 0} data-testid="clip-video" src={c.video_url} playsInline muted preload="auto"
                  ref={(el) => { videos.current[j] = el }}
                  onClick={(e) => tap(e.currentTarget)}
                  onEnded={() => ended(j)}
                  onTimeUpdate={(e) => { const v = e.currentTarget; if (j === live.current.active && v.duration) setFraction(Math.min(1, v.currentTime / v.duration)) }}
                  onError={() => { videos.current[j] = null; setFailed((f) => ({ ...f, [j]: true })) }}>
                  {c.captions_url && <track kind="captions" src={c.captions_url} srcLang="en" label="English" default={captions} onLoad={liftCues} />}
                </video>
              )}
              <h2 className="feed-title">{c.title}</h2>
              {c.source_refs?.length > 0 && <p className="muted small">Sources: {c.source_refs.join(', ')}</p>}
            </div>
          </section>
        ))}
        <section className="feed-slide" aria-label="Question" ref={(el) => { slides.current[total] = el }}>
          <div className="feed-frame feed-end"><p>{endText}</p></div>
        </section>
      </div>

      <div className="feed-hud feed-frame">
        <div className="feed-top">
          <div className="feed-segments" aria-hidden="true">
            {clips.map((_, j) => (
              <span key={j} className="feed-segment" data-testid="clip-segment">
                <span className="feed-fill" style={{ transform: `scaleX(${fill(j)})` }} />
              </span>
            ))}
          </div>
          <div className="feed-row">
            <span role="status" aria-label="Clip position">{slideName(active)}</span>
          </div>
          {!sound && <button type="button" className="feed-sound" onClick={() => setSound(true)}><Icon name="muted" />Tap for sound</button>}
        </div>

        <div className="feed-rail">
          <SideButton icon="replay" label="Replay" onClick={() => { const v = videos.current[active]; if (v) { v.currentTime = 0; play(v) } }} />
          <SideButton icon="captions" label="Captions" aria-pressed={String(captions)} onClick={() => setCaptions(!captions)} />
          <SideButton icon="transcript" label="Transcript" onClick={() => setTranscript(true)} />
          {active < total - 1 && <SideButton icon="down" label="Next clip" onClick={() => goTo(active + 1)} />}
        </div>

        <div className="feed-bottom">
          {showHint && <p className="feed-hint"><Icon name="up" />Swipe up for the next clip</p>}
          <button type="button" className="btn btn-primary feed-done" onClick={onDone}>{doneLabel}</button>
        </div>
      </div>

      {transcript && (
        <div className="feed-sheet" role="dialog" aria-label="Transcript">
          <h2>Transcript</h2>
          <p>{clip?.transcript || 'No transcript for this clip yet.'}</p>
          <button type="button" className="btn btn-secondary" onClick={() => { setTranscript(false); scroller.current?.focus({ preventScroll: true }) }}>Close</button>
        </div>
      )}
    </div>,
    document.body,
  )
}
