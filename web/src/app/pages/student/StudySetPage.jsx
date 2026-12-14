import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useApi } from '../../auth.jsx'
import { Alert, Button, Field, Modal, Spinner, useLoad } from '../../components/ui.jsx'

export function StudySetPage() {
  const { setId } = useParams()
  const api = useApi()
  const navigate = useNavigate()
  const { data, error, loading, reload } = useLoad(() => api.studySet(setId), [api, setId])
  const [title, setTitle] = useState(null)
  const [subject, setSubject] = useState(null)
  const [examDate, setExamDate] = useState(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [file, setFile] = useState(null)
  const [rights, setRights] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [topicCap, setTopicCap] = useState(2)
  const [outline, setOutline] = useState(null)
  const [outlining, setOutlining] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [job, setJob] = useState(null)
  const [generationKey, setGenerationKey] = useState(null)
  const [reportOpen, setReportOpen] = useState(false)
  const [reportCategory, setReportCategory] = useState('incorrect')
  const [reportDescription, setReportDescription] = useState('')
  const [reporting, setReporting] = useState(false)
  const trackedJobEvents = useRef(new Set())
  const closeReport = useCallback(() => setReportOpen(false), [])
  useEffect(() => { if (data?.job) setJob(data.job) }, [data?.job])
  useEffect(() => { if (data?.outline) setOutline(data.outline) }, [data?.outline])
  useEffect(() => {
    if (job?.status === 'outline_ready' && job.report?.outline) setOutline(job.report.outline)
  }, [job])
  useEffect(() => {
    if (!job) return
    const name = job.status === 'outline_ready' ? 'outline_ready'
      : job.status === 'ready' ? 'generation_ready' : job.status === 'failed' ? 'generation_failed' : null
    const key = name && `${job.job_id}:${name}`
    if (name && !trackedJobEvents.current.has(key)) {
      trackedJobEvents.current.add(key)
      api.trackStudyEvent(name, setId)
    }
  }, [api, job, setId])
  useEffect(() => {
    if (job?.status === 'failed') setGenerationKey(`generation-retry-${globalThis.crypto?.randomUUID?.() ?? Date.now()}`)
  }, [job?.job_id, job?.status])
  useEffect(() => {
    if (!job || !['queued', 'running'].includes(job.status)) return undefined
    const timer = setInterval(async () => {
      try {
        const next = await api.studyJob(job.job_id)
        setJob(next)
        if (next.status === 'ready' || next.status === 'failed') await reload()
      } catch (err) { setMessage(err.message) }
    }, 3000)
    return () => clearInterval(timer)
  }, [api, job?.job_id, job?.status, reload])
  if (loading && !data) return <div className="container page"><Spinner /></div>
  if (error) return <div className="container page"><Alert>{error.message}</Alert><Link to="/student">Back to student home</Link></div>
  const saveDetails = async () => {
    setBusy(true)
    setMessage(null)
    try {
      await api.updateStudySet(setId, { title: title ?? data.title, subject: subject ?? data.subject ?? null,
        exam_date: examDate ?? data.exam_date ?? null })
      setTitle(null); setSubject(null); setExamDate(null)
      await reload()
    }
    catch (err) { setMessage(err.message) }
    finally { setBusy(false) }
  }
  const archive = async () => {
    setBusy(true)
    try { await api.updateStudySet(setId, { archived: data.status !== 'archived' }); await reload() }
    catch (err) { setMessage(err.message) }
    finally { setBusy(false) }
  }
  const remove = async () => {
    setBusy(true)
    try { await api.deleteStudySet(setId); api.trackStudyEvent('study_set_deleted'); navigate('/student') }
    catch (err) { setMessage(err.message); setBusy(false) }
  }
  const upload = async (event) => {
    event.preventDefault()
    if (!file || !rights) return
    setUploading(true)
    setMessage(null)
    try {
      const key = `upload-${globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-notes`}`
      await api.uploadStudyMaterial(setId, file, key)
      api.trackStudyEvent('material_upload_completed', setId)
      setFile(null)
      await reload()
    } catch (err) { setMessage(err.message) }
    finally { setUploading(false) }
  }
  const propose = async () => {
    setOutlining(true)
    setMessage(null)
    try {
      const key = `outline-${globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-topics`}`
      const result = await api.proposeStudyOutline(setId, { topic_cap: topicCap }, key)
      setJob(result)
      if (result.status === 'outline_ready') setOutline(result.report?.outline)
      setGenerationKey(`generation-${globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-study`}`)
    } catch (err) { setMessage(err.message) }
    finally { setOutlining(false) }
  }
  const updateTopic = (topicId, changes) => setOutline((current) => current && ({ ...current,
    topics: current.topics.map((topic) => topic.topic_id === topicId ? { ...topic, ...changes } : topic) }))
  const removeTopic = (topicId) => setOutline((current) => current && ({ ...current,
    topics: current.topics.filter((topic) => topic.topic_id !== topicId) }))
  const generate = async () => {
    if (!outline || outline.topics.length < 1 || outline.topics.length > 4) return
    setGenerating(true)
    setMessage(null)
    try {
      const edited = await api.editStudyOutline(setId, { outline_id: outline.outline_id, topics: outline.topics })
      setOutline(edited)
      const result = await api.generateStudySet(setId, { outline_id: outline.outline_id }, generationKey)
      api.trackStudyEvent('outline_accepted', setId)
      api.trackStudyEvent('generation_started', setId)
      setJob(result)
      await reload()
    } catch (err) { setMessage(err.message) }
    finally { setGenerating(false) }
  }
  const retry = async () => {
    if (!job) return
    setGenerating(true)
    setMessage(null)
    try {
      const result = await api.retryStudyJob(job.job_id,
        `retry-${globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-study`}`)
      setJob(result)
      await reload()
    } catch (err) { setMessage(err.message) }
    finally { setGenerating(false) }
  }
  const report = async (event) => {
    event.preventDefault()
    setReporting(true)
    setMessage(null)
    try {
      await api.reportStudySet(setId, { category: reportCategory, description: reportDescription || null })
      api.trackStudyEvent('content_issue_reported', setId)
      setReportOpen(false)
      setReportDescription('')
      await reload()
    } catch (err) { setMessage(err.message) }
    finally { setReporting(false) }
  }
  return (
    <div className="container page">
      <p><Link to="/student">← Student home</Link></p>
      <p className="eyebrow">Private study set · {data.status}</p>
      <h1>{data.title}</h1>
      {data.subject && <p className="muted">{data.subject}</p>}
      {data.exam_date && <p className="muted">Exam date: <time dateTime={data.exam_date}>{data.exam_date}</time></p>}
      {data.status === 'ready' && <Alert>AI-generated study material. Check important details against your course notes.</Alert>}
      {data.status === 'review_pending' && <Alert>This study set is temporarily unavailable while the team reviews a content report.</Alert>}
      {message && <Alert>{message}</Alert>}
      {data.status === 'ready' && <Link className="btn btn-primary" to={`/student/units/${setId}`}>Start studying</Link>}
      {data.status === 'ready' && <Button variant="secondary" onClick={() => setReportOpen(true)}>Report a problem</Button>}
      <section className="card stack" aria-label="Study set details">
        <p>This set is private to your account.</p>
        <Field label="Study set title" value={title ?? data.title} onChange={(e) => setTitle(e.target.value)} maxLength={120} />
        <Field label="Subject (optional)" value={subject ?? data.subject ?? ''} onChange={(e) => setSubject(e.target.value)} maxLength={80} />
        <Field label="Exam date (optional)" type="date" value={examDate ?? data.exam_date ?? ''} onChange={(e) => setExamDate(e.target.value)} />
        <div className="row">
          <Button onClick={saveDetails} disabled={busy || !(title ?? data.title).trim()}>Save changes</Button>
          <Button variant="secondary" onClick={archive} disabled={busy}>{data.status === 'archived' ? 'Restore study set' : 'Archive study set'}</Button>
          <Button variant="danger" onClick={() => setConfirmDelete(true)} disabled={busy}>Delete study set</Button>
        </div>
      </section>
      <section className="card stack" aria-label="Notes and generation" style={{ marginTop: 20 }}>
        <h2 className="card-title">Notes and lessons</h2>
        {!data.generation_enabled ? <Alert>Note processing is disabled by the operator. Your set remains private. No files have been uploaded.</Alert> : <>
          <p className="muted">{data.privacy_notice}</p>
          <p className="muted small">Daily generation quota remaining: {data.quota_remaining ?? 0} jobs.</p>
          <form className="stack" onSubmit={upload}>
            <Field label="Choose notes" type="file" accept=".pdf,.txt,.md" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <label className="check"><input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} />
              I own these notes or have permission to process them.
            </label>
            <Button type="submit" loading={uploading} disabled={!file || !rights}>Upload notes</Button>
          </form>
          {data.materials?.length > 0 && <ul aria-label="Uploaded notes">
            {data.materials.map((material) => <li key={material.material_id}>{material.filename} · {material.byte_size} bytes</li>)}
          </ul>}
          {data.materials?.length > 0 && <div className="stack">
            <Field label="Maximum topics" as="select" value={topicCap} onChange={(e) => setTopicCap(Number(e.target.value))}>
              {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n}</option>)}
            </Field>
            <Button variant="secondary" onClick={propose} loading={outlining}>Propose topics</Button>
          </div>}
          {outline && <div className="stack" role="region" aria-label="Proposed topics">
            <h3>Review these topics before generation</h3>
            <p className="muted">Estimated cost: ${Number(outline.estimate?.approx_usd ?? 0).toFixed(2)} · about {outline.estimate?.approx_seconds ?? 0} seconds.</p>
            {outline.topics.map((topic) => <div className="card stack" key={topic.topic_id}>
              <Field label="Topic name" value={topic.title} onChange={(e) => updateTopic(topic.topic_id, { title: e.target.value })} maxLength={120} />
              <p className="muted">{topic.rationale}</p>
              {topic.source_refs?.length > 0 && <p className="muted small">Sources: {topic.source_refs.join(', ')}</p>}
              <Button variant="secondary" onClick={() => removeTopic(topic.topic_id)}>Remove {topic.title}</Button>
            </div>)}
            <Button onClick={generate} loading={generating} disabled={generating || !outline.topics.length || !data.quota_remaining}>
              Accept topics and start generation
            </Button>
          </div>}
          {job && <div role="status" aria-live="polite">
            {job.status === 'queued' || job.status === 'running' ? `${job.stage || 'Generation is running'} — you can leave and return to this set.`
              : job.status === 'done' ? 'Generation finished. Your private draft is ready for the next study step.'
                : job.status === 'ready' ? 'Your study set is ready.'
                  : job.status === 'failed' ? (job.message || 'Generation failed. Try again when available.') : null}
          </div>}
          {job?.status === 'failed' && <Button variant="secondary" loading={generating} disabled={!data.quota_remaining}
            onClick={retry}>Retry generation</Button>}
        </>}
      </section>
      <Modal open={confirmDelete} title="Delete this study set?" onClose={() => setConfirmDelete(false)}>
        <p>This permanently deletes this study set and its saved progress.</p>
        <div className="modal-foot">
          <Button variant="secondary" onClick={() => setConfirmDelete(false)}>Cancel</Button>
          <Button variant="danger" loading={busy} onClick={remove}>Delete study set</Button>
        </div>
      </Modal>
      <Modal open={reportOpen} title="Report a problem" onClose={closeReport}>
        <form className="stack" onSubmit={report}>
          <Field label="Problem category" as="select" value={reportCategory} onChange={(e) => setReportCategory(e.target.value)}>
            <option value="incorrect">Materially incorrect</option>
            <option value="unsafe">Unsafe content</option>
            <option value="source_mismatch">Does not match my notes</option>
            <option value="other">Other</option>
          </Field>
          <Field label="Short description (optional)" as="textarea" value={reportDescription}
            onChange={(e) => setReportDescription(e.target.value)} maxLength={500} />
          <p className="muted small">Reporting pauses this set while the team reviews it. Do not paste your notes here.</p>
          <div className="modal-foot">
            <Button variant="secondary" onClick={closeReport}>Cancel</Button>
            <Button type="submit" loading={reporting}>Send report</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
