// Test helpers: the whole app on the mock server, which speaks Member A's backend wire format (api/mock.js).
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { App } from '../App.jsx'
import { createApi } from '../api/client.js'
import { createMockServer, mockTransport } from '../api/mock.js'

export function setup({ path = '/', server = createMockServer({ persist: false, latency: 0 }), signIn } = {}) {
  if (signIn) server.signInAs(signIn)
  const api = createApi(mockTransport(server))
  const user = userEvent.setup()
  const view = render(<App api={api} router="memory" initialEntries={[path]} />)
  return { server, api, user, ...view }
}

// The client remembers a seen walkthrough in this browser (the backend doesn't store it yet).
export function sawTour(user) {
  localStorage.setItem(`clipcademy-tours-${user.user_id}`, JSON.stringify([user.role]))
  return user
}

// A teacher with one class, one published unit and one student in the class.
export function seededServer() {
  const server = createMockServer({ persist: false, latency: 0 })
  // Both have seen the walkthrough, so its first-sign-in welcome doesn't cover these pages (walkthrough.test.jsx tests it).
  const teacher = sawTour(server.addUser({ email: 'teach@virginia.edu', display_name: 'Dr. Rivera', role: 'teacher' }))
  const student = sawTour(server.addUser({ email: 'stu@virginia.edu', display_name: 'Sam Lee', role: 'student' }))
  const cls = server.addClass(teacher.user_id, 'BIOL 2100')
  const unit = server.addPublishedUnit(cls.class_id, 'DNA replication')
  server.joinClass(student.user_id, cls.join_code)
  return { server, teacher, student, cls, unit }
}
