import React, { useState } from 'react'
import {
  AlertTriangle, Check, ChevronDown, ChevronRight, Copy, Trash2, X,
} from 'lucide-react'
import { copyText, errorReport } from '../errorUtils.js'

export default function ErrorDrawer({ open, errors = [], onClose, onClear }) {
  const [expanded, setExpanded] = useState(null)
  const [copied, setCopied] = useState(null)

  if (!open) return null

  const copyOne = async (err) => {
    const ok = await copyText(errorReport(err))
    if (ok) {
      setCopied(err.id)
      setTimeout(() => setCopied(null), 1500)
    }
  }
  const copyAll = async () => {
    const ok = await copyText(errors.map(errorReport).join('\n\n---\n\n'))
    if (ok) {
      setCopied('all')
      setTimeout(() => setCopied(null), 1500)
    }
  }

  return (
    <div className="drawer-layer">
      <button className="drawer-backdrop" aria-label="Close recent errors" onClick={onClose} />
      <aside className="error-drawer" role="dialog" aria-modal="true" aria-label="Recent errors">
        <div className="error-drawer-head">
          <div className="card-title"><AlertTriangle size={14} /> Recent Errors <span className="gold">({errors.length})</span></div>
          <div className="row" style={{ gap: 4 }}>
            {errors.length > 0 && (
              <>
                <button className="btn btn-sm" onClick={copyAll}>
                  {copied === 'all' ? <Check size={11} /> : <Copy size={11} />} Copy all
                </button>
                <button className="btn btn-sm btn-danger" onClick={onClear}>
                  <Trash2 size={11} /> Clear
                </button>
              </>
            )}
            <button className="btn btn-sm btn-ghost" onClick={onClose} aria-label="Close error drawer">
              <X size={13} />
            </button>
          </div>
        </div>
        <div className="error-drawer-body">
          {errors.length === 0 ? (
            <div className="empty">No errors logged this session ✓</div>
          ) : errors.map((err) => (
            <div className="error-card" key={err.id}>
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <span className={`status-pill ${err.status >= 500 || !err.status ? 'failed' : ''}`}>
                  {err.status || 'NET'}
                </span>
                <span className="tiny muted mono">{new Date(err.time).toLocaleTimeString()}</span>
              </div>
              <div className="item-title" style={{ marginTop: 6 }}>{err.message}</div>
              <div className="tiny muted mono" style={{ wordBreak: 'break-all' }}>{err.method} {err.url}</div>
              <div className="row" style={{ marginTop: 8 }}>
                <button
                  className="btn btn-sm"
                  onClick={() => setExpanded(expanded === err.id ? null : err.id)}
                  aria-expanded={expanded === err.id}
                >
                  {expanded === err.id ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                  {expanded === err.id ? 'Hide raw JSON' : 'Raw JSON'}
                </button>
                <button className="btn btn-sm" onClick={() => copyOne(err)}>
                  {copied === err.id ? <Check size={11} /> : <Copy size={11} />}
                  {copied === err.id ? 'Copied' : 'Copy Error'}
                </button>
              </div>
              {expanded === err.id && <pre className="error-json">{errorReport(err)}</pre>}
            </div>
          ))}
        </div>
      </aside>
    </div>
  )
}
