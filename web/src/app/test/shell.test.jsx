// US-77: routes, role landing pages, access control and accessibility basics of the app shell.
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { screen } from '@testing-library/react'
import { seededServer, setup } from './helpers.jsx'

describe('app shell', () => {
  it('shows the landing page to signed-out visitors, with sign-up and sign-in', async () => {
    setup({ path: '/' })
    expect(await screen.findByRole('heading', { level: 1, name: /Turn your notes into a short review/i })).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'Get started' })[0]).toHaveAttribute('href', '/signup')
    expect(screen.getAllByRole('link', { name: 'Sign in' })[0]).toHaveAttribute('href', '/signin')
  })

  it('sends a signed-in teacher to the teacher dashboard', async () => {
    const { server, teacher } = seededServer()
    setup({ path: '/', server, signIn: teacher.user_id })
    expect(await screen.findByRole('heading', { level: 1, name: 'Your classes' })).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Main' })).toHaveTextContent('Classes')
  })

  it('sends a signed-in student to the student dashboard', async () => {
    const { server, student } = seededServer()
    setup({ path: '/', server, signIn: student.user_id })
    expect(await screen.findByRole('heading', { level: 1, name: 'Your classes' })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Join a class' })).toBeInTheDocument()
  })

  it('asks a signed-out visitor to sign in before a protected page', async () => {
    setup({ path: '/teacher' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeInTheDocument()
  })

  it('does not let a student into teacher pages', async () => {
    const { server, student } = seededServer()
    setup({ path: '/teacher', server, signIn: student.user_id })
    expect(await screen.findByText('You don’t have access to this page.')).toBeInTheDocument()
  })

  it('shows a not-found page for unknown routes', async () => {
    setup({ path: '/nope' })
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })

  it('has a skip link, a main landmark and a footer with feedback and Premium links', async () => {
    setup({ path: '/' })
    await screen.findByRole('heading', { level: 1 })
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main')
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main')
    const footer = screen.getByRole('contentinfo')
    expect(footer).toHaveTextContent('Feedback')
    expect(footer).toHaveTextContent('Premium')
  })

  it('signs out from the navigation', async () => {
    const { server, teacher } = seededServer()
    const { user } = setup({ path: '/teacher', server, signIn: teacher.user_id })
    await user.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(await screen.findByRole('heading', { level: 1, name: /Turn your notes into a short review/i })).toBeInTheDocument()
    expect(server.state.session).toBeNull()
  })
})

describe('styles', () => {
  const css = readFileSync(resolve(process.cwd(), 'src/app/styles.css'), 'utf8')
  it('turns motion off for people who ask for reduced motion', () => {
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)/)
  })
  it('draws a visible focus ring', () => {
    expect(css).toMatch(/:focus-visible\s*{[^}]*outline/)
  })
})
