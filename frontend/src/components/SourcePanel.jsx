import React, { useState } from 'react'
import { Link2, Upload, ScanLine, ShieldCheck, FileVideo } from 'lucide-react'
import { api, fmtTime } from '../api.js'
import { validateUrl } from '../urlUtils.js'

export default function SourcePanel({
  projectId, project, sources, activeSource, onSelect, onChanged, notify,
}) {
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const [deleteRaw, setDeleteRaw] = useState(false)
  const urlError = url.trim() ? validateUrl(url) : ''

  const addUrl = async () => {
    const invalid = validateUrl(url)
    if (invalid) {
      if (url.trim()) notify(invalid, true)
      return
    }
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      fd.append('url', url.trim())
      const s = await api.form('/api/sources/url', fd)
      setUrl('')
      notify(`Imported: ${s.source_name}`)
      onSelect(s.id)
      await onChanged()
      autoTranscribe(s.id)
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }

  const upload = async (file) => {
    if (!file) return
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      fd.append('file', file)
      const s = await api.form('/api/sources/upload', fd)
      notify(`Loaded local file: ${s.source_name}`)
      onSelect(s.id)
      await onChanged()
      autoTranscribe(s.id)
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }

  // Auto-transcribe runs in the background when the project preference is ON.
  const autoTranscribe = (sourceId) => {
    if (!project?.auto_transcribe) return
    api.post(`/api/sources/${sourceId}/transcribe`, {})
      .then((r) => notify(`Auto-transcribed ${r.words.length} words (${r.model_version})`))
      .catch((e) => notify(`Auto-transcribe failed: ${e.message}`, true))
  }

  const transcribe = async () => {
    if (!activeSource) return
    setBusy(true)
    try {
      const r = await api.post(`/api/sources/${activeSource.id}/transcribe`, {})
      notify(`Transcribed ${r.words.length} words (${r.model_version})`)
      await onChanged()
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div className="card-title"><ScanLine size={14} /> <span className="card-num">01</span> Source</div>
          <span className="tiny muted">URL / STREAM / FILE</span>
        </div>
        <div className="field">
          <label htmlFor="emc2-source-url">YouTube or stream URL</label>
          <div className="row">
            <input id="emc2-source-url" type="url" value={url} onChange={(e) => setUrl(e.target.value)}
              placeholder="https://youtube.com/watch?v=..." onKeyDown={(e) => e.key === 'Enter' && addUrl()}
              aria-invalid={!!urlError} aria-describedby="emc2-source-url-hint" />
            <button className="btn btn-primary" onClick={addUrl}
              disabled={busy || !url.trim() || !!urlError} title="Download with yt-dlp">
              <Link2 size={13} /> {busy ? 'Working…' : 'Add'}
            </button>
          </div>
          <div id="emc2-source-url-hint" className={`field-hint ${urlError ? 'error' : ''}`}>
            {urlError || 'Supports YouTube, public streams and yt-dlp extractors. Failures explain the exact reason.'}
          </div>
        </div>
        <label
          htmlFor="emc2-file"
          className={`empty ${drag ? 'active' : ''}`}
          style={{ display: 'block', padding: '18px 10px', borderColor: drag ? 'var(--gold)' : undefined, cursor: 'pointer' }}
          onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files[0]) }}
        >
          <Upload size={18} className="gold" />
          <div>{busy ? 'Working…' : 'Drop local .mp4 / .mkv / .mov / .webm'}</div>
          <div className="tiny">{busy ? 'Downloading / probing source, please wait' : 'or click to browse'}</div>
          <input id="emc2-file" type="file" accept="video/*,audio/*" hidden disabled={busy}
            onChange={(e) => upload(e.target.files[0])} />
        </label>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="card-title"><FileVideo size={14} /> <span className="card-num">02</span> Library</div>
          <span className="tiny muted">{sources.length} SOURCES</span>
        </div>
        <div className="item-list" style={{ maxHeight: 300 }}>
          {sources.length === 0 && <div className="empty">No sources yet</div>}
          {sources.map((s) => (
            <div key={s.id} className={`item ${activeSource?.id === s.id ? 'active' : ''}`}
              onClick={() => onSelect(s.id)} style={{ cursor: 'pointer' }}>
              <div className="item-title">{s.source_name}</div>
              <div className="row tiny muted mono" style={{ gap: 10 }}>
                <span>{s.kind.toUpperCase()}</span>
                <span>{fmtTime(s.duration_sec)}</span>
                {s.width ? <span>{s.width}×{s.height}</span> : null}
              </div>
            </div>
          ))}
        </div>
      </div>

      {activeSource && (
        <div className="card">
          <div className="card-head">
            <div className="card-title"><ShieldCheck size={14} /> <span className="card-num">03</span> Rights & Speech</div>
          </div>
          <label className="check" style={{ marginBottom: 10 }}>
            <input type="checkbox" checked={!!activeSource.rights_confirmed}
              onChange={async (e) => {
                await api.patch(`/api/sources/${activeSource.id}/rights`, { rights_confirmed: e.target.checked })
                await onChanged()
              }} />
            <span>I have rights to clip this source</span>
          </label>
          <label className="check" style={{ marginBottom: 10 }}>
            <input type="checkbox" checked={deleteRaw}
              onChange={async (e) => {
                setDeleteRaw(e.target.checked)
                if (!e.target.checked) return
                const ok = window.confirm(`Delete the raw source file for "${activeSource.source_name}"? Exported clips and SQLite records are kept.`)
                if (!ok) { setDeleteRaw(false); return }
                try {
                  await api.delete(`/api/sources/${activeSource.id}/raw`)
                  notify('Raw source file deleted')
                  await onChanged()
                } catch (err) {
                  notify(err.message, true)
                } finally {
                  setDeleteRaw(false)
                }
              }} />
            <span>Delete raw source after export</span>
          </label>
          <button className="btn btn-block" onClick={transcribe} disabled={busy}>
            <ScanLine size={13} /> {busy ? 'Working…' : 'Transcribe word timestamps'}
          </button>
          <div className="tiny muted mono" style={{ marginTop: 9 }}>
            faster-whisper · int8 · VAD · word-level JSON
          </div>
        </div>
      )}
    </div>
  )
}
