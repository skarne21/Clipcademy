// US-42, US-43 and B1 in headless Chrome: a course class asks the question first, lets the student open the lesson clip
// and come back to the same question with the saved answer and confidence, runs the wrong-answer loop, survives a refresh,
// follows the server's grading state when this browser's copy is lost or stale, and keeps going when a clip is missing.
// The class API is mocked here, so only the page is under test. Run:
//   npm run dev        (in web/)
//   node e2e/class-loop.mjs
import assert from 'node:assert/strict'
import puppeteer from 'puppeteer-core'

const APP = (process.env.APP ?? 'http://127.0.0.1:5173/').replace(/\/$/, '')
const CHROME =
  process.env.CHROME ??
  { win32: 'C:/Program Files/Google/Chrome/Application/chrome.exe', darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }[process.platform] ??
  '/usr/bin/google-chrome'

const clip = (variant_id, title) => ({ clip_id: variant_id, variant_id, title, video_url: `/e2e/clip.mp4#${variant_id}`,
  captions_url: '/e2e/none.vtt', transcript: `${title} transcript` })
const question = (objective_id, question_id, prompt) => ({ question_id, objective_id, prompt,
  choices: [{ choice_id: 'A', text: 'Only water' }, { choice_id: 'B', text: 'Only solutes' }] })
const COURSE = {
  title: 'Biology 101', join_code: 'ABC234', version: 3,
  objectives: [{
    objective_id: 'osmosis', topic_id: 'cells', label: 'Osmosis',
    clips: [clip('intro_1', 'What moves in osmosis?')],
    followups: { solutes_move_followup: clip('solutes_move_followup', 'Only water crosses'),
      solutes_move_followup_2: clip('solutes_move_followup_2', 'Think of a sieve') },
    questions: [question('osmosis', 'q1', 'What crosses the membrane in osmosis?')],
    retries: { r1: question('osmosis', 'r1', 'Salt water meets fresh water. What moves?'),
      r2: question('osmosis', 'r2', 'A raisin swells in water. What went in?') },
  }, {
    // No follow-up clips at all: the page must say the clip is unavailable and still offer the retry.
    objective_id: 'diffusion', topic_id: 'cells', label: 'Diffusion',
    clips: [], followups: {},
    questions: [question('diffusion', 'd1', 'Which way does a solute diffuse?')],
    retries: { dr1: question('diffusion', 'dr1', 'Perfume spreads across a room. Why?') },
  }],
}

// The server's grading for this course, cut down to the paths the test walks. It keeps its own state, as the real one does.
const server = {}
function grade({ objective_id, question_id, selected_choice_id }) {
  const state = { objective_status: 'in_progress', remediation_count: 0, satisfied_question_ids: [], asked_retry_ids: [],
    expected_question_id: objective_id === 'osmosis' ? 'q1' : 'd1', ...server[objective_id] }
  if (question_id !== state.expected_question_id) return null
  const right = selected_choice_id === 'A'
  const base = { correct: right, feedback: right ? 'Correct. Only water moves.' : 'The membrane blocks solutes; water moves.',
    next_video_request: null, next_question_id: null, review_points: null }
  let result
  if (right) result = { ...base, action: 'complete', remediation_state: { ...state, objective_status: 'complete', expected_question_id: null } }
  else if (state.remediation_count >= 1) {
    result = { ...base, action: 'needs_review', review_points: ['Only water crosses the membrane.'],
      remediation_state: { ...state, objective_status: 'needs_review', expected_question_id: null } }
  } else {
    const retry = objective_id === 'osmosis' ? 'r1' : 'dr1'
    result = { ...base, action: 'review_again', misconception_id: 'solutes_move', next_question_id: retry,
      next_video_request: { variant_id: 'solutes_move_followup', teaching_goal: 'Water moves toward more solute.' },
      remediation_state: { ...state, remediation_count: 1, asked_retry_ids: [retry], expected_question_id: retry } }
  }
  server[objective_id] = result.remediation_state
  return result
}

const browser = await puppeteer.launch({ executablePath: CHROME })
const page = await browser.newPage()
page.on('pageerror', (err) => { throw err })
await page.setRequestInterception(true)
const attempts = []
const restarts = []
page.on('request', (req) => {
  const path = new URL(req.url()).pathname
  const json = (body, status = 200) => req.respond({ status, contentType: 'application/json', body: JSON.stringify(body) })
  if (path === '/courses/ABC234' && req.method() === 'GET') return json(COURSE)
  if (path === '/courses/ABC234/progress' && req.method() === 'POST') return json({ version: 3, objectives: server })
  if (path === '/courses/ABC234/restart' && req.method() === 'POST') {
    const body = JSON.parse(req.postData())
    restarts.push(body)
    delete server[body.objective_id]
    return json({ objective_id: body.objective_id, remediation_state: {} })
  }
  if (path === '/courses/ABC234/attempts' && req.method() === 'POST') {
    const body = JSON.parse(req.postData())
    attempts.push(body)
    const result = grade(body)
    return result ? json(result) : json({ error: { field: 'question_id', message: 'expected another question' } }, 409)
  }
  req.continue()
})

