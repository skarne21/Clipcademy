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
    draft: { clips: [draftClip], questions: [question], hash: 'hash-1', created_at: '2026-11-30T12:00:00Z',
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
  await page.setRequestInterception(true)
  page.on('request', (req) => {
    const { pathname } = new URL(req.url())
    const json = (body) => req.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    if (pathname === '/teacher/courses/econ' && req.method() === 'GET') {
      return json({ ...base, materials: uploaded ? base.materials : [], job: generated ? base.job : null,
        topics: generated ? base.topics : [], clips: published ? [draftClip] : [],
        questions: published ? [question] : [], draft: generated && !published ? base.draft : null,
        review_events: [rejection && { decision: 'rejected', reviewer: rejection.reviewer, reason: rejection.reason,
          corrections: '', review_seconds: 120, upload_to_decision_seconds: 600, decided_at: '2026-11-30T12:05:00Z', checks: {} },
        published && { decision: 'approved', reviewer: 'Teacher One', reason: '', corrections: publication.corrections,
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
          body: JSON.stringify({ error: { field: 'draft_hash', code: 'REVIEW_STALE', message: 'stale' } }) })
      }
      publication = JSON.parse(req.postData())
      published = true
      return json({ ok: true })
    }
    if (pathname === '/teacher/courses/econ/reject' && req.method() === 'POST') {
      rejection = JSON.parse(req.postData())
      return json({ ok: true })
    }
    if (pathname.startsWith('/course-media/')) return req.respond({ status: 404, body: '' })
    req.continue()
  })
  await page.goto(`${APP}/home.html`, { waitUntil: 'networkidle0' })
  await page.evaluate(() => sessionStorage.setItem('clipcademy-teacher-token', 'teacher-secret'))
  await page.goto(`${APP}/teach.html#course/econ`, { waitUntil: 'networkidle0' })
  await page.waitForFunction(() => document.body.innerText.includes('Choose files'))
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
  // B3: the draft's gaps are shown before approval.
  assert.match(before, /What this draft contains/)
  assert.match(before, /missing demand_down_followup/)
  const clickButton = (label) => page.evaluate((l) => [...document.querySelectorAll('button')].find((b) => b.textContent === l).click(), label)

  // B3: rejecting needs a reason; the request quotes the draft hash and the measured review time.
  await page.type('#reviewer', 'Teacher One')
  await page.type('#reason', 'The clip says prices fall.')
  await clickButton('Reject draft')
  await page.waitForFunction(() => document.body.innerText.includes('Review history'))
  assert.equal(rejection.draft_hash, 'hash-1')
  assert.equal(rejection.reason, 'The clip says prices fall.')
  assert.equal(typeof rejection.review_seconds, 'number')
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
  assert.deepEqual({ ...publication, review_seconds: undefined }, { reviewer: 'Teacher One', corrections: 'Reworded question 1.',
    draft_hash: 'hash-1', review_seconds: undefined, checks: { clips: true, questions: true, sources: true } })
  assert.match(await page.evaluate(() => document.body.innerText), /Approved \(version 1\) by Teacher One/)
  assert.match(await page.evaluate(() => document.body.innerText), /Students join at/)
  const studentStatus = await page.evaluate(async () => (await fetch('/courses/ABC234')).status)
  assert.equal(studentStatus, 200)
  console.log('teacher review: upload, generate, private draft, completeness, reject, stale review, checked publication, student link passed')
} finally {
  await browser.close()
}
