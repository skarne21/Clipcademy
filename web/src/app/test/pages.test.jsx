// US-79 Premium waitlist, US-80 feedback (and the admin view), US-82 testimonials.
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import { createMockServer } from '../api/mock.js'
import { seededServer, setup } from './helpers.jsx'

const empty = () => createMockServer({ persist: false, latency: 0 })

describe('cross-school student landing page', () => {
  it('leads with private student study sets and makes the sample easy to try', async () => {
    setup({ path: '/', server: empty() })
    expect(await screen.findByText('For students and teachers at any school')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'Make a study set' }).every((link) => link.getAttribute('href') === '/signup')).toBe(true)
    expect(screen.getAllByRole('link', { name: 'Try a sample' }).every((link) => link.getAttribute('href') === '/tour/student')).toBe(true)
    expect(screen.queryByText(/For UVA/)).not.toBeInTheDocument()
  })
})

describe('feedback (US-80)', () => {
  it('lets anyone send a rating, a comment and an optional email', async () => {
    const server = empty()
    const { user } = setup({ path: '/feedback', server })
    expect(await screen.findByRole('heading', { level: 1, name: 'Send feedback' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Send feedback' }))
    expect(screen.getByText('Pick a rating from 1 to 5.')).toBeInTheDocument()
    expect(screen.getByLabelText('What should we know?')).toHaveAccessibleDescription('Tell us what you think.')
    await user.click(screen.getByRole('radio', { name: '4 stars' }))
    await user.type(screen.getByLabelText('What should we know?'), 'The outline step is great.')
    await user.click(screen.getByRole('button', { name: 'Send feedback' }))
    expect(await screen.findByRole('heading', { name: 'Thanks — we read every message.' })).toBeInTheDocument()
    expect(server.state.feedback[0]).toMatchObject({ rating: 4, text: 'The outline step is great.', email: null })
  })

  it('limits comments to 2,000 characters and fills in a signed-in user’s email', async () => {
    const { server, student } = seededServer()
    setup({ path: '/feedback', server, signIn: student.user_id })
    const email = await screen.findByLabelText('Email (optional)')
    await waitFor(() => expect(email).toHaveValue('stu@virginia.edu'))
    expect(screen.getByLabelText('What should we know?')).toHaveAttribute('maxlength', '2000')
  })
})

describe('admin (US-79, US-80)', () => {
  it('lists feedback as plain text with rating filter, and the waitlist', async () => {
    const { server, teacher } = seededServer()
    server.state.feedback.push(
      { feedback_id: 'f1', rating: 2, text: '<b>bold?</b>', email: null, page: '/teacher', created_at: '2026-12-01T10:00:00Z' },
      { feedback_id: 'f2', rating: 5, text: 'Love it', email: 'a@virginia.edu', page: null, created_at: '2026-12-01T11:00:00Z' })
    server.state.waitlist.push({ email: 'w@virginia.edu', role: 'teacher', school: 'Engineering', created_at: '2026-12-01T12:00:00Z' })
    server.state.analyticsEvents.push({ event_id: 'sample-event', owner_user_id: 'pseudonymous-user',
      event_name: 'first_question_answered', study_set_id: 'opaque-set-id', occurred_at: '2026-12-01T12:30:00Z' })
    const { user } = setup({ path: '/admin', server, signIn: teacher.user_id })
    // Admin lists use the server's admin token (CLIPCADEMY_ADMIN_TOKEN), not an account flag.
    await user.type(await screen.findByLabelText('Admin token'), 'admin-token')
    await user.click(screen.getByRole('button', { name: 'Open admin' }))
    const feedback = await screen.findByRole('table', { name: 'Feedback' })
    expect(within(feedback).getByText('<b>bold?</b>')).toBeInTheDocument()
    expect(feedback.querySelector('b')).toBeNull()
    await user.selectOptions(screen.getByLabelText('Rating'), '5')
    await within(feedback).findByText('Love it')
    expect(within(screen.getByRole('table', { name: 'Feedback' })).queryByText('<b>bold?</b>')).not.toBeInTheDocument()
    const waitlist = screen.getByRole('table', { name: 'Waitlist' })
    expect(within(waitlist).getByText('w@virginia.edu')).toBeInTheDocument()
    const metrics = await screen.findByRole('table', { name: 'Student study metrics' })
    expect(within(metrics).getByText('first_question_answered')).toBeInTheDocument()
    expect(within(metrics).getAllByText('1')).toHaveLength(2)
  })

  it('keeps out anyone without the admin token', async () => {
    const { server, teacher } = seededServer()
    const { user } = setup({ path: '/admin', server, signIn: teacher.user_id })
    await user.type(await screen.findByLabelText('Admin token'), 'guess')
    await user.click(screen.getByRole('button', { name: 'Open admin' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Admins only. That admin token wasn’t accepted.')
    expect(screen.queryByRole('table', { name: 'Feedback' })).not.toBeInTheDocument()
    expect(localStorage.getItem('clipcademy-admin-token')).toBeNull()
  })
})

describe('Premium (US-79)', () => {
  it('compares plans, says Coming soon, and takes no payment', async () => {
    setup({ path: '/premium' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Premium' })).toBeInTheDocument()
    const table = screen.getByRole('table', { name: 'Free and Premium' })
    expect(within(table).getByRole('row', { name: /Price/ })).toHaveTextContent('Coming soon')
    expect(within(table).getByRole('row', { name: /Characters/ })).toHaveTextContent('3 (Nerd, Strict teacher, Chill older brother)')
    expect(screen.queryByLabelText(/card/i)).not.toBeInTheDocument()
  })

  it('joins the waitlist', async () => {
    const server = empty()
    const { user } = setup({ path: '/premium', server })
    await user.type(await screen.findByLabelText('Email'), 'not-an-email')
    await user.selectOptions(screen.getByLabelText('I am a'), 'teacher')
    await user.click(screen.getByRole('button', { name: 'Join the waitlist' }))
    expect(await screen.findByText('Enter a valid email.')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('Email'))
    await user.type(screen.getByLabelText('Email'), 'pat@virginia.edu')
    await user.type(screen.getByLabelText('School or department (optional)'), 'Biology')
    await user.click(screen.getByRole('button', { name: 'Join the waitlist' }))
    expect(await screen.findByText('You’re on the list. We’ll email you when Premium opens.')).toBeInTheDocument()
    expect(server.state.waitlist[0]).toMatchObject({ email: 'pat@virginia.edu', role: 'teacher', school: 'Biology' })
  })

  it('shows a signed-in teacher their current plan', async () => {
    const { server, teacher } = seededServer()
    setup({ path: '/premium', server, signIn: teacher.user_id })
    expect(await screen.findByText('You’re on the Free plan.')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByLabelText('Email')).toHaveValue('teach@virginia.edu'))
  })
})

describe('testimonials (US-82)', () => {
  it('hides the section when there are no permitted quotes', async () => {
    const server = empty()
    server.state.testimonials.push({ quote: 'Unapproved', name: 'X', role: 'Student', permission_date: null })
    setup({ path: '/', server })
    await screen.findByRole('heading', { level: 1 })
    await screen.findByRole('heading', { name: 'Ready to make your first study set?' })
    expect(screen.queryByRole('region', { name: 'What people say' })).not.toBeInTheDocument()
    expect(screen.queryByText('Unapproved')).not.toBeInTheDocument()
  })

  it('shows permitted quotes and pilot results when the API sends them', async () => {
    const server = empty()
    server.state.testimonials.push({ quote: 'My students actually rewatched the clips.', name: 'A. Teacher', role: 'Instructor, BIOL 2100', permission_date: '2026-12-10' })
    server.state.pilot_results = { headline: '5 of 6 finished on day one', detail: 'Alpha study, November 2026.' }
    setup({ path: '/', server })
    const region = await screen.findByRole('region', { name: 'What people say' })
    expect(within(region).getByText('My students actually rewatched the clips.')).toBeInTheDocument()
    expect(within(region).getByText(/A\. Teacher/)).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Pilot results' })).toHaveTextContent('5 of 6 finished on day one')
  })
})
