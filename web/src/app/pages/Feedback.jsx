// US-80: anyone can send a 1–5 rating, a comment and (optionally) an email. Stored in the database (POST /feedback).
import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useAuth } from '../auth.jsx'
import { Alert, Button, Field } from '../components/ui.jsx'

export function Feedback() {
  const { api, user } = useAuth()
  const location = useLocation()
  const [rating, setRating] = useState(null)
  const [text, setText] = useState('')
  const [email, setEmail] = useState(user?.email ?? '')
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [sent, setSent] = useState(false)
  useEffect(() => { if (user?.email) setEmail((e) => e || user.email) }, [user]) // the session loads after first render

  async function submit(e) {
    e.preventDefault()
    const found = {}
    if (!rating) found.rating = 'Pick a rating from 1 to 5.'
    if (!text.trim()) found.text = 'Tell us what you think.'
    setErrors(found)
    if (Object.keys(found).length) return
    setBusy(true)
    try {
      await api.sendFeedback({ rating, text: text.trim(), email: email.trim(), page: location.state?.from ?? null })
      setSent(true)
    } catch (err) {
      setErrors(err.field ? { [err.field]: err.message } : { _: err.message })
    } finally {
      setBusy(false)
    }
  }

  if (sent) {
    return (
      <div className="page-narrow">
        <h1>Thanks — we read every message.</h1>
        <p className="muted">{email.trim() ? 'If you asked a question, we’ll reply by email.' : 'Leave an email next time if you’d like a reply.'}</p>
        <Link to="/" className="btn btn-secondary">Back to ClipCademy</Link>
      </div>
    )
  }
  return (
    <div className="page-narrow">
      <h1>Send feedback</h1>
      <p className="muted">Tell us what works, what’s confusing, or what you’d like next.</p>
      <Alert>{errors._}</Alert>
      <form className="stack" onSubmit={submit} noValidate>
        <fieldset aria-describedby={errors.rating ? 'rating-error' : undefined}>
          <legend>How would you rate ClipCademy?</legend>
          <div className="choice-row">
            {[1, 2, 3, 4, 5].map((n) => (
              <label key={n} className="radio-card" style={{ minWidth: 64, justifyContent: 'center' }}>
                <input type="radio" name="rating" value={n} checked={rating === n} onChange={() => setRating(n)} aria-label={`${n} star${n === 1 ? '' : 's'}`} />
                <span aria-hidden="true">{n} ★</span>
              </label>
            ))}
          </div>
          {errors.rating && <p id="rating-error" className="field-error">{errors.rating}</p>}
        </fieldset>
        <Field as="textarea" label="What should we know?" maxLength={2000} value={text} onChange={(e) => setText(e.target.value)}
          error={errors.text} hint={`${text.length} / 2,000`} />
        <Field label="Email (optional)" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)}
          error={errors.email} hint="Only if you’d like a reply." />
        <Button type="submit" loading={busy}>Send feedback</Button>
      </form>
    </div>
  )
}
