// A class clip that fails to load says so and can be retried, like the biology app's "The clip couldn't load."
// (a black box with no message left students stuck). The API is mocked. Run: npm run dev (in web/), then
// node e2e/class-clip-error.mjs
import assert from 'node:assert/strict'
import puppeteer from 'puppeteer-core'

const APP = (process.env.APP ?? 'http://localhost:5173/').replace(/\/$/, '')
const CHROME =
  process.env.CHROME ??
  { win32: 'C:/Program Files/Google/Chrome/Application/chrome.exe', darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }[process.platform] ??
  '/usr/bin/google-chrome'

const clip = (variant_id, title) => ({ clip_id: variant_id, variant_id, title, video_url: `/e2e/clip.mp4?${variant_id}`,
  captions_url: '/e2e/none.vtt', transcript: `${title} transcript` })
const COURSE = {
  title: 'Biology 101', join_code: 'ABC234',
  objectives: [{
    objective_id: 'osmosis', topic_id: 'cells', label: 'Osmosis',
    clips: [clip('intro_1', 'What moves in osmosis?'), clip('intro_2', 'Why the cell swells')],
    followups: {}, retries: {},
    questions: [{ question_id: 'q1', objective_id: 'osmosis', prompt: 'What crosses the membrane in osmosis?',
      choices: [{ choice_id: 'A', text: 'Only water' }, { choice_id: 'B', text: 'Only solutes' }] }],
  }],
}

const browser = await puppeteer.launch({ executablePath: CHROME, args: ['--autoplay-policy=no-user-gesture-required'] })
const page = await browser.newPage()
page.on('pageerror', (err) => { throw err })
await page.setRequestInterception(true)
let clipsFail = true
page.on('request', (req) => {
  const url = new URL(req.url())
  if (url.pathname === '/courses/ABC234') return req.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(COURSE) })
  if (url.pathname === '/e2e/clip.mp4' && clipsFail) return req.respond({ status: 404, body: 'gone' })
  req.continue()
})
const text = () => page.evaluate(() => document.body.innerText)
const waitText = (s) => page.waitForFunction((t) => document.body.innerText.includes(t), { timeout: 8000 }, s)
  .catch(async () => { throw new Error(`waiting for "${s}" but the page says: ${await text()}`) })
const click = (label) => page.evaluate((l) => [...document.querySelectorAll('button')].find((b) => b.innerText.trim().startsWith(l)).click(), label)

await page.goto(`${APP}/class.html#ABC234`, { waitUntil: 'networkidle0' })
await page.evaluate(() => localStorage.clear())
await page.reload({ waitUntil: 'networkidle0' })
await waitText('Osmosis')
await click('Osmosis')

// The clip fails: the student is told, and can still move on.
await waitText("The clip couldn't load")
assert.ok(await page.$('[role="alert"]'), 'the message is announced')
assert.ok((await text()).includes('Next clip'), 'Next clip is still there')

// Retry once the clip is reachable again: the message goes and the video plays.
clipsFail = false
await click('Retry')
await page.waitForFunction(() => document.querySelector('video').readyState >= 2, { timeout: 8000 })
assert.ok(!(await text()).includes("The clip couldn't load"), 'message cleared after a successful retry')

// A failed message never carries over to the next clip.
clipsFail = true
await click('Next clip')
await waitText('clip 2 of 2')
await waitText("The clip couldn't load")
clipsFail = false
await click('Retry')
await page.waitForFunction(() => document.querySelector('video').readyState >= 2, { timeout: 8000 })

console.log('class-clip-error: all checks passed')
await browser.close()
