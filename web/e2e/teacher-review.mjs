// US-52/#92, A1/A3 and US-57 (B3): the teacher signs in with a cookie session, checks a private draft (what it contains
// and what is missing), can reject it with a reason, is stopped if the draft changed, and publishes with If-Match.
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
    draft: { manifest_hash: 'draft-manifest-hash', created_at: '2026-11-30T12:00:00Z', clips: [draftClip], questions: [question],
      completeness: [{ objective_id: 'prices', label: 'Prices', intro_clips: 1, required_questions: 1, retry_questions: 0,
        followup_clips: 0, misconceptions: 1, problems: ['mistake “demand_down” is missing demand_down_followup'] }] },
    review_events: []
  }
  let uploaded = false
  let generated = false
  let published = false
  let publication = null
  let rejection = null
  let stale = true // the first publish meets a newer draft (B3)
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
    // After sign-in the home page opens /teach.html, which lists courses; unmocked, that request reached the dev proxy
    // (502) and could replace the course page with an error screen, making this test flaky.
    if (pathname === '/teacher/courses' && req.method() === 'GET') {
      return json({ courses: [{ course_id: 'econ', title: 'Economics', join_code: 'ABC234', created_at: '2026-11-30T12:00:00Z' }] })
    }
    if (pathname === '/teacher/courses/econ/progress' && req.method() === 'GET') {  // US-61 panel; covered in teacher-progress.mjs
      return json({ version: published ? 1 : 0, version_id: null, students_joined: 0, students_answered: 0,
        students_on_older_versions: 0, objectives: [], students: [] })
    }
    if (pathname === '/teacher/courses/econ' && req.method() === 'GET') {
      return json({ ...base, materials: uploaded ? base.materials : [], job: generated ? base.job : null,
        topics: generated ? base.topics : [], clips: published ? [draftClip] : [],
        questions: published ? [question] : [], draft: generated && !published ? base.draft : null,
        review_events: [rejection && { decision: 'rejected', reviewer: rejection.body.reviewer, reason: rejection.body.reason,
          corrections: '', review_seconds: 120, upload_to_decision_seconds: 600, decided_at: '2026-11-30T12:05:00Z', checks: {} },
        published && { decision: 'approved', reviewer: 'Teacher One', reason: '', corrections: publication.body.corrections,
          review_seconds: 300, upload_to_decision_seconds: 900, version: 1, decided_at: '2026-11-30T12:10:00Z', checks: {} }].filter(Boolean) })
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
      if (stale) {
        stale = false
        return req.respond({ status: 409, contentType: 'application/json',
          body: JSON.stringify({ error: { field: 'review', code: 'REVIEW_STALE', message: 'stale' } }) })
      }
      publication = { body: JSON.parse(req.postData()), ifMatch: req.headers()['if-match'] }
      published = true
      return json({ ok: true })
    }
    if (pathname === '/teacher/courses/econ/reject' && req.method() === 'POST') {
      rejection = { body: JSON.parse(req.postData()), ifMatch: req.headers()['if-match'] }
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
  // B3: the draft's gaps are shown before approval.
  assert.match(before, /What this draft contains/)
  assert.match(before, /missing demand_down_followup/)
  const clickButton = (label) => page.evaluate((l) => [...document.querySelectorAll('button')].find((b) => b.textContent === l).click(), label)

  // B3: rejecting needs a reason; the request is bound to the manifest hash and carries the measured review time.
  await page.type('#reason', 'The clip says prices fall.')
  await clickButton('Reject draft')
  await page.waitForFunction(() => document.body.innerText.includes('Review history'))
  assert.equal(rejection.ifMatch, 'draft-manifest-hash')
  assert.equal(rejection.body.reason, 'The clip says prices fall.')
  assert.equal(typeof rejection.body.review_seconds, 'number')
  assert.match(await page.evaluate(() => document.body.innerText), /Rejected by Teacher One/)
  rejection = null

  await page.type('#reviewer', 'Teacher One')
  await page.type('#corrections', 'Reworded question 1.')
  for (const name of ['clips', 'questions', 'sources']) await page.click(`#check-${name}`)
  // A stale review is refused with a plain reload message, and nothing is published.
  await clickButton('Publish reviewed class')
  await page.waitForFunction(() => document.body.innerText.includes('changed after you opened this page'))
  assert.equal(published, false)
  await clickButton('Publish reviewed class')
  await page.waitForFunction(() => document.body.innerText.includes('Published clips') && !document.body.innerText.includes('Review draft'))
  assert.deepEqual({ ...publication, body: { ...publication.body, review_seconds: undefined } }, {
    body: { reviewer: 'Teacher One', corrections: 'Reworded question 1.', review_seconds: undefined,
      checks: { clips: true, questions: true, sources: true } },
    ifMatch: 'draft-manifest-hash'
  })
  assert.match(await page.evaluate(() => document.body.innerText), /Approved \(version 1\) by Teacher One/)
  const mutations = teacherRequests.filter((r) => ['POST', 'PUT', 'DELETE'].includes(r.method)
    && r.path !== '/teacher/session')
  assert.ok(mutations.length >= 5)
  assert.ok(mutations.every((r) => r.headers['x-csrf-token'] === 'csrf-test-token'))
  assert.ok(teacherRequests.every((r) => !r.headers.authorization), 'teacher password is never sent as a bearer token')
  assert.match(await page.evaluate(() => document.body.innerText), /Students join at/)
  const studentStatus = await page.evaluate(async () => (await fetch('/courses/ABC234')).status)
  assert.equal(studentStatus, 200)
  console.log('teacher review: cookie sign-in, upload, generate, private draft, completeness, reject, stale review, If-Match publication, CSRF, student link passed')
} finally {
  await browser.close()
}
