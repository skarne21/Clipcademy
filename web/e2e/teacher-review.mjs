// US-52/#92: the teacher checks a private draft before publishing it to students.
import assert from 'node:assert/strict'
import puppeteer from 'puppeteer-core'

const APP = (process.env.APP ?? 'http://127.0.0.1:5173/').replace(/\/$/, '')
const CHROME = process.env.CHROME ??
  { win32: 'C:/Program Files/Google/Chrome/Application/chrome.exe', darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }[process.platform] ??
  '/usr/bin/google-chrome'
const browser = await puppeteer.launch({ executablePath: CHROME })
try {
  const page = await browser.newPage()
  page.on('pageerror', (err) => console.error('browser error:', err.message))
  const draftClip = {
    clip_id: 'draft-0', title: 'Why prices rise', variant_id: 'intro_1', template: 'steps',
    duration_seconds: 20, teaching_goal: 'Explain rising demand', transcript: 'A short explanation.',
    source_refs: ['notes-p1'], video_url: '/course-media/econ/draft.mp4?preview=private',
    captions_url: '/course-media/econ/draft.vtt?preview=private', objective_id: 'prices'
  }
  const question = {
    question_id: 'q1', prompt: 'What happens to price?', objective_id: 'prices',
    choices: [{ choice_id: 'A', text: 'It rises' }], correct_choice_id: 'A',
    feedback: { A: 'Yes' }, source_refs: ['notes-p1']
  }
  const base = {
    course: { course_id: 'econ', title: 'Economics', join_code: 'ABC234' },
    share_path: '/class.html#ABC234', materials: [{ name: 'notes.txt', size: 100 }],
    job: { status: 'done', stage: 'Ready for review', message: 'Ready', report: { skipped: [] } },
    topics: [{ objective_id: 'prices', label: 'Prices', excerpts_verified: false,
      excerpts: [{ ref: 'notes-p1', text: 'Prices rise when demand rises.' }],
      clips: [{ variant_id: 'intro_1', teaching_goal: 'Explain rising demand' }], misconceptions: [] }],
    clips: [], questions: [], review: null,
    draft: { manifest_hash: 'draft-manifest-hash', clips: [draftClip], questions: [question] }
  }
  let uploaded = false
  let generated = false
  let published = false
  let publication = null
  const teacherRequests = []
  await page.setRequestInterception(true)
  page.on('request', (req) => {
    const { pathname } = new URL(req.url())
    const json = (body) => req.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    if (pathname.startsWith('/teacher/')) teacherRequests.push({ path: pathname, method: req.method(), headers: req.headers() })
    if (pathname === '/teacher/session' && req.method() === 'POST') {
      return req.respond({ status: 200, contentType: 'application/json',
        headers: { 'Set-Cookie': 'clipcademy_teacher=test-session; Path=/; Max-Age=28800; HttpOnly; Secure; SameSite=Lax' },
        body: JSON.stringify({ csrf_token: 'csrf-test-token', expires_at: '2099-01-01T00:00:00Z' }) })
    }
    if (pathname === '/teacher/courses/econ' && req.method() === 'GET') {
      return json({ ...base, materials: uploaded ? base.materials : [], job: generated ? base.job : null,
        topics: generated ? base.topics : [], clips: published ? [draftClip] : [],
        questions: published ? [question] : [], draft: generated && !published ? base.draft : null })
    }
    if (pathname === '/teacher/courses/econ/materials/notes.txt' && req.method() === 'PUT') {
      uploaded = true
      return json({ name: 'notes.txt', size: 100 })
    }
    if (pathname === '/teacher/courses/econ/generate' && req.method() === 'POST') {
      generated = true
      return json({ status: 'queued' })
    }
    if (pathname === '/courses/ABC234' && req.method() === 'GET') {
      return published ? json({ title: 'Economics', join_code: 'ABC234', objectives: [] })
        : req.respond({ status: 409, contentType: 'application/json', body: '{"error":{"message":"not ready"}}' })
    }
    if (pathname === '/teacher/courses/econ/publish' && req.method() === 'POST') {
      publication = { body: JSON.parse(req.postData()), ifMatch: req.headers()['if-match'] }
      published = true
      return json({ ok: true })
    }
    if (pathname.startsWith('/course-media/')) return req.respond({ status: 404, body: '' })
    req.continue()
  })
  await page.goto(`${APP}/home.html`, { waitUntil: 'networkidle0' })
  await page.type('#teacher-password', 'teacher-secret')
  await page.click('#sign-in')
  await page.waitForFunction(() => location.pathname.endsWith('/teach.html'))
  assert.equal(await page.evaluate(() => sessionStorage.getItem('clipcademy-teacher-token')), null)
  assert.equal(await page.evaluate(() => sessionStorage.getItem('clipcademy-teacher-csrf')), 'csrf-test-token')
  await page.goto(`${APP}/teach.html#course/econ`, { waitUntil: 'networkidle0' })
  await page.waitForFunction(() => document.body.innerText.includes('Choose files'), { timeout: 8000 })
    .catch(async (err) => { throw new Error(`${err.message}: ${await page.evaluate(() => document.body.innerText)}; ${JSON.stringify(teacherRequests)}`) })
  await page.evaluate(() => {
    const files = new DataTransfer()
    files.items.add(new File(['Notes about prices'], 'notes.txt', { type: 'text/plain' }))
    const input = document.querySelector('#files')
    input.files = files.files
    input.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.waitForFunction(() => [...document.querySelectorAll('button')].some((b) => b.textContent === 'Make clips' && !b.disabled))
  await page.evaluate(() => [...document.querySelectorAll('button')].find((b) => b.textContent === 'Make clips' && !b.disabled).click())
  await page.waitForFunction(() => document.body.innerText.includes('Review draft'), { timeout: 5000 })
    .catch(async (err) => { throw new Error(`${err.message}: ${await page.evaluate(() => document.body.innerText)}`) })
  const before = await page.evaluate(() => document.body.innerText)
  assert.match(before, /Source quotes are unverified/)
  assert.match(before, /Class code ABC234 will work after you publish/)
  assert.ok(!await page.$('.share button'))
  await page.type('#reviewer', 'Teacher One')
  for (const name of ['clips', 'questions', 'sources']) await page.click(`#check-${name}`)
  await page.evaluate(() => [...document.querySelectorAll('button')].find((b) => b.textContent === 'Publish reviewed class').click())
  await page.waitForFunction(() => document.body.innerText.includes('Published clips') && !document.body.innerText.includes('Review draft'))
  assert.deepEqual(publication, {
    body: { reviewer: 'Teacher One', checks: { clips: true, questions: true, sources: true } },
    ifMatch: 'draft-manifest-hash'
  })
  const mutations = teacherRequests.filter((r) => ['POST', 'PUT', 'DELETE'].includes(r.method)
    && r.path !== '/teacher/session')
  assert.ok(mutations.length >= 3)
  assert.ok(mutations.every((r) => r.headers['x-csrf-token'] === 'csrf-test-token'))
  assert.ok(teacherRequests.every((r) => !r.headers.authorization), 'teacher password is never sent as a bearer token')
  assert.match(await page.evaluate(() => document.body.innerText), /Students join at/)
  const studentStatus = await page.evaluate(async () => (await fetch('/courses/ABC234')).status)
  assert.equal(studentStatus, 200)
  console.log('teacher review: upload, generate, private draft, source warning, checked publication, student link passed')
} finally {
  await browser.close()
}
