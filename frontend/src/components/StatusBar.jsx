import React from 'react'
import { AlertTriangle, Menu } from 'lucide-react'

const MODES = [
  ['manual', 'Manual'],
  ['semi_auto', 'Semi-Auto'],
  ['auto', 'Auto'],
]

export default function StatusBar({
  project, onChangeMode, errorCount, onOpenErrors, onOpenMobileNav, onGoHome, killSwitch, health,
}) {
  return (
    <header className="status-bar">
      <button className="btn btn-sm mobile-only" onClick={onOpenMobileNav} aria-label="Open navigation">
        <Menu size={14} />
      </button>

      <button className="status-project" onClick={onGoHome} title="Go to Home">
        <span className="tiny muted mono">ACTIVE PROJECT</span>
        <b>{project?.name || 'No project yet'}</b>
      </button>

      {killSwitch && <span className="status-kill">PAUSED</span>}
      {health && !health.ffmpeg && <span className="status-kill">FFMPEG MISSING</span>}

      <div className="status-spacer" />

      <div className="mode-pill" role="group" aria-label="Operating mode">
        {MODES.map(([key, label]) => (
          <button
            key={key}
            className={project?.mode === key ? 'active' : ''}
            onClick={() => onChangeMode(key)}
            aria-pressed={project?.mode === key}
            title={`Switch to ${label} mode (clips preserved)`}
          >{label}</button>
        ))}
      </div>

      <button
        className={`errors-btn ${errorCount ? 'has-errors' : ''}`}
        onClick={onOpenErrors}
        aria-label={`Recent errors: ${errorCount}`}
        title="Open recent errors drawer"
      >
        <AlertTriangle size={13} />
        <span className="errors-label">Recent Errors</span>
        <span className="errors-count">{errorCount}</span>
      </button>
    </header>
  )
}
