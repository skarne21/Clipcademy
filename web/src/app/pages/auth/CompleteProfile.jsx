import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { homeFor, useAuth } from '../../auth.jsx'
import { Alert, Button, Field } from '../../components/ui.jsx'

export function CompleteProfile() {
  const { api, user, setUser, signOut } = useAuth()
  const navigate = useNavigate()
  const [displayName, setDisplayName] = useState(user.display_name ?? '')
  const [age, setAge] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    setError(null)
    if (!displayName.trim()) { setError('Enter your name.'); return }
    if (user.needs_age_confirmation && (!Number.isInteger(Number(age)) || Number(age) < 18 || Number(age) > 120)) {
      setError('You must be at least 18 to continue.')
      return
    }
    setBusy(true)
    try {
      const result = await api.updateProfile({ display_name: displayName.trim(), ...(user.needs_age_confirmation ? { age: Number(age) } : {}) })
      setUser(result.user)
      navigate(homeFor(result.user), { replace: true })
    } catch (err) {
      setError(err.message || 'Could not save your profile.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page-narrow">
      <h1>Finish your profile</h1>
      <p className="muted">Please update the missing information before continuing.</p>
      <Alert>{error}</Alert>
      <form className="stack" onSubmit={submit} noValidate>
        <Field label="Your name" name="display_name" autoComplete="name" value={displayName}
          onChange={(event) => setDisplayName(event.target.value)} />
        <Field label="Email" type="email" value={user.email} disabled />
        {user.needs_age_confirmation && <Field label="Age" name="age" type="number" min="18" max="120" step="1"
          inputMode="numeric" autoComplete="off" hint="You must be 18 or older. We store that you confirmed the minimum age, not your exact age."
          value={age} onChange={(event) => setAge(event.target.value)} />}
        <Button type="submit" loading={busy}>Save profile</Button>
      </form>
      <p className="muted" style={{ marginTop: 24 }}>Need to leave? <button className="btn-link" type="button" onClick={() => signOut(() => navigate('/'))}>Sign out</button></p>
    </div>
  )
}
