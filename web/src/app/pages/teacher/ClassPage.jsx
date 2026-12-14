// US-67, US-68, US-70: one class — its code and link, its units, its students, and their progress.
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useApi } from '../../auth.jsx'
import { Alert, Badge, Button, Card, EmptyState, Field, Modal, Spinner, useLoad, useToast } from '../../components/ui.jsx'
import { UNIT_STATUS, day, plural, shareLink } from '../../format.js'

function RenameDialog({ open, title, label, initial, onClose, onSave }) {
  const [value, setValue] = useState(initial)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      await onSave(value.trim())
      onClose()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal open={open} title={title} onClose={onClose}>
      <form className="stack" onSubmit={save}>
        <Field label={label} value={value} maxLength={120} onChange={(e) => setValue(e.target.value)} error={error} />
        <div className="modal-foot">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy}>Save</Button>
        </div>
      </form>
    </Modal>
  )
}

function ShareCard({ cls, onNewCode }) {
  const toast = useToast()
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const link = shareLink(cls.join_code)
  const copy = async () => {
    try { await navigator.clipboard.writeText(link); toast('Link copied.') } catch { toast('Couldn’t copy. Select the link and copy it.') }
  }
  const regenerate = async () => {
    setBusy(true)
    try { await onNewCode(); setConfirm(false) } finally { setBusy(false) }
  }
  return (
    <Card title="Invite students">
      <div className="row" style={{ marginBottom: 12 }}>
        <span className="muted">Class code</span>
        <span className="code-chip">{cls.join_code}</span>
        <Button variant="ghost" size="sm" onClick={() => setConfirm(true)}>New code</Button>
      </div>
      <div className="row" style={{ alignItems: 'flex-end' }}>
        <Field label="Share link" readOnly value={link} className="grow" onFocus={(e) => e.target.select()} />
        <Button variant="secondary" onClick={copy}>Copy link</Button>
      </div>
      <p className="small muted" style={{ marginTop: 12, marginBottom: 0 }}>Students sign in with their verified email and join once. New units appear for them automatically.</p>
      <Modal open={confirm} title="Make a new class code?" onClose={() => setConfirm(false)}
        footer={<><Button variant="secondary" onClick={() => setConfirm(false)}>Cancel</Button><Button loading={busy} onClick={regenerate}>Make new code</Button></>}>
        <p>{cls.join_code} will stop working. Students who already joined stay in the class.</p>
      </Modal>
    </Card>
  )
}

function Units({ classId, units, reload }) {
  const api = useApi()
  const toast = useToast()
  const [title, setTitle] = useState('')
  const [error, setError] = useState(null)
  const [renaming, setRenaming] = useState(null)
  const [archiving, setArchiving] = useState(null)
  const act = (fn) => async (...args) => {
    try { await fn(...args); await reload() } catch (err) { toast(err.message, { tone: 'error' }) }
  }
  const add = async (e) => {
    e.preventDefault()
    if (!title.trim()) return setError('Give the unit a title.')
    try {
      await api.createUnit(classId, { title: title.trim() })
      setTitle('')
      setError(null)
      await reload()
    } catch (err) {
      setError(err.message)
    }
  }
  // The backend orders active units only, and an archived unit can't be brought back.
  const active = units.filter((u) => !u.archived)
  const move = act(async (unit, delta) => {
    const ids = active.map((u) => u.unit_id)
    const i = ids.indexOf(unit.unit_id)
    ;[ids[i], ids[i + delta]] = [ids[i + delta], ids[i]]
    await api.reorderUnits(classId, ids)
  })
  const archive = act(async (unit) => { setArchiving(null); await api.updateUnit(classId, unit.unit_id, { archived: true }) })
  return (
    <section className="card" aria-labelledby="units-heading">
      <div className="card-head"><h2 id="units-heading" className="card-title">Units</h2></div>
      <p className="muted">Each upload of notes is a unit. Students see a unit once you publish it.</p>
      {units.length === 0 ? <EmptyState title="No units yet">Add a unit, then upload its notes.</EmptyState> : (
        <ul className="list" style={{ marginBottom: 16 }}>
          {units.map((u, i) => {
            const [label, tone] = UNIT_STATUS[u.status] ?? [u.status, 'neutral']
            return (
              <li key={u.unit_id} className="list-item">
                <div className="row">
                  <Link to={`/teacher/units/${u.unit_id}`} style={{ fontWeight: 600 }}>{u.title}</Link>
                  <Badge tone={tone}>{label}</Badge>
                  {u.archived && <Badge>Archived</Badge>}
                </div>
                <div className="row" style={{ gap: 4 }}>
                  {!u.archived && <>
                    <Button variant="ghost" size="sm" aria-label={`Move ${u.title} up`} disabled={active.indexOf(u) === 0} onClick={() => move(u, -1)}>↑</Button>
                    <Button variant="ghost" size="sm" aria-label={`Move ${u.title} down`} disabled={active.indexOf(u) === active.length - 1} onClick={() => move(u, 1)}>↓</Button>
                    <Button variant="ghost" size="sm" aria-label={`Rename ${u.title}`} onClick={() => setRenaming(u)}>Rename</Button>
                    <Button variant="ghost" size="sm" aria-label={`Archive ${u.title}`} onClick={() => setArchiving(u)}>Archive</Button>
                  </>}
                </div>
              </li>
            )
          })}
        </ul>
      )}
      <form className="row" onSubmit={add} noValidate style={{ alignItems: 'flex-start' }}>
        <Field label="New unit title" placeholder="e.g. Cell division" value={title} maxLength={120}
          onChange={(e) => setTitle(e.target.value)} error={error} className="grow" />
        <Button type="submit" style={{ marginTop: 28 }}>Add unit</Button>
      </form>
      <Modal open={!!archiving} title={`Archive ${archiving?.title}?`} onClose={() => setArchiving(null)}
        footer={<><Button variant="secondary" onClick={() => setArchiving(null)}>Cancel</Button><Button variant="danger" onClick={() => archive(archiving)}>Archive</Button></>}>
        <p>Students stop seeing this unit. Archiving can’t be undone yet.</p>
      </Modal>
      {renaming && (
        <RenameDialog open title="Rename unit" label="Unit title" initial={renaming.title} onClose={() => setRenaming(null)}
          onSave={async (t) => { await api.updateUnit(classId, renaming.unit_id, { title: t }); await reload() }} />
      )}
    </section>
  )
}

