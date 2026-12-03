// US-69: a student's classes, and joining one with a code.
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useApi } from '../../auth.jsx'
import { Alert, Button, EmptyState, Field, Modal, Spinner, useLoad, useToast } from '../../components/ui.jsx'
import { plural } from '../../format.js'

export function JoinDialog({ open, onClose }) {
  const api = useApi()
  const toast = useToast()
  const navigate = useNavigate()
  const [code, setCode] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const join = async (e) => {
    e.preventDefault()
    const clean = code.trim().toUpperCase()
    if (!/^[A-Z0-9]{6}$/.test(clean)) return setError('Class codes are 6 letters and numbers.')
    setBusy(true)
    setError(null)
    try {
      const { class: cls } = await api.joinClass({ code: clean })
      toast(`You joined ${cls.name}.`)
      onClose()
      navigate(`/student/classes/${cls.class_id}`)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }
  return (
    <Modal open={open} title="Join a class" onClose={onClose}>
      <form className="stack" onSubmit={join} noValidate>
        <Field label="Class code" hint="6 letters and numbers, from your teacher." autoComplete="off" autoCapitalize="characters"
          maxLength={6} className="mono" value={code} onChange={(e) => setCode(e.target.value)} error={error} />
        <div className="modal-foot">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy}>Join</Button>
        </div>
      </form>
    </Modal>
  )
}

export function StudentDashboard() {
  const api = useApi()
  const { data, error, loading } = useLoad(() => api.classes(), [api])
  const [joining, setJoining] = useState(false)
  return (
    <div className="container page">
      <div className="page-head">
        <div>
          <p className="eyebrow">Student</p>
          <h1>Your classes</h1>
        </div>
        <Button onClick={() => setJoining(true)}>Join a class</Button>
      </div>
      {loading && !data ? <Spinner /> : error ? <Alert>{error.message}</Alert> : data.classes.length === 0 ? (
        <EmptyState title="No classes yet" action={<Button variant="secondary" onClick={() => setJoining(true)}>Enter a class code</Button>}>
          Ask your teacher for the class code or link.
        </EmptyState>
      ) : (
        <ul className="grid" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {data.classes.map((c) => (
            <li key={c.class_id}>
              <Link to={`/student/classes/${c.class_id}`} className="card card-link">
                <h2 className="card-title">{c.name}</h2>
                <p className="muted" style={{ margin: '8px 0 0' }}>{[c.teacher_name, plural(c.unit_count, 'unit')].filter(Boolean).join(' · ')}</p>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {joining && <JoinDialog open onClose={() => setJoining(false)} />}
    </div>
  )
}
