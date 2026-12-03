// US-78 (B7): the new React app end to end in headless Chrome. A teacher signs up with a UVA email, confirms it from
// the emailed link, signs in with the emailed new-device code, makes a class and a unit, uploads notes, approves the
// proposed outline, reviews the private draft and publishes it. A student then opens the teacher's share link, signs
// up, confirms, signs in, lands in the class, plays the unit and answers a question. The page must log no console
// errors or uncaught exceptions along the way.
//
// Against the real backend (Member A's server, offline AI providers):
//   (cd web && npm run build) && python3 learning/e2e_server.py
//   APP=http://localhost:8766 MAIL_DIR=<the folder it prints> node web/e2e/react-app.mjs
// Against the in-browser mock:
//   VITE_API_MODE=mock npx vite --port 5175   (in web/)
//   node e2e/react-app.mjs
// SHOTS=<dir> also saves a screenshot per step.
import assert from 'node:assert/strict'
import { mkdtempSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import puppeteer from 'puppeteer-core'

const APP = (process.env.APP ?? 'http://localhost:5175').replace(/\/$/, '') + '/app.html'
const CHROME =
  process.env.CHROME ??
  { win32: 'C:/Program Files/Google/Chrome/Application/chrome.exe', darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }[process.platform] ??
  '/usr/bin/google-chrome'
const STAMP = Date.now().toString(36)
const TEACHER = `e2e-teacher-${STAMP}@virginia.edu`
const STUDENT = `e2e-student-${STAMP}@virginia.edu`
const NOTES = join(mkdtempSync(join(tmpdir(), 'clipcademy-e2e-')), 'dna-notes.txt')
writeFileSync(NOTES, 'DNA polymerase adds nucleotides only to the 3′ end. Primase lays down an RNA primer first.\n'.repeat(40))

const browser = await puppeteer.launch({ executablePath: CHROME })
const page = await browser.newPage()
await page.setViewport({ width: 1200, height: 900 })
const problems = []
// Chrome logs every failed request as a console error without its URL, so requests are checked by response instead.
// Expected: the signed-out session probe, and the walkthrough endpoint the backend doesn't have yet (the client keeps
// the seen tour in localStorage; see planning/FINAL_REFRESH_API_HANDOFF.md, React app gaps).
const EXPECTED = [/^GET \/accounts\/me 401$/, /^POST \/accounts\/me\/tours 404$/, /^GET \/favicon\.ico 404$/]
page.on('console', (m) => { if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) problems.push(`console: ${m.text()}`) })
page.on('response', (r) => {
  if (r.status() < 400) return
  const line = `${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`
  if (!EXPECTED.some((x) => x.test(line))) problems.push(`response: ${line}`)
})
page.on('pageerror', (e) => problems.push(`pageerror: ${e.message}`))

const aria = (name, role) => `::-p-aria(${name}${role ? `[role="${role}"]` : ''})`
const click = (name, role = 'button') => page.locator(aria(name, role)).click()
const fill = (label, value) => page.locator(aria(label)).fill(value)
const heading = (text, timeout = 15000) =>
  page.waitForFunction((t) => [...document.querySelectorAll('h1,h2,h3')].some((h) => h.textContent.trim() === t), { timeout }, text)
const go = (hash) => page.goto(`${APP}#${hash}`, { waitUntil: 'networkidle0' })
// SHOTS=<dir> saves a full-page screenshot after each step (used for planning/UX_REVIEW.md).
let shot = 0
const step = async (s) => {
  console.log(`  ✓ ${s}`)
  if (process.env.SHOTS) {
    const name = `${String(++shot).padStart(2, '0')}-${s.replace(/[^a-z0-9]+/gi, '-').replace(/-+$/, '').toLowerCase().slice(0, 40)}.png`
    await page.screenshot({ path: join(process.env.SHOTS, name), fullPage: true })
  }
}

// The newest email of one kind to one address: from the server's local mail folder, or from the mock's outbox.
async function mail(to, purpose) {
  for (let i = 0; i < 100; i++) {
    let rows
    if (process.env.MAIL_DIR) {
      rows = readdirSync(process.env.MAIL_DIR).filter((f) => f.endsWith('.json'))
        .map((f) => JSON.parse(readFileSync(join(process.env.MAIL_DIR, f), 'utf8')))
    } else {
      rows = await page.evaluate(() => window.__clipcademyMock?.outbox ?? [])
    }
    const hit = rows.filter((m) => m.to === to && m.purpose === purpose).at(-1)
    if (hit) return hit.token
    await new Promise((r) => setTimeout(r, 100))
  }
  throw new Error(`no ${purpose} email to ${to}`)
}

