// US-67 to US-70: classes, units, joining, dashboards and class progress.
import { describe, expect, it } from 'vitest'
import { screen, within } from '@testing-library/react'
import { createMockServer } from '../api/mock.js'
import { seededServer, setup } from './helpers.jsx'

describe('teacher classes (US-67)', () => {
  it('starts empty and creates a class, then opens it with its code and share link', async () => {
    const s = createMockServer({ persist: false, latency: 0 })
    const t = s.addUser({ email: 't@virginia.edu', display_name: 'T', role: 'teacher' })
    const { user } = setup({ path: '/teacher', server: s, signIn: t.user_id })
    expect(await screen.findByText('No classes yet')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Create class' }))
    expect(screen.getByLabelText('Class name')).toHaveAccessibleDescription('Give the class a name.')
    await user.type(screen.getByLabelText('Class name'), 'CHEM 1410')
    await user.click(screen.getByRole('button', { name: 'Create class' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'CHEM 1410' })).toBeInTheDocument()
    const code = s.state.classes[0].join_code
    expect(screen.getByText(code)).toBeInTheDocument()
    expect(screen.getByLabelText('Share link')).toHaveValue(`${location.origin}/app.html#/join/${code}`)
  })

  it('lists classes with unit and student counts', async () => {
    const { server, teacher } = seededServer()
    setup({ path: '/teacher', server, signIn: teacher.user_id })
    const card = await screen.findByRole('link', { name: /BIOL 2100/ })
    expect(card).toHaveTextContent('1 unit')
    expect(card).toHaveTextContent('1 student')
  })

  it('regenerates the code after a warning', async () => {
    const { server, teacher, cls } = seededServer()
    const old = cls.join_code
    const { user } = setup({ path: `/teacher/classes/${cls.class_id}`, server, signIn: teacher.user_id })
    await user.click(await screen.findByRole('button', { name: 'New code' }))
    const dialog = screen.getByRole('dialog', { name: 'Make a new class code?' })
    expect(dialog).toHaveTextContent(`${old} will stop working`)
    await user.click(within(dialog).getByRole('button', { name: 'Make new code' }))
    const fresh = server.state.classes[0].join_code
    expect(fresh).not.toBe(old)
    expect(await screen.findByText(fresh)).toBeInTheDocument()
  })

  it('shows the roster and removes a student after confirming', async () => {
    const { server, teacher, cls } = seededServer()
    const { user } = setup({ path: `/teacher/classes/${cls.class_id}`, server, signIn: teacher.user_id })
    const roster = await screen.findByRole('region', { name: 'Students' })
    expect(within(roster).getByText('Sam Lee')).toBeInTheDocument()
    await user.click(within(roster).getByRole('button', { name: 'Remove Sam Lee' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Remove Sam Lee?' })).getByRole('button', { name: 'Remove' }))
    expect(await within(roster).findByText('No students yet. Share the code or link above.')).toBeInTheDocument()
    expect(server.state.members).toHaveLength(0)
  })

  it('renames the class', async () => {
    const { server, teacher, cls } = seededServer()
    const { user } = setup({ path: `/teacher/classes/${cls.class_id}`, server, signIn: teacher.user_id })
    await user.click(await screen.findByRole('button', { name: 'Rename class' }))
    const dialog = screen.getByRole('dialog', { name: 'Rename class' })
    await user.clear(within(dialog).getByLabelText('Class name'))
    await user.type(within(dialog).getByLabelText('Class name'), 'BIOL 2100 Spring')
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'BIOL 2100 Spring' })).toBeInTheDocument()
  })
})

describe('units (US-68)', () => {
  it('adds, renames, reorders and archives units', async () => {
    const { server, teacher, cls } = seededServer()
    const { user } = setup({ path: `/teacher/classes/${cls.class_id}`, server, signIn: teacher.user_id })
    const units = await screen.findByRole('region', { name: 'Units' })
    await user.type(within(units).getByLabelText('New unit title'), 'Cell division')
    await user.click(within(units).getByRole('button', { name: 'Add unit' }))
    const items = () => within(units).getAllByRole('listitem').map((li) => li.querySelector('a')?.textContent)
    await within(units).findByRole('link', { name: 'Cell division' })
    expect(items()).toEqual(['DNA replication', 'Cell division'])
    // The class's unit list only says whether a unit is approved; the unit page has the full status.
    expect(within(units).getByText('Not published')).toBeInTheDocument()
    expect(within(units).getByText('Published')).toBeInTheDocument()

    await user.click(within(units).getByRole('button', { name: 'Move Cell division up' }))
    await within(units).findByRole('button', { name: 'Move DNA replication up' })
    expect(items()).toEqual(['Cell division', 'DNA replication'])
    expect(server.state.units.sort((a, b) => a.position - b.position).map((u) => u.title)).toEqual(['Cell division', 'DNA replication'])

    await user.click(within(units).getByRole('button', { name: 'Rename Cell division' }))
    const dialog = screen.getByRole('dialog', { name: 'Rename unit' })
    await user.clear(within(dialog).getByLabelText('Unit title'))
    await user.type(within(dialog).getByLabelText('Unit title'), 'Mitosis')
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await within(units).findByRole('link', { name: 'Mitosis' })).toBeInTheDocument()

    await user.click(within(units).getByRole('button', { name: 'Archive DNA replication' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Archive DNA replication?' })).getByRole('button', { name: 'Archive' }))
    expect(await within(units).findByText('Archived')).toBeInTheDocument()
    expect(within(units).queryByRole('button', { name: 'Move DNA replication up' })).not.toBeInTheDocument()
  })

  it('opens a unit’s own page from the list', async () => {
    const { server, teacher, cls } = seededServer()
    const { user } = setup({ path: `/teacher/classes/${cls.class_id}`, server, signIn: teacher.user_id })
    await user.click(await screen.findByRole('link', { name: 'DNA replication' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'DNA replication' })).toBeInTheDocument()
  })
})

describe('class progress (US-70)', () => {
  it('shows each student’s progress in each unit by name', async () => {
    const { server, teacher, cls, unit, student } = seededServer()
    server.state.progress[`${student.user_id}:${unit.unit_id}`] = {
      obj_direction: { revision: 3, remediation_state: { objective_status: 'complete' } },
      obj_primer: { revision: 2, remediation_state: { objective_status: 'needs_review' } },
    }
    setup({ path: `/teacher/classes/${cls.class_id}`, server, signIn: teacher.user_id })
    const table = await screen.findByRole('table', { name: 'Class progress' })
    expect(within(table).getByRole('columnheader', { name: 'DNA replication' })).toBeInTheDocument()
    const row = within(table).getByRole('row', { name: /Sam Lee/ })
    expect(row).toHaveTextContent('1 of 2')
    expect(row).toHaveTextContent('1 needs review')
  })
})

describe('students (US-69)', () => {
  it('joins with a code from the dashboard and sees the class', async () => {
    const { server, cls } = seededServer()
    const other = server.addUser({ email: 'new@virginia.edu', display_name: 'New', role: 'student' })
    const { user } = setup({ path: '/student', server, signIn: other.user_id })
    expect(await screen.findByText('No classes yet')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Join a class' }))
    const dialog = screen.getByRole('dialog', { name: 'Join a class' })
    await user.type(within(dialog).getByLabelText('Class code'), 'AB1')
    await user.click(within(dialog).getByRole('button', { name: 'Join' }))
    expect(within(dialog).getByLabelText('Class code')).toHaveAccessibleDescription('Class codes are 6 letters and numbers.')
    await user.clear(within(dialog).getByLabelText('Class code'))
    await user.type(within(dialog).getByLabelText('Class code'), 'ZZZZZZ')
    await user.click(within(dialog).getByRole('button', { name: 'Join' }))
    expect(await within(dialog).findByText('No class has that code. Check it with your teacher.')).toBeInTheDocument()
    await user.clear(within(dialog).getByLabelText('Class code'))
    await user.type(within(dialog).getByLabelText('Class code'), cls.join_code.toLowerCase())
    await user.click(within(dialog).getByRole('button', { name: 'Join' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'BIOL 2100' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('You joined BIOL 2100.')
  })

  it('lists classes and each class’s published units with progress', async () => {
    const { server, student, unit } = seededServer()
    server.state.progress[`${student.user_id}:${unit.unit_id}`] = { obj_direction: { revision: 3, remediation_state: { objective_status: 'complete' } } }
    const { user } = setup({ path: '/student', server, signIn: student.user_id })
    await user.click(await screen.findByRole('link', { name: /BIOL 2100/ }))
    expect(await screen.findByRole('heading', { level: 1, name: 'BIOL 2100' })).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'DNA replication progress' })).toHaveAttribute('aria-valuenow', '1')
    expect(screen.getByText('1 of 2 topics')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Continue DNA replication' })).toHaveAttribute('href', `/student/units/${unit.unit_id}`)
  })

  it('joins from a share link after signing in', async () => {
    const { server, cls } = seededServer()
    const other = server.addUser({ email: 'new@virginia.edu', display_name: 'New', role: 'student' })
    server.trustDevice(other.user_id)
    const { user } = setup({ path: `/join/${cls.join_code}`, server })
    expect(await screen.findByText(/Sign in to join this class/)).toBeInTheDocument()
    await user.click(within(screen.getByRole('main')).getByRole('link', { name: 'Sign in' }))
    await user.type(await screen.findByLabelText('UVA email'), 'new@virginia.edu')
    await user.type(screen.getByLabelText('Password'), 'correct horse')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'BIOL 2100' })).toBeInTheDocument()
    expect(server.state.members.some((m) => m.user_id === other.user_id)).toBe(true)
  })

  it('tells a teacher they can’t join as a student', async () => {
    const { server, teacher, cls } = seededServer()
    setup({ path: `/join/${cls.join_code}`, server, signIn: teacher.user_id })
    expect(await screen.findByText('Teachers can’t join classes as students.')).toBeInTheDocument()
  })
})
