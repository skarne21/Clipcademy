// US-62 to US-66: sign-up, verification, sign-in with emailed code, password reset, privacy, account deletion.
import { describe, expect, it } from 'vitest'
import { screen, within } from '@testing-library/react'
import { createMockServer } from '../api/mock.js'
import { seededServer, setup } from './helpers.jsx'

const server = () => createMockServer({ persist: false, latency: 0 })

async function fillSignUp(user, { email = 'pat@virginia.edu', password = 'correct horse', name = 'Pat Kim', role = 'Teacher' } = {}) {
  await user.type(await screen.findByLabelText('UVA email'), email)
  await user.type(screen.getByLabelText('Password'), password)
  await user.type(screen.getByLabelText('Your name'), name)
  await user.click(screen.getByRole('radio', { name: new RegExp(`^${role}`) }))
  await user.click(screen.getByRole('button', { name: 'Create account' }))
}

describe('sign up (US-62)', () => {
  it('refuses a non-UVA email before calling the server', async () => {
    const s = server()
    const { user } = setup({ path: '/signup', server: s })
    await fillSignUp(user, { email: 'x@virginia.edu.evil.com' })
    expect(screen.getByLabelText('UVA email')).toHaveAccessibleDescription('Use your @virginia.edu email address.')
    expect(s.state.users).toHaveLength(0)
  })

  it('refuses a short password before calling the server', async () => {
    const s = server()
    const { user } = setup({ path: '/signup', server: s })
    await fillSignUp(user, { password: 'short' })
    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription('Use at least 10 characters.')
    expect(s.state.users).toHaveLength(0)
  })

  it('asks for a name and a role', async () => {
    const { user } = setup({ path: '/signup' })
    await user.type(await screen.findByLabelText('UVA email'), 'pat@virginia.edu')
    await user.type(screen.getByLabelText('Password'), 'correct horse')
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    expect(screen.getByLabelText('Your name')).toHaveAccessibleDescription('Enter your name.')
    expect(screen.getByText('Choose teacher or student.')).toBeInTheDocument()
  })

  it('sends a verification email and says to check it, the same way for an existing email', async () => {
    const s = server()
    s.addUser({ email: 'taken@virginia.edu', display_name: 'T', role: 'student' })
    const { user } = setup({ path: '/signup', server: s })
    await fillSignUp(user)
    expect(await screen.findByRole('heading', { name: 'Check your UVA email' })).toBeInTheDocument()
    expect(screen.getByText(/pat@virginia.edu/)).toBeInTheDocument()
    expect(s.outbox.at(-1)).toMatchObject({ kind: 'verify', to: 'pat@virginia.edu' })
  })

  it('links the privacy notice, which says what is stored and how to delete it (US-66)', async () => {
    const { user } = setup({ path: '/signup' })
    await user.click(await screen.findByRole('link', { name: 'privacy notice' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Privacy notice' })).toBeInTheDocument()
    expect(screen.getByText(/What we store/)).toBeInTheDocument()
    expect(screen.getByText(/delete your account/i)).toBeInTheDocument()
  })
})

describe('verify email (US-63)', () => {
  it('signs in from the link and opens the dashboard', async () => {
    const s = server()
    const { user } = setup({ path: '/signup', server: s })
    await fillSignUp(user)
    await screen.findByRole('heading', { name: 'Check your UVA email' })
    const { token } = s.outbox.at(-1)
    setup({ path: `/verify?token=${token}`, server: s })
    expect(await screen.findAllByRole('heading', { level: 1, name: 'Your classes' })).not.toHaveLength(0)
  })

  it('explains an expired link and resends it', async () => {
    const s = server()
    s.addUser({ email: 'pat@virginia.edu', display_name: 'Pat', role: 'teacher', verified: false })
    const { user } = setup({ path: '/verify?token=bogus', server: s })
    expect(await screen.findByText('This link has expired or was already used.')).toBeInTheDocument()
    await user.type(screen.getByLabelText('UVA email'), 'pat@virginia.edu')
    await user.click(screen.getByRole('button', { name: 'Send a new link' }))
    expect(await screen.findByRole('heading', { name: 'Check your UVA email' })).toBeInTheDocument()
    expect(s.outbox.at(-1)).toMatchObject({ kind: 'verify', to: 'pat@virginia.edu' })
  })
})

describe('sign in (US-63, US-64)', () => {
  async function signIn(user, email = 'pat@virginia.edu', password = 'correct horse') {
    await user.type(await screen.findByLabelText('UVA email'), email)
    await user.type(screen.getByLabelText('Password'), password)
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
  }

  it('says when the email or password is wrong', async () => {
    const s = server()
    s.addUser({ email: 'pat@virginia.edu', display_name: 'Pat', role: 'teacher' })
    const { user } = setup({ path: '/signin', server: s })
    await signIn(user, 'pat@virginia.edu', 'wrong password')
    expect(await screen.findByRole('alert')).toHaveTextContent('Email or password is not correct.')
  })

  it('offers to resend the link to an unverified account', async () => {
    const s = server()
    s.addUser({ email: 'pat@virginia.edu', display_name: 'Pat', role: 'teacher', verified: false })
    const { user } = setup({ path: '/signin', server: s })
    await signIn(user)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Confirm your email first.')
    await user.click(within(alert).getByRole('button', { name: 'Send the link again' }))
    expect(await screen.findByRole('heading', { name: 'Check your UVA email' })).toBeInTheDocument()
  })

  it('asks for the emailed code on a new device, then remembers the device', async () => {
    const s = server()
    s.addUser({ email: 'pat@virginia.edu', display_name: 'Pat', role: 'teacher' })
    const first = setup({ path: '/signin', server: s })
    await signIn(first.user)
    expect(await screen.findByRole('heading', { name: 'Enter the 6-digit code' })).toBeInTheDocument()
    expect(localStorage.getItem('clipcademy-device')).toBeTruthy()
    await first.user.type(screen.getByLabelText('Code from your email'), '000000')
    await first.user.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That code isn’t right.')
    await first.user.clear(screen.getByLabelText('Code from your email'))
    await first.user.type(screen.getByLabelText('Code from your email'), s.outbox.at(-1).code)
    await first.user.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Your classes' })).toBeInTheDocument()
    first.unmount()
    s.state.session = null
    const again = setup({ path: '/signin', server: s })
    await signIn(again.user)
    expect(await screen.findByRole('heading', { level: 1, name: 'Your classes' })).toBeInTheDocument()
  })

  it('only accepts digits in the code field', async () => {
    const s = server()
    s.addUser({ email: 'pat@virginia.edu', display_name: 'Pat', role: 'teacher' })
    const { user } = setup({ path: '/signin', server: s })
    await signIn(user)
    const input = await screen.findByLabelText('Code from your email')
    await user.type(input, '12ab34')
    expect(input).toHaveValue('1234')
    expect(input).toHaveAttribute('inputmode', 'numeric')
    expect(input).toHaveAttribute('autocomplete', 'one-time-code')
  })

  it('returns to the page that asked for sign-in', async () => {
    const { server: s, student } = seededServer()
    localStorage.setItem('clipcademy-device', 'known-device')
    s.state.devices.push(`${student.user_id}:known-device`)
    const { user } = setup({ path: '/student/classes/' + s.state.classes[0].class_id, server: s })
    await screen.findByRole('heading', { level: 1, name: 'Sign in' })
    await signIn(user, 'stu@virginia.edu')
    expect(await screen.findByRole('heading', { level: 1, name: 'BIOL 2100' })).toBeInTheDocument()
  })

  it('goes to sign-in when the session runs out', async () => {
    const { server: s, teacher } = seededServer()
    const { user } = setup({ path: '/teacher', server: s, signIn: teacher.user_id })
    await screen.findByRole('heading', { level: 1, name: 'Your classes' })
    s.state.session = null
    await user.type(screen.getByLabelText('Class name'), 'Chem 1410')
    await user.click(screen.getByRole('button', { name: 'Create class' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeInTheDocument()
  })
})

describe('password reset (US-64)', () => {
  it('always answers the same, and sets a new password from the link', async () => {
    const s = server()
    s.addUser({ email: 'pat@virginia.edu', display_name: 'Pat', role: 'teacher' })
    const { user, unmount } = setup({ path: '/signin', server: s })
    await user.click(await screen.findByRole('link', { name: 'Forgot password?' }))
    await user.type(await screen.findByLabelText('UVA email'), 'pat@virginia.edu')
    await user.click(screen.getByRole('button', { name: 'Send reset link' }))
    expect(await screen.findByText('If that account exists, we sent a reset link.')).toBeInTheDocument()
    const { token } = s.outbox.at(-1)
    unmount()
    const reset = setup({ path: `/reset?token=${token}`, server: s })
    await reset.user.type(await screen.findByLabelText('New password'), 'short')
    await reset.user.click(screen.getByRole('button', { name: 'Save new password' }))
    expect(screen.getByLabelText('New password')).toHaveAccessibleDescription('Use at least 10 characters.')
    await reset.user.clear(screen.getByLabelText('New password'))
    await reset.user.type(screen.getByLabelText('New password'), 'brand new pass')
    await reset.user.click(screen.getByRole('button', { name: 'Save new password' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Password changed. Sign in with your new password.')
    expect(s.state.users[0].password).toBe('brand new pass')
  })

  it('explains a used or expired reset link', async () => {
    const { user } = setup({ path: '/reset?token=nope' })
    await user.type(await screen.findByLabelText('New password'), 'brand new pass')
    await user.click(screen.getByRole('button', { name: 'Save new password' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This link has expired or was already used.')
    expect(screen.getByRole('link', { name: 'Get a new link' })).toHaveAttribute('href', '/forgot')
  })
})

describe('account (US-66)', () => {
  it('deletes the account only after the password is typed again', async () => {
    const { server: s, teacher } = seededServer()
    const { user } = setup({ path: '/account', server: s, signIn: teacher.user_id })
    expect(await screen.findByText('teach@virginia.edu')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Delete my account' }))
    const dialog = await screen.findByRole('dialog', { name: 'Delete your account?' })
    await user.type(within(dialog).getByLabelText('Password'), 'wrong password')
    await user.click(within(dialog).getByRole('button', { name: 'Delete account' }))
    expect(await within(dialog).findByText('That password isn’t right.')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { level: 1, name: /class notes/i })).not.toBeInTheDocument()
    await user.clear(within(dialog).getByLabelText('Password'))
    await user.type(within(dialog).getByLabelText('Password'), 'correct horse')
    await user.click(within(dialog).getByRole('button', { name: 'Delete account' }))
    expect(await screen.findByRole('heading', { level: 1, name: /class notes/i })).toBeInTheDocument()
    expect(s.state.users.find((u) => u.user_id === teacher.user_id)).toBeUndefined()
  })
})