async function signUpAndConfirm(email, name, role, landsOn = 'Your classes') {
  const password = 'correct horse battery'
  await go('/signup')
  await heading('Create your account')
  await fill('UVA email', email)
  await fill('Password', password)
  await fill('Your name', name)
  await page.click(`input[name=role][value=${role}]`)
  await click('Create account')
  await heading('Check your UVA email')
  await go(`/verify?token=${encodeURIComponent(await mail(email, 'verify'))}`)
  await heading('Email confirmed')
  await page.locator('main a::-p-text(Sign in)').click()
  await heading('Sign in')
  await fill('UVA email', email)
  await fill('Password', password)
  await click('Sign in')
  // This browser is new to the account, so the server emails a 6-digit code.
  await heading('Enter the 6-digit code')
  await fill('Code from your email', await mail(email, 'signin'))
  await click('Confirm')
  const dialog = await page.waitForSelector(aria('Welcome to ClipCademy', 'dialog'))
  await (await dialog.waitForSelector(aria('Skip for now', 'button'))).click()
  await heading(landsOn)
  await page.waitForFunction(() => !document.querySelector('[role=dialog]'))
}

try {
  await page.goto(APP, { waitUntil: 'networkidle0' })
  await page.evaluate(() => { localStorage.clear(); sessionStorage.clear() })
  await page.reload({ waitUntil: 'networkidle0' })
  await heading('Turn your class notes into clips students actually watch.')
  await step('landing page')

  // Teacher
  await signUpAndConfirm(TEACHER, 'E2E Teacher', 'teacher')
  await step('teacher signed up, confirmed the email link and signed in with the emailed code')
  await fill('Class name', 'BIOL 2100 · e2e')
  await click('Create class')
  await heading('BIOL 2100 · e2e')
  const shareLink = await page.$eval('input[readonly]', (i) => i.value)
  assert.match(shareLink, /\/app\.html#\/join\/[A-Z0-9]{6}$/)
  await step(`class created, share link ${shareLink.split('#')[1]}`)

  await fill('New unit title', 'DNA replication')
  await click('Add unit')
  await click('DNA replication', 'link')
  await heading('1. Upload notes')
  await (await page.$('#unit-files')).uploadFile(NOTES)
  await page.waitForSelector(aria('Uploaded notes', 'list'))
  await step('notes uploaded')

  await page.locator(aria('Most topics')).fill('3')
  await click('Propose topics')
  await heading('Proposed topics')
  await page.locator(aria('Accept and make clips', 'button')).setTimeout(20000).click()
  await step('outline proposed and accepted')

  await heading('Review the draft', 30000)
  const clips = await page.$$('article[aria-label^="Clip:"]')
  const questions = await page.$$('article[aria-label^="Question:"]')
  assert.ok(clips.length > 0 && questions.length > 0, 'the draft lists clips and questions')
  await fill('Reviewer name', 'E2E Teacher')
  for (const box of await page.$$('fieldset input[type=checkbox]')) await box.click()
  await click('Publish to students')
  await heading('Published · version 1')
  await step(`draft reviewed (${clips.length} clips, ${questions.length} questions) and published`)

  await click('Sign out')
  await heading('Turn your class notes into clips students actually watch.')
  await step('teacher signed out')

  // Student
  await page.goto(shareLink, { waitUntil: 'networkidle0' })
  await heading('Join a class')
  await click('Create an account', 'link')
  // The join code waits through sign-up, confirmation and sign-in, so the student lands in the class.
  await signUpAndConfirm(STUDENT, 'E2E Student', 'student', 'BIOL 2100 · e2e')
  await step('student signed up from the share link and joined the class')

  await click('Start DNA replication', 'link')
  await heading('DNA replication')
  await click('Start the first question')
  await page.waitForSelector(aria('Choices', 'group'))
  assert.equal(await page.$('video'), null, 'the player starts on a question, not a clip')
  await page.locator('[aria-label="Choices"] button').click()
  await click('Sure')
  await click('Check answer')
  await page.waitForFunction(() => [...document.querySelectorAll('h1,h2,h3')].some((h) => ['Correct', 'Not quite'].includes(h.textContent.trim())))
  await step('student answered the first question')

  // A reload resumes on the same screen, and the topic list shows the topic as started.
  const result = await page.$eval('main h1', (h) => h.textContent.trim())
  await page.reload({ waitUntil: 'networkidle0' })
  await heading(result)
  await page.locator('main button.btn-link::-p-text(Topics)').click()
  // One question can finish a topic (the offline pipeline makes one), so any started status counts.
  await page.waitForFunction(() => /In progress|Complete|Needs review/.test(document.querySelector('main').innerText))
  await step('progress survives a reload')

  assert.deepEqual(problems, [], 'no console errors, uncaught exceptions or unexpected failed requests')
  await step('no console errors')
  console.log('react-app e2e passed')
} catch (err) {
  await page.screenshot({ path: join(tmpdir(), 'clipcademy-react-app-failure.png'), fullPage: true }).catch(() => {})
  console.error(problems.join('\n'))
  throw err
} finally {
  await browser.close()
}
