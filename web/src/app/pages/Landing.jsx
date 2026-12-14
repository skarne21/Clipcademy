// Landing page (US-77). Real product content only: a sample clip, a sample question, how it works.
import { Link } from 'react-router-dom'
import { Testimonials } from '../components/Testimonials.jsx'

export function Landing() {
  return (
    <>
      <section className="container hero">
        <p className="eyebrow">For UVA teachers and students</p>
        <h1>Turn your class notes into clips students actually watch.</h1>
        <p className="lede">
          Upload your notes. ClipCademy proposes the topics, makes short narrated clips with questions, and waits for
          your review before any student sees them.
        </p>
        <div className="row">
          <Link to="/signup" className="btn btn-primary">Get started</Link>
          <Link to="/signin" className="btn btn-secondary">Sign in</Link>
          <Link to="/tour/teacher" className="btn btn-ghost">Take the tour</Link>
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
            <li className="step"><h3>Upload notes</h3><p className="muted">PDFs or text, up to two files per unit. Set how many topics you want and how to split them.</p></li>
            <li className="step"><h3>Approve the outline</h3><p className="muted">See the proposed topics first. Nothing is generated until you accept them.</p></li>
            <li className="step"><h3>Review every clip</h3><p className="muted">Pick a style and character per topic, check the clips and questions, then publish.</p></li>
            <li className="step"><h3>Students practise</h3><p className="muted">They answer from memory first. A wrong answer gets a follow-up clip and a fresh question.</p></li>
          </ol>
        </div>
      </section>

      <section className="section">
        <div className="container grid">
          <div>
            <h2>One code per class</h2>
            <p className="muted">Students join once. Each new upload becomes a unit in the same class, so you never send another code.</p>
          </div>
          <div>
            <h2>Progress on any device</h2>
            <p className="muted">Students can sign in with a verified email from any school, so their answers follow them from laptop to phone.</p>
          </div>
          <div>
            <h2>You stay in control</h2>
            <p className="muted">Drafts stay private until you approve them. Edits reach students without losing their progress.</p>
          </div>
        </div>
      </section>

      <Testimonials />

      <section className="section">
        <div className="container row-between">
          <div>
            <h2>Ready to try it with your class?</h2>
            <p className="muted">Free for UVA teachers. Premium characters and styles are coming soon.</p>
          </div>
          <div className="row">
            <Link to="/signup" className="btn btn-primary">Create your account</Link>
            <Link to="/premium" className="btn btn-secondary">See Premium</Link>
          </div>
        </div>
      </section>
    </>
  )
}
