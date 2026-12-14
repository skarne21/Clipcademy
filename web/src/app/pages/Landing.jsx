// Landing page (US-77). Real product content only: a sample clip, a sample question, how it works.
import { Link } from 'react-router-dom'
import { Testimonials } from '../components/Testimonials.jsx'

export function Landing() {
  return (
    <>
      <section className="container hero">
        <p className="eyebrow">For students and teachers at any school</p>
        <h1>Turn your notes into a short review and practice what you remember.</h1>
        <p className="lede">
          Make a private study set from your own notes, or learn from materials your teacher shares with your class.
          Review short lessons, answer questions from memory, and pick up where you left off.
        </p>
        <div className="row">
          <Link to="/signup" className="btn btn-primary">Make a study set</Link>
          <Link to="/tour/student" className="btn btn-secondary">Try a sample</Link>
          <Link to="/tour/teacher" className="btn btn-ghost">Teacher tour</Link>
        </div>
        <div className="hero-media" aria-label="A sample clip and question">
          <video src="/walkthrough/polymerase-3prime.mp4" muted loop autoPlay playsInline aria-hidden="true" />
          <div className="hero-panel" aria-hidden="true">
            <p className="eyebrow" style={{ color: '#aab2c5' }}>Question 1 of 2</p>
            <p className="q">Where does DNA polymerase add new pieces?</p>
            <div className="opt ok">A. Only to the 3′ end</div>
            <div className="opt">B. Only to the 5′ end</div>
            <div className="opt">C. To either end</div>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <h2>How it works</h2>
          <ol className="steps" style={{ listStyle: 'none', padding: 0 }}>
            <li className="step"><h3>Bring your notes</h3><p className="muted">Create a private study set from supported notes, or join a teacher’s class.</p></li>
            <li className="step"><h3>Choose what to study</h3><p className="muted">Review the proposed topics before lessons are generated.</p></li>
            <li className="step"><h3>Check what you remember</h3><p className="muted">Answer questions from memory first, then use a short explanation when you need help.</p></li>
            <li className="step"><h3>Pick up where you left off</h3><p className="muted">Your private sets and progress stay with your account across devices.</p></li>
          </ol>
        </div>
      </section>

      <section className="section">
        <div className="container grid">
          <div>
            <h2>Study on your own</h2>
            <p className="muted">Make a private study set directly from your notes without waiting for a teacher to create a class.</p>
          </div>
          <div>
            <h2>Progress on any device</h2>
            <p className="muted">Students can sign in with a verified email from any school, so their answers follow them from laptop to phone.</p>
          </div>
          <div>
            <h2>Learn with your class</h2>
            <p className="muted">Join a teacher’s class when you have a code, and keep its work alongside your own private study sets.</p>
          </div>
        </div>
      </section>

      <Testimonials />

      <section className="section">
        <div className="container row-between">
          <div>
            <h2>Ready to make your first study set?</h2>
            <p className="muted">Create an account with a verified email from any school.</p>
          </div>
          <div className="row">
            <Link to="/signup" className="btn btn-primary">Make a study set</Link>
            <Link to="/tour/student" className="btn btn-secondary">Try a sample</Link>
          </div>
        </div>
      </section>
    </>
  )
}
