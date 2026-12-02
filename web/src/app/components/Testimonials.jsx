// US-82: only real quotes the server has permission to show. Hidden when there are none; never made up.
// Pilot results appear only when the API sends them (the team decides; see FINAL_REFRESH_SPEC.md section 12).
import { useApi } from '../auth.jsx'
import { useLoad } from './ui.jsx'

export function Testimonials() {
  const api = useApi()
  const { data } = useLoad(() => api.testimonials().catch(() => null), [api])
  const quotes = data?.testimonials ?? []
  const pilot = data?.pilot_results
  if (!quotes.length && !pilot) return null
  return (
    <>
      {pilot && (
        <section className="section" aria-labelledby="pilot-heading">
          <div className="container">
            <h2 id="pilot-heading">Pilot results</h2>
            <p className="quote">{pilot.headline}</p>
            <p className="muted">{pilot.detail}</p>
          </div>
        </section>
      )}
      {quotes.length > 0 && (
        <section className="section" aria-labelledby="quotes-heading">
          <div className="container">
            <h2 id="quotes-heading">What people say</h2>
            <div className="grid">
              {quotes.map((q, i) => (
                <figure key={i} className="card" style={{ margin: 0 }}>
                  <blockquote className="quote" style={{ margin: 0 }}>{q.quote}</blockquote>
                  <figcaption className="muted" style={{ marginTop: 12 }}>— {q.name}, {q.role}</figcaption>
                </figure>
              ))}
            </div>
          </div>
        </section>
      )}
    </>
  )
}
