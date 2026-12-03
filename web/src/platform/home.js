// Home page (US-48): students type a class code, teachers type the teacher password.
import '../style.css'
import './platform.css'
import { api, h, mount, remember } from './dom.js'

const app = document.getElementById('app')

// Line icons (static paths). h() makes HTML elements, so SVG gets its own namespace here.
const NS = 'http://www.w3.org/2000/svg'
function icon(paths) {
  const svg = document.createElementNS(NS, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('class', 'icon')
  svg.setAttribute('aria-hidden', 'true')
  for (const d of paths) {
    const path = document.createElementNS(NS, 'path')
    path.setAttribute('d', d)
    svg.append(path)
  }
  return svg
}
const STUDENT = ['M22 10 12 5 2 10l10 5 10-5Z', 'M6 12v5c0 1.7 2.7 3 6 3s6-1.3 6-3v-5']
const TEACHER = ['M3 4h18', 'M4 4v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V4', 'M12 16v4', 'M8 20h8', 'M8 11l3-3 2 2 3-3']

function form({ id, kind, icon: paths, blurb, label, fieldLabel, inputId, inputClass, inputAttrs, button, buttonId, onsubmit }) {
  const input = h('input', { id: inputId, class: `field ${inputClass ?? ''}`.trim(), autocomplete: 'off', ...inputAttrs })
  const message = h('p', { class: 'error-text', role: 'alert' })
  return h('section', { class: `panel entry ${kind}`, 'aria-labelledby': id },
    h('div', { class: 'entry-head' },
      h('span', { class: 'icon-chip' }, icon(paths)),
      h('div', {}, h('h2', { id }, label), h('p', {}, blurb))),
    h('form', { class: 'stack', onsubmit: async (e) => {
      e.preventDefault()
      message.textContent = (await onsubmit(input.value.trim())) ?? ''
    } },
      h('label', { for: inputId, class: 'field-label' }, fieldLabel),
      input, message,
      h('button', { type: 'submit', class: 'primary', id: buttonId }, button)))
}

async function joinClass(raw) {
  const code = raw.toUpperCase()
  if (!/^[A-Z0-9]{6}$/.test(code)) return 'Class codes are 6 letters and numbers.'
  try {
    await api('GET', `/courses/${code}`)
  } catch (err) {
    return err.status === 404 ? `No class has the code ${code}. Check it with your teacher.` : `Couldn't check that code. ${err.message}`
  }
  location.href = `/class.html#${code}`
}

async function signIn(password) {
  if (!password) return 'Type the teacher password.'
  try {
    await api('GET', '/teacher/courses', { token: password })
  } catch (err) {
    return err.status === 401 ? 'That password isn’t right.' : `Couldn't sign in. ${err.message}`
  }
  remember.set('clipcademy-teacher-token', password) // the key teach.js reads
  location.href = '/teach.html'
}

mount(app,
  h('div', { class: 'entry-grid' },
    form({ id: 'join-heading', kind: 'student', icon: STUDENT, label: 'Join a class',
      blurb: 'Watch your class’s clips and practise from memory.',
      inputId: 'class-code', inputClass: 'code-input', buttonId: 'join', button: 'Join class',
      fieldLabel: 'Class code from your teacher', inputAttrs: { maxlength: '6', autocapitalize: 'characters', placeholder: 'FJ65HA' },
      onsubmit: joinClass }),
    form({ id: 'teacher-heading', kind: 'teacher', icon: TEACHER, label: 'Teacher sign in',
      blurb: 'Upload notes, make clips and questions, share a class code.',
      inputId: 'teacher-password', buttonId: 'sign-in', button: 'Sign in',
      fieldLabel: 'Teacher password', inputAttrs: { type: 'password' }, onsubmit: signIn })),
  h('p', { class: 'note' }, 'Taking part in the biology study? ', h('a', { href: '/index.html' }, 'Open the study app'), '.'))
