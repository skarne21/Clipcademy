// Styles, characters and backgrounds, with the backend's IDs (video/course/media_catalog.json, backgrounds.json).
// The server's GET /plans is the source of truth for IDs, names and tiers; the mock serves this list, the walkthrough
// shows it, and the Premium page reads the plan table below. Every background is free on the backend.

export const STYLES = [
  { id: 'stick_figure', name: 'Stick figure', description: 'Character and teaching board on grass and sky.', plan: 'free' },
  { id: 'whiteboard', name: 'Whiteboard drawing', description: 'Diagrams and key terms are drawn on a whiteboard as they’re spoken.', plan: 'premium' },
  { id: 'props', name: 'Stick figure with props', description: 'The character uses props for the topic, like a beaker or a DNA strand.', plan: 'premium' },
]

// Recast per Q6d: no accents, slang or ethnic coding; no voice clones of real people.
export const CHARACTERS = [
  { id: 'nerd', name: 'Nerd', description: 'Over-excited about details. “Okay but here’s the cool part…”', plan: 'free' },
  { id: 'strict_teacher', name: 'Strict teacher', description: 'No-nonsense and precise. “This will be on the exam.”', plan: 'free' },
  { id: 'chill_brother', name: 'Chill older brother', description: 'Relaxed, helps you cram. “Alright, real talk…”', plan: 'free' },
  { id: 'jock', name: 'Jock', description: 'Hypes every idea like a big play. “Let’s GO, mitochondria!”', plan: 'premium' },
  { id: 'caring_uncle', name: 'Strict but caring uncle', description: 'Tough love and life lessons. “See? Not so hard.”', plan: 'premium' },
  { id: 'commentator', name: 'Sports commentator', description: 'Live play-by-play of every process.', plan: 'premium' },
  { id: 'storyteller', name: 'Storytime narrator', description: 'Turns each concept into a short story.', plan: 'premium' },
  { id: 'trailer', name: 'Dramatic movie trailer', description: '“In a world… where cells must divide…”', plan: 'premium' },
  { id: 'detective', name: 'Detective', description: 'Solves the concept clue by clue.', plan: 'premium' },
]

export const BACKGROUNDS = [
  { id: 'meadow', name: 'Meadow', description: 'The classic open field.', plan: 'free' },
  { id: 'campus', name: 'Campus', description: 'Trees and a school building behind the board.', plan: 'free' },
  { id: 'skyline', name: 'City skyline', description: 'Buildings on the horizon.', plan: 'free' },
]

export const PLAN_TABLE = [
  ['Characters', '3 (Nerd, Strict teacher, Chill older brother)', `All ${CHARACTERS.length}, plus new ones as they’re added`],
  ['Video styles', 'Stick figure', 'Stick figure, whiteboard, props'],
  ['Backgrounds', `All ${BACKGROUNDS.length}`, `All ${BACKGROUNDS.length}`],
  ['Upload credits', '3 units per month', '20 units per month'],
  ['Topics per unit', '1 to 10', '1 to 10'],
  ['Classes and students', 'Unlimited', 'Unlimited'],
  ['Price', 'Free', 'Coming soon'],
]

export const TOPIC_CAP_MAX = 10

// About 7–8 clips, $0.40 and 1.5 minutes per topic (spec section 5).
export const estimateFor = (topics) => ({
  topics,
  clips: Math.round(topics * 7.5),
  minutes: Math.max(1, Math.ceil(topics * 1.5)),
  cost_usd: Math.round(topics * 40) / 100,
})