function Roster({ classId, roster, reload }) {
  const api = useApi()
  const [removing, setRemoving] = useState(null)
  const [busy, setBusy] = useState(false)
  const remove = async () => {
    setBusy(true)
    try {
      await api.removeStudent(classId, removing.user_id)
      setRemoving(null)
      await reload()
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="card" aria-labelledby="students-heading">
      <div className="card-head"><h2 id="students-heading" className="card-title">Students</h2><span className="muted">{plural(roster.length, 'student')}</span></div>
      {roster.length === 0 ? <p className="muted">No students yet. Share the code or link above.</p> : (
        <ul className="list">
          {roster.map((s) => (
            <li key={s.user_id} className="list-item">
              <div>
                <div style={{ fontWeight: 600 }}>{s.display_name}</div>
                {s.email && <div className="small muted">{s.email}</div>}
              </div>
              <div className="row">
                <span className="small muted">Joined {day(s.joined_at)}</span>
                <Button variant="ghost" size="sm" aria-label={`Remove ${s.display_name}`} onClick={() => setRemoving(s)}>Remove</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Modal open={!!removing} title={`Remove ${removing?.display_name}?`} onClose={() => setRemoving(null)}
        footer={<><Button variant="secondary" onClick={() => setRemoving(null)}>Cancel</Button><Button variant="danger" loading={busy} onClick={remove}>Remove</Button></>}>
        <p>They lose access to this class. They can rejoin with the class code.</p>
      </Modal>
    </section>
  )
}

function ProgressTable({ progress }) {
  if (!progress.units.length) return <p className="muted">Publish a unit to see how students are doing.</p>
  if (!progress.students.length) return <p className="muted">No students have joined yet.</p>
  return (
    <div className="table-wrap">
      <table>
        <caption className="visually-hidden">Class progress</caption>
        <thead>
          <tr><th scope="col">Student</th>{progress.units.map((u) => <th key={u.unit_id} scope="col">{u.title}</th>)}</tr>
        </thead>
        <tbody>
          {progress.students.map((s) => (
            <tr key={s.user_id}>
              <th scope="row">{s.display_name}</th>
              {progress.units.map((u) => {
                const p = s.units[u.unit_id]
                return (
                  <td key={u.unit_id}>
                    {p.done} of {p.total}
                    {p.due > 0 && <> · <Badge tone="bad">{p.due} needs review</Badge></>}
                    {p.status === 'not_started' && <span className="muted small"> · not started</span>}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function TeacherClass() {
  const { classId } = useParams()
  const api = useApi()
  const view = useLoad(() => Promise.all([api.classView(classId), api.classProgress(classId)]), [api, classId])
  const [renaming, setRenaming] = useState(false)
  if (view.loading && !view.data) return <div className="container page"><Spinner /></div>
  if (view.error) return <div className="container page"><Alert>{view.error.message}</Alert><Link to="/teacher">Back to your classes</Link></div>
  const [{ class: cls, units, roster }, progress] = view.data
  return (
    <div className="container page">
      <Link to="/teacher" className="small">← Your classes</Link>
      <div className="page-head" style={{ marginTop: 8 }}>
        <div>
          <p className="eyebrow">Class</p>
          <h1>{cls.name}</h1>
        </div>
        <Button variant="secondary" onClick={() => setRenaming(true)}>Rename class</Button>
      </div>
      <div className="stack">
        <ShareCard cls={cls} onNewCode={async () => { await api.newClassCode(classId); await view.reload() }} />
        <Units classId={classId} units={units} reload={view.reload} />
        <section className="card" aria-labelledby="progress-heading">
          <div className="card-head"><h2 id="progress-heading" className="card-title">How students are doing</h2></div>
          <ProgressTable progress={progress} />
        </section>
        <Roster classId={classId} roster={roster ?? []} reload={view.reload} />
      </div>
      {renaming && <RenameDialog open title="Rename class" label="Class name" initial={cls.name} onClose={() => setRenaming(false)}
        onSave={async (name) => { await api.renameClass(classId, name); await view.reload() }} />}
    </div>
  )
}
