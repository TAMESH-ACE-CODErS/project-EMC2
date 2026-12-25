import React, { useState } from 'react'
import {
  Activity, ArrowRight, CheckCircle2, FolderOpen, HardDrive, Link2, Plus,
  Power, Scissors, ShieldAlert, Sparkles, Trash2, Upload,
} from 'lucide-react'
import { api } from '../api.js'
import { validateUrl } from '../urlUtils.js'

const MODE_INFO = [
  ['manual', 'Manual', 'AI scoring is off. You choose every moment, genre and export setting.'],
  ['semi_auto', 'Semi-Auto', 'AI proposes moments, genres and scores — you approve or edit each field.'],
  ['auto', 'Auto', 'Pipeline runs within your guardrails, approval threshold and PAUSE ALL switch.'],
]

const EMPTY_PROJECT = {
  name: '', description: '', mode: 'semi_auto', allowed_genres: '', min_confidence_pct: 50,
}

export default function HomePanel({
  projects, project, health, killSwitch, configStatus, sources, clips,
  onChangeMode, onSelectProject, onProjectCreated, onChanged, onOpenSection,
  onSelectSource, notify,
}) {
  const [np, setNp] = useState(EMPTY_PROJECT)
  const [showNew, setShowNew] = useState(false)
  const [creating, setCreating] = useState(false)
  const [url, setUrl] = useState('')
  const [urlBusy, setUrlBusy] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [killBusy, setKillBusy] = useState(false)
  const [cleanBusy, setCleanBusy] = useState(false)

  const urlError = url.trim() ? validateUrl(url) : ''
  const tmp = health?.tmp_usage || {}
  const clipsCount = (clips || []).length
  const sourcesCount = (sources || []).length
  const keyCount = ['gemini', 'groq', 'openrouter'].filter((k) => configStatus?.[k]).length

  const createProject = async (e) => {
    e.preventDefault()
    if (!np.name.trim()) {
      notify('Project name is required', true)
      return
    }
    setCreating(true)
    try {
      const body = {
        name: np.name.trim(),
        description: np.description.trim(),
        mode: np.mode,
        allowed_genres: np.allowed_genres.split(',').map((g) => g.trim().toLowerCase()).filter(Boolean),
        min_confidence_pct: Number(np.min_confidence_pct) || 50,
      }
      const r = await api.post('/api/projects', body)
      notify(`Project created: ${r.name}`)
      setNp(EMPTY_PROJECT)
      setShowNew(false)
      await onProjectCreated(r.id)
    } catch (err) {
      notify(err.message, true)
    } finally {
      setCreating(false)
    }
  }

  const addUrl = async (e) => {
    e?.preventDefault()
    const invalid = validateUrl(url)
    if (invalid) {
      notify(invalid, true)
      return
    }
    if (!project) return
    setUrlBusy(true)
    try {
      const fd = new FormData()
      fd.append('project_id', project.id)
      fd.append('url', url.trim())
      const s = await api.form('/api/sources/url', fd)
      setUrl('')
      notify(`Imported: ${s.source_name}`)
      onSelectSource(s.id)
      await onChanged()
      onOpenSection('sources')
    } catch (err) {
      notify(err.message, true)
    } finally {
      setUrlBusy(false)
    }
  }

  const uploadFile = async (file) => {
    if (!file || !project) return
    setUploading(true)
    try {
      const fd = new FormData()
      fd.append('project_id', project.id)
      fd.append('file', file)
      const s = await api.form('/api/sources/upload', fd)
      notify(`Loaded local file: ${s.source_name}`)
      onSelectSource(s.id)
      await onChanged()
      onOpenSection('sources')
    } catch (err) {
      notify(err.message, true)
    } finally {
      setUploading(false)
    }
  }

  const toggleKill = async () => {
    setKillBusy(true)
    try {
      const r = await api.post('/api/system/kill-switch', { active: !killSwitch })
      notify(r.message)
      await onChanged()
    } catch (err) {
      notify(err.message, true)
    } finally {
      setKillBusy(false)
    }
  }

  const cleanTemp = async (dryRun) => {
    setCleanBusy(true)
    try {
      const r = await api.post(`/api/system/clean-temp?dry_run=${dryRun ? 'true' : 'false'}`, {})
      if (dryRun) {
        notify(`Temp dry-run: ${r.count ?? 0} files · ${r.total_mb ?? 0} MB eligible`)
      } else {
        notify(`Cleaned ${r.count ?? 0} temp files · ${r.total_mb ?? 0} MB freed`)
        await onChanged()
      }
    } catch (err) {
      notify(err.message, true)
    } finally {
      setCleanBusy(false)
    }
  }

  return (
    <div className="stack">
      <div className="card hero-card">
        <div className="hero-copy">
          <div className="eyebrow mono">ERSTER MOND CLIPPING CONSOLE</div>
          <h1>Clip → Countdown → Publish<span className="gold">.</span></h1>
          <p className="muted small" style={{ maxWidth: 640 }}>
            Local-first studio for clipping, montage countdown slides and automated publishing.
            No local generative video models — lightweight by design.
          </p>
          <div className="row row-wrap" style={{ marginTop: 14 }}>
            <button className="btn btn-primary" onClick={() => onOpenSection('sources')}>
              <FolderOpen size={13} /> Add a source
            </button>
            <button className="btn" onClick={() => onOpenSection('clips')}>
              <Scissors size={13} /> Open Clips
            </button>
            <button className="btn" onClick={() => onOpenSection('publish')}>
              <Sparkles size={13} /> Publish &amp; Excel
            </button>
          </div>
        </div>
        <div className="hero-status">
          <div className="status-chip-row">
            <span className={`chip ${health?.ffmpeg ? 'ok' : 'bad'}`}>
              {health?.ffmpeg ? <CheckCircle2 size={12} /> : <ShieldAlert size={12} />} FFmpeg
            </span>
            <span className={`chip ${health?.ffprobe ? 'ok' : 'bad'}`}>
              {health?.ffprobe ? <CheckCircle2 size={12} /> : <ShieldAlert size={12} />} ffprobe
            </span>
            <span className="chip">
              <Activity size={12} /> Whisper {health?.whisper_model?.model || 'base'}
            </span>
            <span className={`chip ${configStatus?.youtube_oauth ? 'ok' : ''}`}>
              {configStatus?.youtube_oauth ? <CheckCircle2 size={12} /> : <ShieldAlert size={12} />} YouTube OAuth {configStatus?.youtube_oauth ? 'ready' : 'not connected'}
            </span>
            <span className={`chip ${keyCount ? 'ok' : ''}`}>
              <Sparkles size={12} /> Cloud AI keys: {keyCount}/3
            </span>
          </div>
          <div className="tiny muted mono" style={{ marginTop: 10 }}>
            {sourcesCount} sources · {clipsCount} clips · {tmp.total_mb ?? 0} MB temp
          </div>
        </div>
      </div>

      <div className="home-grid">
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div className="card-title"><span className="card-num">01</span> Active Project</div>
              <button className="btn btn-sm" onClick={() => setShowNew((v) => !v)}>
                <Plus size={11} /> {showNew ? 'Close' : 'New project'}
              </button>
            </div>

            {showNew && (
              <form className="inline-form" onSubmit={createProject}>
                <div className="field">
                  <label htmlFor="emc2-new-project-name">Project name</label>
                  <input id="emc2-new-project-name" value={np.name} maxLength={120}
                    onChange={(e) => setNp({ ...np, name: e.target.value })}
                    placeholder="e.g. Erster Mond Shorts" autoFocus />
                </div>
                <div className="field">
                  <label htmlFor="emc2-new-project-desc">Description</label>
                  <input id="emc2-new-project-desc" value={np.description}
                    onChange={(e) => setNp({ ...np, description: e.target.value })}
                    placeholder="Optional short description" />
                </div>
                <div className="grid-2">
                  <div className="field">
                    <label htmlFor="emc2-new-project-mode">Starting mode</label>
                    <select id="emc2-new-project-mode" value={np.mode}
                      onChange={(e) => setNp({ ...np, mode: e.target.value })}>
                      {MODE_INFO.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="emc2-new-project-conf">Min confidence %</label>
                    <input id="emc2-new-project-conf" type="number" min="0" max="100"
                      value={np.min_confidence_pct}
                      onChange={(e) => setNp({ ...np, min_confidence_pct: e.target.value })} />
                  </div>
                </div>
                <div className="field">
                  <label htmlFor="emc2-new-project-genres">Allowed genres (comma separated, blank = all)</label>
                  <input id="emc2-new-project-genres" value={np.allowed_genres}
                    onChange={(e) => setNp({ ...np, allowed_genres: e.target.value })}
                    placeholder="funny, motivation, facts" />
                </div>
                <div className="row">
                  <button className="btn btn-primary" type="submit" disabled={creating || !np.name.trim()}>
                    <Plus size={12} /> {creating ? 'Creating…' : 'Create project'}
                  </button>
                  <button className="btn" type="button" onClick={() => setShowNew(false)}>Cancel</button>
                </div>
              </form>
            )}

            {!project ? (
              <div className="empty">No project yet — create one to begin.</div>
            ) : (
              <>
                <div className="field">
                  <label htmlFor="emc2-home-project-select">Selected project</label>
                  <select id="emc2-home-project-select" value={project.id}
                    onChange={(e) => onSelectProject(Number(e.target.value))}>
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>{p.name} · {p.mode}</option>
                    ))}
                  </select>
                </div>
                <div className="row row-wrap" style={{ justifyContent: 'space-between' }}>
                  <div>
                    <div className="item-title">{project.name}</div>
                    <div className="tiny muted">{project.description || 'No description yet.'}</div>
                  </div>
                  <div className="row row-wrap">
                    <button className="btn btn-sm" onClick={() => onOpenSection('sources')}>
                      <FolderOpen size={11} /> Sources ({sourcesCount})
                    </button>
                    <button className="btn btn-sm" onClick={() => onOpenSection('clips')}>
                      <Scissors size={11} /> Clips ({clipsCount})
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <div className="card-title"><span className="card-num">02</span> Operating Mode</div>
              <span className="tiny muted mono">SWITCHING PRESERVES CLIPS</span>
            </div>
            <div className="mode-grid">
              {MODE_INFO.map(([key, label, desc]) => (
                <button
                  key={key}
                  className={`mode-card ${project?.mode === key ? 'active' : ''}`}
                  onClick={() => onChangeMode(key)}
                  aria-pressed={project?.mode === key}
                  disabled={!project}
                >
                  <b>{label}</b>
                  <span className="tiny muted">{desc}</span>
                  {project?.mode === key && <span className="tiny gold mono">ACTIVE</span>}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div className="card-title"><span className="card-num">03</span> Quick Add Source</div>
              <span className="tiny muted mono">YOUTUBE / STREAM / FILE</span>
            </div>
            <form onSubmit={addUrl}>
              <div className="field">
                <label htmlFor="emc2-quick-url">Paste a URL</label>
                <div className="row">
                  <input id="emc2-quick-url" type="url" value={url}
                    onChange={(e) => setUrl(e.target.value)}
                    placeholder="https://youtube.com/watch?v=..." disabled={!project}
                    aria-invalid={!!urlError} aria-describedby="emc2-quick-url-hint" />
                  <button className="btn btn-primary" type="submit"
                    disabled={!project || urlBusy || !url.trim() || !!urlError}>
                    <Link2 size={13} /> {urlBusy ? 'Working…' : 'Add'}
                  </button>
                </div>
                <div id="emc2-quick-url-hint" className={`field-hint ${urlError ? 'error' : ''}`}>
                  {urlError || 'Live validation runs before download — backend returns the exact reason on failure.'}
                </div>
              </div>
            </form>
            <label htmlFor="emc2-quick-file" className="btn btn-block" style={{ cursor: 'pointer', marginTop: 4 }}>
              <Upload size={13} /> {uploading ? 'Uploading…' : 'Or choose a local video file'}
              <input id="emc2-quick-file" type="file" accept="video/*,audio/*" hidden disabled={!project || uploading}
                onChange={(e) => uploadFile(e.target.files[0])} />
            </label>
            <div className="tiny muted" style={{ marginTop: 8 }}>
              After adding, you will land in <b>Sources</b> to confirm rights and transcribe.
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div className="card-title"><span className="card-num">04</span> Storage &amp; Safety</div>
              <span className={`chip ${killSwitch ? 'bad' : 'ok'}`}>{killSwitch ? 'PAUSED' : 'ACTIVE'}</span>
            </div>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
              <span className="small muted"><HardDrive size={13} /> Temp workspace</span>
              <span className="mono small">{tmp.count ?? 0} files · {tmp.total_mb ?? 0} MB</span>
            </div>
            <div className="row row-wrap">
              <button className={`btn ${killSwitch ? '' : 'btn-danger'}`} onClick={toggleKill} disabled={killBusy}>
                <Power size={12} /> {killBusy ? 'Working…' : killSwitch ? 'Release PAUSE ALL' : 'PAUSE ALL'}
              </button>
              <button className="btn" onClick={() => cleanTemp(true)} disabled={cleanBusy}>
                Clean temp dry-run
              </button>
              <button className="btn" onClick={() => cleanTemp(false)} disabled={cleanBusy || killSwitch}>
                <Trash2 size={12} /> Clean temp now
              </button>
            </div>
            <div className="tiny muted" style={{ marginTop: 10 }}>
              Kill switch blocks rendering, publishing and cleanup instantly. TTL cleanup lives in Settings.
            </div>
            {killSwitch && (
              <div className="inline-alert" style={{ marginTop: 10 }}>
                <ShieldAlert size={13} /> PAUSE ALL is active — exports and publishing are blocked.
              </div>
            )}
            <button className="btn btn-sm btn-ghost" style={{ marginTop: 10, paddingLeft: 0 }} onClick={() => onOpenSection('settings')}>
              Open Settings <ArrowRight size={11} />
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
