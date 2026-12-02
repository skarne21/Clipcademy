// One unit, end to end for the teacher:
// upload notes → topic cap, instructions and look (US-72, US-74–76) → outline review (US-73) → generation →
// private draft review and publish (US-68; If-Match on the manifest hash) → published, with history.
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useApi } from '../../auth.jsx'
import { Alert, Badge, Button, Card, Field, Spinner, useLoad } from '../../components/ui.jsx'
import { TOPIC_CAP_MAX, estimateFor } from '../../sample/catalog.js'
import { UNIT_STATUS, money, plural, when } from '../../format.js'

const estimateText = (n, lead) => {
  const e = estimateFor(n)
  return `${lead}: about ${e.clips} clips, ${e.minutes} minutes, ${money(e.cost_usd)}.`
}

function Upload({ unitId, materials, reload }) {
  const api = useApi()
  const [status, setStatus] = useState(null)
  const [error, setError] = useState(null)
  const onFiles = async (e) => {
    const files = [...e.target.files]
    e.target.value = ''
    setError(null)
    for (const file of files) {
      setStatus(`Uploading ${file.name}…`)
      try {
        await api.uploadMaterial(unitId, file)
      } catch (err) {
        setError(`${file.name}: ${err.message}`)
        break
      }
    }
    setStatus(null)
    await reload()
  }
  return (
    <Card title="1. Upload notes">
      <p className="muted">Up to two files: PDF (slides exported as PDF work too, up to 100 pages), .txt or .md, up to 18 MB each.</p>
      {materials.length > 0 && (
        <ul className="list" aria-label="Uploaded notes" style={{ marginBottom: 12 }}>
          {materials.map((m) => <li key={m.name} className="list-item"><span>{m.name}</span><span className="small muted">{Math.max(1, Math.ceil(m.size / 1024))} KB</span></li>)}
        </ul>
      )}
      <Alert>{error}</Alert>
      <div className="row">
        <label htmlFor="unit-files" className="btn btn-secondary">Choose files</label>
        <input id="unit-files" type="file" className="visually-hidden" multiple accept=".pdf,.txt,.md" onChange={onFiles} />
        {status && <span className="muted" role="status">{status}</span>}
      </div>
    </Card>
  )
}

// One picker (style, character or background). Premium items are listed but disabled on Free (US-74–76).
function Picker({ label, items, value, onChange, inherit }) {
  return (
    <Field as="select" label={label} value={value ?? ''} onChange={(e) => onChange(e.target.value || null)}>
      {inherit && <option value="">Same as unit ({inherit})</option>}
      {items.map((x) => <option key={x.id} value={x.id} disabled={!x.available}>{x.name}{x.plan === 'premium' && !x.available ? ' (Premium)' : ''}</option>)}
    </Field>
  )
}

function Settings({ unit, settings, catalog, outlineReady, reload }) {
  const api = useApi()
  const [form, setForm] = useState(settings)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }))
  const describe = (list, id) => list.find((x) => x.id === id)
  const propose = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.saveSettings(unit.unit_id, form)
      await api.startOutline(unit.unit_id)
      await reload()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card title="2. Topics and look">
      <div className="stack">
        <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
          <Field as="select" label="Most topics" value={String(form.topic_cap)} onChange={(e) => set('topic_cap', Number(e.target.value))}
            error={error?.field === 'topic_cap' ? error.message : null} hint="The outline may have fewer if your notes don’t support more.">
            {Array.from({ length: TOPIC_CAP_MAX }, (_, i) => <option key={i + 1} value={String(i + 1)}>{i + 1}</option>)}
          </Field>
          <Picker label="Style" items={catalog.styles} value={form.style} onChange={(v) => set('style', v)} />
          <Picker label="Character" items={catalog.characters} value={form.character} onChange={(v) => set('character', v)} />
          <Picker label="Background" items={catalog.backgrounds} value={form.background} onChange={(v) => set('background', v)} />
        </div>
        <p className="small muted" style={{ margin: 0 }}>
          {describe(catalog.characters, form.character)?.description}
          {catalog.plan === 'free' && <> · More styles, characters and backgrounds come with Premium. <Link to="/premium">See Premium</Link></>}
        </p>
        <Field as="textarea" label="How should we split this up?" maxLength={1000} value={form.split_instructions}
          onChange={(e) => set('split_instructions', e.target.value)} hint="Optional. For example: one topic per lecture, or group by chapter."
          error={error?.field === 'split_instructions' ? error.message : null} />
        <p aria-live="polite" style={{ margin: 0 }}><strong>{estimateText(form.topic_cap, `Up to ${plural(form.topic_cap, 'topic')}`)}</strong></p>
        <p className="small muted" style={{ margin: 0 }}>Proposing topics is free; clips and voices are only made after you accept the outline.</p>
        <Alert>{error && !['topic_cap', 'split_instructions'].includes(error.field) && error.message}</Alert>
        <div className="row">
          <Button loading={busy} onClick={propose}>{outlineReady ? 'Re-run outline' : 'Propose topics'}</Button>
        </div>
      </div>
    </Card>
  )
}

