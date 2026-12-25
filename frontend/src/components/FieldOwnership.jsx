import React, { useEffect, useState } from 'react'
import { Cpu, User } from 'lucide-react'
import { api } from '../api.js'

const FIELDS = [
  ['moment_detection', 'Candidate moment detection'],
  ['genre_classification', 'Genre + confidence classification'],
  ['captions', 'Caption & title drafting'],
  ['watermark_placement', 'Watermark placement suggestions'],
  ['publish_approval', 'Publish approval'],
]

export default function FieldOwnership({ project, onChanged, notify }) {
  const [own, setOwn] = useState({})
  useEffect(() => {
    try { setOwn(JSON.parse(project.field_ownership_json || '{}')) } catch { setOwn({}) }
  }, [project.field_ownership_json])

  const save = async (field, value) => {
    const next = { ...own, [field]: value }
    setOwn(next)
    try {
      await api.patch(`/api/projects/${project.id}`, { field_ownership: next })
      notify(`${field} → ${value}`)
      onChanged()
    } catch (e) { notify(e.message, true) }
  }

  return (
    <div className="card">
      <div className="card-head">
        <div className="card-title"><Cpu size={14} /> <span className="card-num">18</span> Semi-Auto Field Ownership</div>
        <span className="tiny muted">WHO HANDLES EACH STEP</span>
      </div>
      <div className="item-list" style={{ maxHeight: 'none' }}>
        {FIELDS.map(([key, label]) => (
          <div key={key} className="item row" style={{ justifyContent: 'space-between', gap: 10 }}>
            <span className="small">{label}</span>
            <div className="mode-pill">
              <button className={own[key] === 'user' || !own[key] ? 'active' : ''}
                onClick={() => save(key, 'user')} title="User decides this field">
                <User size={10} style={{ verticalAlign: 'middle', marginRight: 4 }} />User
              </button>
              <button className={own[key] === 'ai' ? 'active' : ''}
                onClick={() => save(key, 'ai')} title="AI / agent handles this field">
                <Cpu size={10} style={{ verticalAlign: 'middle', marginRight: 4 }} />AI
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
