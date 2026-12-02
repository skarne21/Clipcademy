// US-79/US-80: admin view of feedback (filter by rating) and the Premium waitlist. Text is shown as text, never HTML.
import { useState } from 'react'
import { useApi } from '../auth.jsx'
import { Alert, Card, EmptyState, Field, Spinner, useLoad } from '../components/ui.jsx'
import { when } from '../format.js'

export function Admin() {
  const api = useApi()
  const [rating, setRating] = useState('')
  const feedback = useLoad(() => api.adminFeedback({ rating }), [api, rating])
  const waitlist = useLoad(() => api.adminWaitlist(), [api])
  const denied = feedback.error?.status === 403 || waitlist.error?.status === 403
  if (denied) return <div className="page-narrow"><h1>Admin</h1><Alert>Admins only.</Alert></div>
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
      </div>
    </div>
  )
}
