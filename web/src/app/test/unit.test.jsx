// US-72 to US-76 (and the review half of US-68): a unit's upload, topic cap, outline, pickers and review.
import { describe, expect, it } from 'vitest'
import { screen, within } from '@testing-library/react'
import { createMockServer } from '../api/mock.js'
import { setup } from './helpers.jsx'

function world({ plan = 'free', materials = [{ name: 'notes.pdf', size: 1200 }] } = {}) {
  const server = createMockServer({ persist: false, latency: 0, autoFinish: 'immediate' })
  const teacher = server.addUser({ email: 't@virginia.edu', display_name: 'Dr. Rivera', role: 'teacher', plan })
  const cls = server.addClass(teacher.user_id, 'BIOL 2100')
  const unit = server.addUnit(cls.class_id, 'DNA replication', { materials })
  return { server, teacher, cls, unit, path: `/teacher/units/${unit.unit_id}` }
}
const unitIn = (server, unit) => server.state.units.find((u) => u.unit_id === unit.unit_id)

describe('upload (US-72)', () => {
  it('uploads notes and lists them', async () => {
    const { server, teacher, path } = world({ materials: [] })
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const input = await screen.findByLabelText('Choose files')
    expect(input).toHaveAttribute('accept', '.pdf,.txt,.md')
    await user.upload(input, new File(['Helicase opens DNA.'], 'lecture1.txt', { type: 'text/plain' }))
    const files = await screen.findByRole('list', { name: 'Uploaded notes' })
    expect(within(files).getByText('lecture1.txt')).toBeInTheDocument()
  })

  it('explains that notes are needed before proposing topics', async () => {
    const { server, teacher, path } = world({ materials: [] })
    const { user } = setup({ path, server, signIn: teacher.user_id })
    await user.click(await screen.findByRole('button', { name: 'Propose topics' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Upload your notes first.')
  })
})

describe('topic cap and instructions (US-72)', () => {
  it('offers 1 to 10 topics, an instructions box, and a live estimate', async () => {
    const { server, teacher, path } = world()
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const cap = await screen.findByLabelText('Most topics')
    expect(within(cap).getAllByRole('option').map((o) => o.value)).toEqual(['1', '2', '3', '4', '5', '6', '7', '8', '9', '10'])
    await user.selectOptions(cap, '6')
    expect(screen.getByText(/about 45 clips/)).toHaveTextContent('Up to 6 topics: about 45 clips, 9 minutes, $2.40.')
    const box = screen.getByLabelText('How should we split this up?')
    expect(box.tagName).toBe('TEXTAREA')
    expect(box).toHaveAttribute('maxlength', '1000')
    expect(screen.getByText(/Proposing topics is free/)).toBeInTheDocument()
  })
})

describe('outline review (US-73)', () => {
  async function propose(user, { cap = '6', instructions = 'one per lecture' } = {}) {
    await user.selectOptions(await screen.findByLabelText('Most topics'), cap)
    if (instructions) await user.type(screen.getByLabelText('How should we split this up?'), instructions)
    await user.click(screen.getByRole('button', { name: 'Propose topics' }))
    return screen.findByRole('region', { name: 'Proposed topics' })
  }

  it('shows the outline with the reason when the notes support fewer topics, and spends nothing yet', async () => {
    const { server, teacher, unit, path } = world()
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const outline = await propose(user)
    expect(within(outline).getByText('The notes supported 4 topics out of the requested maximum of 6.')).toBeInTheDocument()
    expect(within(outline).getAllByLabelText(/^Topic \d name$/)).toHaveLength(4)
    expect(within(outline).getByText('Clip and voice generation starts only after you accept.')).toBeInTheDocument()
    expect(within(outline).getByText(/4 topics: about 30 clips/)).toBeInTheDocument()
    expect(unitIn(server, unit).outline).toMatchObject({ topic_cap: 6, splitting_instructions: 'one per lecture' })
    expect(server.state.paidCalls).toBe(0)
  })

  it('renames topics, then accepts and starts generation', async () => {
    const { server, teacher, unit, path } = world()
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const outline = await propose(user)
    const first = within(outline).getByLabelText('Topic 1 name')
    await user.clear(first)
    await user.type(first, 'Unzipping DNA')
    await user.click(within(outline).getByRole('button', { name: 'Accept and make clips' }))
    expect(await screen.findByRole('heading', { name: 'Review the draft' })).toBeInTheDocument()
    expect(server.state.paidCalls).toBe(1)
    expect(unitIn(server, unit).job.request.topic_titles[0]).toBe('Unzipping DNA')
  })

  it('re-runs the outline with changed instructions', async () => {
    const { server, teacher, unit, path } = world()
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const outline = await propose(user, { cap: '2', instructions: '' })
    expect(within(outline).getAllByLabelText(/^Topic \d name$/)).toHaveLength(2)
    await user.type(screen.getByLabelText('How should we split this up?'), 'group by chapter')
    await user.selectOptions(screen.getByLabelText('Most topics'), '3')
    await user.click(screen.getByRole('button', { name: 'Re-run outline' }))
    const again = await screen.findByRole('region', { name: 'Proposed topics' })
    await within(again).findByLabelText('Topic 3 name')
    expect(unitIn(server, unit).outline).toMatchObject({ topic_cap: 3, splitting_instructions: 'group by chapter' })
    expect(server.state.paidCalls).toBe(0)
  })

  it('cancels the outline', async () => {
    const { server, teacher, unit, path } = world()
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const outline = await propose(user)
    await user.click(within(outline).getByRole('button', { name: 'Cancel' }))
    expect(await screen.findByRole('button', { name: 'Propose topics' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Proposed topics' })).not.toBeInTheDocument()
    expect(unitIn(server, unit).outline).toBeNull()
  })

  it('says it is reading the notes while the outline runs', async () => {
    // The backend answers the outline request in one call, so the spinner shows while that request is open.
    const server = createMockServer({ persist: false, latency: 150 })
    const teacher = server.addUser({ email: 't@virginia.edu', display_name: 'T', role: 'teacher' })
    const unit = server.addUnit(server.addClass(teacher.user_id, 'C').class_id, 'U', { materials: [{ name: 'n.pdf', size: 1 }] })
    const { user } = setup({ path: `/teacher/units/${unit.unit_id}`, server, signIn: teacher.user_id })
    await user.click(await screen.findByRole('button', { name: 'Propose topics' }))
    expect(await screen.findByText('Reading your notes and proposing topics…')).toBeInTheDocument()
  })
})

describe('style, character and background pickers (US-74 to US-76)', () => {
  it('marks Premium options and keeps them unavailable on Free', async () => {
    const { server, teacher, path } = world()
    setup({ path, server, signIn: teacher.user_id })
    const style = await screen.findByLabelText('Style')
    expect(within(style).getByRole('option', { name: 'Stick figure' })).toBeEnabled()
    expect(within(style).getByRole('option', { name: 'Whiteboard drawing (Premium)' })).toBeDisabled()
    const character = screen.getByLabelText('Character')
    expect(within(character).getAllByRole('option').filter((o) => !o.disabled).map((o) => o.textContent))
      .toEqual(['Nerd', 'Strict teacher', 'Chill older brother'])
    // Every background is free on the backend's catalog.
    const background = screen.getByLabelText('Background')
    expect(within(background).getAllByRole('option').every((o) => !o.disabled)).toBe(true)
    expect(screen.getByRole('link', { name: 'See Premium' })).toHaveAttribute('href', '/premium')
  })

  it('lets Premium teachers choose any option', async () => {
    const { server, teacher, path } = world({ plan: 'premium' })
    setup({ path, server, signIn: teacher.user_id })
    const style = await screen.findByLabelText('Style')
    expect(within(style).getByRole('option', { name: 'Whiteboard drawing' })).toBeEnabled()
  })

  it('saves unit defaults and per-topic overrides', async () => {
    const { server, teacher, unit, path } = world({ plan: 'premium' })
    const { user } = setup({ path, server, signIn: teacher.user_id })
    await user.selectOptions(await screen.findByLabelText('Style'), 'whiteboard')
    await user.selectOptions(screen.getByLabelText('Character'), 'detective')
    await user.selectOptions(screen.getByLabelText('Most topics'), '2')
    await user.click(screen.getByRole('button', { name: 'Propose topics' }))
    const outline = await screen.findByRole('region', { name: 'Proposed topics' })
    const topic2Character = within(outline).getByLabelText('Character for topic 2')
    expect(within(topic2Character).getByRole('option', { name: 'Same as unit (Detective)' })).toBeInTheDocument()
    await user.selectOptions(topic2Character, 'jock')
    await user.selectOptions(within(outline).getByLabelText('Style for topic 1'), 'props')
    await user.selectOptions(within(outline).getByLabelText('Background for topic 1'), 'skyline')
    await user.click(within(outline).getByRole('button', { name: 'Accept and make clips' }))
    await screen.findByRole('heading', { name: 'Review the draft' })
    expect(unitIn(server, unit).job.request).toMatchObject({ unit_style: 'whiteboard', unit_character: 'detective',
      topic_styles: ['props', null], topic_characters: [null, 'jock'], topic_backgrounds: ['skyline', 'meadow'] })
  })
})

describe('draft review (US-68 review flow)', () => {
  async function toDraft(user) {
    await user.selectOptions(await screen.findByLabelText('Most topics'), '2')
    await user.click(screen.getByRole('button', { name: 'Propose topics' }))
    const outline = await screen.findByRole('region', { name: 'Proposed topics' })
    await user.click(within(outline).getByRole('button', { name: 'Accept and make clips' }))
    return screen.findByRole('region', { name: 'Review the draft' })
  }

  it('shows what the draft contains, privately, with every clip and question', async () => {
    const { server, teacher, path } = world()
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const review = await toDraft(user)
    expect(within(review).getByText('Students can’t see this draft until you publish it.')).toBeInTheDocument()
    expect(within(review).getByRole('table', { name: 'What this draft contains' })).toBeInTheDocument()
    expect(within(review).getAllByRole('article', { name: /^Clip:/ }).length).toBeGreaterThan(0)
    const question = within(review).getAllByRole('article', { name: /^Question:/ })[0]
    expect(question).toHaveTextContent('(correct)')
    expect(question).toHaveTextContent('Sources: notes.pdf p. 3')
  })

  it('publishes only after the three checks and a reviewer name', async () => {
    const { server, teacher, unit, path } = world()
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const review = await toDraft(user)
    const publish = within(review).getByRole('button', { name: 'Publish to students' })
    expect(publish).toBeDisabled()
    await user.type(within(review).getByLabelText('Reviewer name'), 'Dr. Rivera')
    for (const box of within(review).getAllByRole('checkbox')) await user.click(box)
    expect(publish).toBeEnabled()
    await user.click(publish)
    expect(await screen.findByText('Published · version 1')).toBeInTheDocument()
    expect(unitIn(server, unit).published.version).toBe(1)
    expect(screen.getByRole('region', { name: 'Review history' })).toHaveTextContent('Approved (version 1) by Dr. Rivera')
    // UX review: once published, the edit steps are tucked away so the page doesn't read as unfinished work.
    const update = screen.getByText('Update this unit').closest('details')
    expect(update).not.toHaveAttribute('open')
    expect(within(update).getByText('1. Upload notes')).toBeInTheDocument()
  })

  it('refuses a stale review and offers to reload', async () => {
    const { server, teacher, unit, path } = world()
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const review = await toDraft(user)
    unitIn(server, unit).draft.manifest_hash = 'changed'
    await user.type(within(review).getByLabelText('Reviewer name'), 'Dr. Rivera')
    for (const box of within(review).getAllByRole('checkbox')) await user.click(box)
    await user.click(within(review).getByRole('button', { name: 'Publish to students' }))
    expect(await within(review).findByRole('alert')).toHaveTextContent('This draft changed after you opened it. Reload and review the new draft.')
    await user.click(within(review).getByRole('button', { name: 'Reload the draft' }))
    expect(await screen.findByRole('region', { name: 'Review the draft' })).toBeInTheDocument()
    expect(unitIn(server, unit).published).toBeNull()
  })

  it('rejects a draft with a reason and keeps students on the published version', async () => {
    const { server, teacher, unit, path } = world()
    const { user } = setup({ path, server, signIn: teacher.user_id })
    const review = await toDraft(user)
    await user.type(within(review).getByLabelText('Reviewer name'), 'Dr. Rivera')
    await user.click(within(review).getByRole('button', { name: 'Reject draft' }))
    expect(within(review).getByLabelText('Why reject it?')).toHaveAccessibleDescription('Say why you’re rejecting it.')
    await user.type(within(review).getByLabelText('Why reject it?'), 'Topic 2 is wrong')
    await user.click(within(review).getByRole('button', { name: 'Reject draft' }))
    expect(await screen.findByRole('region', { name: 'Review history' })).toHaveTextContent('Rejected')
    expect(unitIn(server, unit).draft).toBeNull()
  })
})