const text = () => page.evaluate(() => document.body.innerText)
const waitText = (s) => page.waitForFunction((t) => document.body.innerText.includes(t), { timeout: 8000 }, s).catch(async (e) => { throw new Error(`waiting for "${s}" but the page says: ${await text()}`) })
const click = async (label) => {
  const find = (l) => [...document.querySelectorAll('button')].find((x) => x.innerText.trim().startsWith(l) && !x.disabled)
  await page.waitForFunction(find, { timeout: 8000 }, label).catch(async () => { throw new Error(`no button "${label}" in: ${await text()}`) })
  await page.evaluate((l) => [...document.querySelectorAll('button')].find((x) => x.innerText.trim().startsWith(l) && !x.disabled).click(), label)
}
const pick = (letter) => page.evaluate((l) => [...document.querySelectorAll('.choice-button')].find((b) => b.innerText.trim().startsWith(l)).click(), letter)
const answer = async (letter) => {
  await pick(letter)
  await waitText('How sure are you?')
  await click('Unsure')
  await click('Check answer')
}
const pressed = () => page.evaluate(() => [...document.querySelectorAll('[aria-pressed="true"]')].map((b) => b.innerText.trim().split('\n')[0]))
const local = () => page.evaluate(() => {
  const key = Object.keys(localStorage).find((k) => k.startsWith('clipcademy-class-progress-'))
  return JSON.parse(localStorage.getItem(key))
})
const videoSrc = () => page.evaluate(() => document.querySelector('video')?.getAttribute('src') ?? '')

await page.goto(`${APP}/class.html#ABC234`, { waitUntil: 'networkidle0' })
await page.evaluate(() => localStorage.clear())
await page.reload({ waitUntil: 'networkidle0' })
await waitText('0 of 2 topics finished')
assert.match(await text(), /earlier answers can’t be recovered/, 'the page says progress lives in this browser only')
await click('Start the first question')

// A fresh objective starts with retrieval, before its teaching clip, and says where the student is.
await waitText('What crosses the membrane in osmosis?')
assert.match(await text(), /question 1 of 1/)
assert.equal(await videoSrc(), '', 'no clip plays before the first question')

// B1: pick an answer and confidence, open the lesson clip, come back to the same question with both still chosen.
await pick('B')
await click('Unsure')
await click('Stuck? Watch the lesson clip')
assert.equal((await local()).osmosis.step, 'clips')
await waitText('lesson clip 1 of 1')
await click('Back to the question')
await waitText('What crosses the membrane in osmosis?')
assert.deepEqual(await pressed(), ['B', 'Unsure'])
assert.equal(attempts.length, 0, 'reviewing clips does not submit an answer')

// Wrong: feedback names the chosen answer, then the follow-up clip for that mistake (US-42).
await click('Check answer')
await waitText('The membrane blocks solutes; water moves.')
assert.match(await text(), /Your answer: B\. Only solutes/)
assert.equal((await local()).osmosis.last_result.confidence, 'unsure')
assert.equal(attempts[0].confidence, 'unsure')
assert.equal(attempts[0].question_id, 'q1')
assert.ok(attempts[0].attempt_id, 'attempt_id is sent')
await click('Watch explanation')
await waitText('Only water crosses')
assert.match(await videoSrc(), /solutes_move_followup$/)

// A refresh keeps the place (US-43).
await page.reload({ waitUntil: 'networkidle0' })
await waitText('Only water crosses')
assert.match(await videoSrc(), /solutes_move_followup$/)
assert.equal((await local()).osmosis.last_result.confidence, 'unsure', 'confidence remains saved after a refresh')

// B1: this browser's saved copy is lost; the server's grading state brings the student back to the retry question.
await page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith('clipcademy-class-progress-')).forEach((k) => localStorage.removeItem(k)))
await page.reload({ waitUntil: 'networkidle0' })
await waitText('Salt water meets fresh water. What moves?')
assert.match(await text(), /new question/)

// B1: another tab answered the retry already. The refused answer explains itself and resumes where the server is.
server.osmosis = { ...server.osmosis, objective_status: 'needs_review', expected_question_id: null, remediation_count: 2 }
await answer('A')
await waitText('This topic moved on in another tab or window.')
await click('Continue where you left off')
await waitText('Needs review')

// Restart clears the topic on the server too, then starts with the question again.
await click('Restart')
await waitText('What crosses the membrane in osmosis?')
assert.deepEqual(restarts.map((r) => [r.objective_id, r.version]), [['osmosis', 3]])
assert.equal(server.osmosis, undefined)

// Wrong twice: the second follow-up cycle ends in Needs review with the key points.
await answer('B')
await click('Watch explanation')
await waitText('Only water crosses')
await click('Now a new question')
await waitText('Salt water meets fresh water. What moves?')
await answer('B')
await click('See summary')
await waitText('Go over these')
assert.ok((await text()).includes('Only water crosses the membrane.'))

// The summary leads to the next unfinished topic. Its follow-up clip is missing: say so, keep the feedback and the retry.
await click('Next topic')
await waitText('Which way does a solute diffuse?')
assert.ok(!(await text()).includes('Stuck? Watch the lesson clip'), 'no clip link when the topic has no lesson clip')
await answer('B')
await click('Watch explanation')
await waitText('Clip unavailable')
assert.match(await text(), /Water moves toward more solute\./)
await click('Now a new question')
await waitText('Perfume spreads across a room. Why?')
await answer('A')
await click('See summary')
await waitText('Complete')
await click('Return home')
await waitText('2 of 2 topics finished')
assert.match(await text(), /Needs review/)

await browser.close()
console.log('class-loop: all checks passed')
