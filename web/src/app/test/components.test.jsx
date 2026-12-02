// US-77: shared components every page uses.
import { describe, expect, it, vi } from 'vitest'
import { render, screen, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { Button, Card, EmptyState, Field, Modal, ProgressBar, ToastProvider, useToast } from '../components/ui.jsx'

describe('Button', () => {
  it('is a real button that runs its handler', async () => {
    const onClick = vi.fn()
    render(<Button onClick={onClick}>Save</Button>)
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(onClick).toHaveBeenCalledOnce()
    expect(screen.getByRole('button')).toHaveAttribute('type', 'button')
  })

  it('is disabled and busy while loading', () => {
    render(<Button loading>Save</Button>)
    const button = screen.getByRole('button')
    expect(button).toBeDisabled()
    expect(button).toHaveAttribute('aria-busy', 'true')
  })

  it('applies the variant class', () => {
    render(<Button variant="secondary">Cancel</Button>)
    expect(screen.getByRole('button')).toHaveClass('btn', 'btn-secondary')
  })
})

describe('Field', () => {
  it('labels its input and links the error to it', () => {
    render(<Field label="Email" name="email" error="Use your UVA email." />)
    const input = screen.getByLabelText('Email')
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(input).toHaveAccessibleDescription('Use your UVA email.')
  })

  it('shows a hint when there is no error', () => {
    render(<Field label="Password" name="password" type="password" hint="At least 10 characters." />)
    const input = screen.getByLabelText('Password')
    expect(input).not.toHaveAttribute('aria-invalid')
    expect(input).toHaveAccessibleDescription('At least 10 characters.')
  })

  it('can render a textarea and a select', () => {
    render(<>
      <Field as="textarea" label="Comment" name="text" />
      <Field as="select" label="Role" name="role"><option value="teacher">Teacher</option></Field>
    </>)
    expect(screen.getByLabelText('Comment').tagName).toBe('TEXTAREA')
    expect(screen.getByLabelText('Role').tagName).toBe('SELECT')
  })
})

describe('Card and EmptyState', () => {
  it('renders a card with a heading', () => {
    render(<Card title="Your classes">body</Card>)
    expect(screen.getByRole('heading', { name: 'Your classes' })).toBeInTheDocument()
  })

  it('renders an empty state with its action', () => {
    render(<EmptyState title="No classes yet" action={<Button>Create a class</Button>}>Create one to start.</EmptyState>)
    expect(screen.getByText('No classes yet')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create a class' })).toBeInTheDocument()
  })
})

describe('ProgressBar', () => {
  it('exposes its value to assistive technology and as text', () => {
    render(<ProgressBar value={3} max={8} label="Unit progress" />)
    const bar = screen.getByRole('progressbar', { name: 'Unit progress' })
    expect(bar).toHaveAttribute('aria-valuenow', '3')
    expect(bar).toHaveAttribute('aria-valuemax', '8')
    expect(screen.getByText('3 of 8')).toBeInTheDocument()
  })

  it('never shows more than the maximum', () => {
    render(<ProgressBar value={12} max={8} label="p" />)
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '8')
  })
})

describe('Modal', () => {
  function Harness() {
    const [open, setOpen] = useState(false)
    return <>
      <Button onClick={() => setOpen(true)}>Open</Button>
      <Modal open={open} title="Regenerate the code?" onClose={() => setOpen(false)}>
        <Button onClick={() => setOpen(false)}>Confirm</Button>
      </Modal>
    </>
  }

  it('is a labelled modal dialog that takes focus and closes on Escape, returning focus', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    const opener = screen.getByRole('button', { name: 'Open' })
    await user.click(opener)
    const dialog = screen.getByRole('dialog', { name: 'Regenerate the code?' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(dialog.contains(document.activeElement)).toBe(true)
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(opener).toHaveFocus()
  })

  it('keeps Tab focus inside the dialog', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    await user.click(screen.getByRole('button', { name: 'Open' }))
    const dialog = screen.getByRole('dialog')
    for (let i = 0; i < 4; i++) {
      await user.tab()
      expect(dialog.contains(document.activeElement)).toBe(true)
    }
  })
})

describe('Toast', () => {
  function Shout() {
    const toast = useToast()
    return <Button onClick={() => toast('Class created')}>Go</Button>
  }

  it('announces messages in a polite live region and clears them', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    render(<ToastProvider><Shout /></ToastProvider>)
    await user.click(screen.getByRole('button', { name: 'Go' }))
    expect(screen.getByRole('status')).toHaveTextContent('Class created')
    await act(() => vi.advanceTimersByTime(6000))
    expect(screen.getByRole('status')).not.toHaveTextContent('Class created')
    vi.useRealTimers()
  })
})
