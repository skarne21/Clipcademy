// B6: the showcase visitor path against a real, running server (no mocks), on a 320 px phone-width screen with
// reduced motion. Seed the demo class first, then point APP at the same build visitors will use:
//   python3 learning/demo.py reset --data <CLIPCADEMY_DATA> --reviewer "<who reviewed it>"
//   CLIPCADEMY_DATA=<same folder> python3 learning/server.py          (after: cd web && npm run build)
//   APP=http://localhost:8000 node e2e/showcase.mjs
// Visitor path: open the class, see a question before any explanation, answer it (wrong), see feedback, watch the
// follow-up clip (it must load), answer the fresh retry question (right), and continue to the next question.
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import puppeteer from 'puppeteer-core'

const APP = (process.env.APP ?? 'http://localhost:8000').replace(/\/$/, '')
const CODE = (process.env.CODE ?? 'TRYME2').toUpperCase()
const PREFIX = 'showcase-'
const CHROME = process.env.CHROME ??
  { win32: 'C:/Program Files/Google/Chrome/Application/chrome.exe', darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }[process.platform] ??
  '/usr/bin/google-chrome'
// The demo class is seeded from the biology answer key, so the script knows which choice is right.
const KEY = JSON.parse(await readFile(new URL('../../learning/data/answer_key.json', import.meta.url), 'utf8'))
const correct = (qid) => KEY[qid.replace(PREFIX, '')].correct_choice_id

const browser = await puppeteer.launch({ executablePath: CHROME, args: process.env.CHROME_NO_SANDBOX === '1' ? ['--no-sandbox'] : [] })
const errors = []
try {
  const page = await browser.newPage()
  await page.setViewport({ width: 320, height: 640, isMobile: true, hasTouch: true })
  await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }])
  page.on('pageerror', (e) => errors.push(e.message))
  const text = () => page.evaluate(() => document.body.innerText)
  const waitText = (s) => page.waitForFunction((t) => document.body.innerText.includes(t), { timeout: 15000 }, s)
    .catch(async () => { throw new Error(`waiting for "${s}" but the page says: ${await text()}`) })
  const click = async (label) => {
    const find = (l) => [...document.querySelectorAll('button')].find((x) => x.innerText.trim().startsWith(l) && !x.disabled)
    await page.waitForFunction(find, { timeout: 15000 }, label).catch(async () => { throw new Error(`no button "${label}" in: ${await text()}`) })
    await page.evaluate((l) => [...document.querySelectorAll('button')].find((x) => x.innerText.trim().startsWith(l) && !x.disabled).click(), label)
  }
  const shownQuestion = async () => {
    const prompt = await page.$eval('h1.prompt', (el) => el.innerText)
    const course = await page.evaluate(async (code) => (await fetch(`/courses/${code}`)).json(), CODE)
    const all = course.objectives.flatMap((o) => [...o.questions, ...Object.values(o.retries)])
    return all.find((q) => q.prompt === prompt)
  }
  const answer = async (choice) => {
    await page.evaluate((c) => [...document.querySelectorAll('.choice-button')].find((b) => b.innerText.trim().startsWith(c)).click(), choice)
    await click('Sure')
    await click('Check answer')
  }

  const start = Date.now()
  await page.goto(`${APP}/class.html#${CODE}`, { waitUntil: 'networkidle0' })
  await page.evaluate(() => localStorage.clear())
  await page.reload({ waitUntil: 'networkidle0' })
  await waitText('Sample course (demo)')
  await click('Start the first question')
  await page.waitForSelector('h1.prompt')
  assert.equal(await page.$('video'), null, 'a question comes before any explanation clip')
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'no sideways scroll at 320 px')

  const first = await shownQuestion()
  const wrong = first.choices.find((c) => c.choice_id !== correct(first.question_id)).choice_id
  await answer(wrong)
  await waitText('Not quite')
  await waitText('Why that answer doesn’t fit')

  await click('Watch explanation')
  await page.waitForSelector('video')
  const media = await page.$eval('video', (v) => new Promise((resolve) => {
    if (v.readyState >= 1) return resolve({ ok: true, src: v.currentSrc })
    v.addEventListener('loadedmetadata', () => resolve({ ok: true, src: v.currentSrc }), { once: true })
    v.addEventListener('error', () => resolve({ ok: false, src: v.currentSrc }), { once: true })
    setTimeout(() => resolve({ ok: false, src: v.currentSrc, timeout: true }), 12000)
  }))
  assert.ok(media.ok, `the follow-up clip loads: ${JSON.stringify(media)}`)
  assert.match(media.src, /\/course-media\//)

  await click('Now a new question')
  await page.waitForSelector('h1.prompt')
  const retry = await shownQuestion()
  assert.notEqual(retry.question_id, first.question_id, 'the retry is a fresh question')
  await answer(correct(retry.question_id))
  await waitText('Correct')
  await click('Next question')
  await page.waitForSelector('h1.prompt')
  assert.match(await text(), /question 2 of/)
  assert.deepEqual(errors, [], 'no page errors')
  console.log(`showcase: visitor path passed on ${APP} (class ${CODE}, ${Math.round((Date.now() - start) / 1000)} s)`)
} finally {
  await browser.close()
}
