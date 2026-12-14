// US-69: a student's classes, and joining one with a code.
import { useCallback, useEffect, useMemo, useState } from 'react'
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
  const sets = useLoad(() => api.studySets(), [api])
  const [joining, setJoining] = useState(false)
  const [creating, setCreating] = useState(false)
  const [title, setTitle] = useState('')
  const [subject, setSubject] = useState('')
  const [examDate, setExamDate] = useState('')
  const [createError, setCreateError] = useState(null)
  const [saving, setSaving] = useState(false)
  const closeCreate = useCallback(() => setCreating(false), [])
  useEffect(() => {
    api.trackStudyEvent('return_session_started')
  }, [api])
  const prioritySet = useMemo(() => (sets.data?.study_sets ?? [])
    .filter((set) => set.status === 'ready')
    .sort((a, b) => (b.progress?.objectives_need_review ?? 0) - (a.progress?.objectives_need_review ?? 0))
    .find((set) => set.progress?.started), [sets.data])
  const create = async (e) => {
    e.preventDefault()
    setSaving(true)
    setCreateError(null)
    try {
      const created = await api.createStudySet({ title, subject: subject || null, exam_date: examDate || null })
      api.trackStudyEvent('study_set_created', created.study_set_id)
      setTitle('')
      setSubject('')
      setExamDate('')
      setCreating(false)
      await sets.reload()
    } catch (err) {
      setCreateError(err.message)
    } finally {
      setSaving(false)
    }
  }
  return (
    <div className="container page">
      <div className="page-head">
        <div>
          <p className="eyebrow">Student</p>
          <h1>Your classes</h1>
        </div>
        <Button onClick={() => setJoining(true)}>Join a class</Button>
      </div>
      <section className="stack" aria-label="My study sets" style={{ marginBottom: 32 }}>
        <div className="page-head">
          <div><p className="eyebrow">Private to you</p><h2>My study sets</h2></div>
          <Button onClick={() => { setCreating(true); api.trackStudyEvent('study_set_create_started') }}>Make a study set</Button>
        </div>
        {prioritySet && <div className="card" aria-label="Continue studying">
          <p className="eyebrow">Continue studying</p>
          <h3 className="card-title">{prioritySet.title}</h3>
          <p className="muted">{prioritySet.progress.objectives_need_review > 0
            ? `${prioritySet.progress.objectives_need_review} topics need review.`
            : `${prioritySet.progress.objectives_complete} of ${prioritySet.progress.objectives_total} topics completed.`}</p>
          <Link className="btn btn-primary" to={`/student/units/${prioritySet.study_set_id}`}>
            {prioritySet.progress.objectives_need_review > 0
              ? `Review ${prioritySet.progress.objectives_need_review} topics in ${prioritySet.title}`
              : `Continue studying ${prioritySet.title}`}
          </Link>
        </div>}
        {sets.loading && !sets.data ? <Spinner label="Loading study sets…" /> : sets.error ? <Alert>{sets.error.message}</Alert>
          : sets.data.study_sets.length === 0 ? <EmptyState title="No study sets yet">Turn your notes into a short review and practice what you remember.</EmptyState>
            : <ul className="grid" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {sets.data.study_sets.map((set) => <li key={set.study_set_id}>
                <Link to={`/student/study-sets/${set.study_set_id}`} className="card card-link">
                  <h3 className="card-title">{set.title}</h3>
                  <p className="muted" style={{ margin: '8px 0 0' }}>{[set.subject,
                    set.status === 'archived' ? 'Archived' : set.status === 'ready' ? 'Ready to study' : set.status].filter(Boolean).join(' · ')}</p>
                  {set.progress?.started && <p className="small" style={{ margin: '6px 0 0' }}>
                    {set.progress.objectives_need_review > 0
                      ? `${set.progress.objectives_need_review} topic${set.progress.objectives_need_review === 1 ? '' : 's'} need review`
                      : `${set.progress.objectives_complete} of ${set.progress.objectives_total} topics completed`}
                  </p>}
                </Link>
              </li>)}
            </ul>}
      </section>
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
      <Modal open={creating} title="Make a study set" onClose={closeCreate}>
        <form className="stack" onSubmit={create} noValidate>
          <Field label="Study set title" hint="Name the material you want to review." value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} required />
          <Field label="Subject (optional)" value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={80} />
          <Field label="Exam date (optional)" type="date" value={examDate} onChange={(e) => setExamDate(e.target.value)} />
          {createError && <Alert>{createError}</Alert>}
          <p className="muted small">Your study set is private to your account. Notes and generation options come next.</p>
          <div className="modal-foot">
            <Button variant="secondary" onClick={closeCreate}>Cancel</Button>
            <Button type="submit" loading={saving} disabled={!title.trim()}>Create study set</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
