// US-63/64: email and password, then an emailed 6-digit code when this device is new to the account.
import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { homeFor, useAuth } from '../../auth.jsx'
import { Alert, Button, Field } from '../../components/ui.jsx'

export function SignIn() {
  const { api, setUser } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const from = location.state?.from
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [challenge, setChallenge] = useState(null)
  const [code, setCode] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const done = ({ user }) => {
    setUser(user)
    navigate(from && from !== '/signin' ? from : homeFor(user), { replace: true })
  }

  async function submit(e) {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      const result = await api.signIn({ email: email.trim().toLowerCase(), password })
      if (result.status === 'code_required') setChallenge(result.challenge_id)
      else done(result)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  async function submitCode(e) {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      done(await api.signInCode({ challenge_id: challenge, code }))
    } catch (err) {
      setError(err)
      if (err.code === 'CODE_EXPIRED') { setChallenge(null); setCode('') }
    } finally {
      setBusy(false)
    }
  }

  const resend = async () => {
    await api.resendVerification(email.trim()).catch(() => {})
    navigate(`/check-email?email=${encodeURIComponent(email.trim().toLowerCase())}`)
  }

  if (challenge) {
    return (
      <div className="page-narrow">
        <h1>Enter the 6-digit code</h1>
        <p className="muted">This device is new to your account, so we emailed a code to <strong>{email}</strong>. We’ll remember this device for 30 days.</p>
        <Alert>{error?.message}</Alert>
        <form className="stack" onSubmit={submitCode}>
          <Field label="Code from your email" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
            value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))} autoFocus />
          <Button type="submit" loading={busy} disabled={code.length !== 6}>Confirm</Button>
        </form>
        <p style={{ marginTop: 16 }}><button type="button" className="btn-link" onClick={() => { setChallenge(null); setCode(''); setError(null) }}>Start again</button></p>
      </div>
    )
  }

  return (
    <div className="page-narrow">
      <h1>Sign in</h1>
      <p className="muted">Use the email address you verified when creating your account.</p>
      <Alert action={error?.code === 'INVALID_CREDENTIALS' && <Button size="sm" variant="secondary" onClick={resend}>Send the link again</Button>}>
        {error?.message}
        {error?.code === 'INVALID_CREDENTIALS' && <> Just signed up? Confirm your email first.</>}
      </Alert>
      <form className="stack" onSubmit={submit}>
        <Field label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field label="Password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        <div className="row-between">
          <Link to="/forgot">Forgot password?</Link>
          <Button type="submit" loading={busy}>Sign in</Button>
        </div>
      </form>
      <p className="muted" style={{ marginTop: 24 }}>New to ClipCademy? <Link to="/signup">Create an account</Link></p>
    </div>
  )
}
