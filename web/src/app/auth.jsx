// Who is signed in (US-62 to US-64). The server session cookie is the truth; this only mirrors GET /auth/me.
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { Spinner } from './components/ui.jsx'

const AuthContext = createContext(null)

// US-63: a random ID per browser so the server can remember this device for 30 days.
export function deviceId() {
  try {
    let id = localStorage.getItem('clipcademy-device')
    if (!id) {
      id = crypto.randomUUID()
      localStorage.setItem('clipcademy-device', id)
    }
    return id
  } catch {
    return 'no-storage'
  }
}

export function AuthProvider({ api, children }) {
  const [user, setUserState] = useState(undefined) // undefined while loading, null when signed out
  const [leaving, setLeaving] = useState(false) // signed out on purpose: protected pages go home, not to sign-in
  const setUser = useCallback((next) => { setLeaving(false); setUserState(next) }, [])
  useEffect(() => {
    let live = true
    api.me().then((r) => live && setUserState(r?.user ?? null)).catch(() => live && setUserState(null))
    const off = api.onSignedOut(() => setUserState(null))
    return () => { live = false; off() }
  }, [api])
  const signOut = useCallback(async (then) => {
    try { await api.signOut() } catch { /* already signed out */ }
    setLeaving(true)
    setUserState(null)
    then?.()
  }, [api])
  const value = useMemo(() => ({ api, user, setUser, signOut, leaving }), [api, user, setUser, signOut, leaving])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export const useAuth = () => useContext(AuthContext)
export const useApi = () => useContext(AuthContext).api

export const homeFor = (user) => (user?.role === 'teacher' ? '/teacher' : '/student')

// Pages that need a signed-in user, optionally with one role.
export function RequireUser({ role, children }) {
  const { user, leaving } = useAuth()
  const location = useLocation()
  if (user === undefined) return <div className="container page"><Spinner /></div>
  if (!user) return <Navigate to={leaving ? '/' : '/signin'} replace state={leaving ? null : { from: location.pathname + location.search }} />
  if (role && user.role !== role) {
    return (
      <div className="page-narrow">
        <h1>No access</h1>
        <p>You don’t have access to this page.</p>
        <Link to={homeFor(user)}>Go to your classes</Link>
      </div>
    )
  }
  return children
}
