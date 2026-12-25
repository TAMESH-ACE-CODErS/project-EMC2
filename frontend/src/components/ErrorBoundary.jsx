import React from 'react'
import { AlertTriangle, Check, Copy, RotateCcw } from 'lucide-react'
import { copyText } from '../errorUtils.js'

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props)
    this.state = { error: null, info: null, copied: false }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    this.setState({ info })
    console.error('[EMC2 RENDER ERROR]', {
      message: error?.message,
      stack: error?.stack,
      componentStack: info?.componentStack,
    })
  }

  render() {
    if (!this.state.error) return this.props.children
    const { error, info, copied } = this.state
    const raw = JSON.stringify({
      message: error?.message,
      stack: error?.stack,
      componentStack: info?.componentStack,
    }, null, 2)
    return (
      <div className="boundary-fallback">
        <div className="card">
          <div className="card-title" style={{ color: 'var(--danger)' }}>
            <AlertTriangle size={15} /> UI render error
          </div>
          <p className="small muted">
            The interface hit an unexpected error. Details were logged to the browser console.
          </p>
          <pre className="error-json">{raw}</pre>
          <div className="row row-wrap" style={{ marginTop: 12 }}>
            <button className="btn btn-primary" onClick={() => window.location.reload()}>
              <RotateCcw size={12} /> Reload EMC²
            </button>
            <button
              className="btn"
              onClick={async () => {
                const ok = await copyText(raw)
                this.setState({ copied: ok })
              }}
            >
              {copied ? <Check size={12} /> : <Copy size={12} />} {copied ? 'Copied' : 'Copy Error'}
            </button>
          </div>
        </div>
      </div>
    )
  }
}
