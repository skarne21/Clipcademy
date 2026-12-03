// Demo data for `VITE_API_MODE=mock` (dev only). Same accounts every time; password "correct horse". The admin page
// takes the mock's admin token, "admin-token".
export function seedDemo(server) {
  if (server.state.users.length) return
  const teacher = server.addUser({ email: 'teacher@virginia.edu', display_name: 'Dr. Rivera', role: 'teacher' })
  const student = server.addUser({ email: 'student@virginia.edu', display_name: 'Sam Lee', role: 'student' })
  server.addUser({ email: 'premium@virginia.edu', display_name: 'Prof. Chen', role: 'teacher', plan: 'premium' })
  const cls = server.addClass(teacher.user_id, 'BIOL 2100 · Fall 2026')
  server.addPublishedUnit(cls.class_id, 'DNA replication')
  server.joinClass(student.user_id, cls.join_code)
}
