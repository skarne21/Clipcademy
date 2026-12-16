// US-81: copy the pre-made walkthrough clips from the reviewed alpha media (video/media) into public/walkthrough,
// so the tour, the landing page and the mock API never call an AI provider or spend credits.
// Run once after the source clips change: node scripts/build-walkthrough.mjs
import { copyFile, mkdir, readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'

const MEDIA = resolve(import.meta.dirname, '../../video/media')
const OUT = resolve(import.meta.dirname, '../public/walkthrough')
const SAMPLE_MANIFEST = resolve(import.meta.dirname, '../src/app/sample/manifest.json')
const CLIPS = {
  'polymerase-3prime': 'dna_replication.intro_1.d11ca1d4537082b5',
  'needs-a-start': 'dna_replication.intro_3.b851453dec165565',
  'primase-primer': 'dna_replication.intro_4.af2c8908cd9274f4',
  'direction-fix-1': 'dna_replication.direction_followup.195dba1dd79e03bd',
  'direction-fix-2': 'dna_replication.direction_followup_2.68f4109f25ede7bc',
  'primer-fix-1': 'dna_replication.primer_followup.e98903ec583f4b42',
}

await mkdir(OUT, { recursive: true })
await mkdir(resolve(import.meta.dirname, '../src/app/sample'), { recursive: true })
const manifest = {}
for (const [name, source] of Object.entries(CLIPS)) {
  await copyFile(`${MEDIA}/${source}.mp4`, `${OUT}/${name}.mp4`)
  await copyFile(`${MEDIA}/${source}.vtt`, `${OUT}/${name}.vtt`)
  const meta = JSON.parse(await readFile(`${MEDIA}/${source}.json`, 'utf8'))
  manifest[name] = { source, transcript: meta.transcript, duration_seconds: meta.duration_seconds, source_refs: meta.source_refs }
}
const serializedManifest = `${JSON.stringify(manifest, null, 2)}\n`
await Promise.all([
  writeFile(`${OUT}/manifest.json`, serializedManifest),
  writeFile(SAMPLE_MANIFEST, serializedManifest),
])
console.log(`copied ${Object.keys(CLIPS).length} clips to public/walkthrough`)
