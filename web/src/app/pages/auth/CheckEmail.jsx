// US-62/63: after sign-up, or when a link is resent. The same page whether or not the account exists.
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useApi } from '../../auth.jsx'
import { Button, useToast } from '../../components/ui.jsx'

export function CheckEmail() {
  const api = useApi()
  const toast = useToast()
  const [params] = useSearchParams()
  const email = params.get('email') ?? ''
  const [busy, setBusy] = useState(false)
  const resend = async () => {
    setBusy(true)
    try {
      await api.resendVerification(email)
      toast('We sent the link again.')
    } catch (err) {
      toast(err.message, { tone: 'error' })
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="page-narrow">
      <h1>Check your UVA email</h1>
      <p className="lede">We sent a link to <strong>{email || 'your email'}</strong>. Open it to confirm your account. It works for 24 hours.</p>
      <p className="muted">Nothing there? Check your junk folder, or send it again.</p>
      <div className="row">
        {email && <Button variant="secondary" loading={busy} onClick={resend}>Send it again</Button>}
        <Link to="/signin">Back to sign in</Link>
      </div>
    </div>
  )
}
