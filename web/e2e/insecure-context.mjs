// Phones on the same Wi-Fi open the app over plain http://<computer's IP> (web/README.md), which is not a secure
// context, so crypto.randomUUID is missing there. The study app and a class must still work, and every ID they send
// must still be a UUID. The API is mocked. Run: npm run dev (in web/), then node e2e/insecure-context.mjs
import assert from 'node:assert/strict'
import puppeteer from 'puppeteer-core'

const APP = (process.env.APP ?? 'http://localhost:5173/').replace(/\/$/, '')
const CHROME =
  process.env.CHROME ??
  { win32: 'C:/Program Files/Google/Chrome/Application/chrome.exe', darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }[process.platform] ??
  '/usr/bin/google-chrome'
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/

const COURSE = {
  title: 'Biology 101', join_code: 'ABC234',
  objectives: [{
    objective_id: 'osmosis', topic_id: 'cells', label: 'Osmosis',
    clips: [{ clip_id: 'intro_1', variant_id: 'intro_1', title: 'What moves in osmosis?', video_url: '/e2e/clip.mp4',
      captions_url: '/e2e/none.vtt', transcript: 'Only water moves.' }],
    followups: {}, retries: {},
    questions: [{ question_id: 'q1', objective_id: 'osmosis', prompt: 'What crosses the membrane in osmosis?',
      choices: [{ choice_id: 'A', text: 'Only water' }, { choice_id: 'B', text: 'Only solutes' }] }],
  }],
}

const browser = await puppeteer.launch({ executablePath: CHROME })
const page = await browser.newPage()
const errors = []
page.on('pageerror', (err) => errors.push(err.message))
await page.evaluateOnNewDocument(() => { delete Crypto.prototype.randomUUID }) // what an insecure page has
await page.setRequestInterception(true)
const sent = []
page.on('request', (req) => {
  const path = new URL(req.url()).pathname
  const json = (body) => req.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
  if (path === '/courses/ABC234') return json(COURSE)
  if (path === '/courses/ABC234/attempts') {
    sent.push(JSON.parse(req.postData()))
    return json({ correct: true, action: 'complete', feedback: 'Correct. Only water moves.', next_video_request: null,
      next_question_id: null, review_points: null,
      remediation_state: { objective_status: 'complete', expected_question_id: null, remediation_count: 0,
        satisfied_question_ids: ['q1'], asked_retry_ids: [] } })
  }
  if (path === '/events') {
    sent.push(JSON.parse(req.postData()))
    return req.respond({ status: 201, contentType: 'application/json', body: '{}' })
  }
  req.continue()
})
const waitText = (s) => page.waitForFunction((t) => document.body.innerText.includes(t), { timeout: 8000 }, s)
  .catch(async () => { throw new Error(`waiting for "${s}"; page errors: ${errors.join(' | ') || 'none'}`) })
const click = (label) => page.evaluate((l) => [...document.querySelectorAll('button')].find((b) => b.innerText.trim().startsWith(l)).click(), label)

// The study app starts (its event module makes a session ID as it loads).
await page.goto(`${APP}/index.html`, { waitUntil: 'networkidle0' })
assert.equal(await page.evaluate(() => typeof crypto.randomUUID), 'undefined', 'randomUUID removed, as on http')
await waitText('Participant code')

// A class: watch the clip, answer, get graded.
await page.goto(`${APP}/class.html#ABC234`, { waitUntil: 'networkidle0' })
await page.evaluate(() => localStorage.clear())
await page.reload({ waitUntil: 'networkidle0' })
await waitText('Osmosis')
await click('Osmosis')
await waitText('clip 1 of 1')
await click('Answer the question')
await page.waitForSelector('.choice-button')
await page.evaluate(() => [...document.querySelectorAll('.choice-button')].find((b) => b.innerText.includes('Only water')).click())
await click('Check answer')
await waitText('Correct')

const attempt = sent.find((b) => b.attempt_id)
assert.ok(attempt, 'the answer was sent')
assert.match(attempt.attempt_id, UUID)
assert.deepEqual(errors, [])
console.log('insecure-context: all checks passed')
await browser.close()
