// US-69 and US-71: the student player — question first, follow-up clip and new question on a mistake, progress on
// the server, and a notice when the teacher updates the unit.
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, within } from '@testing-library/react'
import { seededServer, setup } from './helpers.jsx'

function open() {
  const w = seededServer()
  return { ...w, path: `/student/units/${w.unit.unit_id}` }
}

async function answer(user, choice, confidence = 'Sure') {
  await user.click(await screen.findByRole('button', { name: new RegExp(`^${choice}\\b`) }))
  await user.click(screen.getByRole('button', { name: confidence }))
  await user.click(screen.getByRole('button', { name: 'Check answer' }))
}

describe('player (US-69)', () => {
  it('lists the unit’s topics and starts on a question, never a clip', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    expect(await screen.findByRole('heading', { level: 1, name: 'DNA replication' })).toBeInTheDocument()
    expect(screen.getByText('0 of 2 topics finished.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Start the first question' }))
    expect(await screen.findByRole('heading', { name: 'Where does DNA polymerase add new pieces?' })).toBeInTheDocument()
    expect(screen.getByText('Which way new DNA grows · question 1 of 2')).toBeInTheDocument()
    expect(document.querySelector('video')).toBeNull()
  })

  it('needs a choice and a confidence before checking', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    await user.click(await screen.findByRole('button', { name: 'Start the first question' }))
    const check = await screen.findByRole('button', { name: 'Check answer' })
    expect(check).toBeDisabled()
    await user.click(screen.getByRole('button', { name: /^A\b/ }))
    expect(screen.getByRole('button', { name: /^A\b/ })).toHaveAttribute('aria-pressed', 'true')
    expect(check).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Unsure' }))
    expect(check).toBeEnabled()
  })

  it('completes a topic with correct answers', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    await user.click(await screen.findByRole('button', { name: 'Start the first question' }))
    await answer(user, 'A')
    expect(await screen.findByRole('heading', { name: 'Correct' })).toBeInTheDocument()
    expect(screen.getByText('Your answer: A. Only to the 3′ end')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next question' }))
    await answer(user, 'B')
    await user.click(await screen.findByRole('button', { name: 'See summary' }))
    expect(await screen.findByRole('heading', { name: 'Complete' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next topic' }))
    expect(await screen.findByRole('heading', { name: 'Can DNA polymerase start a new strand from nothing?' })).toBeInTheDocument()
  })

  it('shows a follow-up clip and a new question after a mistake, and needs review after repeated mistakes', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    await user.click(await screen.findByRole('button', { name: 'Start the first question' }))
    await answer(user, 'B')
    expect(await screen.findByRole('heading', { name: 'Not quite' })).toBeInTheDocument()
    expect(screen.getByText(/only join the 3′ end/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Watch explanation' }))
    expect(await screen.findByRole('heading', { name: 'Pieces join at the back' })).toBeInTheDocument()
    expect(document.querySelector('video track[kind="captions"]')).not.toBeNull()
    await user.click(screen.getByRole('button', { name: 'Now a new question' }))
    expect(await screen.findByText('Which way new DNA grows · new question')).toBeInTheDocument()
    await answer(user, 'A')
    await user.click(await screen.findByRole('button', { name: 'Watch explanation' }))
    await user.click(await screen.findByRole('button', { name: 'Now a new question' }))
    await answer(user, 'B')
    await user.click(await screen.findByRole('button', { name: 'See summary' }))
    expect(await screen.findByRole('heading', { name: 'Needs review' })).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Go over these' })).toHaveTextContent('So new DNA always grows 5′ to 3′.')
    await user.click(screen.getByRole('button', { name: 'Restart' }))
    expect(await screen.findByRole('heading', { name: 'Where does DNA polymerase add new pieces?' })).toBeInTheDocument()
  })

  it('keeps progress on the server, so another device resumes where the student was', async () => {
    const { server, student, path } = open()
    const first = setup({ path, server, signIn: student.user_id })
    await first.user.click(await screen.findByRole('button', { name: 'Start the first question' }))
    await answer(first.user, 'A')
    await screen.findByRole('heading', { name: 'Correct' })
    first.unmount()
    localStorage.clear()
    const second = setup({ path, server, signIn: student.user_id })
    const topic = await screen.findByRole('button', { name: /Which way new DNA grows/ })
    expect(topic).toHaveTextContent('In progress')
    await second.user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('heading', { name: 'Which way does a new DNA strand grow?' })).toBeInTheDocument()
  })

  it('opens the lesson clip from the question and comes back to the same choices', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    await user.click(await screen.findByRole('button', { name: 'Start the first question' }))
    await user.click(await screen.findByRole('button', { name: /^C\b/ }))
    await user.click(screen.getByRole('button', { name: 'Guessed' }))
    await user.click(screen.getByRole('button', { name: /Watch the lesson clip/ }))
    expect(await screen.findByRole('heading', { name: 'Polymerase adds to the 3′ end' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Back to the question' }))
    expect(await screen.findByRole('button', { name: /^C\b/ })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Guessed' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('falls back to the transcript when a clip fails to load', async () => {
    const { server, student, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    await user.click(await screen.findByRole('button', { name: 'Start the first question' }))
    await user.click(await screen.findByRole('button', { name: /Watch the lesson clip/ }))
    fireEvent.error(await screen.findByTestId('clip-video'))
    expect(await screen.findByText('Clip unavailable. Read the transcript below, then carry on.')).toBeInTheDocument()
    expect(screen.getByText(/Meet DNA polymerase/).closest('details')).toHaveAttribute('open')
  })
})

describe('teacher updates (US-71)', () => {
  it('shows what changed and clears the notice', async () => {
    const { server, student, unit, path } = open()
    server.state.progress[`${student.user_id}:${unit.unit_id}`] = { obj_direction: { revision: 1, remediation_state: { objective_status: 'in_progress', expected_question_id: 'dir_q2', satisfied_question_ids: ['dir_q1'], asked_retry_ids: [], remediation_count: 0 } } }
    server.republishUnit(unit.unit_id, (c) => { c.objectives[0].questions[1].prompt = 'What stops the strands rejoining?'; return c })
    const { user, unmount } = setup({ path, server, signIn: student.user_id })
    const notice = await screen.findByRole('region', { name: 'Your teacher updated this unit' })
    expect(notice).toHaveTextContent('1 changed question')
    await user.click(within(notice).getByRole('button', { name: 'Got it' }))
    expect(screen.queryByRole('region', { name: 'Your teacher updated this unit' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Which way new DNA grows/ })).toHaveTextContent('In progress')
    // The backend keeps sending the update; this browser remembers it was dismissed.
    unmount()
    setup({ path, server, signIn: student.user_id })
    await screen.findByRole('button', { name: /Which way new DNA grows/ })
    expect(screen.queryByRole('region', { name: 'Your teacher updated this unit' })).not.toBeInTheDocument()
  })

  it('reloads cleanly when the unit changes mid-question', async () => {
    const { server, student, unit, path } = open()
    const { user } = setup({ path, server, signIn: student.user_id })
    await user.click(await screen.findByRole('button', { name: 'Start the first question' }))
    await screen.findByRole('heading', { name: 'Where does DNA polymerase add new pieces?' })
    server.state.progress[`${student.user_id}:${unit.unit_id}`] = {}
    server.republishUnit(unit.unit_id)
    await answer(user, 'A')
    expect(await screen.findByRole('alert')).toHaveTextContent('Your teacher updated this unit since you opened it.')
    await user.click(screen.getByRole('button', { name: 'Load the update' }))
    expect(await screen.findByRole('region', { name: 'Your teacher updated this unit' })).toBeInTheDocument()
  })
})
