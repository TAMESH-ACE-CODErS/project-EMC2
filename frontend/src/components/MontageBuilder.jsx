import React, { useState } from 'react'
import { Clapperboard, Layers3, Play, Volume2 } from 'lucide-react'
import { api } from '../api.js'

export default function MontageBuilder({ project, clips, compilations, onChanged, notify }) {
  const [title, setTitle] = useState('Countdown Compilation')
  const [picked, setPicked] = useState([])
  const [topN, setTopN] = useState(0)
  const [genre, setGenre] = useState('')
  const [aspect, setAspect] = useState('9:16')
  const [slideSec, setSlideSec] = useState(2.0)
  const [countdown, setCountdown] = useState(true)
  const [intro, setIntro] = useState('')
  const [outro, setOutro] = useState('')
  const [voice, setVoice] = useState(false)
  const [busy, setBusy] = useState(false)

  const toggle = (id) => setPicked((arr) => arr.includes(id) ? arr.filter((x) => x !== id) : [...arr, id])
  const build = async () => {
    setBusy(true)
    try {
      const r = await api.post('/api/compilations', {
        project_id: project.id, title, clip_ids: picked, top_n: Number(topN) || 0,
        genre: genre || null, aspect, slide_sec: Number(slideSec) || 2,
        countdown, intro_text: intro, outro_text: outro, voiceover_enabled: voice,
      })
      notify(`Compilation built: #${r.id} (${r.output_path.split(/[\\/]/).pop()})`)
      await onChanged()
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }

  return (
    <div className="wide-grid">
      <div className="card">
        <div className="card-head">
          <div className="card-title"><Clapperboard size={14} /> <span className="card-num">10</span> Countdown Slideshow Builder</div>
          <span className="tiny muted">PILLOW SLIDES + FFMPEG CONCAT</span>
        </div>
        <div className="field"><label>Compilation title</label><input value={title} onChange={(e) => setTitle(e.target.value)} /></div>
        <div className="grid-3">
          <div className="field">
            <label>Aspect</label>
            <select value={aspect} onChange={(e) => setAspect(e.target.value)}>
              <option value="9:16">9:16</option><option value="1:1">1:1</option><option value="16:9">16:9</option>
            </select>
          </div>
          <div className="field"><label>Slide duration (s)</label><input type="number" step="0.5" value={slideSec} onChange={(e) => setSlideSec(e.target.value)} /></div>
          <div className="field"><label>Top-N by quality (0 = manual)</label><input type="number" value={topN} onChange={(e) => setTopN(e.target.value)} /></div>
        </div>
        <div className="grid-2">
          <div className="field"><label>Genre filter (optional)</label><input value={genre} placeholder="e.g. funny" onChange={(e) => setGenre(e.target.value)} /></div>
          <div className="field"><label>Intro / Outro text</label>
            <div className="row">
              <input value={intro} placeholder="Intro" onChange={(e) => setIntro(e.target.value)} />
              <input value={outro} placeholder="Outro" onChange={(e) => setOutro(e.target.value)} />
            </div>
          </div>
        </div>
        <div className="row row-wrap" style={{ marginBottom: 12 }}>
          <label className="check"><input type="checkbox" checked={countdown} onChange={(e) => setCountdown(e.target.checked)} /> #N → #1 countdown slides</label>
          <label className="check"><input type="checkbox" checked={voice} onChange={(e) => setVoice(e.target.checked)} /> <Volume2 size={12} /> Optional TTS voiceover</label>
        </div>
        <button className="btn btn-primary btn-block" onClick={build} disabled={busy || (!picked.length && !topN)}>
          <Layers3 size={13} /> {busy ? 'Assembling…' : `Build compilation (${picked.length || topN} clips)`}
        </button>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="card-title"><Layers3 size={14} /> <span className="card-num">11</span> Select Clips</div>
          <span className="tiny muted">{picked.length} SELECTED</span>
        </div>
        <div className="item-list" style={{ maxHeight: 420 }}>
          {clips.length === 0 && <div className="empty">Export clips first to build a compilation</div>}
          {clips.map((c) => (
            <label key={c.id} className="item row" style={{ cursor: 'pointer', gap: 9 }}>
              <input type="checkbox" checked={picked.includes(c.id)} onChange={() => toggle(c.id)} />
              <div style={{ minWidth: 0, flex: 1 }}>
                <div className="mono small" style={{ wordBreak: 'break-all' }}>{c.filename}</div>
                <div className="tiny muted mono">{c.predicted_genre} {c.genre_confidence?.toFixed(1)}% · Q {c.quality_overall}</div>
              </div>
            </label>
          ))}
        </div>
      </div>

      <div className="card" style={{ gridColumn: '1 / -1' }}>
        <div className="card-head">
          <div className="card-title"><Play size={14} /> Built Compilations</div>
          <span className="tiny muted">{compilations.length} TOTAL</span>
        </div>
        {compilations.length === 0 ? (
          <div className="empty">No compilations yet</div>
        ) : (
          <div className="item-list" style={{ maxHeight: 260 }}>
            {compilations.map((c) => (
              <div key={c.id} className="item row" style={{ justifyContent: 'space-between' }}>
                <div>
                  <div className="item-title">{c.title}</div>
                  <div className="tiny mono muted">{c.aspect} · slide {c.slide_sec}s · {c.created_at}</div>
                </div>
                <a className="btn btn-sm" href={`/api/compilations/${c.id}/file`} target="_blank" rel="noreferrer">
                  <Play size={11} /> Play
                </a>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
