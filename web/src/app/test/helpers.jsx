// Test helpers: the whole app on the mock server (planning/FINAL_REFRESH_API_CONTRACT.md).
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

// A teacher with one class, one published unit and one student in the class.
export function seededServer() {
  const server = createMockServer({ persist: false, latency: 0 })
  // Both have seen the walkthrough, so its first-sign-in welcome doesn't cover these pages (walkthrough.test.jsx tests it).
  const teacher = server.addUser({ email: 'teach@virginia.edu', display_name: 'Dr. Rivera', role: 'teacher', tours_seen: ['teacher'] })
  const student = server.addUser({ email: 'stu@virginia.edu', display_name: 'Sam Lee', role: 'student', tours_seen: ['student'] })
  const cls = server.addClass(teacher.user_id, 'BIOL 2100')
  const unit = server.addPublishedUnit(cls.class_id, 'DNA replication')
  server.joinClass(student.user_id, cls.join_code)
  return { server, teacher, student, cls, unit }
}
