// US-66: your details, replay the walkthrough, and delete the account (type your email to confirm).
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../../auth.jsx'
import { Button, Card, Field, Modal } from '../../components/ui.jsx'

export function Account() {
  const { api, user, signOut } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function remove(e) {
    e.preventDefault()
    if (confirm.trim().toLowerCase() !== user.email.toLowerCase()) { setError('Type your email exactly as shown.'); return }
    setBusy(true)
    setError(null)
    try {
      await api.deleteAccount()
      await signOut(() => navigate('/'))
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <div className="container page" style={{ maxWidth: 760 }}>
      <h1>Account</h1>
      <div className="stack">
        <Card title="Your details">
          <dl className="stack" style={{ gap: 8, margin: 0 }}>
            <div><dt className="muted small">Name</dt><dd style={{ margin: 0 }}>{user.display_name}</dd></div>
            <div><dt className="muted small">Email</dt><dd style={{ margin: 0 }}>{user.email}</dd></div>
            <div><dt className="muted small">Role</dt><dd style={{ margin: 0 }}>{user.role === 'teacher' ? 'Teacher' : 'Student'}</dd></div>
            {user.role === 'teacher' && <div><dt className="muted small">Plan</dt><dd style={{ margin: 0 }}>{user.plan === 'premium' ? 'Premium' : 'Free'} · <Link to="/premium">Compare plans</Link></dd></div>}
          </dl>
        </Card>
        <Card title="Walkthrough">
          <p className="muted">Replay the tour any time.</p>
          <div className="row">
            {user.role === 'teacher' && <Link className="btn btn-secondary" to="/tour/teacher">Teacher tour</Link>}
            <Link className="btn btn-secondary" to="/tour/student">Student tour</Link>
          </div>
        </Card>
        <Card title="Delete account">
          <p className="muted">This removes your name, email and account data. For teachers, it also removes their classes, units, uploaded notes and generated media. It can’t be undone.</p>
          <Button variant="danger" onClick={() => setOpen(true)}>Delete my account</Button>
        </Card>
      </div>
      <Modal open={open} title="Delete your account?" onClose={() => { setOpen(false); setError(null); setConfirm('') }}>
        <form className="stack" onSubmit={remove}>
          <p>{user.role === 'teacher'
            ? 'Your classes, units, uploaded notes and generated media will be removed.'
            : 'Your class memberships and progress will be removed.'} To confirm, type <strong>{user.email}</strong>.</p>
          <Field label="Your email" type="email" autoComplete="off" value={confirm}
            onChange={(e) => setConfirm(e.target.value)} error={error} />
          <div className="modal-foot">
            <Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" variant="danger" loading={busy} disabled={!confirm.trim()}>Delete account</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
