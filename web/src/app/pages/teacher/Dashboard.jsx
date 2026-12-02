// US-67: a teacher's classes, and creating a new one.
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useApi } from '../../auth.jsx'
import { Alert, Button, Card, EmptyState, Field, Spinner, useLoad } from '../../components/ui.jsx'
import { plural } from '../../format.js'

export function TeacherDashboard() {
  const api = useApi()
  const navigate = useNavigate()
  const { data, error, loading } = useLoad(() => api.classes(), [api])
  const [name, setName] = useState('')
  const [fieldError, setFieldError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function create(e) {
    e.preventDefault()
    if (!name.trim()) return setFieldError('Give the class a name.')
    setBusy(true)
    setFieldError(null)
    try {
      const { class: cls } = await api.createClass({ name: name.trim() })
      navigate(`/teacher/classes/${cls.class_id}`)
    } catch (err) {
      setFieldError(err.message)
      setBusy(false)
    }
  }

  return (
    <div className="container page">
      <div className="page-head">
        <div>
          <p className="eyebrow">Teacher</p>
          <h1>Your classes</h1>
        </div>
      </div>
      <div className="stack">
        <Card title="New class">
          <form className="row" onSubmit={create} noValidate style={{ alignItems: 'flex-start' }}>
            <Field label="Class name" placeholder="e.g. BIOL 2100 Fall 2026" maxLength={120} value={name}
              onChange={(e) => setName(e.target.value)} error={fieldError} hint="Students see this name." className="grow" />
            <Button type="submit" loading={busy} style={{ marginTop: 28 }}>Create class</Button>
          </form>
        </Card>
        {loading && !data ? <Spinner /> : error ? <Alert>{error.message}</Alert> : data.classes.length === 0 ? (
          <EmptyState title="No classes yet">Create your first class to get a code to share with students.</EmptyState>
        ) : (
          <ul className="grid" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
            {data.classes.map((c) => (
              <li key={c.class_id}>
                <Link to={`/teacher/classes/${c.class_id}`} className="card card-link">
                  <h2 className="card-title">{c.name}</h2>
                  <p className="muted" style={{ margin: '8px 0 0' }}>{plural(c.unit_count, 'unit')} · {plural(c.student_count, 'student')}</p>
                  <p className="small muted mono" style={{ margin: '4px 0 0' }}>Code {c.join_code}</p>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
