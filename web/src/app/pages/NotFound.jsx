import { Link } from 'react-router-dom'

export function NotFound() {
  return (
    <div className="page-narrow">
      <h1>Page not found</h1>
      <p className="muted">That link doesn’t go anywhere. It may be old, or mistyped.</p>
      <Link to="/" className="btn btn-primary">Go home</Link>
    </div>
  )
}
