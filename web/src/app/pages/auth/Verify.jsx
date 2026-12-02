// US-63: the emailed link signs the user in. An expired or used link explains itself and offers a new one.
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { homeFor, useAuth } from '../../auth.jsx'
import { Alert, Button, Field, Spinner } from '../../components/ui.jsx'
import { takePendingJoin } from '../student/JoinPage.jsx'

export function Verify() {
  const { api, setUser } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [error, setError] = useState(null)
  const [email, setEmail] = useState('')
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return // the link is single-use: never send it twice (React StrictMode runs effects twice)
    started.current = true
    api.verifyEmail(params.get('token') ?? '')
      .then(({ user }) => {
        setUser(user)
        const join = takePendingJoin()
        navigate(join && user.role === 'student' ? `/join/${join}` : homeFor(user), { replace: true })
      })
      .catch((err) => setError(err))
  }, [api, navigate, params, setUser])

  const resend = async (e) => {
    e.preventDefault()
    await api.resendVerification(email.trim()).catch(() => {})
    navigate(`/check-email?email=${encodeURIComponent(email.trim().toLowerCase())}`)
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
