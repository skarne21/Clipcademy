// US-66: what is stored, who can see it, and how to delete it (FERPA applies to named student records).
import { Link } from 'react-router-dom'

export function Privacy() {
  return (
    <div className="container page" style={{ maxWidth: 760 }}>
      <p className="eyebrow">Privacy</p>
      <h1>Privacy notice</h1>
      <p className="lede">ClipCademy serves students across schools. We keep account and study data private and collect only what the product needs.</p>
      <h2>What we store</h2>
      <ul>
        <li>Your email, name, role, age confirmation timestamp, and a hash of your password (never the password itself or your exact age).</li>
        <li>The classes you teach or have joined.</li>
        <li>For students: your answers, how sure you said you were, and your progress in each unit.</li>
        <li>For teachers: the notes you upload, the clips and questions made from them, and your review decisions.</li>
      </ul>
      <h2>Who can see it</h2>
      <ul>
        <li>A teacher sees the names and progress of students in their own classes, and nobody else’s.</li>
        <li>A student sees only their own answers and progress.</li>
        <li>We don’t sell data or show ads. Notes are sent to our AI providers only to make your clips.</li>
      </ul>
      <h2>Deleting your data</h2>
      <p>
        You can delete your account at any time in <Link to="/account">Account settings</Link>. That removes your name, email and
        answers; we keep only anonymous counts, such as how many answers a question received.
      </p>
      <p className="muted">Questions? Use the <Link to="/feedback">feedback page</Link> and leave your email.</p>
    </div>
  )
}