function Outline({ unit, outline, settings, catalog, reload }) {
  const api = useApi()
  const [topics, setTopics] = useState(outline.topics)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null)
  useEffect(() => setTopics(outline.topics), [outline])
  const setTopic = (i, k, v) => setTopics((list) => list.map((t, j) => (j === i ? { ...t, [k]: v } : t)))
  const nameOf = (list, id) => list.find((x) => x.id === id)?.name ?? id
  const run = (which, fn) => async () => {
    setBusy(which)
    setError(null)
    try { await fn(); await reload() } catch (err) { setError(err) } finally { setBusy(null) }
  }
  const accept = run('accept', async () => {
    await api.editOutline(unit.unit_id, topics.map(({ topic_id, name, style, character, background }) => ({ topic_id, name, style, character, background })))
    await api.acceptOutline(unit.unit_id)
  })
  const cancel = run('cancel', () => api.cancelOutline(unit.unit_id))
  return (
    <section className="card" aria-labelledby="outline-heading">
      <div className="card-head"><h2 id="outline-heading" className="card-title">Proposed topics</h2></div>
      {outline.reason && <Alert tone="warn">{outline.reason}</Alert>}
      <p className="muted">Rename topics or change the look of any topic. Each topic defaults to the unit’s style, character and background.</p>
      <ol className="stack" style={{ paddingLeft: 0, listStyle: 'none' }}>
        {topics.map((t, i) => (
          <li key={t.topic_id} className="list-item" style={{ display: 'grid', gap: 12, gridTemplateColumns: 'minmax(0, 1fr)' }}>
            <Field label={`Topic ${i + 1} name`} value={t.name} maxLength={120} onChange={(e) => setTopic(i, 'name', e.target.value)} hint={t.summary} />
            <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
              <Picker label={`Style for topic ${i + 1}`} items={catalog.styles} value={t.style} inherit={nameOf(catalog.styles, settings.style)} onChange={(v) => setTopic(i, 'style', v)} />
              <Picker label={`Character for topic ${i + 1}`} items={catalog.characters} value={t.character} inherit={nameOf(catalog.characters, settings.character)} onChange={(v) => setTopic(i, 'character', v)} />
              <Picker label={`Background for topic ${i + 1}`} items={catalog.backgrounds} value={t.background} inherit={nameOf(catalog.backgrounds, settings.background)} onChange={(v) => setTopic(i, 'background', v)} />
            </div>
          </li>
        ))}
      </ol>
      <p><strong>{estimateText(topics.length, plural(topics.length, 'topic'))}</strong></p>
      <p className="muted">Clip and voice generation starts only after you accept.</p>
      <Alert>{error?.message}</Alert>
      <div className="row">
        <Button loading={busy === 'accept'} disabled={!!busy || topics.some((t) => !t.name.trim())} onClick={accept}>Accept and make clips</Button>
        <Button variant="secondary" loading={busy === 'cancel'} disabled={!!busy} onClick={cancel}>Cancel</Button>
      </div>
    </section>
  )
}

