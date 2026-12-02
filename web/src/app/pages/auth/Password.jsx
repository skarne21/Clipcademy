// US-64: forgot password (always the same answer) and the reset page reached from the emailed link.
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useApi } from '../../auth.jsx'
import { Alert, Button, Field, useToast } from '../../components/ui.jsx'

export function ForgotPassword() {
  const api = useApi()
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.forgotPassword({ email: email.trim().toLowerCase() })
      setSent(true)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="page-narrow">
      <h1>Reset your password</h1>
      {sent ? (
        <>
          <p className="lede">If that account exists, we sent a reset link.</p>
          <p className="muted">The link works for one hour. <Link to="/signin">Back to sign in</Link></p>
        </>
      ) : (
        <>
          <Alert>{error?.message}</Alert>
          <form className="stack" onSubmit={submit}>
            <Field label="UVA email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            <Button type="submit" loading={busy}>Send reset link</Button>
          </form>
        </>
      )}
    </div>
  )
}

export function ResetPassword() {
  const api = useApi()
  const toast = useToast()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  async function submit(e) {
    e.preventDefault()
    if (password.length < 10) return setError({ field: 'password', message: 'Use at least 10 characters.' })
    setBusy(true)
    setError(null)
    try {
      await api.resetPassword({ token: params.get('token') ?? '', password })
      toast('Password changed. Sign in with your new password.')
      navigate('/signin', { replace: true })
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }
  const tokenProblem = error && !error.field
  return (
    <div className="page-narrow">
      <h1>Choose a new password</h1>
      <p className="muted">Changing it signs you out everywhere else.</p>
      <Alert action={error?.code === 'TOKEN_INVALID' && <Link to="/forgot">Get a new link</Link>}>{tokenProblem && error.message}</Alert>
      <form className="stack" onSubmit={submit} noValidate>
        <Field label="New password" type="password" autoComplete="new-password" hint="At least 10 characters."
          value={password} onChange={(e) => setPassword(e.target.value)} error={error?.field === 'password' ? error.message : null} />
        <Button type="submit" loading={busy}>Save new password</Button>
      </form>
    </div>
  )
}
