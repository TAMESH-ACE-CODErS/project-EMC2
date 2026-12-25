import React, { useEffect, useState } from 'react'
import { Stamp, Upload, Plus, Eye, Trash2, Clock } from 'lucide-react'
import { api } from '../api.js'

const DEFAULT = {
  name: 'Custom', text: 'ERSTER MOND', logo_path: '', color: '#C9A227',
  font_size: 42, opacity_pct: 80, position: 'top_right', margin_px: 54,
  start_sec: 0, end_sec: '', animation: 'fade', show_sec: 4, every_sec: 20,
}

export default function WatermarkStudio({ presets, sources, activeSource, onChanged, notify }) {
  const [p, setP] = useState(DEFAULT)
  const [aspect, setAspect] = useState('9:16')
  const [time, setTime] = useState(0)
  const [preview, setPreview] = useState('')
  const [sim, setSim] = useState(0)
  const [busy, setBusy] = useState(false)
  const set = (k, v) => setP((o) => ({ ...o, [k]: v }))

  const loadPreset = (id) => {
    const found = presets.find((x) => x.id === Number(id))
    if (found) setP({ ...found, end_sec: found.end_sec ?? '' })
  }

  // Debounced live server-side overlay preview on the real video frame
  useEffect(() => {
    let cancelled = false
    const t = setTimeout(async () => {
      try {
        const body = {
          source_id: activeSource?.id ?? null,
          time_sec: time, aspect_ratio: aspect,
          preset: { ...p, logo_path: p.logo_path || null,
                    end_sec: p.end_sec === '' ? null : Number(p.end_sec),
                    margin_px: Number(p.margin_px), opacity_pct: Number(p.opacity_pct),
                    font_size: Number(p.font_size), show_sec: Number(p.show_sec),
                    every_sec: Number(p.every_sec), start_sec: Number(p.start_sec) },
        }
        const r = await fetch('/api/watermarks/preview', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        })
        if (!r.ok) throw new Error((await r.text()).slice(0, 200))
        const blob = await r.blob()
        if (!cancelled) {
          const url = URL.createObjectURL(blob)
          setPreview((prev) => { if (prev) URL.revokeObjectURL(prev); return url })
        }
      } catch (e) { if (!cancelled) notify(e.message, true) }
    }, 260)
    return () => { cancelled = true; clearTimeout(t) }
  }, [p, aspect, time, activeSource?.id])

  // Interval pop-in simulator: show Y sec every X sec
  useEffect(() => {
    const every = Math.max(1, Number(p.every_sec) || 20)
    const id = setInterval(() => setSim((v) => (v + 0.25) % every), 250)
    return () => clearInterval(id)
  }, [p.every_sec])

  const upload = async (file) => {
    if (!file) return
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const r = await api.form('/api/watermarks/upload', fd)
      set('logo_path', r.logo_path)
      notify(`Logo ready: ${r.filename} (${r.ext})`)
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }

  const save = async () => {
    try {
      const body = { ...p, end_sec: p.end_sec === '' ? null : Number(p.end_sec) }
      delete body.id
      const r = await api.post('/api/watermarks', body)
      notify(`Preset saved: ${r.name}`)
      onChanged()
    } catch (e) { notify(e.message, true) }
  }

  const showSec = Math.max(0.2, Number(p.show_sec) || 4)
  const everySec = Math.max(showSec, Number(p.every_sec) || 20)
  const onAir = sim <= showSec

  return (
    <div className="wide-grid">
      <div className="card">
        <div className="card-head">
          <div className="card-title"><Stamp size={14} /> <span className="card-num">08</span> Live Watermark Preview</div>
          <div className="mode-pill">
            <button className={aspect === '9:16' ? 'active' : ''} onClick={() => setAspect('9:16')}>9:16</button>
            <button className={aspect === '16:9' ? 'active' : ''} onClick={() => setAspect('16:9')}>16:9</button>
          </div>
        </div>
        <div style={{ display: 'flex', justifyContent: 'center', background: '#08090C', padding: 14, border: '1px solid var(--line-soft)' }}>
          <div className="wm-frame" style={{ width: aspect === '9:16' ? 270 : 480, aspectRatio: aspect === '9:16' ? '9/16' : '16/9' }}>
            {preview ? <img src={preview} alt="Watermark overlay preview" /> : <span className="tiny muted">Loading preview…</span>}
            <div className="wm-guides" />
          </div>
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          <Clock size={12} className="gold" />
          <span className="tiny mono muted">FRAME AT</span>
          <label htmlFor="emc2-frame-time" style={{ display: 'none' }}>Preview frame time</label>
          <input id="emc2-frame-time" type="range" min="0" max={Math.max(10, activeSource?.duration_sec || 60)} step="0.5"
            value={time} onChange={(e) => setTime(Number(e.target.value))} />
          <span className="mono gold small">{time.toFixed(1)}s</span>
        </div>
        <div style={{ marginTop: 14 }}>
          <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
            <span className="tiny mono muted">INTERVAL POP-IN SIMULATOR</span>
            <span className={`tiny mono ${onAir ? 'gold' : 'muted'}`}>
              {onAir ? `VISIBLE ${sim.toFixed(1)} / ${showSec}s` : `HIDDEN · next in ${(everySec - sim).toFixed(1)}s`}
            </span>
          </div>
          <div className="wm-interval">
            {Array.from({ length: 20 }).map((_, i) => {
              const t = i * everySec / 20
              return <span key={i} className={t < showSec ? 'on' : ''} />
            })}
          </div>
          <div className="tiny muted mono" style={{ marginTop: 5 }}>
            show {showSec}s every {everySec}s · animation: {p.animation} · safe margin {p.margin_px}px
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="card-title"><Eye size={14} /> <span className="card-num">09</span> Watermark Presets</div>
          <button className="btn btn-sm" onClick={save}><Plus size={11} /> Save preset</button>
        </div>
        <div className="field">
          <label>Load reusable preset</label>
          <select onChange={(e) => loadPreset(e.target.value)} value="">
            <option value="">— select —</option>
            {presets.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </div>
        <div className="field">
          <label>Logo (.png, .svg, .jpg) — optional</label>
          <div className="row">
            <button className="btn btn-sm" onClick={() => document.getElementById('wm-logo').click()} disabled={busy}>
              <Upload size={11} /> Upload logo
            </button>
            <span className="tiny muted mono" style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {p.logo_path ? p.logo_path.split(/[\\/]/).pop() : 'text only'}
            </span>
            <input id="wm-logo" type="file" accept=".png,.svg,.jpg,.jpeg,.webp" hidden
              onChange={(e) => upload(e.target.files[0])} />
          </div>
        </div>
        <div className="grid-2">
          <div className="field"><label>Preset name</label><input value={p.name} onChange={(e) => set('name', e.target.value)} /></div>
          <div className="field"><label>Custom text</label><input value={p.text} onChange={(e) => set('text', e.target.value)} /></div>
        </div>
        <div className="grid-2">
          <div className="field"><label>Color</label><input type="text" value={p.color} onChange={(e) => set('color', e.target.value)} /></div>
          <div className="field"><label>Font size (px)</label><input type="number" value={p.font_size} onChange={(e) => set('font_size', Number(e.target.value))} /></div>
        </div>
        <div className="field">
          <label>Opacity — {p.opacity_pct}%</label>
          <input type="range" min="0" max="100" value={p.opacity_pct} onChange={(e) => set('opacity_pct', Number(e.target.value))} />
        </div>
        <div className="grid-2">
          <div className="field">
            <label>Position</label>
            <select value={p.position} onChange={(e) => set('position', e.target.value)}>
              {['top_left','top_center','top_right','bottom_left','bottom_center','bottom_right','center'].map((x) =>
                <option key={x} value={x}>{x}</option>)}
            </select>
          </div>
          <div className="field">
            <label>Animation</label>
            <select value={p.animation} onChange={(e) => set('animation', e.target.value)}>
              <option value="fade">Fade in/out</option>
              <option value="static">Static interval</option>
            </select>
          </div>
        </div>
        <div className="field">
          <label>Safe margin (px) — {p.margin_px}</label>
          <input type="range" min="16" max="160" value={p.margin_px} onChange={(e) => set('margin_px', Number(e.target.value))} />
        </div>
        <div className="grid-2">
          <div className="field"><label>Show (Y sec)</label><input type="number" step="0.5" value={p.show_sec} onChange={(e) => set('show_sec', Number(e.target.value))} /></div>
          <div className="field"><label>Every (X sec)</label><input type="number" step="0.5" value={p.every_sec} onChange={(e) => set('every_sec', Number(e.target.value))} /></div>
        </div>
        <div className="grid-2">
          <div className="field"><label>Start (s)</label><input type="number" step="0.5" value={p.start_sec} onChange={(e) => set('start_sec', Number(e.target.value))} /></div>
          <div className="field"><label>End (s, blank = clip end)</label><input type="number" step="0.5" value={p.end_sec} onChange={(e) => set('end_sec', e.target.value)} /></div>
        </div>
        <div className="tiny muted mono" style={{ marginTop: 6 }}>
          Watermarks are strictly optional — "None" preset exports with zero branding.
        </div>
        <div className="item-list" style={{ maxHeight: 160, marginTop: 12 }}>
          {presets.map((x) => (
            <div key={x.id} className="item row" style={{ justifyContent: 'space-between', padding: '6px 9px' }}>
              <span className="mono small">{x.name}</span>
              {x.name !== 'None' && x.name !== 'Erster Mond' && (
                <button className="btn btn-sm btn-ghost" onClick={async () => {
                  await api.delete(`/api/watermarks/${x.id}`); notify('Preset deleted'); onChanged()
                }}><Trash2 size={11} /></button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
