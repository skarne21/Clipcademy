// US-79/US-80: admin view of feedback (filter by rating) and the Premium waitlist. Text is shown as text, never HTML.
// The backend guards these lists with the server's admin token (CLIPCADEMY_ADMIN_TOKEN), not an admin account, so the
// page asks for the token and keeps it for this browser.
import { useEffect, useState } from 'react'
import { useApi } from '../auth.jsx'
import { Alert, Button, Card, EmptyState, Field, Spinner, useLoad } from '../components/ui.jsx'
import { when } from '../format.js'

function TokenForm({ onSave, rejected }) {
  const [token, setToken] = useState('')
  return (
    <div className="page-narrow">
      <h1>Admin</h1>
      {rejected && <Alert>Admins only. That admin token wasn’t accepted.</Alert>}
      <form className="stack" onSubmit={(e) => { e.preventDefault(); onSave(token.trim()) }}>
        <Field label="Admin token" type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)}
          hint="The server’s CLIPCADEMY_ADMIN_TOKEN. Kept in this browser only." />
        <Button type="submit" disabled={!token.trim()}>Open admin</Button>
      </form>
    </div>
  )
}

export function Admin() {
  const api = useApi()
  const [hasToken, setHasToken] = useState(() => api.hasAdminToken())
  const [rejected, setRejected] = useState(false)
  if (!hasToken) return <TokenForm rejected={rejected} onSave={(t) => { api.setAdminToken(t); setRejected(false); setHasToken(true) }} />
  return <AdminLists onDenied={() => { api.setAdminToken(null); setRejected(true); setHasToken(false) }} />
}

function AdminLists({ onDenied }) {
  const api = useApi()
  const [rating, setRating] = useState('')
  const feedback = useLoad(() => api.adminFeedback({ rating }), [api, rating])
  const waitlist = useLoad(() => api.adminWaitlist(), [api])
  const studentAnalytics = useLoad(() => api.adminStudentAnalytics(), [api])
  const denied = [feedback, waitlist, studentAnalytics].some((result) => [401, 403].includes(result.error?.status))
  useEffect(() => { if (denied) onDenied() }, [denied, onDenied])
  if (denied) return null
  return (
    <div className="container page">
      <h1>Admin</h1>
      <div className="stack">
        <Card title="Feedback" actions={
          <Field as="select" label="Rating" value={rating} onChange={(e) => setRating(e.target.value)}>
            <option value="">All ratings</option>
            {[5, 4, 3, 2, 1].map((n) => <option key={n} value={String(n)}>{n}</option>)}
          </Field>}>
          {feedback.error ? <Alert>{feedback.error.message}</Alert> : !feedback.data ? <Spinner /> : feedback.data.items.length === 0
            ? <EmptyState title="No feedback yet" /> : (
              <div className="table-wrap">
                <table>
                  <caption className="visually-hidden">Feedback</caption>
                  <thead><tr><th scope="col">Rating</th><th scope="col">Comment</th><th scope="col">Email</th><th scope="col">Page</th><th scope="col">Received</th></tr></thead>
                  <tbody>
                    {feedback.data.items.map((f) => (
                      <tr key={f.feedback_id}>
                        <td>{f.rating} ★</td><td style={{ whiteSpace: 'pre-wrap' }}>{f.text}</td><td>{f.email ?? '–'}</td><td>{f.page ?? '–'}</td><td>{when(f.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
        </Card>
        <Card title="Premium waitlist">
          {waitlist.error ? <Alert>{waitlist.error.message}</Alert> : !waitlist.data ? <Spinner /> : waitlist.data.items.length === 0
            ? <EmptyState title="Nobody on the waitlist yet" /> : (
              <div className="table-wrap">
                <table>
                  <caption className="visually-hidden">Waitlist</caption>
                  <thead><tr><th scope="col">Email</th><th scope="col">Role</th><th scope="col">School</th><th scope="col">Joined</th></tr></thead>
                  <tbody>
                    {waitlist.data.items.map((w) => <tr key={w.email}><td>{w.email}</td><td>{w.role}</td><td>{w.school ?? '–'}</td><td>{when(w.created_at)}</td></tr>)}
                  </tbody>
                </table>
              </div>
            )}
        </Card>
        <Card title="Student study metrics">
          {studentAnalytics.error ? <Alert>{studentAnalytics.error.message}</Alert> : !studentAnalytics.data ? <Spinner /> : <>
            <div className="row">
              <p>Activated students: <strong>{studentAnalytics.data.retention.activated_users}</strong></p>
              <p>Returned in 7 days: <strong>{studentAnalytics.data.retention.retained_7_day_users}</strong></p>
              <p>Returned in 30 days: <strong>{studentAnalytics.data.retention.retained_30_day_users}</strong></p>
              <p>Estimated generation cost: <strong>${studentAnalytics.data.generation_costs.estimated_provider_cost_usd.toFixed(2)}</strong></p>
            </div>
            {studentAnalytics.data.events.length === 0 ? <EmptyState title="No student study events yet" /> : (
              <div className="table-wrap">
                <table>
                  <caption className="visually-hidden">Student study metrics</caption>
                  <thead><tr><th scope="col">Event</th><th scope="col">Count</th><th scope="col">Students</th></tr></thead>
                  <tbody>{studentAnalytics.data.events.map((event) => <tr key={event.event_name}>
                    <td>{event.event_name}</td><td>{event.count}</td><td>{event.users}</td>
                  </tr>)}</tbody>
                </table>
              </div>
            )}
          </>}
        </Card>
      </div>
    </div>
  )
}
