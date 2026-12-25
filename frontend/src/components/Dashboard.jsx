import React from 'react'
import { BarChart3, Download, TrendingUp, Database } from 'lucide-react'
import { api } from '../api.js'

export default function Dashboard({ summary, feedback, notify }) {
  const genres = Object.entries(summary?.by_genre || {}).sort((a, b) => b[1].count - a[1].count)
  const max = Math.max(1, ...genres.map(([, v]) => v.count))
  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div className="card-title"><BarChart3 size={14} /> <span className="card-num">15</span> Excel-Backed Dashboard</div>
          <div className="row">
            <button className="btn btn-sm" onClick={async () => { await api.post('/api/analytics/workbook/sync', {}); notify('Workbook synced') }}>
              <Database size={11} /> Sync
            </button>
            <a className="btn btn-sm btn-primary" href="/api/analytics/workbook">
              <Download size={11} /> emc2_tracker.xlsx
            </a>
          </div>
        </div>
        <div className="metrics">
          <div className="metric"><div className="metric-label">Total clips</div><div className="metric-value">{summary?.total_clips ?? 0}</div></div>
          <div className="metric"><div className="metric-label">Published</div><div className="metric-value">{summary?.published ?? 0}</div></div>
          <div className="metric"><div className="metric-label">Queued</div><div className="metric-value">{summary?.queued ?? 0}</div></div>
          <div className="metric"><div className="metric-label">Failed</div><div className="metric-value danger">{summary?.failed ?? 0}</div></div>
          <div className="metric"><div className="metric-label">Suggestions</div><div className="metric-value">{summary?.suggestions ?? 0}</div></div>
          <div className="metric"><div className="metric-label">Workbook</div><div className="metric-value" style={{ fontSize: 15 }}>{summary?.workbook_exists ? 'READY' : 'PENDING'}</div></div>
        </div>
      </div>

      <div className="wide-grid">
        <div className="card">
          <div className="card-head">
            <div className="card-title"><TrendingUp size={14} /> Genre Distribution</div>
            <span className="tiny muted">CONFIRMED OR PREDICTED</span>
          </div>
          {genres.length === 0 ? <div className="empty">Export clips to see genre distribution</div> : genres.map(([g, v]) => (
            <div className="bar-row" key={g}>
              <span className="gold">{g}</span>
              <div className="bar-track"><div className="bar-fill" style={{ width: `${v.count / max * 100}%` }} /></div>
              <span style={{ textAlign: 'right' }}>{v.count} · Q{v.avg_quality}</span>
            </div>
          ))}
        </div>
        <div className="card">
          <div className="card-head">
            <div className="card-title"><TrendingUp size={14} /> Structured Feedback Loop</div>
            <span className="tiny muted">NO MODEL RETRAINING</span>
          </div>
          {!feedback?.has_data ? (
            <div className="empty">{feedback?.message || 'No published performance data yet'}</div>
          ) : (
            <div className="item-list">
              {(feedback.recommendations || []).map((r, i) => (
                <div key={i} className="item small">{r}</div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="card-title"><Database size={14} /> Automation History</div>
          <span className="tiny muted">SHEET 5 · RECENT RUNS</span>
        </div>
        {!summary?.recent_runs?.length ? <div className="empty">No automation runs recorded</div> : (
          <div className="item-list" style={{ maxHeight: 220 }}>
            {summary.recent_runs.map((r) => (
              <div key={r.execution_id} className="item row" style={{ justifyContent: 'space-between' }}>
                <span className="mono small">{r.execution_id} · {r.mode} · source {r.source_id ?? 'N/A'}</span>
                <span className="tiny mono muted">{r.clips_created} created · {r.skipped_by_threshold} skipped · {r.start_time}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
