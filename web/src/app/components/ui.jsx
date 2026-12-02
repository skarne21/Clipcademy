// Shared components (US-77). Every page builds from these so focus, labels, errors and motion behave the same.
import { createContext, useCallback, useContext, useEffect, useId, useRef, useState } from 'react'

export function Button({ variant = 'primary', size, loading = false, className = '', type = 'button', children, disabled, ...props }) {
  return (
    <button type={type} className={['btn', `btn-${variant}`, size && `btn-${size}`, className].filter(Boolean).join(' ')}
      disabled={disabled || loading} aria-busy={loading ? 'true' : undefined} {...props}>
      {loading && <span className="spinner" aria-hidden="true" />}
      {children}
    </button>
  )
}

export function Field({ label, error, hint, as: As = 'input', id, className = '', children, ...props }) {
  const auto = useId()
  const fieldId = id ?? `f${auto}`
  const describedBy = error ? `${fieldId}-error` : hint ? `${fieldId}-hint` : undefined
  return (
    <div className={`field ${error ? 'has-error' : ''} ${className}`}>
      <label htmlFor={fieldId} className="field-label">{label}</label>
      <As id={fieldId} className="input" aria-invalid={error ? 'true' : undefined} aria-describedby={describedBy} {...props}>
        {children}
      </As>
      {error ? <p id={`${fieldId}-error`} className="field-error">{error}</p>
        : hint ? <p id={`${fieldId}-hint`} className="field-hint">{hint}</p> : null}
    </div>
  )
}

export function Card({ title, as: As = 'section', headingLevel = 2, actions, className = '', children, ...props }) {
  const Heading = `h${headingLevel}`
  return (
    <As className={`card ${className}`} {...props}>
      {(title || actions) && (
        <div className="card-head">
          {title && <Heading className="card-title">{title}</Heading>}
          {actions && <div className="card-actions">{actions}</div>}
        </div>
      )}
      {children}
    </As>
  )
}

export function EmptyState({ title, action, children }) {
  return (
    <div className="empty">
      <p className="empty-title">{title}</p>
      {children && <p className="muted">{children}</p>}
      {action}
    </div>
  )
}

export function ProgressBar({ value, max, label, showText = true, noun }) {
  const v = Math.max(0, Math.min(value, max))
  const pct = max ? Math.round((v / max) * 100) : 0
  return (
    <div className="progress">
      <div className="progress-track" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={v}>
        <div className="progress-fill" style={{ width: `${pct}%` }} />
      </div>
      {showText && <span className="progress-text">{v} of {max}{noun ? ` ${noun}` : ''}</span>}
    </div>
  )
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

export function Modal({ open, title, onClose, children, footer }) {
  const ref = useRef(null)
  const titleId = useId()
  useEffect(() => {
    if (!open) return undefined
    const opener = document.activeElement
    const dialog = ref.current
    ;(dialog.querySelector(FOCUSABLE) ?? dialog).focus()
    const onKey = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); onClose?.() }
      if (e.key !== 'Tab') return
      const items = [...dialog.querySelectorAll(FOCUSABLE)]
      if (!items.length) { e.preventDefault(); return }
      const first = items[0]
      const last = items.at(-1)
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      if (opener instanceof HTMLElement) opener.focus()
    }
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div ref={ref} className="modal" role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1}>
        <h2 id={titleId} className="modal-title">{title}</h2>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  )
}

const ToastContext = createContext(() => {})

export function ToastProvider({ children }) {
  const [items, setItems] = useState([])
  const toast = useCallback((message, { tone = 'info' } = {}) => {
    const key = Math.random().toString(36).slice(2)
    setItems((list) => [...list, { key, message, tone }])
    setTimeout(() => setItems((list) => list.filter((t) => t.key !== key)), 5000)
  }, [])
  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => <div key={t.key} className={`toast toast-${t.tone}`}>{t.message}</div>)}
      </div>
    </ToastContext.Provider>
  )
}

export const useToast = () => useContext(ToastContext)

export function Alert({ tone = 'error', children, action }) {
  if (!children) return null
  return (
    <div className={`alert alert-${tone}`} role={tone === 'error' ? 'alert' : 'status'}>
      <div>{children}</div>
      {action}
    </div>
  )
}

export function Badge({ tone = 'neutral', children }) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function Spinner({ label = 'Loading…' }) {
  return <p className="loading" role="status"><span className="spinner" aria-hidden="true" />{label}</p>
}

// Load data for a page: { data, error, loading, reload }.
export function useLoad(fn, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  const seq = useRef(0)
  const reload = useCallback(async () => {
    const n = ++seq.current
    setState((s) => ({ ...s, loading: true }))
    try {
      const data = await fn()
      if (n === seq.current) setState({ data, error: null, loading: false })
    } catch (error) {
      if (n === seq.current) setState({ data: null, error, loading: false })
    }
  }, deps) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { reload() }, [reload])
  return { ...state, reload }
}

// Field errors from an ApiError: { [field]: message }, plus a general message when no field is named.
export function errorsFrom(err) {
  if (!err) return {}
  return err.field ? { [err.field]: err.message } : { _: err.message }
}
