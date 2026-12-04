// Pre-made sample content shared by the mock API, the landing page and the walkthrough (US-81). Nothing here calls an
// AI provider. The clips are the team's reviewed DNA replication clips from video/media, copied into
// public/walkthrough by scripts/build-walkthrough.mjs; transcripts come from public/walkthrough/manifest.json.
// The shape follows the course payload the real server returns (planning/V2_PILOT_API_CONTRACT.md); SAMPLE_KEY is a
// private answer key that only the mock server and the tour read. Students never receive it.
import manifest from '../../../public/walkthrough/manifest.json'

const clip = (file, title, extra = {}) => ({
  title, transcript: manifest[file].transcript, duration_seconds: manifest[file].duration_seconds,
  video_url: `/walkthrough/${file}.mp4`, captions_url: `/walkthrough/${file}.vtt`, ...extra,
})
const q = (question_id, prompt, choices) => ({ question_id, prompt, choices: choices.map(([choice_id, text]) => ({ choice_id, text })) })

export const SAMPLE_OBJECTIVES = [
  {
    objective_id: 'obj_direction',
    label: 'Which way new DNA grows',
    clips: [clip('polymerase-3prime', 'Polymerase adds to the 3′ end', { variant_id: 'intro_1' })],
    questions: [
      q('dir_q1', 'Where does DNA polymerase add new pieces?', [['A', 'Only to the 3′ end'], ['B', 'Only to the 5′ end'], ['C', 'To either end']]),
      q('dir_q2', 'Which way does a new DNA strand grow?', [['A', '3′ to 5′'], ['B', '5′ to 3′'], ['C', 'Both ways at once']]),
    ],
    retries: {
      dir_r1: q('dir_r1', 'A new nucleotide arrives at a growing strand. Which end can it join?', [['A', 'The 5′ end'], ['B', 'The 3′ end'], ['C', 'Either end']]),
      dir_r2: q('dir_r2', 'In which direction is new DNA built?', [['A', '5′ to 3′'], ['B', '3′ to 5′'], ['C', 'It depends on the strand']]),
    },
    followups: {
      direction_v1: clip('direction-fix-1', 'Pieces join at the back'),
      direction_v2: clip('direction-fix-2', 'Only one side fits'),
    },
  },
  {
    objective_id: 'obj_primer',
    label: 'How a new strand gets started',
    clips: [
      clip('needs-a-start', 'Polymerase can’t start from nothing', { variant_id: 'intro_1' }),
      clip('primase-primer', 'Primase lays the first brick', { variant_id: 'intro_2' }),
    ],
    questions: [
      q('pri_q1', 'Can DNA polymerase start a new strand from nothing?', [['A', 'Yes, it can start anywhere'], ['B', 'No, it needs a 3′ end to add to'], ['C', 'Only on the leading strand']]),
    ],
    retries: {
      pri_r1: q('pri_r1', 'Which enzyme lays down the RNA primer?', [['A', 'DNA polymerase'], ['B', 'Ligase'], ['C', 'Primase']]),
      pri_r2: q('pri_r2', 'What does a primer give DNA polymerase?', [['A', 'A 3′ end to add to'], ['B', 'Energy to start'], ['C', 'A new template']]),
    },
    followups: {
      start_v1: clip('primer-fix-1', 'A starter block'),
      start_v2: clip('primase-primer', 'Primase is the starter'),
    },
  },
]

export const SAMPLE_KEY = {
  objectives: {
    obj_direction: {
      required: ['dir_q1', 'dir_q2'],
      misconceptions: { direction: { retry_question_ids: ['dir_r1', 'dir_r2'], variant_ids: ['direction_v1', 'direction_v2'], teaching_goal: 'New pieces only join the 3′ end, so DNA grows 5′ to 3′.' } },
      review_points: ['DNA polymerase adds new pieces only to the 3′ end.', 'So new DNA always grows 5′ to 3′.'],
    },
    obj_primer: {
      required: ['pri_q1'],
      misconceptions: { start: { retry_question_ids: ['pri_r1', 'pri_r2'], variant_ids: ['start_v1', 'start_v2'], teaching_goal: 'Polymerase needs a primer’s 3′ end to start.' } },
      review_points: ['DNA polymerase can’t start a strand from nothing.', 'Primase lays a short RNA primer that polymerase extends.'],
    },
  },
  questions: {
    dir_q1: { correct: 'A', counts_for: 'dir_q1', wrong: { B: 'direction', C: 'direction' } },
    dir_q2: { correct: 'B', counts_for: 'dir_q2', wrong: { A: 'direction', C: 'direction' } },
    dir_r1: { correct: 'B', counts_for: 'dir_q1', wrong: { A: 'direction', C: 'direction' } },
    dir_r2: { correct: 'A', counts_for: 'dir_q1', wrong: { B: 'direction', C: 'direction' } },
    pri_q1: { correct: 'B', counts_for: 'pri_q1', wrong: { A: 'start', C: 'start' } },
    pri_r1: { correct: 'C', counts_for: 'pri_q1', wrong: { A: 'start', B: 'start' } },
    pri_r2: { correct: 'A', counts_for: 'pri_q1', wrong: { B: 'start', C: 'start' } },
  },
  feedback: {
    right: 'Right — that matches what the notes say.',
    direction: 'New pieces only join the 3′ end, so DNA always grows 5′ to 3′.',
    start: 'DNA polymerase needs an existing 3′ end. Primase lays a short RNA primer first.',
  },
}

// A sample outline for the teacher walkthrough and the mock's outline step.
export const SAMPLE_OUTLINE_TOPICS = [
  { name: 'Which way new DNA grows', summary: 'Polymerase only adds to the 3′ end.' },
  { name: 'How a new strand gets started', summary: 'Primase lays an RNA primer first.' },
  { name: 'Leading and lagging strands', summary: 'One strand is built in pieces.' },
  { name: 'Proofreading and repair', summary: 'How mistakes get fixed.' },
  { name: 'Telomeres', summary: 'Why chromosome ends shorten.' },
  { name: 'Ligase joins fragments', summary: 'Sealing Okazaki fragments into one strand.' },
  { name: 'Replication origins', summary: 'Where copying starts and why there are many.' },
  { name: 'Mutation rates', summary: 'How often copying errors slip through.' },
  { name: 'Topoisomerase', summary: 'Relieving the twist ahead of the fork.' },
  { name: 'Semi-conservative copying', summary: 'Each new helix keeps one old strand.' },
]
