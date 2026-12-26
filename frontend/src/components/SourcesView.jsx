import React from 'react'
import {
  ArrowRight, CheckCircle2, Circle, FileVideo, ListChecks, ShieldCheck,
} from 'lucide-react'
import SourcePanel from './SourcePanel.jsx'
import { fmtTime } from '../api.js'

export default function SourcesView({
  project, sources, activeSource, transcript, onSelect, onChanged, notify, onOpenClips,
}) {
  const words = transcript?.words?.length || 0
  const steps = [
    { done: !!activeSource, label: 'Add a source', hint: 'YouTube URL, stream URL or local video file' },
    { done: !!activeSource?.rights_confirmed, label: 'Confirm clipping rights', hint: 'Required by publishing guardrails' },
    { done: words > 0, label: 'Transcribe word timestamps', hint: 'Local faster-whisper · cached in SQLite' },
    { done: false, label: 'Clip in Clips', hint: 'Set boundaries, export genre(confidence)(seed).mp4' },
  ]

  if (!project) {
    return <div className="card"><div className="empty">Create a project on Home before adding sources.</div></div>
  }

  return (
    <div className="split-grid">
      <SourcePanel
        projectId={project.id}
        project={project}
        sources={sources}
        activeSource={activeSource}
        onSelect={onSelect}
        onChanged={onChanged}
        notify={notify}
      />

      <div className="stack">
        <div className="card">
          <div className="card-head">
            <div className="card-title"><FileVideo size={14} /> <span className="card-num">S1</span> Active Source</div>
            {activeSource && (
              <button className="btn btn-sm btn-primary" onClick={onOpenClips}>
                Open Clips <ArrowRight size={11} />
              </button>
            )}
          </div>
          {!activeSource ? (
            <div className="empty">No source selected — paste a URL or drop a local file on the left.</div>
          ) : (
            <>
              <div className="item-title" style={{ fontSize: 16 }}>{activeSource.source_name}</div>
              <div className="detail-grid" style={{ marginTop: 12 }}>
                <div><span className="tiny muted mono">TYPE</span><b>{(activeSource.kind || '').toUpperCase()}</b></div>
                <div><span className="tiny muted mono">DURATION</span><b>{fmtTime(activeSource.duration_sec)}</b></div>
                <div><span className="tiny muted mono">RESOLUTION</span><b>{activeSource.width ? `${activeSource.width}×${activeSource.height}` : '—'}</b></div>
                <div><span className="tiny muted mono">TRANSCRIPT</span><b>{words ? `${words} words` : 'Not transcribed'}</b></div>
                <div><span className="tiny muted mono">RIGHTS</span><b className={activeSource.rights_confirmed ? 'gold' : ''}>{activeSource.rights_confirmed ? 'Confirmed' : 'Not confirmed'}</b></div>
                <div><span className="tiny muted mono">LANGUAGE</span><b>{transcript?.language || '—'}</b></div>
              </div>
              {activeSource.url && (
                <div className="tiny muted mono" style={{ marginTop: 12, wordBreak: 'break-all' }}>{activeSource.url}</div>
              )}
            </>
          )}
        </div>

        <div className="card">
          <div className="card-head">
            <div className="card-title"><ListChecks size={14} /> Ingest Checklist</div>
            <span className="tiny muted mono">1 → 4</span>
          </div>
          <div className="checklist">
            {steps.map((step) => (
              <div key={step.label} className={`checklist-row ${step.done ? 'done' : ''}`}>
                {step.done
                  ? <CheckCircle2 size={16} className="gold" />
                  : <Circle size={16} className="muted" />}
                <div>
                  <div className="small"><b>{step.label}</b></div>
                  <div className="tiny muted">{step.hint}</div>
                </div>
              </div>
            ))}
          </div>
          <div className="inline-alert" style={{ marginTop: 12 }}>
            <ShieldCheck size={13} />
            URL failures now explain the exact reason (invalid URL, missing extractor, unsupported stream or download failure) in both the toast and backend console.
          </div>
        </div>
      </div>
    </div>
  )
}
