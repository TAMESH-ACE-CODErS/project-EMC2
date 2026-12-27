import React, { useEffect, useState } from 'react'
import { Layers, Check, X, Edit3, Send, Sparkles, Play, Download, Trash2, Copy } from 'lucide-react'
import { api, fmtTime } from '../api.js'
import ScoreBadge from './ScoreBadge.jsx'

export default function ReviewDeck({
  project, clips, candidates, onChanged, onResearch, notify,
}) {
  const [view, setView] = useState('clips')
  const [selectedId, setSelectedId] = useState(null)
  const [editGenre, setEditGenre] = useState('')
  const [editing, setEditing] = useState(false)
  const [checkedIds, setCheckedIds] = useState([])
  const [clipChecked, setClipChecked] = useState([])
  const [bulkBusy, setBulkBusy] = useState(false)
  const [dlBusy, setDlBusy] = useState(false)
  const [delBusy, setDelBusy] = useState(false)
  const [noteDraft, setNoteDraft] = useState('')
  const [channelDraft, setChannelDraft] = useState('')

  const list = view === 'clips' ? clips : candidates
  const selected = list.find((x) => x.id === selectedId) || list[0] || null

  useEffect(() => {
    setNoteDraft(selected?.reuse_note || '')
    setChannelDraft(selected?.target_channel || '')
  }, [selected?.id, selected?.reuse_note, selected?.target_channel])

  const toggleCandidate = (id, ev) => {
    ev.stopPropagation()
    setCheckedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }
  const toggleClip = (id, ev) => {
    ev.stopPropagation()
    setClipChecked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const bulk = async (action) => {
    if (!checkedIds.length) return
    try {
      const r = await api.post('/api/clips/candidates/bulk', { ids: checkedIds, action })
      notify(`${action === 'accept' ? 'Accepted' : 'Rejected'} ${r.updated} candidates`)
      setCheckedIds([])
      await onChanged()
    } catch (e) { notify(e.message, true) }
  }

  const exportSelected = async () => {
    if (!checkedIds.length) return
    setBulkBusy(true)
    try {
      const r = await api.post('/api/clips/candidates/export', {
        ids: checkedIds, project_id: project.id,
      })
      const failNote = r.failures?.length ? ` · ${r.failures.length} failed` : ''
      notify(`Exported ${r.exported.length} clips${failNote}`, !!r.failures?.length)
      setCheckedIds([])
      await onChanged()
    } catch (e) { notify(e.message, true) } finally { setBulkBusy(false) }
  }

  const downloadSelected = async () => {
    if (!clipChecked.length) return
    setDlBusy(true)
    try {
      const res = await fetch('/api/clips/batch-download', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ clip_ids: clipChecked }),
      })
      if (!res.ok) {
        let msg = 'Download failed'
        try { const j = await res.json(); msg = j.detail || msg } catch {}
        throw new Error(msg)
      }
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'emc2_clips.zip'
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
      notify(`Downloaded ${clipChecked.length} clip(s) as .zip`)
    } catch (e) { notify(e.message, true) } finally { setDlBusy(false) }
  }

  const deleteSelected = async () => {
    if (!clipChecked.length) return
    setDelBusy(true)
    try {
      const preview = await api.post('/api/clips/batch-delete', { clip_ids: clipChecked, dry_run: true })
      const ok = window.confirm(
        `Delete ${preview.deleted_count} clip(s) and remove their media files?\n\nThis will free about ${preview.freed_mb} MB. This cannot be undone.`
      )
      if (!ok) return
      const r = await api.post('/api/clips/batch-delete', { clip_ids: clipChecked })
      notify(`Deleted ${r.deleted_count} clip(s) · freed ${r.freed_mb} MB`)
      setClipChecked([])
      if (selected && clipChecked.includes(selected.id)) setSelectedId(null)
      await onChanged()
    } catch (e) { notify(e.message, true) } finally { setDelBusy(false) }
  }

  const saveReuse = async () => {
    if (!selected || view !== 'clips') return
    try {
      await api.patch(`/api/clips/${selected.id}`, {
        reuse_note: noteDraft,
        target_channel: channelDraft,
      })
      notify('Reuse note saved')
      await onChanged()
    } catch (e) { notify(e.message, true) }
  }

  const copyDescription = async () => {
    if (!selected) return
    const parts = [selected.filename || `Clip #${selected.id}`]
    if (selected.start_sec != null) parts.push(`${fmtTime(selected.start_sec)} → ${fmtTime(selected.end_sec)}`)
    if (selected.reuse_note) parts.push(selected.reuse_note)
    const tags = (selected.target_channel
      ? [`#${String(selected.target_channel).replace(/^#/, '')}`]
      : ['#shorts', '#clips'])
    const text = [...parts, tags.join(' ')].join('\n')
    try {
      if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text)
      else {
        const ta = document.createElement('textarea')
        ta.value = text
        document.body.appendChild(ta)
        ta.select()
        document.execCommand('copy')
        ta.remove()
      }
      notify('Description + hashtags copied')
    } catch (e) { notify(e.message, true) }
  }

  const act = async (status) => {
    if (!selected || view !== 'clips') return
    try {
      await api.patch(`/api/clips/${selected.id}`, { status })
      notify(`Clip #${selected.id} → ${status}`)
      await onChanged()
    } catch (e) { notify(e.message, true) }
  }
  const saveEdit = async () => {
    if (!selected || !editGenre.trim()) return
    try {
      await api.patch(`/api/clips/${selected.id}`, { confirmed_genre: editGenre.trim().toLowerCase() })
      setEditing(false)
      notify(`Confirmed genre: ${editGenre}`)
      await onChanged()
    } catch (e) { notify(e.message, true) }
  }
  const queueSelected = async () => {
    if (!selected) return
    try {
      const r = await api.post('/api/publish/queue', {
        clip_id: selected.id, project_id: project.id, approved: true,
        description: selected.reuse_note || undefined,
      })
      notify(r.queued ? `Queued clip #${selected.id}` : `Blocked: ${r.reasons.join('; ')}`, !r.queued)
      await onChanged()
    } catch (e) { notify(e.message, true) }
  }

  useEffect(() => {
    if (project.mode !== 'semi_auto' || view !== 'clips' || editing) return
    const onKey = (e) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return
      if (e.key.toLowerCase() === 'a') act('approved')
      if (e.key.toLowerCase() === 'r') act('rejected')
      if (e.key.toLowerCase() === 'e') { setEditing(true); setEditGenre(selected?.confirmed_genre || selected?.predicted_genre || '') }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [project.mode, view, editing, selected?.id])

  const overlapCount = (x) => {
    try { return x?.overlap_info ? Object.keys(JSON.parse(x.overlap_info)).length : 0 } catch { return 0 }
  }

  return (
    <div className="card">
      <div className="card-head">
        <div className="card-title"><Layers size={14} /> <span className="card-num">07</span> Review Deck</div>
        <div className="mode-pill">
          <button className={view === 'clips' ? 'active' : ''} onClick={() => setView('clips')}>Clips ({clips.length})</button>
          <button className={view === 'candidates' ? 'active' : ''} onClick={() => setView('candidates')}>Candidates ({candidates.length})</button>
        </div>
      </div>

      {project.mode === 'semi_auto' && view === 'clips' && (
        <div className="row row-wrap" style={{ marginBottom: 12, gap: 8 }}>
          <span className="tiny muted mono">KEYBOARD TRIAGE</span>
          <span className="keycap">A</span><span className="tiny muted">Approve</span>
          <span className="keycap">R</span><span className="tiny muted">Reject</span>
          <span className="keycap">E</span><span className="tiny muted">Edit</span>
        </div>
      )}

      {view === 'clips' && clips.length > 0 && (
        <div className="row row-wrap" style={{ marginBottom: 12, gap: 8 }}>
          <button className="btn btn-sm" onClick={() => setClipChecked(clips.map((x) => x.id))}>Select all</button>
          <button className="btn btn-sm" disabled={!clipChecked.length} onClick={() => setClipChecked([])}>Clear</button>
          <button className="btn btn-sm" disabled={!clipChecked.length || dlBusy} onClick={downloadSelected}>
            <Download size={11} /> {dlBusy ? 'Zipping…' : `Download selected (.zip)${clipChecked.length ? ` (${clipChecked.length})` : ''}`}
          </button>
          <button className="btn btn-sm btn-danger" disabled={!clipChecked.length || delBusy} onClick={deleteSelected}>
            <Trash2 size={11} /> {delBusy ? 'Deleting…' : 'Delete selected'}
          </button>
        </div>
      )}

      {view === 'candidates' && candidates.length > 0 && (
        <div className="row row-wrap" style={{ marginBottom: 12, gap: 8 }}>
          <button className="btn btn-sm" onClick={() => setCheckedIds(candidates.map((x) => x.id))}>
            Select all
          </button>
          <button className="btn btn-sm" disabled={!checkedIds.length}
            onClick={() => setCheckedIds([])}>Clear</button>
          <button className="btn btn-sm" disabled={!checkedIds.length} onClick={() => bulk('accept')}>
            <Check size={11} /> Accept selected ({checkedIds.length})
          </button>
          <button className="btn btn-sm" disabled={!checkedIds.length} onClick={() => bulk('reject')}>
            <X size={11} /> Reject selected
          </button>
          <button className="btn btn-sm btn-primary" disabled={!checkedIds.length || bulkBusy} onClick={exportSelected}>
            <Send size={11} /> {bulkBusy ? 'Rendering…' : 'Export selected'}
          </button>
        </div>
      )}

      <div className="item-list" style={{ maxHeight: 520 }}>
        {list.length === 0 && <div className="empty">No {view} yet</div>}
        {list.map((x) => (
          <div key={x.id} className={`item ${selected?.id === x.id ? 'active' : ''}`}
            onClick={() => setSelectedId(x.id)} style={{ cursor: 'pointer' }}>
            <div className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
              <div className="row" style={{ gap: 8, minWidth: 0 }}>
                {view === 'candidates' && (
                  <label className="check" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" checked={checkedIds.includes(x.id)}
                      onClick={(e) => toggleCandidate(x.id, e)} onChange={() => {}}
                      aria-label="Select candidate" />
                  </label>
                )}
                {view === 'clips' && (
                  <label className="check" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" checked={clipChecked.includes(x.id)}
                      onClick={(e) => toggleClip(x.id, e)} onChange={() => {}}
                      aria-label="Select clip" />
                  </label>
                )}
                <div className="item-title mono" style={{ fontSize: 11 }}>
                  {view === 'clips' ? x.filename : `${fmtTime(x.start_sec)} → ${fmtTime(x.end_sec)}`}
                </div>
              </div>
              <div className="row" style={{ gap: 6, flexShrink: 0 }}>
                {view === 'clips' && overlapCount(x) > 0 && (
                  <span className="badge badge-reuse" title={x.reuse_note || 'Shares timeline with another clip'}>REUSED SEGMENT</span>
                )}
                <span className={`status-pill ${x.status || x.gate_status || ''}`}>
                  {x.status || x.gate_status}
                </span>
              </div>
            </div>
            {view === 'clips' ? (
              <ScoreBadge clip={x} />
            ) : (
              <div className="row tiny mono" style={{ gap: 8, marginTop: 4 }}>
                <span className="gold">{x.predicted_genre} {x.genre_confidence?.toFixed(1)}%</span>
                {x.reject_reason && <span className="danger" title={x.reject_reason}>below gate</span>}
                {overlapCount(x) > 0 && <span className="badge badge-reuse">overlaps {overlapCount(x)}</span>}
              </div>
            )}
            <div className="tiny muted mono" style={{ marginTop: 5 }}>
              {view === 'clips'
                ? `${x.aspect_ratio} · ${x.captions_enabled ? 'CC' : 'no CC'} · ${x.watermark_preset_id ? 'WM' : 'no WM'}${x.target_channel ? ` · → ${x.target_channel}` : ''}`
                : (x.quality_json ? `cue ${x.quality_json.cue_score ?? 'N/A'}` : '')}
            </div>
            {view === 'clips' && x.thumb_path && (
              <img src={`/api/clips/${x.id}/thumbnail`} alt="" style={{
                width: '100%', maxHeight: 96, objectFit: 'contain', marginTop: 6,
                border: '1px solid var(--line-soft)', background: '#000',
              }} />
            )}
          </div>
        ))}
      </div>

      {selected && view === 'clips' && (
        <div style={{ borderTop: '1px solid var(--line-soft)', marginTop: 12, paddingTop: 12 }}>
          {selected.overlap_info && (
            <div className="reuse-note" style={{ marginBottom: 10 }}>
              <div className="tiny gold mono" style={{ marginBottom: 4 }}>REUSED SEGMENT · avoid reposting the same angle on one channel</div>
              <div className="tiny muted" style={{ marginBottom: 8 }}>{selected.reuse_note || 'Shares timeline with another asset.'}</div>
              <div className="row row-wrap" style={{ gap: 8 }}>
                <input type="text" value={noteDraft} onChange={(e) => setNoteDraft(e.target.value)}
                  placeholder="Reuse note (editable, for cross-channel posting)" style={{ flex: 1, minWidth: 180 }} />
                <input type="text" value={channelDraft} onChange={(e) => setChannelDraft(e.target.value)}
                  placeholder="Target channel (optional)" style={{ width: 180 }} />
                <button className="btn btn-sm" onClick={saveReuse}>Save note</button>
              </div>
            </div>
          )}
          {editing ? (
            <div className="row">
              <input type="text" value={editGenre} onChange={(e) => setEditGenre(e.target.value)}
                placeholder="Confirm genre" onKeyDown={(e) => e.key === 'Enter' && saveEdit()} />
              <button className="btn btn-primary btn-sm" onClick={saveEdit}>Save</button>
              <button className="btn btn-sm" onClick={() => setEditing(false)}>Cancel</button>
            </div>
          ) : (
            <div className="row row-wrap">
              <a className="btn btn-sm" href={`/api/clips/${selected.id}/file`} target="_blank" rel="noreferrer">
                <Play size={11} /> Play
              </a>
              <button className="btn btn-sm" onClick={() => act('approved')}><Check size={11} /> A</button>
              <button className="btn btn-sm" onClick={() => act('rejected')}><X size={11} /> R</button>
              <button className="btn btn-sm" onClick={() => { setEditing(true); setEditGenre(selected.confirmed_genre || selected.predicted_genre || '') }}>
                <Edit3 size={11} /> E
              </button>
              <button className="btn btn-sm" onClick={copyDescription}><Copy size={11} /> Copy Description + Hashtags</button>
              <button className="btn btn-sm" onClick={() => onResearch?.(selected)}><Sparkles size={11} /> Research</button>
              <button className="btn btn-sm btn-primary" onClick={queueSelected}><Send size={11} /> Queue</button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
