import React, { useState } from 'react'
import { BookOpenCheck, Check, X, ShieldAlert, Lightbulb } from 'lucide-react'
import { api } from '../api.js'

export default function ResearchPanel({ suggestions, activeClip, onChanged, notify }) {
  const [text, setText] = useState('')
  const [web, setWeb] = useState(false)
  const [busy, setBusy] = useState(false)
  const [deciding, setDeciding] = useState(null)
  const [selected, setSelected] = useState(null)

  const run = async () => {
    setBusy(true)
    try {
      const r = await api.post('/api/research', {
        clip_id: activeClip?.id ?? null, transcript_text: text, web_research: web,
      })
      setSelected(r)
      notify(`Suggestions generated (${r.source})`)
      await onChanged()
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }
  const decide = async (id, decision) => {
    if (deciding) return
    setDeciding(id)
    try {
      await api.patch(`/api/research/${id}/decision`, { decision })
      notify(`Marked ${decision}`)
      setSelected((s) => s && s.id === id ? { ...s, user_decision: decision } : s)
      onChanged()
    } catch (e) { notify(e.message, true) } finally { setDeciding(null) }
  }
  const s = selected || suggestions[0] || null

  return (
    <div className="wide-grid">
      <div className="card">
        <div className="card-head">
          <div className="card-title"><BookOpenCheck size={14} /> <span className="card-num">12</span> Research & Content Suggestions</div>
        </div>
        <div className="field">
          <label>Transcript / moment context (blank uses selected clip transcript)</label>
          <textarea value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Paste transcript words or leave blank to use the active clip…" />
        </div>
        <div className="row row-wrap" style={{ marginBottom: 12 }}>
          <label className="check"><input type="checkbox" checked={web} onChange={(e) => setWeb(e.target.checked)} /> Optional web research</label>
          {activeClip && <span className="tiny mono gold">CLIP #{activeClip.id} · {activeClip.filename}</span>}
        </div>
        <button className="btn btn-primary btn-block" onClick={run} disabled={busy}>
          <Lightbulb size={13} /> {busy ? 'Analysing…' : 'Generate suggestions'}
        </button>
        <div className="tiny muted mono" style={{ marginTop: 10 }}>
          [VERIFIED] facts come strictly from transcript. Titles, hooks, captions and voiceovers are [CREATIVE] ideas.
        </div>
        <div className="item-list" style={{ maxHeight: 320, marginTop: 12 }}>
          {suggestions.map((x) => (
            <div key={x.id} className={`item ${s?.id === x.id ? 'active' : ''}`}
              onClick={() => setSelected(x)} style={{ cursor: 'pointer' }}>
              <div className="item-title">{x.title || '(no title)'}</div>
              <div className="row tiny mono" style={{ justifyContent: 'space-between' }}>
                <span className="muted">{x.user_decision}</span>
                <span className="gold">{x.source || 'local'}</span>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="card-title"><ShieldAlert size={14} /> Verified vs Creative</div>
          {s && <span className="status-pill">{s.user_decision}</span>}
        </div>
        {!s ? <div className="empty">Run Research or choose a saved suggestion</div> : (
          <div className="stack" style={{ gap: 12 }}>
            <div>
              <div className="tiny gold mono" style={{ marginBottom: 6 }}>[VERIFIED] TRANSCRIPT FACTS</div>
              {(s.verified_facts || []).length ? (s.verified_facts || []).map((f, i) => (
                <div key={i} className="item small" style={{ marginBottom: 5 }}>{f}</div>
              )) : <div className="tiny muted">No speech detected</div>}
            </div>
            <div>
              <div className="tiny ok mono" style={{ marginBottom: 6 }}>[CREATIVE] SUGGESTIONS</div>
              <div className="field"><label>Title</label><div className="mono small">{s.title}</div></div>
              <div className="field"><label>Caption versions</label>
                {(s.caption_versions || []).map((c, i) => <div key={i} className="small" style={{ marginBottom: 4 }}>{c}</div>)}
              </div>
              <div className="field"><label>Hashtags</label><div className="mono small gold">{(s.hashtags || []).join(' ')}</div></div>
              <div className="field"><label>Hook / Voiceover / Platform</label>
                <div className="small">{s.hook}</div>
                <div className="small muted">{s.voiceover_idea}</div>
                <div className="small muted">{s.platform}</div>
              </div>
            </div>
            {s.performance_note && <div className="item tiny muted">{s.performance_note}</div>}
            <div className="row">
              <button className="btn btn-sm" onClick={() => decide(s.id, 'accepted')} disabled={deciding !== null}><Check size={11} /> {deciding ? '…' : 'Accept'}</button>
              <button className="btn btn-sm btn-danger" onClick={() => decide(s.id, 'rejected')} disabled={deciding !== null}><X size={11} /> {deciding ? '…' : 'Reject'}</button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
