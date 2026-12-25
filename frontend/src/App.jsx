import React, { useCallback, useEffect, useState } from 'react'
import {
  Sliders, Stamp, Clapperboard, BookOpenCheck, Send, BarChart3, Trash2, Plus, X,
} from 'lucide-react'
import { api } from './api.js'
import Header from './components/Header.jsx'
import SourcePanel from './components/SourcePanel.jsx'
import TranscriptWorkspace from './components/TranscriptWorkspace.jsx'
import ReviewDeck from './components/ReviewDeck.jsx'
import WatermarkStudio from './components/WatermarkStudio.jsx'
import MontageBuilder from './components/MontageBuilder.jsx'
import ResearchPanel from './components/ResearchPanel.jsx'
import AutomationPanel from './components/AutomationPanel.jsx'
import Dashboard from './components/Dashboard.jsx'
import RetentionPanel from './components/RetentionPanel.jsx'

const TABS = [
  ['console', 'Console', Sliders],
  ['watermark', 'Watermark', Stamp],
  ['montage', 'Montage', Clapperboard],
  ['research', 'Research', BookOpenCheck],
  ['automation', 'Automation', Send],
  ['analytics', 'Analytics', BarChart3],
  ['retention', 'Retention', Trash2],
]

export default function App() {
  const [tab, setTab] = useState('console')
  const [health, setHealth] = useState(null)
  const [projects, setProjects] = useState([])
  const [projectId, setProjectId] = useState(null)
  const [sources, setSources] = useState([])
  const [sourceId, setSourceId] = useState(null)
  const [transcript, setTranscript] = useState({ words: [] })
  const [clips, setClips] = useState([])
  const [candidates, setCandidates] = useState([])
  const [presets, setPresets] = useState([])
  const [compilations, setCompilations] = useState([])
  const [suggestions, setSuggestions] = useState([])
  const [queue, setQueue] = useState([])
  const [dashboard, setDashboard] = useState(null)
  const [feedback, setFeedback] = useState(null)
  const [oauth, setOauth] = useState(null)
  const [killSwitch, setKillSwitch] = useState(false)
  const [toast, setToast] = useState(null)
  const [newProject, setNewProject] = useState(false)
  const [npName, setNpName] = useState('')
  const [npDesc, setNpDesc] = useState('')
  const [npGenres, setNpGenres] = useState('')
  const [npConf, setNpConf] = useState(50)

  const notify = useCallback((message, isErr = false) => {
    setToast({ message, isErr, id: Date.now() })
  }, [])
  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 5200)
    return () => clearTimeout(t)
  }, [toast])

  const project = projects.find((p) => p.id === projectId) || projects[0] || null
  const projectSources = sources.filter((s) => s.project_id === project?.id)
  const activeSource = projectSources.find((s) => s.id === sourceId) || projectSources[0] || null
  const activeClip = clips[0] || null
  const guardrails = project?.guardrails || null
  const retention = project?.retention || null

  const loadAll = useCallback(async () => {
    try {
      const [
        h, pr, sr, cl, ca, wp, co, su, qu, da, fb, oa,
      ] = await Promise.all([
        api.get('/api/health'),
        api.get('/api/projects'),
        api.get('/api/sources'),
        api.get('/api/clips'),
        api.get('/api/clips/candidates'),
        api.get('/api/watermarks'),
        api.get('/api/compilations'),
        api.get('/api/research'),
        api.get('/api/publish/queue'),
        api.get('/api/analytics/summary'),
        api.get('/api/analytics/feedback'),
        api.get('/api/publish/oauth/status'),
      ])
      const details = await Promise.all(pr.map((p) => api.get(`/api/projects/${p.id}`)))
      setHealth(h)
      setKillSwitch(!!h.kill_switch)
      setProjects(details)
      setSources(sr)
      setClips(cl)
      setCandidates(ca)
      setPresets(wp)
      setCompilations(co)
      setSuggestions(su)
      setQueue(qu)
      setDashboard(da)
      setFeedback(fb)
      setOauth(oa)
      if (!projectId && pr.length) setProjectId(pr[0].id)
      if (!sourceId && sr.length) setSourceId(sr[0].id)
    } catch (e) { notify(`Backend unavailable: ${e.message}`, true) }
  }, [projectId, sourceId, notify])

  useEffect(() => { loadAll() }, [])

  // Associate every .field <label> with its control for keyboard & screen-reader access.
  useEffect(() => {
    const bind = () => {
      document.querySelectorAll('.field').forEach((field, i) => {
        const label = field.querySelector(':scope > label')
        const control = field.querySelector('input, select, textarea')
        if (!label || !control) return
        if (!control.id) control.id = `emc2-field-${i}`
        if (!label.htmlFor) label.htmlFor = control.id
        if (!control.name && !control.getAttribute('aria-label')) {
          control.setAttribute('aria-label', label.textContent.trim())
        }
      })
    }
    bind()
    const obs = new MutationObserver(bind)
    obs.observe(document.body, { childList: true, subtree: true })
    return () => obs.disconnect()
  }, [tab])

  const loadTranscript = useCallback(async (sid) => {
    if (!sid) { setTranscript({ words: [] }); return }
    try { setTranscript(await api.get(`/api/sources/${sid}/transcript`)) }
    catch { setTranscript({ words: [] }) }
  }, [])

  useEffect(() => { loadTranscript(activeSource?.id) }, [activeSource?.id, loadTranscript])

  const onChangeMode = async (mode) => {
    if (!project) return
    try {
      await api.patch(`/api/projects/${project.id}`, { mode })
      notify(`Mode → ${mode.replace('_', '-').toUpperCase()} (clips preserved)`)
      await loadAll()
    } catch (e) { notify(e.message, true) }
  }
  const onKillSwitch = async () => {
    try {
      const r = await api.post('/api/system/kill-switch', { active: !killSwitch })
      setKillSwitch(r.active)
      notify(r.message)
    } catch (e) { notify(e.message, true) }
  }
  const onCleanTemp = async () => {
    try {
      const r = await api.post('/api/system/clean-temp?dry_run=true', {})
      const proceed = window.confirm(
        `tmp_work/ holds ${r.count} files (${r.total_mb} MB). Clean them now?\nExports, SQLite and Excel are preserved.`
      )
      if (!proceed) return
      const done = await api.post('/api/system/clean-temp?dry_run=false', {})
      notify(`Cleaned ${done.count} temp files · ${done.total_mb} MB freed`)
      await loadAll()
    } catch (e) { notify(e.message, true) }
  }
  const createProject = async () => {
    if (!npName.trim()) return
    try {
      const r = await api.post('/api/projects', {
        name: npName.trim(), description: npDesc,
        allowed_genres: npGenres.split(',').map((x) => x.trim().toLowerCase()).filter(Boolean),
        min_confidence_pct: Number(npConf),
      })
      setProjectId(r.id)
      setNewProject(false)
      setNpName(''); setNpDesc(''); setNpGenres('')
      notify(`Project created: ${r.name}`)
      await loadAll()
    } catch (e) { notify(e.message, true) }
  }
  const refresh = async () => { await loadAll(); if (activeSource?.id) await loadTranscript(activeSource.id) }

  return (
    <div className="shell">
      <Header
        projects={projects} project={project} health={health} killSwitch={killSwitch}
        onSelectProject={(id) => { setProjectId(id); setSourceId(null) }}
        onCreateProject={() => setNewProject(true)}
        onChangeMode={onChangeMode} onCleanTemp={onCleanTemp} onKillSwitch={onKillSwitch}
      />

      <nav className="tabs">
        {TABS.map(([key, label, Icon]) => (
          <button key={key} className={`tab ${tab === key ? 'active' : ''}`} onClick={() => setTab(key)}>
            <Icon size={13} /> {label}
          </button>
        ))}
      </nav>

      {newProject && (
        <div className="card" style={{ marginBottom: 18, borderColor: 'var(--gold-line)' }}>
          <div className="card-head">
            <div className="card-title"><Plus size={14} /> New Automation Project</div>
            <button className="btn btn-sm btn-ghost" onClick={() => setNewProject(false)}><X size={13} /></button>
          </div>
          <div className="grid-2">
            <div className="field"><label>Project name</label><input value={npName} onChange={(e) => setNpName(e.target.value)} placeholder="Podcast Shorts" /></div>
            <div className="field"><label>Description (optional)</label><input value={npDesc} onChange={(e) => setNpDesc(e.target.value)} /></div>
          </div>
          <div className="grid-2">
            <div className="field"><label>Allowed genres (blank = all)</label><input value={npGenres} onChange={(e) => setNpGenres(e.target.value)} placeholder="funny, comedy" /></div>
            <div className="field"><label>Min genre confidence %</label><input type="number" value={npConf} onChange={(e) => setNpConf(e.target.value)} /></div>
          </div>
          <button className="btn btn-primary" onClick={createProject}>Create project</button>
        </div>
      )}

      {!project ? (
        <div className="empty">Loading EMC² console…</div>
      ) : tab === 'console' ? (
        <div className="studio-grid">
          <SourcePanel
            projectId={project.id} sources={sources.filter((s) => s.project_id === project.id)}
            activeSource={activeSource} onSelect={setSourceId}
            onChanged={refresh} notify={notify}
          />
          <TranscriptWorkspace
            activeSource={activeSource} transcript={transcript} project={project}
            presets={presets} onTranscriptChanged={loadTranscript}
            onClipCreated={refresh} onCandidates={refresh} notify={notify}
          />
          <ReviewDeck
            project={project}
            clips={clips.filter((c) => c.project_id === project.id)}
            candidates={candidates} onChanged={refresh}
            onResearch={() => setTab('research')} notify={notify}
          />
        </div>
      ) : tab === 'watermark' ? (
        <WatermarkStudio presets={presets} sources={sources} activeSource={activeSource}
          onChanged={refresh} notify={notify} />
      ) : tab === 'montage' ? (
        <MontageBuilder project={project}
          clips={clips.filter((c) => c.project_id === project.id)}
          compilations={compilations.filter((c) => c.project_id === project.id)}
          onChanged={refresh} notify={notify} />
      ) : tab === 'research' ? (
        <ResearchPanel suggestions={suggestions} activeClip={activeClip}
          onChanged={refresh} notify={notify} />
      ) : tab === 'automation' ? (
        <AutomationPanel project={{ ...project, guardrails, retention }}
          guardrails={guardrails} queue={queue.filter((q) => q.project_id === project.id)}
          oauth={oauth} killSwitch={killSwitch} onChanged={refresh} notify={notify} />
      ) : tab === 'analytics' ? (
        <Dashboard summary={dashboard} feedback={feedback} notify={notify} />
      ) : (
        <RetentionPanel project={project} retention={retention} onChanged={refresh} notify={notify} />
      )}

      {toast && <div className={`toast ${toast.isErr ? 'err' : ''}`}>{toast.message}</div>}
    </div>
  )
}
