import React, { useState } from 'react'

export default function ScoreBadge({ clip }) {
  const [show, setShow] = useState(false)
  const genre = clip.confirmed_genre || clip.predicted_genre || 'unknown'
  const conf = clip.genre_confidence != null ? Number(clip.genre_confidence).toFixed(1) : 'N/A'
  const q = clip.quality_overall != null ? Number(clip.quality_overall).toFixed(1) : 'N/A'
  return (
    <div className="badges">
      <span className="badge badge-genre" title="Genre Confidence — likelihood this belongs to the category">
        {genre} <b>{conf}%</b>
      </span>
      <span className="badge badge-quality" style={{ position: 'relative' }}
        onMouseEnter={() => setShow(true)} onMouseLeave={() => setShow(false)}
        onClick={() => setShow((v) => !v)}
        title="Separate Overall Clip Quality Score — hover for breakdown">
        Quality <b>{q}</b>
        {show && (
          <div className="tooltip">
            <span className="gold" style={{ gridColumn: '1/-1', fontWeight: 600 }}>
              QUALITY BREAKDOWN (0–100)
            </span>
            <span>Audio</span><b>{clip.audio_quality ?? 'N/A'}</b>
            <span>Visual</span><b>{clip.visual_quality ?? 'N/A'}</b>
            <span>Boundary</span><b>{clip.boundary_quality ?? 'N/A'}</b>
            <span>Context</span><b>{clip.context_completeness ?? 'N/A'}</b>
            <span>Duplicate (higher = dup)</span><b>{clip.duplicate_score ?? 'N/A'}</b>
            <span>Overall weighted</span><b>{q}</b>
          </div>
        )}
      </span>
    </div>
  )
}
