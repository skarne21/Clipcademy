// Mock mode only: the emails the mock server "sent" (verification links, sign-in codes, reset links), so the account
// flows can be tried locally without an email provider. Never part of a production build.
import { useEffect, useState } from 'react'

export function DevMail({ server }) {
  const [, tick] = useState(0)
  useEffect(() => {
    const t = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(t)
  }, [])
  const mail = [...server.outbox].reverse().slice(0, 8)
  return (
    <details className="devmail">
      <summary>Dev mail ({server.outbox.length})</summary>
      <div className="card">
        <p className="small muted">Mock API: emails are shown here instead of being sent. Demo accounts use the password “correct horse”: teacher@virginia.edu, student@virginia.edu, premium@virginia.edu. Admin token: admin-token.</p>
        {mail.length === 0 ? <p className="small">No emails yet.</p> : (
          <ul className="list">
            {mail.map((m, i) => (
              <li key={i} className="list-item" style={{ display: 'block' }}>
                <div className="small muted">To {m.to}</div>
                {m.purpose === 'signin' ? <div>Sign-in code: <strong className="mono">{m.token}</strong></div>
                  : <a href={`/app.html#/${m.purpose === 'verify' ? 'verify' : 'reset'}?token=${encodeURIComponent(m.token)}`}>{m.purpose === 'verify' ? 'Confirm email link' : 'Reset password link'}</a>}
              </li>
            ))}
          </ul>
        )}
        <button type="button" className="btn-link small" onClick={() => { server.reset(); localStorage.clear(); location.reload() }}>Reset mock data</button>
      </div>
    </details>
  )
}
