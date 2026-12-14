// US-62/112: sign up with a verified email, password, name, age confirmation and role.
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { isValidEmail } from '../../api/client.js'
import { useApi } from '../../auth.jsx'
import { Alert, Button, Field } from '../../components/ui.jsx'

export function validateSignUp({ email, password, display_name, age, role }) {
  const errors = {}
  if (!isValidEmail(email)) errors.email = 'Enter a valid email address.'
  if ((password ?? '').length < 10) errors.password = 'Use at least 10 characters.'
  if (!display_name?.trim()) errors.display_name = 'Enter your name.'
  if (!Number.isInteger(Number(age)) || Number(age) < 18 || Number(age) > 120) errors.age = 'You must be at least 18 to create an account.'
  if (!['teacher', 'student'].includes(role)) errors.role = 'Choose teacher or student.'
  return errors
}

export function SignUp() {
  const api = useApi()
  const navigate = useNavigate()
  const [form, setForm] = useState({ email: '', password: '', display_name: '', age: '', role: '' })
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))

  async function submit(e) {
    e.preventDefault()
    const found = validateSignUp(form)
    setErrors(found)
    if (Object.keys(found).length) return
    setBusy(true)
    try {
      const email = form.email.trim().toLowerCase()
      await api.signUp({ ...form, email, age: Number(form.age), display_name: form.display_name.trim() })
      navigate(`/check-email?email=${encodeURIComponent(email)}`)
    } catch (err) {
      setErrors(err.field ? { [err.field]: err.message } : { _: err.message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page-narrow">
      <h1>Create your account</h1>
      <p className="muted">For students and teachers at any school. We’ll email you a link to confirm your account.</p>
      <Alert>{errors._}</Alert>
      <form className="stack" onSubmit={submit} noValidate>
        <Field label="Email" name="email" type="email" autoComplete="email" placeholder="you@example.edu"
          value={form.email} onChange={set('email')} error={errors.email} />
        <Field label="Password" name="password" type="password" autoComplete="new-password" hint="At least 10 characters."
          value={form.password} onChange={set('password')} error={errors.password} />
        <Field label="Your name" name="display_name" autoComplete="name" hint="Your teacher and classmates see this."
          value={form.display_name} onChange={set('display_name')} error={errors.display_name} />
        <Field label="Age" name="age" type="number" min="18" max="120" step="1" inputMode="numeric" autoComplete="off" required
          hint="You must be 18 or older. We store that you confirmed the minimum age, not your exact age."
          value={form.age} onChange={set('age')} error={errors.age} />
        <fieldset aria-describedby={errors.role ? 'role-error' : undefined}>
          <legend>I am a</legend>
          <div className="stack" style={{ gap: 8 }}>
            {[['teacher', 'Teacher', 'I run classes and upload notes.'], ['student', 'Student', 'I join my teacher’s classes.']].map(([value, label, hint]) => (
              <label key={value} className="radio-card">
                <input type="radio" name="role" value={value} checked={form.role === value} onChange={set('role')} />
                <span><strong>{label}</strong> <span className="muted">— {hint}</span></span>
              </label>
            ))}
          </div>
          {errors.role && <p id="role-error" className="field-error">{errors.role}</p>}
        </fieldset>
        <p className="small muted">
          By creating an account you agree to how we handle your data, described in our{' '}
          <Link to="/privacy">privacy notice</Link>.
        </p>
        <Button type="submit" loading={busy}>Create account</Button>
      </form>
      <p className="muted" style={{ marginTop: 24 }}>Already have an account? <Link to="/signin">Sign in</Link></p>
    </div>
  )
}
