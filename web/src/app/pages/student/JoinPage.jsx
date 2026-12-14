// US-69: /join/<code> from a teacher's share link. Signed-out visitors sign in (or sign up) first; the code is kept
// for this tab so joining finishes after email verification too.
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useAuth } from '../../auth.jsx'
import { Alert, Spinner } from '../../components/ui.jsx'

const PENDING = 'clipcademy-pending-join'
export function takePendingJoin() {
  try {
    const code = sessionStorage.getItem(PENDING)
    sessionStorage.removeItem(PENDING)
    return code
  } catch {
    return null
  }
}

export function peekPendingJoin() {
  try { return sessionStorage.getItem(PENDING) } catch { return null }
}

export function JoinPage() {
  const { code } = useParams()
  const { api, user } = useAuth()
  const navigate = useNavigate()
  const [error, setError] = useState(null)
  const started = useRef(false)

  useEffect(() => {
    if (!user || user.role !== 'student' || started.current) return
    started.current = true
    api.joinClass({ code })
      .then(({ class: cls }) => { takePendingJoin(); navigate(`/student/classes/${cls.class_id}`, { replace: true }) })
      .catch(setError)
  }, [api, code, navigate, user])

  useEffect(() => {
    if (user === null) { try { sessionStorage.setItem(PENDING, code) } catch { /* private window */ } }
  }, [code, user])

  if (user === undefined) return <div className="page-narrow"><Spinner /></div>
  if (!user) {
    return (
      <div className="page-narrow">
        <h1>Join a class</h1>
        <p className="lede">Sign in to join this class with your verified email.</p>
        <div className="row">
          <Link className="btn btn-primary" to="/signin" state={{ from: `/join/${code}` }}>Sign in</Link>
          <Link className="btn btn-secondary" to="/signup">Create an account</Link>
        </div>
      </div>
    )
  }
  if (user.role !== 'student') {
    return <div className="page-narrow"><h1>Join a class</h1><Alert>Teachers can’t join classes as students.</Alert><Link to="/teacher">Go to your classes</Link></div>
  }
  if (error) {
    return <div className="page-narrow"><h1>Join a class</h1><Alert>{error.message}</Alert><Link to="/student">Go to your classes</Link></div>
  }
  return <div className="page-narrow"><h1>Join a class</h1><Spinner label="Joining…" /></div>
}
