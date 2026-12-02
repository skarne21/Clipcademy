// US-79: Free vs Premium, "Coming soon", and a waitlist. No payments (FINAL_REFRESH_SPEC.md section 8).
import { useEffect, useState } from 'react'
import { useAuth } from '../auth.jsx'
import { Alert, Badge, Button, Card, Field } from '../components/ui.jsx'
import { PLAN_TABLE } from '../sample/catalog.js'

export function Premium() {
  const { api, user } = useAuth()
  const [email, setEmail] = useState(user?.email ?? '')
  const [role, setRole] = useState(user?.role ?? 'teacher')
  const [school, setSchool] = useState('')
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [joined, setJoined] = useState(false)
  useEffect(() => { // the session loads after first render
    if (!user) return
    setEmail((e) => e || user.email)
    setRole(user.role)
  }, [user])

  async function join(e) {
    e.preventDefault()
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) return setErrors({ email: 'Enter a valid email.' })
    setBusy(true)
    setErrors({})
    try {
      await api.joinWaitlist({ email: email.trim(), role, school: school.trim() })
      setJoined(true)
    } catch (err) {
      setErrors(err.field ? { [err.field]: err.message } : { _: err.message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="container page" style={{ maxWidth: 900 }}>
      <p className="eyebrow">Plans</p>
      <div className="row" style={{ alignItems: 'baseline' }}>
        <h1>Premium</h1>
        <Badge tone="accent">Coming soon</Badge>
      </div>
      <p className="lede">More characters, more styles and more uploads for teachers who use ClipCademy every week. Free stays free.</p>
      {user?.role === 'teacher' && <p>{user.plan === 'premium' ? 'You’re on the Premium plan.' : 'You’re on the Free plan.'}</p>}
      <div className="table-wrap" style={{ margin: '24px 0' }}>
        <table>
          <caption className="visually-hidden">Free and Premium</caption>
          <thead><tr><th scope="col">Feature</th><th scope="col">Free</th><th scope="col">Premium</th></tr></thead>
          <tbody>
            {PLAN_TABLE.map(([feature, free, premium]) => (
              <tr key={feature}><th scope="row">{feature}</th><td>{free}</td><td>{premium}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <Card title="Join the waitlist">
        {joined ? <p role="status">You’re on the list. We’ll email you when Premium opens.</p> : (
          <form className="stack" onSubmit={join} noValidate>
            <Alert>{errors._}</Alert>
            <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
              <Field label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} />
              <Field as="select" label="I am a" value={role} onChange={(e) => setRole(e.target.value)} error={errors.role}>
                <option value="teacher">Teacher</option>
                <option value="student">Student</option>
                <option value="other">Other</option>
              </Field>
              <Field label="School or department (optional)" value={school} maxLength={120} onChange={(e) => setSchool(e.target.value)} />
            </div>
            <p className="small muted" style={{ margin: 0 }}>No payment details now. We’ll only email you about Premium.</p>
            <div><Button type="submit" loading={busy}>Join the waitlist</Button></div>
          </form>
        )}
      </Card>
    </div>
  )
}