function Completeness({ rows }) {
  if (!rows?.length) return null
  const gaps = rows.reduce((n, r) => n + r.problems.length, 0)
  return (
    <>
      <p className={gaps ? '' : 'muted'}>{gaps ? `${plural(gaps, 'gap')} found. Students get text feedback where a clip is missing; reject the draft if a gap matters.` : 'Every topic has intro clips, required questions, and a follow-up clip for each mistake.'}</p>
      <div className="table-wrap" style={{ marginBottom: 16 }}>
        <table>
          <caption className="visually-hidden">What this draft contains</caption>
          <thead><tr>{['Topic', 'Intro clips', 'Required questions', 'Retry questions', 'Follow-up clips', 'Gaps'].map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.objective_id}>
                <th scope="row">{r.label}</th><td>{r.intro_clips}</td><td>{r.required_questions}</td><td>{r.retry_questions}</td>
                <td>{r.followup_clips} for {plural(r.misconceptions, 'mistake')}</td>
                <td>{r.problems.length ? <ul>{r.problems.map((p) => <li key={p}>{p}</li>)}</ul> : 'None'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function Review({ unit, draft, published, reload }) {
  const api = useApi()
  const started = useRef(Date.now())
  const [reviewer, setReviewer] = useState('')
  const [corrections, setCorrections] = useState('')
  const [reason, setReason] = useState('')
  const [checks, setChecks] = useState({ clips: false, questions: false, sources: false })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null)
  const ready = reviewer.trim() && Object.values(checks).every(Boolean)
  const decide = (which, fn) => async () => {
    setError(null)
    if (which === 'reject' && !reason.trim()) return setError({ field: 'reason', message: 'Say why you’re rejecting it.' })
    setBusy(which)
    try { await fn(); await reload() } catch (err) { setError(err) } finally { setBusy(null) }
  }
  const seconds = () => Math.round((Date.now() - started.current) / 1000)
  const publish = decide('publish', () => api.publishUnit(unit.unit_id, draft.manifest_hash,
    { reviewer: reviewer.trim(), corrections: corrections.trim(), checks, review_seconds: seconds() }))
  const reject = decide('reject', () => api.rejectUnit(unit.unit_id, draft.manifest_hash, { reviewer: reviewer.trim(), reason: reason.trim() }))
  const stale = error?.code === 'REVIEW_STALE'
  return (
    <section className="card" aria-labelledby="review-heading">
      <div className="card-head"><h2 id="review-heading" className="card-title">Review the draft</h2><Badge tone="warn">Private draft</Badge></div>
      <p>Students can’t see this draft until you publish it.</p>
      {published && <p className="muted">Students keep version {published.version} until then.</p>}
      <p className="small muted">Made {when(draft.created_at)}: {plural(draft.clips.length, 'clip')} and {plural(draft.questions.length, 'question')}.</p>
      <Completeness rows={draft.completeness} />
      <h3>Clips</h3>
      <div className="stack" style={{ marginBottom: 16 }}>
        {draft.clips.map((c, i) => (
          <article key={`${c.title}-${i}`} aria-label={`Clip: ${c.title}`} className="list-item" style={{ alignItems: 'flex-start' }}>
            <video src={c.video_url} controls playsInline preload="metadata" style={{ width: 140, borderRadius: 8, background: '#000' }}>
              <track kind="captions" src={c.captions_url} srcLang="en" label="English" />
            </video>
            <div className="grow">
              <h4 style={{ margin: '0 0 4px' }}>{c.title}</h4>
              <p className="small" style={{ margin: '0 0 4px' }}>{c.transcript}</p>
              <p className="small muted" style={{ margin: 0 }}>Sources: {c.source_refs.join(', ')}</p>
            </div>
          </article>
        ))}
      </div>
      <h3>Questions</h3>
      <div className="stack" style={{ marginBottom: 16 }}>
        {draft.questions.map((q) => (
          <article key={q.question_id} aria-label={`Question: ${q.prompt}`} className="list-item" style={{ display: 'block' }}>
            <h4 style={{ margin: '0 0 8px' }}>{q.prompt}</h4>
            <ol style={{ margin: '0 0 8px', paddingLeft: 20 }}>
              {q.choices.map((c) => (
                <li key={c.choice_id} style={{ listStyle: 'none' }}>
                  <strong>{c.choice_id}. {c.text}</strong>{c.choice_id === q.correct_choice_id && <span className="verdict-ok"> (correct)</span>}
                  <div className="small muted">{q.feedback[c.choice_id]}</div>
                </li>
              ))}
            </ol>
            <p className="small muted" style={{ margin: 0 }}>Sources: {q.source_refs.join(', ')}</p>
          </article>
        ))}
      </div>
      <h3>Your review</h3>
      <div className="stack">
        <Field label="Reviewer name" autoComplete="name" maxLength={120} value={reviewer} onChange={(e) => setReviewer(e.target.value)} />
        <Field as="textarea" label="Corrections" hint="Optional: what you had to fix or would change." maxLength={2000} value={corrections} onChange={(e) => setCorrections(e.target.value)} />
        <fieldset>
          <legend>Before you publish</legend>
          {[['clips', 'I watched every clip, including captions and narration.'], ['questions', 'I checked every question, answer and feedback.'],
            ['sources', 'I checked every source quote against my notes, including each PDF page.']].map(([k, label]) => (
            <label key={k} className="check"><input type="checkbox" checked={checks[k]} onChange={(e) => setChecks((c) => ({ ...c, [k]: e.target.checked }))} /> {label}</label>
          ))}
        </fieldset>
        {stale ? (
          <Alert action={<Button size="sm" variant="secondary" onClick={reload}>Reload the draft</Button>}>This draft changed after you opened it. Reload and review the new draft.</Alert>
        ) : <Alert>{error && error.field !== 'reason' && error.message}</Alert>}
        <div className="row">
          <Button disabled={!ready || !!busy} loading={busy === 'publish'} onClick={publish}>Publish to students</Button>
        </div>
        <Field as="textarea" label="Why reject it?" maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)}
          hint="Rejecting discards this draft. Students keep what they have now." error={error?.field === 'reason' ? error.message : null} />
        <div className="row"><Button variant="secondary" loading={busy === 'reject'} disabled={!!busy} onClick={reject}>Reject draft</Button></div>
      </div>
    </section>
  )
}

