import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import manifest from '../sample/manifest.json'

const publicManifest = JSON.parse(readFileSync(resolve(process.cwd(), 'public/walkthrough/manifest.json'), 'utf8'))

describe('walkthrough sample manifest', () => {
  it('keeps bundled clip metadata in sync with the public media files', () => {
    expect(manifest).toEqual(publicManifest)
    expect(Object.keys(manifest)).toHaveLength(6)
    for (const clip of Object.values(manifest)) {
      expect(clip.transcript).toBeTruthy()
      expect(clip.duration_seconds).toBeGreaterThan(0)
    }
  })
})
