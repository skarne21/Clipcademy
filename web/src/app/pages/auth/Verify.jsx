// US-63: the emailed link confirms the address; then the person signs in (the backend does not sign in from the link).
// An expired or used link explains itself and offers a new one.
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../../auth.jsx'
import { Alert, Button, Field, Spinner } from '../../components/ui.jsx'
import { peekPendingJoin } from '../student/JoinPage.jsx'

export function Verify() {
  const { api } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [error, setError] = useState(null)
  const [done, setDone] = useState(false)
  const [email, setEmail] = useState('')
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return // the link is single-use: never send it twice (React StrictMode runs effects twice)
    started.current = true
    api.verifyEmail(params.get('token') ?? '')
      .then(() => setDone(true))
      .catch((err) => setError(err))
  }, [api, params])

  const resend = async (e) => {
    e.preventDefault()
    await api.resendVerification(email.trim()).catch(() => {})
    navigate(`/check-email?email=${encodeURIComponent(email.trim().toLowerCase())}`)
  }

  if (done) {
    // A share link opened before sign-up still finishes joining after sign-in (JoinPage keeps the code).
    const join = peekPendingJoin()
    return (
      <div className="page-narrow">
        <h1>Email confirmed</h1>
        <p className="lede">Your UVA email is confirmed. Sign in to {join ? 'join the class' : 'get started'}.</p>
        <Link className="btn btn-primary" to="/signin" state={join ? { from: `/join/${join}` } : undefined}>Sign in</Link>
      </div>
    )
  }
  if (!error) return <div className="page-narrow"><h1>Confirming your email</h1><Spinner label="One moment…" /></div>
  return (
    <div className="page-narrow">
      <h1>Confirm your email</h1>
      <Alert>{error.message}</Alert>
      <form className="stack" onSubmit={resend}>
        <Field label="UVA email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        <Button type="submit">Send a new link</Button>
      </form>
    </div>
  )
}
