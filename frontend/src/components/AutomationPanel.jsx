import React, { useEffect, useState } from 'react'
import { Shield, Send, RefreshCw, ExternalLink, Package, Lock } from 'lucide-react'
import { api } from '../api.js'
import FieldOwnership from './FieldOwnership.jsx'

export default function AutomationPanel({
  project, guardrails, queue, oauth, killSwitch, onChanged, notify,
}) {
  const [g, setG] = useState({})
  const [busy, setBusy] = useState(false)
  useEffect(() => { setG(guardrails || {}) }, [guardrails?.project_id, JSON.stringify(guardrails)])

  const set = (k, v) => setG((o) => ({ ...o, [k]: v }))
  const save = async () => {
    try {
      await api.patch(`/api/projects/${project.id}/guardrails`, {
        daily_target: Number(g.daily_target), weekly_target: Number(g.weekly_target),
        monthly_target: Number(g.monthly_target), max_clips_per_day: Number(g.max_clips_per_day),
        publish_windows: String(g.publish_windows || '').split(',').map((x) => x.trim()).filter(Boolean),
        api_spend_cap_usd: Number(g.api_spend_cap_usd),
        approval_threshold_pct: Number(g.approval_threshold_pct),
        max_failed_retries: Number(g.max_failed_retries),
        duplicate_check_enabled: !!g.duplicate_check_enabled,
        rights_confirmed: !!g.rights_confirmed,
        paused: !!g.paused,
      })
      notify('Guardrails saved')
      onChanged()
    } catch (e) { notify(e.message, true) }
  }
  const connect = async () => {
    try {
      const r = await api.get('/api/publish/oauth/start')
      window.open(r.authorization_url, '_blank')
    } catch (e) { notify(e.message, true) }
  }
  const run = async () => {
    setBusy(true)
    try {
      const r = await api.post('/api/publish/run', {})
      notify(`Publisher: ${r.ran ? `${r.published} published, ${r.fallback} fallback, ${r.blocked} blocked` : r.blocked}`)
      onChanged()
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }
  const refresh = async () => {
    try { const r = await api.post('/api/publish/metrics/refresh', {}); notify(`${r.updated} metrics updated`) }
    catch (e) { notify(e.message, true) }
  }

  return (
    <div className="wide-grid">
      <div className="card">
        <div className="card-head">
          <div className="card-title"><Shield size={14} /> <span className="card-num">13</span> Automation Guardrails</div>
          <span className={`status-pill ${project.mode === 'auto' ? 'approved' : ''}`}>{project.mode} MODE</span>
        </div>
        {killSwitch && <div className="item danger" style={{ marginBottom: 12 }}>PAUSE ALL is engaged — no automated action can run.</div>}
        <div className="grid-3">
          <div className="field"><label>Daily target</label><input type="number" value={g.daily_target ?? 3} onChange={(e) => set('daily_target', e.target.value)} /></div>
          <div className="field"><label>Weekly target</label><input type="number" value={g.weekly_target ?? 15} onChange={(e) => set('weekly_target', e.target.value)} /></div>
          <div className="field"><label>Monthly target</label><input type="number" value={g.monthly_target ?? 60} onChange={(e) => set('monthly_target', e.target.value)} /></div>
        </div>
        <div className="grid-3">
          <div className="field"><label>Max clips / day</label><input type="number" value={g.max_clips_per_day ?? 5} onChange={(e) => set('max_clips_per_day', e.target.value)} /></div>
          <div className="field"><label>Approval threshold %</label><input type="number" value={g.approval_threshold_pct ?? 75} onChange={(e) => set('approval_threshold_pct', e.target.value)} /></div>
          <div className="field"><label>API spend cap ($)</label><input type="number" step="0.5" value={g.api_spend_cap_usd ?? 0} onChange={(e) => set('api_spend_cap_usd', e.target.value)} /></div>
        </div>
        <div className="field">
          <label>Publishing time windows (UTC HH:MM-HH:MM, comma separated)</label>
          <input value={typeof g.publish_windows === 'string' ? g.publish_windows : (g.publish_windows || []).join(', ')}
            onChange={(e) => set('publish_windows', e.target.value)} placeholder="09:00-12:00, 17:00-21:00" />
        </div>
        <div className="field"><label>Failed upload retries</label>
          <input type="number" value={g.max_failed_retries ?? 3} onChange={(e) => set('max_failed_retries', e.target.value)} />
        </div>
        <div className="row row-wrap" style={{ marginBottom: 12 }}>
          <label className="check"><input type="checkbox" checked={!!g.rights_confirmed} onChange={(e) => set('rights_confirmed', e.target.checked)} /> Rights confirmed</label>
          <label className="check"><input type="checkbox" checked={!!g.duplicate_check_enabled} onChange={(e) => set('duplicate_check_enabled', e.target.checked)} /> Duplicate check</label>
          <label className="check"><input type="checkbox" checked={!!g.paused} onChange={(e) => set('paused', e.target.checked)} /> Pause automation</label>
        </div>
        <button className="btn btn-primary btn-block" onClick={save}><Lock size={12} /> Save guardrails</button>
        <div className="tiny muted mono" style={{ marginTop: 10 }}>
          Automatic never means unrestricted. Export Bundle fallback is created when OAuth or quota blocks an upload.
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="card-title"><Send size={14} /> <span className="card-num">14</span> Publisher & Queue</div>
          <span className="tiny mono muted">{queue.length} ITEMS</span>
        </div>
        <div className="row row-wrap" style={{ marginBottom: 12 }}>
          <button className="btn btn-sm" onClick={connect}>
            <ExternalLink size={11} /> {oauth?.connected ? 'YouTube connected' : 'Connect YouTube OAuth'}
          </button>
          <button className="btn btn-sm btn-primary" onClick={run} disabled={busy}><Send size={11} /> Run publisher</button>
          <button className="btn btn-sm" onClick={refresh}><RefreshCw size={11} /> Poll metrics</button>
        </div>
        <div className="item-list" style={{ maxHeight: 440 }}>
          {queue.length === 0 && <div className="empty">Queue clips from the Review Deck to publish</div>}
          {queue.map((q) => (
            <div key={q.id} className="item">
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <span className="mono small">#{q.id} · clip {q.clip_id} · {q.platform}</span>
                <span className={`status-pill ${q.status}`}>{q.status}</span>
              </div>
              <div className="tiny mono muted" style={{ marginTop: 4 }}>
                retries {q.retries} · {q.scheduled_at}
              </div>
              {q.error && <div className="tiny danger" style={{ marginTop: 4 }}>{q.error}</div>}
              {q.remote_url && <a className="tiny gold" href={q.remote_url} target="_blank" rel="noreferrer">{q.remote_url}</a>}
              <div style={{ marginTop: 6 }}>
                <button className="btn btn-sm btn-ghost" onClick={async () => {
                  const r = await api.post(`/api/publish/export-bundle/${q.id}`, {})
                  notify(`Export bundle: ${r.bundle.split(/[\\/]/).pop()}`)
                }}><Package size={10} /> Export bundle</button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {project.mode === 'semi_auto' && (
        <div style={{ gridColumn: '1 / -1' }}>
          <FieldOwnership project={project} onChanged={onChanged} notify={notify} />
        </div>
      )}
    </div>
  )
}
