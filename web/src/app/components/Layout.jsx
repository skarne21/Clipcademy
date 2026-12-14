// Page frame (US-77): skip link, top navigation by role, footer with Feedback, Premium and Privacy.
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import { homeFor, useAuth } from '../auth.jsx'

export function Layout() {
  const { api, user, signOut } = useAuth()
  const navigate = useNavigate()
  const out = () => signOut(() => navigate('/'))
  return (
    <div className="app">
      <a className="skip-link" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById('main')?.focus() }}>Skip to content</a>
      <header className="topbar">
        <div className="topbar-inner">
          <Link to={user ? homeFor(user) : '/'} className="brand" aria-label="ClipCademy home">Clip<span>Cademy</span></Link>
          <nav className="nav" aria-label="Main">
            {user ? (
              <>
                <NavLink to={homeFor(user)} end>Classes</NavLink>
                <NavLink to={`/tour/${user.role}`}>Help</NavLink>
                {api.hasAdminToken?.() && <NavLink to="/admin">Admin</NavLink>}
                <NavLink to="/account">Account</NavLink>
                <button type="button" className="linklike" onClick={out}>Sign out</button>
              </>
            ) : (
              <>
                <NavLink to="/premium">Premium</NavLink>
                <NavLink to="/signin">Sign in</NavLink>
                <Link to="/signup" className="btn btn-primary btn-sm">Get started</Link>
              </>
            )}
          </nav>
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
      <footer className="footer">
        <div className="footer-inner">
          <span>© {new Date().getFullYear()} ClipCademy · For students and teachers at any school</span>
          <nav aria-label="Footer">
            <Link to="/feedback">Feedback</Link>
            <Link to="/premium">Premium</Link>
            <Link to="/privacy">Privacy</Link>
          </nav>
        </div>
      </footer>
    </div>
  )
}
