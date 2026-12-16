// US-81: interactive walkthrough on pre-made content. No AI calls, no credits, no waiting.
import { describe, expect, it } from 'vitest'
import { waitFor } from '@testing-library/react'
import { screen, within } from '@testing-library/react'
import { createMockServer } from '../api/mock.js'
import { setup } from './helpers.jsx'

function newUser(role) {
  const server = createMockServer({ persist: false, latency: 0 })
  const user = server.addUser({ email: `${role}@virginia.edu`, display_name: 'New', role })
  const calls = []
  const handle = server.handle
  server.handle = (req) => { calls.push(`${req.method} ${req.path}`); return handle(req) }
  return { server, user, calls }
}

// The backend has no field for this yet, so the client remembers a seen tour in this browser.
const seen = (u) => JSON.parse(localStorage.getItem(`clipcademy-tours-${u.user_id}`) ?? 'null')

async function next(user, times = 1) {
  for (let i = 0; i < times; i++) await user.click(screen.getByRole('button', { name: 'Next' }))
}

describe('first sign-in welcome', () => {
  it('offers the tour once, and skipping remembers it', async () => {
    const { server, user: teacher } = newUser('teacher')
    const first = setup({ path: '/teacher', server, signIn: teacher.user_id })
    const dialog = await screen.findByRole('dialog', { name: 'Welcome to ClipCademy' })
    await first.user.click(within(dialog).getByRole('button', { name: 'Skip for now' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(seen(teacher)).toEqual(['teacher'])
    first.unmount()
    setup({ path: '/teacher', server, signIn: teacher.user_id })
    await screen.findByRole('heading', { level: 1, name: 'Your classes' })
    expect(screen.queryByRole('dialog', { name: 'Welcome to ClipCademy' })).not.toBeInTheDocument()
  })

  it('is offered to the next person who signs in on the same tab after someone skipped it', async () => {
    const { server, user: teacher } = newUser('teacher')
    const student = server.addUser({ email: 'next@virginia.edu', display_name: 'Next', role: 'student' })
    const { user } = setup({ path: '/teacher', server, signIn: teacher.user_id })
    await user.click(within(await screen.findByRole('dialog', { name: 'Welcome to ClipCademy' })).getByRole('button', { name: 'Skip for now' }))
    await user.click(screen.getByRole('button', { name: 'Sign out' }))
    await user.click(within(await screen.findByRole('navigation', { name: 'Main' })).getByRole('link', { name: 'Sign in' }))
    await user.type(await screen.findByLabelText('Email'), 'next@virginia.edu')
    await user.type(screen.getByLabelText('Password'), 'correct horse')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    await user.type(await screen.findByLabelText('Code from your email'), server.outbox.at(-1).token)
    await user.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByRole('dialog', { name: 'Welcome to ClipCademy' })).toHaveTextContent('one-minute tour')
  })

  it('does not appear for signed-out visitors', async () => {
    setup({ path: '/' })
    await screen.findByRole('heading', { level: 1 })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('teacher tour', () => {
  it('walks upload, topic cap, outline, pickers, generation and review, then the student side, with no API calls', async () => {
    const { server, user: teacher, calls } = newUser('teacher')
    const { user } = setup({ path: '/teacher', server, signIn: teacher.user_id })
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Start the tour' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Teacher walkthrough' })).toBeInTheDocument()
    const before = calls.length

    expect(screen.getByText('Step 1 of 7')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Upload your notes' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Use the sample notes' }))
    expect(screen.getByText('dna-replication-lecture.pdf')).toBeInTheDocument()

    await next(user)
    expect(screen.getByRole('heading', { name: 'Choose how many topics' })).toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Most topics'), '6')
    expect(screen.getByText(/Up to 6 topics: about 45 clips/)).toBeInTheDocument()
    await user.type(screen.getByLabelText('How should we split this up?'), 'one per lecture')

    await next(user)
    expect(screen.getByRole('heading', { name: 'Check the outline' })).toBeInTheDocument()
    expect(screen.getByText(/only support 4 distinct topics/)).toBeInTheDocument()
    const name = screen.getByLabelText('Topic 1 name')
    await user.clear(name)
    await user.type(name, 'Unzipping DNA')
    expect(name).toHaveValue('Unzipping DNA')

    await next(user)
    expect(screen.getByRole('heading', { name: 'Pick a style, character and background' })).toBeInTheDocument()
    expect(within(screen.getByLabelText('Character')).getByRole('option', { name: 'Jock (Premium)' })).toBeDisabled()

    await next(user)
    expect(screen.getByRole('heading', { name: 'Clips are made' })).toBeInTheDocument()
    expect(screen.getByText('Pre-made for this tour: no waiting and no credits used.')).toBeInTheDocument()

    await next(user)
    expect(screen.getByRole('heading', { name: 'Review before students see anything' })).toBeInTheDocument()
    const publish = screen.getByRole('button', { name: 'Publish (tour)' })
    expect(publish).toBeDisabled()
    for (const box of screen.getAllByRole('checkbox')) await user.click(box)
    expect(publish).toBeEnabled()

    await next(user)
    expect(screen.getByRole('heading', { name: 'Share one code' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Continue to the student side' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Student walkthrough' })).toBeInTheDocument()
    expect(calls.slice(before)).toEqual(['POST /accounts/me/tours'])
    expect(seen(server.state.users[0])).toContain('teacher')
  })
})

describe('student tour', () => {
  it('covers clips, answering, a wrong answer’s follow-up and new question, and due reviews', async () => {
    const { server, user: student, calls } = newUser('student')
    const { user } = setup({ path: '/student', server, signIn: student.user_id })
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Start the tour' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Student walkthrough' })).toBeInTheDocument()
    await waitFor(() => expect(server.state.analyticsEvents.map((event) => event.event_name)).toContain('sample_opened'))
    const beforeFinish = calls.length
    expect(screen.getByText('Step 1 of 4')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Answer from memory first' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /^B\b/ }))
    await user.click(screen.getByRole('button', { name: 'Sure' }))
    await user.click(screen.getByRole('button', { name: 'Check answer' }))
    expect(screen.getByText('Not quite')).toBeInTheDocument()

    await next(user)
    expect(screen.getByRole('heading', { name: 'A wrong answer gets a short clip' })).toBeInTheDocument()
    expect(document.querySelector('video')).toHaveAttribute('src', '/walkthrough/direction-fix-1.mp4')

    await next(user)
    expect(screen.getByRole('heading', { name: 'Then a new question' })).toBeInTheDocument()
    expect(screen.getByText('A new nucleotide arrives at a growing strand. Which end can it join?')).toBeInTheDocument()

    await next(user)
    expect(screen.getByRole('heading', { name: 'Reviews come back when they’re due' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Finish' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Your classes' })).toBeInTheDocument()
    expect(server.state.analyticsEvents.map((event) => event.event_name)).toContain('sample_completed')
    expect(calls.slice(beforeFinish)).toEqual(['POST /student/analytics', 'POST /accounts/me/tours',
      'GET /classes', 'GET /student/study-sets', 'POST /student/analytics'])
    expect(seen(student)).toEqual(['student'])
  })

  it('can be skipped from inside the tour', async () => {
    const { server, user: student } = newUser('student')
    const { user } = setup({ path: '/tour/student', server, signIn: student.user_id })
    await user.click(await screen.findByRole('button', { name: 'Skip tour' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Your classes' })).toBeInTheDocument()
    expect(seen(student)).toEqual(['student'])
  })
})

describe('replay', () => {
  it('opens from Help in the navigation', async () => {
    const { server, user: teacher } = newUser('teacher')
    server.state.users[0].tours_seen = ['teacher']
    const { user } = setup({ path: '/teacher', server, signIn: teacher.user_id })
    await user.click(await screen.findByRole('link', { name: 'Help' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Teacher walkthrough' })).toBeInTheDocument()
  })

  it('works for signed-out visitors from the landing page', async () => {
    const { user } = setup({ path: '/' })
    await user.click(await screen.findByRole('link', { name: 'Teacher tour' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Teacher walkthrough' })).toBeInTheDocument()
  })
})
