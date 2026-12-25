import React, { useState } from 'react'
import { Trash2, Eye, HardDrive, ShieldCheck } from 'lucide-react'
import { api } from '../api.js'

const UNITS = ['years', 'months', 'days', 'hours', 'minutes', 'seconds']

export default function RetentionPanel({ project, retention, onChanged, notify }) {
  const [ttl, setTtl] = useState(retention || {})
  const [preview, setPreview] = useState(null)
  const [tempPreview, setTempPreview] = useState(null)
  const [busy, setBusy] = useState(false)

  const save = async () => {
    try {
      const body = Object.fromEntries(UNITS.map((u) => [u, Number(ttl[u]) || 0]))
      await api.put(`/api/projects/${project.id}/retention`, body)
      notify('TTL policy saved')
      onChanged()
    } catch (e) { notify(e.message, true) }
  }
  const dryRun = async () => {
    try {
      const r = await api.get(`/api/projects/${project.id}/retention/preview`)
      setPreview(r)
      notify(r.configured ? `Dry-run: ${r.count} files · ${r.total_mb} MB` : r.message)
    } catch (e) { notify(e.message, true) }
  }
  const run = async () => {
    setBusy(true)
    try {
      const r = await api.post(`/api/projects/${project.id}/retention/run`, {})
      notify(`Deleted ${r.deleted ?? 0} files, freed ${r.freed_mb ?? 0} MB · SQLite & Excel preserved`)
      setPreview(null)
      onChanged()
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }
  const cleanDry = async () => {
    const r = await api.post('/api/system/clean-temp?dry_run=true', {})
    setTempPreview(r)
    notify(`Temp files: ${r.count} · ${r.total_mb} MB`)
  }
  const cleanNow = async () => {
    try {
      const r = await api.post('/api/system/clean-temp?dry_run=false', {})
      notify(`Cleaned ${r.count} temp files · ${r.total_mb} MB freed`)
      setTempPreview(null)
      onChanged()
    } catch (e) { notify(e.message, true) }
  }

  return (
    <div className="wide-grid">
      <div className="card">
        <div className="card-head">
          <div className="card-title"><Trash2 size={14} /> <span className="card-num">16</span> Custom TTL Auto-Delete</div>
          <span className="tiny mono gold">{retention?.total_seconds ?? 0}s</span>
        </div>
        <p className="small muted" style={{ marginTop: 0 }}>
          Expire exported clips after a precise duration. SQLite records and the Excel tracker are always preserved.
        </p>
        <div className="grid-3">
          {UNITS.map((u) => (
            <div className="field" key={u}>
              <label>{u}</label>
              <input type="number" min="0" value={ttl[u] ?? 0} onChange={(e) => setTtl((o) => ({ ...o, [u]: Number(e.target.value) }))} />
            </div>
          ))}
        </div>
        <div className="row row-wrap">
          <button className="btn btn-primary" onClick={save}>Save policy</button>
          <button className="btn" onClick={dryRun}><Eye size={12} /> Dry-Run Preview</button>
          <button className="btn btn-danger" onClick={run} disabled={busy || !retention?.total_seconds}>
            <Trash2 size={12} /> Delete expired
          </button>
        </div>
        {preview && (
          <div style={{ marginTop: 14 }}>
            <div className="tiny gold mono" style={{ marginBottom: 6 }}>
              DRY RUN · {preview.count ?? 0} FILES · {preview.total_mb ?? 0} MB
            </div>
            <div className="item-list" style={{ maxHeight: 200 }}>
              {(preview.files || []).map((f) => <div key={f} className="item mono tiny">{f}</div>)}
              {!preview.files?.length && <div className="empty">No files eligible for deletion</div>}
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-head">
          <div className="card-title"><HardDrive size={14} /> <span className="card-num">17</span> tmp_work Cleanup</div>
        </div>
        <p className="small muted" style={{ marginTop: 0 }}>
          Downloads, intermediate renders, slides and previews live in <span className="mono">tmp_work/</span>.
          Cleaning them never touches finished clips in <span className="mono">exports/</span>.
        </p>
        <div className="row">
          <button className="btn" onClick={cleanDry}><Eye size={12} /> Preview temp files</button>
          <button className="btn btn-danger" onClick={cleanNow}><Trash2 size={12} /> Clean now</button>
        </div>
        {tempPreview && (
          <div className="item mono small" style={{ marginTop: 12 }}>
            {tempPreview.count} files · {tempPreview.total_mb} MB
          </div>
        )}
        <div className="item row" style={{ marginTop: 16, gap: 9 }}>
          <ShieldCheck size={15} className="ok" />
          <span className="small">Protected: <span className="mono">data/emc2.db</span>, <span className="mono">analytics/emc2_tracker.xlsx</span></span>
        </div>
      </div>
    </div>
  )
}
