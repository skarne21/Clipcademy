import { describe, expect, it } from 'vitest'
import { screen, within } from '@testing-library/react'
import { createMockServer } from '../api/mock.js'
import { setup } from './helpers.jsx'

describe('student-owned study sets (US-106)', () => {
  it('creates and lists a private study set from the student dashboard', async () => {
    const server = createMockServer({ persist: false, latency: 0 })
    const student = server.addUser({ email: 'learner@virginia.edu', display_name: 'Learner', role: 'student' })
    const { user } = setup({ path: '/student', server, signIn: student.user_id })
    const sets = await screen.findByRole('region', { name: 'My study sets' })
    expect(await within(sets).findByText('No study sets yet')).toBeInTheDocument()
    await user.click(within(sets).getByRole('button', { name: 'Make a study set' }))
    await user.type(screen.getByLabelText('Study set title'), 'Cell biology review')
    await user.type(screen.getByLabelText('Subject (optional)'), 'Biology')
    await user.type(screen.getByLabelText('Exam date (optional)'), '2027-05-12')
    await user.click(screen.getByRole('button', { name: 'Create study set' }))
    expect(await within(sets).findByRole('link', { name: /Cell biology review/ })).toBeInTheDocument()
    expect(server.state.studySets[0]).toMatchObject({ title: 'Cell biology review', subject: 'Biology', exam_date: '2027-05-12', visibility: 'private' })
    expect(server.state.analyticsEvents.map((event) => event.event_name)).toEqual(expect.arrayContaining([
      'return_session_started', 'study_set_create_started', 'study_set_created',
    ]))
    await user.click(within(sets).getByRole('link', { name: /Cell biology review/ }))
    const titleInput = await screen.findByLabelText('Study set title')
    expect(screen.getByLabelText('Exam date (optional)')).toHaveValue('2027-05-12')
    await user.clear(titleInput)
    await user.type(titleInput, 'Cell exam prep')
    await user.clear(screen.getByLabelText('Subject (optional)'))
    await user.type(screen.getByLabelText('Subject (optional)'), 'Cell biology')
    await user.clear(screen.getByLabelText('Exam date (optional)'))
    await user.type(screen.getByLabelText('Exam date (optional)'), '2027-06-03')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByRole('heading', { name: 'Cell exam prep' })).toBeInTheDocument()
    expect(server.state.studySets[0]).toMatchObject({ subject: 'Cell biology', exam_date: '2027-06-03' })
    await user.click(screen.getByRole('button', { name: 'Archive study set' }))
    expect(await screen.findByText('Private study set · archived')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Delete study set' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Delete this study set?' })).getByRole('button', { name: 'Delete study set' }))
    expect(await screen.findByText('No study sets yet')).toBeInTheDocument()
    expect(server.state.studySets).toHaveLength(0)
  })

  it('prioritizes a continue action for a set with topics needing review', async () => {
    const server = createMockServer({ persist: false, latency: 0 })
    const student = server.addUser({ email: 'continue@example.edu', display_name: 'Learner', role: 'student' })
    server.state.studySets.push({ study_set_id: 'due-set', owner_user_id: student.user_id, title: 'Chemistry review',
      subject: 'Chemistry', exam_date: null, visibility: 'private', status: 'ready',
      progress: { started: true, objectives_need_review: 2, objectives_complete: 1, objectives_total: 4 },
      created_at: new Date().toISOString(), updated_at: new Date().toISOString() })
    const { user } = setup({ path: '/student', server, signIn: student.user_id })
    const action = await screen.findByRole('link', { name: 'Review 2 topics in Chemistry review' })
    expect(action).toHaveAttribute('href', '/student/units/due-set')
    expect(server.state.analyticsEvents).toContainEqual(expect.objectContaining({ event_name: 'return_session_started' }))
  })

  it('uploads notes with rights confirmation, reviews a bounded outline, then queues generation', async () => {
    const server = createMockServer({ persist: false, latency: 0, studentGenerationEnabled: true })
    const student = server.addUser({ email: 'notes@virginia.edu', display_name: 'Learner', role: 'student' })
    const { user } = setup({ path: '/student', server, signIn: student.user_id })
    const sets = await screen.findByRole('region', { name: 'My study sets' })
    await user.click(within(sets).getByRole('button', { name: 'Make a study set' }))
    await user.type(screen.getByLabelText('Study set title'), 'DNA review')
    await user.click(screen.getByRole('button', { name: 'Create study set' }))
    await user.click(await within(sets).findByRole('link', { name: /DNA review/ }))

    const file = new File(['Polymerase copies DNA.'], 'notes.txt', { type: 'text/plain' })
    await user.upload(await screen.findByLabelText('Choose notes'), file)
    expect(screen.getByText(/Test mode: use synthetic notes only/)).toBeInTheDocument()
    await user.click(screen.getByLabelText(/I own these notes/))
    await user.click(screen.getByRole('button', { name: 'Upload notes' }))
    expect(await screen.findByText('notes.txt · 22 bytes')).toBeInTheDocument()
    expect(server.state.analyticsEvents.map((event) => event.event_name)).toContain('material_upload_completed')

    await user.click(screen.getByRole('button', { name: 'Propose topics' }))
    const outline = await screen.findByRole('region', { name: 'Proposed topics' })
    expect(server.state.analyticsEvents.map((event) => event.event_name)).toContain('outline_ready')
    expect(within(outline).getAllByLabelText('Topic name')).toHaveLength(2)
    await user.click(within(outline).getByRole('button', { name: 'Remove Key idea two' }))
    await user.click(within(outline).getByRole('button', { name: 'Accept topics and start generation' }))
    expect(await screen.findByText(/Waiting to start/)).toBeInTheDocument()
    expect(server.state.studySets[0].job.status).toBe('queued')
    expect(server.state.studySets[0].outline.topics).toHaveLength(1)
    expect(server.state.analyticsEvents.map((event) => event.event_name)).toEqual(expect.arrayContaining([
      'outline_accepted', 'generation_started',
    ]))
  })

  it('reports generated content and pauses the set while it is reviewed', async () => {
    const server = createMockServer({ persist: false, latency: 0 })
    const student = server.addUser({ email: 'report@virginia.edu', display_name: 'Learner', role: 'student' })
    server.signInAs(student.user_id)
    server.state.studySets.push({ study_set_id: 'ready-study-set', owner_user_id: student.user_id, title: 'Ready set',
      subject: null, exam_date: null, visibility: 'private', status: 'ready', materials: [], outline: null,
      created_at: new Date().toISOString(), updated_at: new Date().toISOString() })
    const { user } = setup({ path: '/student/study-sets/ready-study-set', server, signIn: student.user_id })
    await user.click(await screen.findByRole('button', { name: 'Report a problem' }))
    await user.selectOptions(screen.getByLabelText('Problem category'), 'source_mismatch')
    await user.type(screen.getByLabelText('Short description (optional)'), 'The cited page does not match.')
    await user.click(screen.getByRole('button', { name: 'Send report' }))
    expect(await screen.findByText(/temporarily unavailable while the team reviews/)).toBeInTheDocument()
    expect(server.state.studySets[0]).toMatchObject({ status: 'review_pending', report: { category: 'source_mismatch' } })
    expect(server.state.analyticsEvents.map((event) => event.event_name)).toContain('content_issue_reported')
  })
})
