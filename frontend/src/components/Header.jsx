import React from 'react'
import { HardDrive, Pause, Play, Plus, Trash2, Radio } from 'lucide-react'

const MODES = [
  ['manual', 'Manual'],
  ['semi_auto', 'Semi-Auto'],
  ['auto', 'Auto'],
]

export default function Header({
  projects, project, health, onSelectProject, onCreateProject,
  onChangeMode, onCleanTemp, onKillSwitch, killSwitch,
}) {
  return (
    <header className="topbar">
      <div className="brand">
        <div className="brand-mark">EMC<sup>2</sup></div>
        <div className="brand-sub">Erster Mond<br />Clipping Console</div>
      </div>

      <div className="row" style={{ gap: 8 }}>
        <label htmlFor="emc2-project-switcher" style={{ display: 'none' }}>Active project</label>
        <select
          id="emc2-project-switcher"
          className="project-select"
          value={project?.id ?? ''}
          onChange={(e) => onSelectProject(Number(e.target.value))}
          aria-label="Active project"
        >
          {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <button className="btn btn-sm" onClick={onCreateProject} title="New automation project">
          <Plus size={13} /> New
        </button>
      </div>

      <div className="mode-pill" title="Switch operating mode anytime without losing clips">
        {MODES.map(([key, label]) => (
          <button
            key={key}
            className={project?.mode === key ? 'active' : ''}
            onClick={() => onChangeMode(key)}
          >{label}</button>
        ))}
      </div>

      <div className="topbar-spacer" />

      <div className="disk-badge" title="tmp_work/ disk usage">
        <HardDrive size={12} />
        <span>tmp_work <b>{health?.tmp_usage?.mb ?? 0} MB</b></span>
        <button className="btn btn-sm btn-ghost" onClick={onCleanTemp} title="Dry-run clean temp files">
          <Trash2 size={11} /> Clean
        </button>
      </div>

      {health?.ffmpeg ? (
        <span className="disk-badge" title="FFmpeg verified"><Radio size={12} className="ok" /> FFmpeg</span>
      ) : (
        <span className="disk-badge danger">FFmpeg missing</span>
      )}

      <button
        className={`kill ${killSwitch ? 'active' : ''}`}
        onClick={onKillSwitch}
        title="Global kill switch — blocks automation, rendering and publishing"
      >
        {killSwitch ? <Play size={12} /> : <Pause size={12} />}
        {killSwitch ? 'PAUSED' : 'PAUSE ALL'}
      </button>
    </header>
  )
}
