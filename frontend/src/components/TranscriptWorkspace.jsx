import React, { useEffect, useMemo, useRef, useState } from 'react'
import { Play, Pause, Scissors, Sparkles, ChevronLeft, ChevronRight, Film, Captions, Volume2, Info, ScanLine } from 'lucide-react'
import { api, fmtTime } from '../api.js'

function groupSentences(words) {
  const out = []
  let cur = []
  for (let i = 0; i < words.length; i++) {
    const w = words[i]
    cur.push(w)
    const gap = i + 1 < words.length ? words[i + 1].start - w.end : 99
    if (gap > 0.5 || /[.!?…]$/.test(w.text || '')) {
      out.push(cur)
      cur = []
    }
  }
  if (cur.length) out.push(cur)
  return out
}

export default function TranscriptWorkspace({
  activeSource, transcript, project, presets, onTranscriptChanged,
  onClipCreated, onCandidates, notify,
}) {
  const videoRef = useRef(null)
  const [playing, setPlaying] = useState(false)
  const [now, setNow] = useState(0)
  const [duration, setDuration] = useState(activeSource?.duration_sec || 0)
  const [sel, setSel] = useState({ start: 0, end: 0 })
  const [activeSent, setActiveSent] = useState(-1)
  const [busy, setBusy] = useState(false)
  const [checked, setChecked] = useState([])
  const lastCheckRef = useRef(-1)
  const [autoTr, setAutoTr] = useState(!!project?.auto_transcribe)
  const [showInfo, setShowInfo] = useState(false)
  const [trBusy, setTrBusy] = useState(false)
  const autoTrTriedRef = useRef(null)
  const [opts, setOpts] = useState({
    aspect_ratio: '9:16', crop_mode: 'blurred_bg',
    captions_enabled: false, watermark_enabled: false, watermark_preset_id: null,
    normalize_audio: true, remove_silence: false, use_smart_boundaries: true,
    pad_pre: 2, pad_post: 2, confirmed_genre: '', genre_confidence: '',
    outro_template: 'none', outro_text: '',
  })
  const set = (k, v) => setOpts((o) => ({ ...o, [k]: v }))

  useEffect(() => {
    setNow(0)
    setDuration(activeSource?.duration_sec || 0)
    setSel({ start: 0, end: 0 })
    setActiveSent(-1)
    setChecked([])
    lastCheckRef.current = -1
  }, [activeSource?.id])

  const words = transcript?.words || []
  const sentences = useMemo(() => groupSentences(words), [words])
  const activeWord = words.findIndex((w) => now >= w.start && now <= w.end)
  const srcUrl = activeSource ? `/api/sources/${activeSource.id}/media` : ''

  // Keep the checkbox in sync with the persisted per-project preference.
  useEffect(() => { setAutoTr(!!project?.auto_transcribe) },
    [project?.id, project?.auto_transcribe])

  const toggleAutoTr = async (e) => {
    const checked = e.target.checked
    setAutoTr(checked)
    if (!project?.id) return
    try {
      await api.patch(`/api/projects/${project.id}`, { auto_transcribe: checked })
    } catch (err) {
      setAutoTr(!checked)
      notify(err.message, true)
    }
  }

  const runTranscribe = async () => {
    if (!activeSource || trBusy) return
    autoTrTriedRef.current = activeSource.id
    setTrBusy(true)
    try {
      const r = await api.post(`/api/sources/${activeSource.id}/transcribe`, {})
      notify(`Transcribed ${r.words.length} words (${r.model_version})`)
      await onTranscriptChanged?.(activeSource.id)
    } catch (e) { notify(e.message, true) } finally { setTrBusy(false) }
  }

  // Auto-transcribe: when a source without a cached transcript becomes active,
  // run local faster-whisper once (backend skips when a cache exists).
  useEffect(() => {
    if (!autoTr || !activeSource) return
    if (transcript?.source_id !== activeSource.id) return // transcript not loaded yet
    if (words.length > 0 || autoTrTriedRef.current === activeSource.id) return
    autoTrTriedRef.current = activeSource.id
    let cancelled = false
    ;(async () => {
      setTrBusy(true)
      try {
        const r = await api.post(`/api/sources/${activeSource.id}/transcribe`, {})
        if (cancelled) return
        notify(`Auto-transcribed ${r.words.length} words (${r.model_version})`)
        await onTranscriptChanged?.(activeSource.id)
      } catch (e) { if (!cancelled) notify(e.message, true) }
      finally { if (!cancelled) setTrBusy(false) }
    })()
    return () => { cancelled = true }
  }, [autoTr, activeSource?.id, transcript?.source_id, words.length,
      onTranscriptChanged, notify])

  const seek = (t) => {
    const clamped = Math.max(0, Math.min(duration || t, t))
    if (videoRef.current) videoRef.current.currentTime = clamped
    setNow(clamped)
  }
  const togglePlay = () => {
    const v = videoRef.current
    if (!v) return
    if (v.paused) { v.play(); setPlaying(true) } else { v.pause(); setPlaying(false) }
  }
  const selectSentence = (idx, grp) => {
    setActiveSent(idx)
    const nudge = opts.use_smart_boundaries ? 0 : 2
    const start = Math.max(0, grp[0].start - nudge)
    const end = Math.min(duration || grp[grp.length - 1].end + 5, grp[grp.length - 1].end + nudge)
    setSel({ start: +start.toFixed(2), end: +end.toFixed(2) })
    seek(start)
  }
  const nudge = (side, delta) => {
    setSel((s) => {
      if (side === 'start') return { ...s, start: Math.max(0, +(s.start + delta).toFixed(2)) }
      return { ...s, end: Math.max(s.start + 0.5, +(s.end + delta).toFixed(2)) }
    })
  }
  const useSelection = (cand) => {
    setSel({ start: cand.start_sec, end: cand.end_sec })
    if (cand.predicted_genre) set('confirmed_genre', cand.predicted_genre)
    seek(cand.start_sec)
  }

  const detect = async () => {
    if (project.mode === 'manual') {
      notify('AI is disabled in Manual mode — switch to Semi-Auto or Auto for moment detection', true)
      return
    }
    if (!activeSource) return
    setBusy(true)
    try {
      // Auto-transcribe before detection so the transcript box reflects the words
      // the detector used (backend reuses its own cache when present).
      if (autoTr && words.length === 0) {
        autoTrTriedRef.current = activeSource.id
        const t = await api.post(`/api/sources/${activeSource.id}/transcribe`, {})
        await onTranscriptChanged?.(activeSource.id)
        if (!t.words?.length) {
          notify('Transcription produced no words — detection needs spoken content', true)
          setBusy(false)
          return
        }
      }
      const r = await api.post('/api/clips/candidates', {
        source_id: activeSource.id, project_id: project.id,
      })
      notify(`Detected ${r.candidates.length} moments · ${r.accepted} accepted, ${r.rejected_by_threshold} below threshold`)
      onCandidates?.(r)
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }

  const toggleCheck = (idx, ev) => {
    ev.stopPropagation()
    if (ev.shiftKey && lastCheckRef.current >= 0 && lastCheckRef.current !== idx) {
      const a = Math.min(lastCheckRef.current, idx)
      const b = Math.max(lastCheckRef.current, idx)
      setChecked((prev) => {
        const range = []
        for (let i = a; i <= b; i++) range.push(i)
        return [...new Set([...prev, ...range])].sort((x, y) => x - y)
      })
    } else {
      lastCheckRef.current = idx
      setChecked((prev) => (prev.includes(idx)
        ? prev.filter((i) => i !== idx)
        : [...prev, idx].sort((x, y) => x - y)))
    }
  }

  const createCandidates = async () => {
    if (!checked.length || !activeSource) return
    setBusy(true)
    try {
      const ranges = checked.map((i) => ({
        start_sec: +sentences[i][0].start.toFixed(2),
        end_sec: +sentences[i][sentences[i].length - 1].end.toFixed(2),
      }))
      const r = await api.post('/api/clips/candidates/batch', {
        source_id: activeSource.id, project_id: project.id, ranges,
      })
      notify(`Created ${r.created} candidates from selection`)
      setChecked([])
      lastCheckRef.current = -1
      onCandidates?.(r)
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }

  const exportClip = async () => {
    if (!activeSource || sel.end <= sel.start) {
      notify('Select a transcript sentence or set start/end first', true)
      return
    }
    setBusy(true)
    try {
      const body = {
        project_id: project.id, source_id: activeSource.id,
        start_sec: sel.start, end_sec: sel.end,
        aspect_ratio: opts.aspect_ratio, crop_mode: opts.crop_mode,
        crop_offset_x: opts.crop_offset_x || 0, crop_offset_y: opts.crop_offset_y || 0,
        captions_enabled: opts.captions_enabled,
        watermark_enabled: opts.watermark_enabled,
        watermark_preset_id: opts.watermark_enabled ? opts.watermark_preset_id : null,
        normalize_audio: opts.normalize_audio, remove_silence: opts.remove_silence,
        use_smart_boundaries: opts.use_smart_boundaries,
        pad_pre: Number(opts.pad_pre) || 2, pad_post: Number(opts.pad_post) || 2,
        end_pad_sec: 1.2,
        outro_template: opts.outro_template,
        outro_text: opts.outro_template === 'custom' ? ((opts.outro_text || '').trim() || null) : null,
      }
      if (opts.confirmed_genre) body.confirmed_genre = opts.confirmed_genre
      if (opts.genre_confidence) body.genre_confidence = Number(opts.genre_confidence)
      const clip = await api.post('/api/clips', body)
      notify(`Exported ${clip.filename}`)
      onClipCreated?.(clip)
    } catch (e) { notify(e.message, true) } finally { setBusy(false) }
  }

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div className="card-title"><Film size={14} /> <span className="card-num">04</span> Monitor</div>
          <span className="tiny mono muted">{activeSource?.source_name || 'NO SOURCE LOADED'}</span>
        </div>
        <div className="stage">
          <span className="stage-cross tl" /><span className="stage-cross tr" />
          <span className="stage-cross bl" /><span className="stage-cross br" />
          {activeSource ? (
            <video ref={videoRef} src={srcUrl} preload="metadata"
              onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || duration)}
              onTimeUpdate={(e) => setNow(e.currentTarget.currentTime)}
              onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
              onClick={togglePlay} />
          ) : (
            <div className="stage-empty">
              <div style={{ fontFamily: 'var(--display)', fontSize: 22, color: 'var(--gold)' }}>EMC²</div>
              <div>Import a YouTube URL, stream, or local file to begin clipping</div>
            </div>
          )}
        </div>
        <div className="transport">
          <button className="btn btn-sm" onClick={togglePlay} disabled={!activeSource}>
            {playing ? <Pause size={12} /> : <Play size={12} />}
          </button>
          <label htmlFor="emc2-playback" style={{ display: 'none' }}>Video position</label>
          <input id="emc2-playback" type="range" min="0" max={duration || 1} step="0.1" value={now}
            onChange={(e) => seek(Number(e.target.value))} disabled={!activeSource} />
          <span className="timecode">{fmtTime(now)}</span>
          <span className="tiny muted mono">/ {fmtTime(duration)}</span>
        </div>

        <div className="grid-3" style={{ marginTop: 12 }}>
          <div className="field" style={{ margin: 0 }}>
            <label>Clip start</label>
            <input type="number" step="0.1" value={sel.start || ''}
              onChange={(e) => setSel((s) => ({ ...s, start: Number(e.target.value) }))} />
          </div>
          <div className="field" style={{ margin: 0 }}>
            <label>Clip end</label>
            <input type="number" step="0.1" value={sel.end || ''}
              onChange={(e) => setSel((s) => ({ ...s, end: Number(e.target.value) }))} />
          </div>
          <div className="field" style={{ margin: 0 }}>
            <label>Duration</label>
            <div className="mono gold" style={{ padding: '8px 0', fontSize: 15 }}>
              {fmtTime(Math.max(0, sel.end - sel.start))}
            </div>
          </div>
        </div>
        <div className="row row-wrap" style={{ marginTop: 10 }}>
          <button className="btn btn-sm" onClick={() => nudge('start', -2)}><ChevronLeft size={11} /> [-2s] start</button>
          <button className="btn btn-sm" onClick={() => nudge('start', 2)}>[+2s] start</button>
          <button className="btn btn-sm" onClick={() => nudge('end', -2)}>[-2s] end</button>
          <button className="btn btn-sm" onClick={() => nudge('end', 2)}>[+2s] end <ChevronRight size={11} /></button>
          <span className="topbar-spacer" />
          <button className="btn btn-sm" onClick={detect} disabled={busy || !activeSource}>
            <Sparkles size={11} /> {project.mode === 'manual' ? 'AI off (Manual)' : 'Detect candidates'}
          </button>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="card-title"><Captions size={14} /> <span className="card-num">05</span> Transcript-Alongside-Video
            <span className="info-wrap">
              <button type="button" className="info-btn" aria-label="About this panel"
                onClick={() => setShowInfo((v) => !v)}
                onMouseEnter={() => setShowInfo(true)}
                onMouseLeave={() => setShowInfo(false)}
                onFocus={() => setShowInfo(true)}
                onBlur={() => setShowInfo(false)}>
                <Info size={12} />
              </button>
              {showInfo && (
                <div className="tooltip transcript-info" role="note">
                  <b>WHY IT'S HERE</b>
                  <span>Powers punchline-safe auto-clipping, word-to-seek playback and .ass captions.</span>
                  <b>HOW TO USE</b>
                  <span>1. Click any word to jump the video preview to that timestamp.</span>
                  <span>2. Check sentence boxes (Shift-click a range) to select lines.</span>
                  <span>3. Click "Create candidates from selected" or set Clip start/end.</span>
                  <span>4. Leave Auto-transcribe checked to let EMC² generate transcripts automatically.</span>
                </div>
              )}
            </span>
          </div>
          <span className="tiny mono muted">{words.length} WORDS · CLICK WORD TO SEEK</span>
        </div>
        <div className="row row-wrap" style={{ marginBottom: 10, gap: 8 }}>
          <label className="check">
            <input type="checkbox" checked={autoTr} onChange={toggleAutoTr}
              aria-label="Auto-transcribe new sources and before Detect candidates" />
            Auto-transcribe new sources & before Detect candidates
          </label>
          {activeSource && words.length === 0 && (
            <>
              <button className="btn btn-sm" onClick={runTranscribe} disabled={trBusy}>
                <ScanLine size={11} /> {trBusy ? 'Transcribing…' : 'Run Transcription'}
              </button>
              <span className="tiny muted">local faster-whisper · cached in SQLite</span>
            </>
          )}
        </div>
        {sentences.length > 0 && (
          <div className="row row-wrap" style={{ marginBottom: 10, gap: 8 }}>
            <button className="btn btn-sm" onClick={createCandidates} disabled={busy || !checked.length}>
              <Scissors size={11} /> Create candidates from selected ({checked.length})
            </button>
            {checked.length > 0 && (
              <button className="btn btn-sm" onClick={() => { setChecked([]); lastCheckRef.current = -1 }}>
                Clear
              </button>
            )}
            <span className="tiny muted">Check sentences · Shift-click for ranges</span>
          </div>
        )}
        <div className="transcript">
          {sentences.length === 0 ? (
            <div className="empty">
              {activeSource
                ? 'No word timestamps yet — hit Run Transcription above, or leave Auto-transcribe checked.'
                : 'Import a source first, then transcribe to unlock word-level timestamps.'}
            </div>
          ) : sentences.map((grp, idx) => {
            const st = grp[0].start
            const en = grp[grp.length - 1].end
            return (
              <div key={idx} className={`sentence ${activeSent === idx ? 'selected' : ''}`}>
                <div className="sentence-meta">
                  <label className="check" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" checked={checked.includes(idx)}
                      onClick={(e) => toggleCheck(idx, e)} onChange={() => {}}
                      aria-label="Select sentence" />
                  </label>
                  <span className="tiny mono gold">{fmtTime(st)} — {fmtTime(en)}</span>
                  <button className="btn btn-sm" onClick={() => selectSentence(idx, grp)}>
                    <Scissors size={10} /> Clip sentence
                  </button>
                </div>
                <div style={{ fontSize: 13, lineHeight: 1.75 }}>
                  {grp.map((w, wi) => (
                    <span key={wi}
                      className={`word ${words[activeWord] === w ? 'active' : ''}`}
                      onClick={() => seek(w.start)}
                      title={`${fmtTime(w.start)}–${fmtTime(w.end)} · ${Math.round((w.probability || 0) * 100)}%`}
                    >{w.text}{wi < grp.length - 1 ? ' ' : ''}</span>
                  ))}
                </div>
              </div>
            )
          })}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="card-title"><Scissors size={14} /> <span className="card-num">06</span> Export Settings</div>
          <span className="tiny muted">MANUAL CONTROLS · AI OPTIONAL</span>
        </div>
        <div className="grid-3">
          <div className="field">
            <label>Aspect ratio</label>
            <select value={opts.aspect_ratio} onChange={(e) => set('aspect_ratio', e.target.value)}>
              <option value="9:16">9:16 Vertical</option>
              <option value="1:1">1:1 Square</option>
              <option value="16:9">16:9 Horizontal</option>
            </select>
          </div>
          <div className="field">
            <label>Smart reframing</label>
            <select value={opts.crop_mode} onChange={(e) => set('crop_mode', e.target.value)}>
              <option value="blurred_bg">Blurred background fill</option>
              <option value="center_crop">Center crop + offset</option>
              <option value="letterbox">Letterbox</option>
            </select>
          </div>
          <div className="field">
            <label>Watermark preset</label>
            <select value={opts.watermark_preset_id ?? ''} disabled={!opts.watermark_enabled}
              onChange={(e) => set('watermark_preset_id', e.target.value ? Number(e.target.value) : null)}>
              <option value="">None</option>
              {presets.filter((p) => p.name !== 'None').map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="row row-wrap" style={{ marginBottom: 12 }}>
          <label className="check"><input type="checkbox" checked={opts.captions_enabled}
            onChange={(e) => set('captions_enabled', e.target.checked)} /> <Captions size={12} /> Captions (.ass)</label>
          <label className="check"><input type="checkbox" checked={opts.watermark_enabled}
            onChange={(e) => set('watermark_enabled', e.target.checked)} /> Watermark (optional)</label>
          <label className="check"><input type="checkbox" checked={opts.normalize_audio}
            onChange={(e) => set('normalize_audio', e.target.checked)} /> <Volume2 size={12} /> -14 LUFS audio</label>
          <label className="check"><input type="checkbox" checked={opts.remove_silence}
            onChange={(e) => set('remove_silence', e.target.checked)} /> Remove silence</label>
          <label className="check"><input type="checkbox" checked={opts.use_smart_boundaries}
            onChange={(e) => set('use_smart_boundaries', e.target.checked)} /> Smart boundaries</label>
        </div>
        <div className="grid-3">
          <div className="field">
            <label>Pre-pad (s)</label>
            <input type="number" step="0.5" value={opts.pad_pre}
              disabled={!opts.use_smart_boundaries} onChange={(e) => set('pad_pre', Number(e.target.value))} />
          </div>
          <div className="field">
            <label>Post-pad (s)</label>
            <input type="number" step="0.5" value={opts.pad_post}
              disabled={!opts.use_smart_boundaries} onChange={(e) => set('pad_post', Number(e.target.value))} />
          </div>
          <div className="field">
            <label>Confirm genre (optional)</label>
            <input type="text" placeholder="auto-detect" value={opts.confirmed_genre}
              onChange={(e) => set('confirmed_genre', e.target.value)} />
          </div>
          <div className="field">
            <label>Outro voiceover (CTA)</label>
            <select value={opts.outro_template} onChange={(e) => set('outro_template', e.target.value)}>
              <option value="none">None</option>
              <option value="follow">Follow for more</option>
              <option value="part2">Full story · Part 2</option>
              <option value="bio">Full info in bio</option>
              <option value="custom">Custom text</option>
            </select>
          </div>
          {opts.outro_template === 'custom' && (
            <div className="field">
              <label>Custom outro text</label>
              <input type="text" maxLength={200} placeholder="Closing CTA line (spoken, ~200 chars)"
                value={opts.outro_text} onChange={(e) => set('outro_text', e.target.value)} />
            </div>
          )}
          {opts.outro_template !== 'none' && (
            <span className="tiny muted" style={{ gridColumn: '1 / -1' }}>
              Spoken end-card appended via Vaaya TTS · needs VAAYA_API_KEY in .env
            </span>
          )}
        </div>
        <button className="btn btn-primary btn-block" onClick={exportClip} disabled={busy || !activeSource}>
          <Scissors size={13} /> {busy ? 'Rendering…' : 'Export clip → {genre}(conf)(seed).mp4'}
        </button>
      </div>
    </div>
  )
}
