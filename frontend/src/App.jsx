import React, { useCallback, useEffect, useState } from 'react'
import { api, subscribeErrors, clearErrorLog } from './api.js'
import Sidebar, { SECTIONS } from './components/Sidebar.jsx'
import StatusBar from './components/StatusBar.jsx'
import HomePanel from './components/HomePanel.jsx'
import SourcesView from './components/SourcesView.jsx'
import TranscriptWorkspace from './components/TranscriptWorkspace.jsx'
import ReviewDeck from './components/ReviewDeck.jsx'
import MontageBuilder from './components/MontageBuilder.jsx'
import ResearchPanel from './components/ResearchPanel.jsx'
import AutomationPanel from './components/AutomationPanel.jsx'
import Dashboard from './components/Dashboard.jsx'
import WatermarkStudio from './components/WatermarkStudio.jsx'
import RetentionPanel from './components/RetentionPanel.jsx'
import ErrorToast from './components/ErrorToast.jsx'
import ErrorDrawer from './components/ErrorDrawer.jsx'

export default function App() {
  const [section, setSection] = useState('home')
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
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
  const [configStatus, setConfigStatus] = useState(null)
  const [toast, setToast] = useState(null)
  const [errorLog, setErrorLog] = useState([])
  const [apiError, setApiError] = useState(null)

  const notify = useCallback((message, isErr = false) => {
    setToast({ message, isErr, id: Date.now() })
  }, [])
  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 5200)
    return () => clearTimeout(t)
  }, [toast])

  // Subscribe to the shared error ring buffer (max 50 entries) so the
  // Recent Errors badge/drawer and the API-error toast stay in sync.
  useEffect(() => subscribeErrors((log) => {
    setErrorLog(log)
    if (log.length) setApiError(log[0])
  }), [])

  const project = projects.find((p) => p.id === projectId) || projects[0] || null
  const projectSources = sources.filter((s) => s.project_id === project?.id)
  const activeSource = projectSources.find((s) => s.id === sourceId) || projectSources[0] || null
  const activeClip = clips[0] || null
  const guardrails = project?.guardrails || null
  const retention = project?.retention || null

  const loadAll = useCallback(async () => {
    try {
      const [
        h, pr, sr, cl, ca, wp, co, su, qu, da, fb, oa, cs,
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
        api.get('/api/system/config-status'),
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
      setConfigStatus(cs)
      if (!projectId && pr.length) setProjectId(pr[0].id)
      if (!sourceId && sr.length) setSourceId(sr[0].id)
    } catch (e) { notify(`Backend unavailable: ${e.message}`, true) }
  }, [projectId, sourceId, notify])

  useEffect(() => { loadAll() }, [])

  // Live backend health poll for the status bar (independent of full data refresh).
  useEffect(() => {
    let alive = true
    const pollHealth = async () => {
      try {
        const h = await api.get('/api/health')
        if (!alive) return
        setHealth(h)
        setKillSwitch(!!h.kill_switch)
      } catch {
        if (alive) setHealth(null)
      }
    }
    pollHealth()
    const t = setInterval(pollHealth, 15000)
    return () => { alive = false; clearInterval(t) }
  }, [])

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
  }, [section])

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
  const onSelectProject = useCallback((id) => {
    setProjectId(id)
    setSourceId(null)
  }, [])
  const onProjectCreated = useCallback(async (id) => {
    setProjectId(id)
    await loadAll()
  }, [loadAll])
  const refresh = async () => { await loadAll(); if (activeSource?.id) await loadTranscript(activeSource.id) }

  const currentSection = SECTIONS.find((s) => s.key === section) || SECTIONS[0]

  return (
    <div className="app-shell">
      <Sidebar
        section={section}
        onNavigate={setSection}
        collapsed={sidebarCollapsed}
        onToggleCollapsed={() => setSidebarCollapsed((v) => !v)}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <div className="app-main">
        <StatusBar
          project={project}
          onChangeMode={onChangeMode}
          errorCount={errorLog.length}
          onOpenErrors={() => setDrawerOpen(true)}
          onOpenMobileNav={() => setMobileNavOpen(true)}
          onGoHome={() => setSection('home')}
          killSwitch={killSwitch}
          health={health}
        />

        <main className="app-content">
          <div className="section-head">
            <span className="section-title">{currentSection.label}</span>
            <span className="tiny muted mono">{section}</span>
          </div>

          {!project && section !== 'home' && (
            <div className="empty">Create a project on Home first.</div>
          )}

          {section === 'home' && (
            <HomePanel
              projects={projects} project={project} health={health} killSwitch={killSwitch}
              configStatus={configStatus} sources={sources} clips={clips}
              onChangeMode={onChangeMode} onSelectProject={onSelectProject}
              onProjectCreated={onProjectCreated} onChanged={refresh}
              onOpenSection={setSection} onSelectSource={setSourceId} notify={notify}
            />
          )}

          {section === 'sources' && (
            <SourcesView
              project={project} sources={sources} activeSource={activeSource} transcript={transcript}
              onSelect={setSourceId} onChanged={refresh} notify={notify}
              onOpenClips={() => setSection('clips')}
            />
          )}

          {section === 'clips' && project && (
            <div className="studio-grid">
              <TranscriptWorkspace
                activeSource={activeSource} transcript={transcript} project={project}
                presets={presets} onTranscriptChanged={loadTranscript}
                onClipCreated={refresh} onCandidates={refresh} notify={notify}
              />
              <ReviewDeck
                project={project}
                clips={clips.filter((c) => c.project_id === project.id)}
                candidates={candidates} onChanged={refresh}
                onResearch={() => setSection('research')} notify={notify}
              />
            </div>
          )}

          {section === 'montage' && project && (
            <MontageBuilder
              project={project}
              clips={clips.filter((c) => c.project_id === project.id)}
              compilations={compilations.filter((c) => c.project_id === project.id)}
              onChanged={refresh} notify={notify}
            />
          )}

          {section === 'research' && (
            <ResearchPanel suggestions={suggestions} activeClip={activeClip}
              onChanged={refresh} notify={notify} />
          )}

          {section === 'publish' && project && (
            <>
              <AutomationPanel
                project={{ ...project, guardrails, retention }}
                guardrails={guardrails}
                queue={queue.filter((q) => q.project_id === project.id)}
                oauth={oauth} killSwitch={killSwitch} onChanged={refresh} notify={notify}
              />
              <Dashboard summary={dashboard} feedback={feedback} notify={notify} />
            </>
          )}

          {section === 'settings' && project && (
            <>
              <WatermarkStudio presets={presets} sources={sources} activeSource={activeSource}
                onChanged={refresh} notify={notify} />
              <RetentionPanel project={project} retention={retention}
                onChanged={refresh} notify={notify} />
              {configStatus && (
                <div className="card">
                  <div className="card-head">
                    <div className="card-title">Configuration Status</div>
                  </div>
                  <div className="detail-grid">
                    <div><span className="tiny muted mono">GEMINI</span><b>{configStatus.gemini ? 'ready' : 'missing'}</b></div>
                    <div><span className="tiny muted mono">GROQ</span><b>{configStatus.groq ? 'ready' : 'missing'}</b></div>
                    <div><span className="tiny muted mono">OPENROUTER</span><b>{configStatus.openrouter ? 'ready' : 'missing'}</b></div>
                    <div><span className="tiny muted mono">YOUTUBE OAUTH</span><b>{configStatus.youtube_oauth ? 'ready' : 'not connected'}</b></div>
                    <div><span className="tiny muted mono">COOKIES FROM BROWSER</span><b>{configStatus.cookies_from_browser ? 'enabled' : 'off'}</b></div>
                    <div><span className="tiny muted mono">TTS</span><b>{configStatus.tts_enabled ? 'enabled' : 'off'}</b></div>
                    <div><span className="tiny muted mono">LLM PROVIDER</span><b className="mono">{configStatus.llm_provider}</b></div>
                    <div><span className="tiny muted mono">WHISPER MODEL</span><b className="mono">{configStatus.whisper_model}</b></div>
                  </div>
                </div>
              )}
            </>
          )}

          {toast && <div className={`toast ${toast.isErr ? 'err' : ''}`}>{toast.message}</div>}
        </main>
      </div>

      {apiError && <ErrorToast error={apiError} onDismiss={() => setApiError(null)} />}
      <ErrorDrawer
        open={drawerOpen}
        errors={errorLog}
        onClose={() => setDrawerOpen(false)}
        onClear={() => {
          clearErrorLog()
          setErrorLog([])
          setApiError(null)
        }}
      />
    </div>
  )
}