function History({ events }) {
  if (!events?.length) return null
  return (
    <section className="card" aria-labelledby="history-heading">
      <div className="card-head"><h2 id="history-heading" className="card-title">Review history</h2></div>
      <ul className="list">
        {events.map((e, i) => (
          <li key={i} className="list-item" style={{ display: 'block' }}>
            <strong>{e.decision === 'approved' ? `Approved (version ${e.version})` : 'Rejected'}</strong> by {e.reviewer}
            <span className="small muted"> · {when(e.decided_at)}</span>
            {e.reason && <div className="small">Reason: {e.reason}</div>}
            {e.corrections && <div className="small">Corrections: {e.corrections}</div>}
          </li>
        ))}
      </ul>
    </section>
  )
}

export function UnitPage() {
  const { unitId } = useParams()
  const api = useApi()
  const view = useLoad(() => Promise.all([api.teacherUnit(unitId), api.catalog()]), [api, unitId])
  const { data, reload } = view
  const busy = data && (data[0].unit.status === 'outlining' || data[0].unit.status === 'generating')
  useEffect(() => {
    if (!busy) return undefined
    const t = setTimeout(reload, 1500)
    return () => clearTimeout(t)
  }, [busy, data, reload])

  if (view.loading && !data) return <div className="container page"><Spinner /></div>
  if (view.error) return <div className="container page"><Alert>{view.error.message}</Alert><Link to="/teacher">Back to your classes</Link></div>
  const [{ unit, materials, settings, outline, job, draft, published, review_events }, catalog] = data
  const [label, tone] = UNIT_STATUS[unit.status] ?? [unit.status, 'neutral']
  const editing = !['generating', 'in_review'].includes(unit.status)
  const steps = <>
    <Upload unitId={unit.unit_id} materials={materials} reload={reload} />
    <Settings key={JSON.stringify(settings)} unit={unit} settings={settings} catalog={catalog} outlineReady={unit.status === 'outline_ready'} reload={reload} />
  </>
  return (
    <div className="container page" style={{ maxWidth: 960 }}>
      <Link to={`/teacher/classes/${unit.class_id}`} className="small">← Back to the class</Link>
      <div className="page-head" style={{ marginTop: 8 }}>
        <div>
          <p className="eyebrow">Unit</p>
          <h1>{unit.title}</h1>
        </div>
        <Badge tone={tone}>{label}</Badge>
      </div>
      <div className="stack">
        {published && (
          <Card title={`Published · version ${published.version}`} headingLevel={2}>
            <p className="muted">Students see {plural(published.objectives.length, 'topic')}: {published.objectives.map((o) => o.label).join(', ')}.</p>
            <p className="small muted" style={{ margin: 0 }}>To change it, open “Update this unit” below to upload new notes or re-run the outline. Students keep their progress when you publish an update.</p>
          </Card>
        )}
        {editing && (unit.status === 'published' ? (
          // Once published, the edit steps wait behind a disclosure so the page doesn't read as unfinished work.
          <details className="update-unit">
            <summary>Update this unit</summary>
            <div className="stack" style={{ marginTop: 16 }}>{steps}</div>
          </details>
        ) : steps)}
        {unit.status === 'outlining' && <Card title="Proposed topics"><Spinner label="Reading your notes and proposing topics…" /></Card>}
        {unit.status === 'outline_ready' && outline?.status === 'ready' && <Outline unit={unit} outline={outline} settings={settings} catalog={catalog} reload={reload} />}
        {unit.status === 'generating' && (
          <Card title="Making clips">
            <Spinner label={job?.stage ?? 'Working…'} />
            <p className="muted" style={{ margin: 0 }}>This takes a few minutes. You can leave this page; the draft waits for your review.</p>
          </Card>
        )}
        {unit.status === 'in_review' && draft && <Review key={draft.manifest_hash} unit={unit} draft={draft} published={published} reload={reload} />}
        <History events={review_events} />
      </div>
    </div>
  )
}
