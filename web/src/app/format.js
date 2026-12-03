export const plural = (n, word, many = `${word}s`) => `${n} ${n === 1 ? word : many}`
export const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '')
export const day = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { dateStyle: 'medium' }) : '')
export const money = (usd) => `$${Number(usd).toFixed(2)}`
export const shareLink = (code) => `${location.origin}/app.html#/join/${code}`

// Teacher-facing names for a unit's status (US-68).
export const UNIT_STATUS = {
  empty: ['Needs notes', 'neutral'],
  draft: ['Not published', 'neutral'],
  outlining: ['Proposing topics', 'accent'],
  outline_ready: ['Outline ready', 'warn'],
  generating: ['Making clips', 'accent'],
  in_review: ['Ready for review', 'warn'],
  published: ['Published', 'ok'],
  failed: ['Failed', 'bad'],
}
