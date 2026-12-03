// US-69: one class for a student — its published units and how far they've got in each.
import { Link, useParams } from 'react-router-dom'
import { useApi } from '../../auth.jsx'
import { Alert, Badge, EmptyState, ProgressBar, Spinner, useLoad } from '../../components/ui.jsx'

export function StudentClass() {
  const { classId } = useParams()
  const api = useApi()
  const { data, error, loading } = useLoad(() => api.classView(classId), [api, classId])
  if (loading && !data) return <div className="container page"><Spinner /></div>
  if (error) return <div className="container page"><Alert>{error.message}</Alert><Link to="/student">Back to your classes</Link></div>
  const { class: cls, units } = data
  return (
    <div className="container page">
      <Link to="/student" className="small">← Your classes</Link>
      <div className="page-head" style={{ marginTop: 8 }}>
        <div>
          <p className="eyebrow">Class</p>
          <h1>{cls.name}</h1>
          {cls.teacher_name && <p className="muted" style={{ margin: 0 }}>{cls.teacher_name}</p>}
        </div>
      </div>
      {units.length === 0 ? <EmptyState title="Nothing published yet">Your teacher hasn’t published a unit. Check back soon.</EmptyState> : (
        <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {units.map((u) => {
            const p = u.progress
            const started = p.status !== 'not_started'
            return (
              <li key={u.unit_id} className="card">
                <div className="row-between">
                  <div className="grow">
                    <h2 className="card-title">{u.title}</h2>
                    <div className="row" style={{ marginTop: 8 }}>
                      <div className="grow" style={{ maxWidth: 320 }}><ProgressBar value={p.done} max={p.total} label={`${u.title} progress`} noun={p.total === 1 ? 'topic' : 'topics'} /></div>
                      {p.due > 0 && <Badge tone="warn">{p.due} to review</Badge>}
                      {p.status === 'complete' && <Badge tone="ok">Complete</Badge>}
                    </div>
                  </div>
                  <Link to={`/student/units/${u.unit_id}`} className={`btn ${started ? 'btn-secondary' : 'btn-primary'}`}
                    aria-label={`${started ? 'Continue' : 'Start'} ${u.title}`}>
                    {started ? 'Continue' : 'Start'}
                  </Link>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
