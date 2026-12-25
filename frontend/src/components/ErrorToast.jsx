import React, { useState } from 'react'
import { AlertTriangle, Check, ChevronDown, ChevronUp, Copy, X } from 'lucide-react'
import { copyText, errorReport } from '../errorUtils.js'

export default function ErrorToast({ error, onDismiss }) {
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  if (!error) return null

  const raw = errorReport(error)
  const copy = async () => {
    const ok = await copyText(raw)
    setCopied(ok)
    if (ok) setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className="error-toast" role="alert" aria-live="assertive">
      <div className="error-toast-head">
        <div className="row" style={{ gap: 7 }}>
          <AlertTriangle size={14} />
          <span className="error-toast-title">
            Request failed{error.status ? ` · HTTP ${error.status}` : ' · network'}
          </span>
        </div>
        <button className="btn btn-sm btn-ghost" onClick={onDismiss} aria-label="Dismiss error toast">
          <X size={12} />
        </button>
      </div>
      <div className="error-toast-msg">{error.message}</div>
      {error.method && <div className="error-toast-meta mono tiny">{error.method} {error.url}</div>}
      <div className="row row-wrap" style={{ marginTop: 8 }}>
        <button className="btn btn-sm" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
          {open ? <ChevronUp size={11} /> : <ChevronDown size={11} />}
          {open ? 'Hide raw JSON' : 'Show raw JSON'}
        </button>
        <button className="btn btn-sm" onClick={copy}>
          {copied ? <Check size={11} /> : <Copy size={11} />}
          {copied ? 'Copied' : 'Copy Error'}
        </button>
        <span className="tiny muted mono" style={{ marginLeft: 'auto' }}>also logged to console</span>
      </div>
      {open && <pre className="error-json" aria-label="Raw error JSON">{raw}</pre>}
    </div>
  )
}
