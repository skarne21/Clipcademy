// US-61 in headless Chrome: the teacher page shows how the published class is doing (written before the
// implementation, TDD red). The teacher API is mocked, so only the page is under test. Run:
//   npm run dev        (in web/)
//   node e2e/teacher-progress.mjs
import assert from 'node:assert/strict'
import puppeteer from 'puppeteer-core'

const APP = (process.env.APP ?? 'http://127.0.0.1:5173/').replace(/\/$/, '')
const CHROME = process.env.CHROME ??
  { win32: 'C:/Program Files/Google/Chrome/Application/chrome.exe', darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }[process.platform] ??
  '/usr/bin/google-chrome'

const clip = { clip_id: 'c1', title: 'Why prices rise', variant_id: 'intro_1', template: 'steps', duration_seconds: 20,
  teaching_goal: 'Explain rising demand', transcript: 'A short explanation.', source_refs: ['notes-p1'],
  video_url: '/course-media/econ/v/clip.mp4', captions_url: '/course-media/econ/v/clip.vtt', objective_id: 'prices' }
const course = (published) => ({
  course: { course_id: 'econ', title: 'Economics', join_code: 'ABC234' }, share_path: '/class.html#ABC234',
  materials: [], job: null, topics: [], draft: null, review: null, review_events: [],
  clips: published ? [clip] : [], questions: [] })
const REPORT = {
  version: 2, version_id: 'v2', students_joined: 3, students_answered: 2, students_on_older_versions: 1,
  objectives: [{ objective_id: 'prices', label: 'How prices move', not_started: 1, in_progress: 0, complete: 1,
    needs_review: 1, answers: 5, first_try_correct_rate: 0.5,
    mistakes: [{ misconception_id: 'demand_down', label: 'Thinks rising demand lowers price', count: 3 }],
    confidence: { sure: { right: 2, wrong: 1 }, unsure: { right: 0, wrong: 0 }, guessed: { right: 0, wrong: 2 } } }],
  students: [
    { label: 'Student 1', joined_at: '2026-12-01T10:00:00Z', last_answer_at: null, answers: 0, topics: { prices: 'not_started' } },
    { label: 'Student 2', joined_at: '2026-12-01T10:01:00Z', last_answer_at: '2026-12-01T10:05:00Z', answers: 2, topics: { prices: 'complete' } },
    { label: 'Student 3', joined_at: '2026-12-01T10:02:00Z', last_answer_at: '2026-12-01T10:06:00Z', answers: 3, topics: { prices: 'needs_review' } }],
}

const browser = await puppeteer.launch({ executablePath: CHROME })
try {
  const page = await browser.newPage()
  page.on('pageerror', (err) => { throw err })
  let published = true
  let reports = 0
  await page.setRequestInterception(true)
  page.on('request', (req) => {
    const { pathname } = new URL(req.url())
    const json = (body) => req.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    if (pathname === '/teacher/courses' && req.method() === 'GET') return json({ courses: [] })
    if (pathname === '/teacher/courses/econ' && req.method() === 'GET') return json(course(published))
    if (pathname === '/teacher/courses/econ/progress' && req.method() === 'GET') {
      reports++
      return json(published ? REPORT : { version: 0, version_id: null, students_joined: 0, students_answered: 0,
        students_on_older_versions: 0, objectives: [], students: [] })
    }
    if (pathname.startsWith('/course-media/')) return req.respond({ status: 404, body: '' })
    req.continue()
  })
  const text = () => page.evaluate(() => document.body.innerText)
  const waitText = (s) => page.waitForFunction((t) => document.body.innerText.includes(t), { timeout: 8000 }, s)
    .catch(async () => { throw new Error(`waiting for "${s}" but the page says: ${await text()}`) })

  await page.goto(`${APP}/home.html`, { waitUntil: 'networkidle0' })
  await page.evaluate(() => sessionStorage.setItem('clipcademy-teacher-csrf', 'csrf-test'))
  await page.goto(`${APP}/teach.html#course/econ`, { waitUntil: 'networkidle0' })
  await waitText('Class progress')

  // Class summary: joined, answered, older-version students.
  await waitText('3 students joined')
  const body = await text()
  assert.match(body, /2 answered at least one question/)
  assert.match(body, /1 still on an earlier version/)

  // Per topic: status counts, answers, first-try rate.
  const row = await page.$eval('table.progress-topics tbody tr', (tr) => [...tr.children].map((c) => c.innerText.trim()))
  assert.deepEqual(row, ['How prices move', '1', '0', '1', '1', '5', '50%'])

  // Mistakes with the teacher-facing label, and confidence with "sure but wrong" called out.
  assert.match(body, /Thinks rising demand lowers price/)
  assert.match(body, /3 times/)
  assert.match(body, /Sure but wrong: 1/)
  assert.match(body, /Guessed: 0 right, 2 wrong/)

  // Anonymous students in join order with each topic's status.
  const students = await page.$$eval('table.progress-students tbody tr', (rows) => rows.map((tr) => [...tr.children].map((c) => c.innerText.trim())))
  assert.deepEqual(students.map((r) => r[0]), ['Student 1', 'Student 2', 'Student 3'])
  assert.deepEqual(students.map((r) => r.at(-1)), ['Not started', 'Complete', 'Needs review'])
  assert.ok(!/session|token/i.test(await page.$eval('table.progress-students', (t) => t.innerText)), 'no session IDs or tokens shown')

  // Refresh fetches the report again.
  const before = reports
  await page.evaluate(() => [...document.querySelectorAll('button')].find((b) => b.textContent === 'Refresh progress').click())
  await new Promise((r) => setTimeout(r, 300))
  assert.ok(reports > before, 'Refresh progress asks the server again')

  // Before anything is published: a plain message, no tables.
  published = false
  await page.reload({ waitUntil: 'networkidle0' })
  await waitText('Publish a reviewed class to see how students are doing.')
  assert.equal(await page.$('table.progress-topics'), null)
  console.log('teacher progress: summary, topic table, mistakes, confidence, anonymous students, refresh, unpublished passed')
} finally {
  await browser.close()
}
