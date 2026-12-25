const BASE = ''

const MAX_ERROR_LOG = 50
let errorLog = []
const errorListeners = new Set()

function emitErrors() {
  errorListeners.forEach((fn) => {
    try { fn(errorLog) } catch { /* listener errors must never break requests */ }
  })
}

export function getErrorLog() { return errorLog }
export function subscribeErrors(fn) {
  errorListeners.add(fn)
  return () => errorListeners.delete(fn)
}
export function clearErrorLog() {
  errorLog = []
  emitErrors()
}
function pushError(entry) {
  errorLog = [entry, ...errorLog].slice(0, MAX_ERROR_LOG)
  emitErrors()
  return entry
}

/** Turn any FastAPI detail shape (string, 422 array, object, raw text) into readable text. */
export function formatDetail(detail, fallback = 'Request failed') {
  if (detail == null || detail === '') return fallback
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const parts = detail.map((item) => {
      if (typeof item === 'string') return item
      if (item && typeof item === 'object') {
        const loc = Array.isArray(item.loc) ? item.loc.join('.') : ''
        const msg = item.msg || item.message || item.type || 'invalid value'
        return loc ? `${loc}: ${msg}` : msg
      }
      return String(item)
    }).filter(Boolean)
    return parts.length ? parts.join('; ') : fallback
  }
  if (typeof detail === 'object') {
    for (const key of ['detail', 'message', 'reason', 'error']) {
      const val = detail[key]
      if (typeof val === 'string' && val.trim()) return val
      if (val && typeof val === 'object') return formatDetail(val, fallback)
    }
    try { return JSON.stringify(detail) } catch { return fallback }
  }
  return String(detail)
}

function toPayload(body) {
  if (body === undefined || body === null) return undefined
  if (typeof FormData !== 'undefined' && body instanceof FormData) {
    const out = {}
    for (const [k, v] of body.entries()) {
      out[k] = typeof v === 'string' ? v : (v && v.name ? `[file] ${v.name} (${v.size || 0} bytes)` : '[file]')
    }
    return out
  }
  if (typeof body === 'string') {
    try { return JSON.parse(body) } catch { return body }
  }
  return body
}

function recordFailure({ method, url, status, payload, detail, message }) {
  const entry = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    time: new Date().toISOString(),
    method,
    url,
    status,
    payload,
    detail,
    message,
  }
  pushError(entry)
  // Build-phase dual logging: structured browser console entry + UI toast/drawer.
  console.error('[EMC2 API ERROR]', { method, url, status, payload, detail, message })
  return entry
}

async function request(path, opts = {}) {
  const method = (opts.method || 'GET').toUpperCase()
  const url = BASE + path
  const payload = toPayload(opts.body)

  let res
  try {
    res = await fetch(url, opts)
  } catch (networkErr) {
    const detail = `${networkErr?.name || 'Error'}: ${networkErr?.message || 'fetch failed'}`
    const message = `Network error — is the EMC² backend running? (${detail})`
    const entry = recordFailure({ method, url, status: 0, payload, detail, message })
    const error = new Error(message)
    Object.assign(error, { status: 0, method, url, payload, detail, raw: detail, entry })
    throw error
  }

  const ct = res.headers.get('content-type') || ''
  if (!res.ok) {
    let detail = null
    let rawText = ''
    if (ct.includes('application/json')) {
      try {
        const body = await res.json()
        detail = body && typeof body === 'object' && 'detail' in body ? body.detail : body
      } catch {
        detail = null
      }
    } else {
      try { rawText = (await res.text()).slice(0, 500) } catch { /* ignore */ }
    }
    if (detail == null && rawText) detail = rawText

    let message
    if (typeof detail === 'string' && detail.trim()) {
      message = ct.includes('application/json') ? detail : `${res.status} ${res.statusText}: ${detail}`
    } else {
      message = formatDetail(detail, `${res.status} ${res.statusText}`)
    }
    const entry = recordFailure({ method, url, status: res.status, payload, detail, message })
    const error = new Error(message)
    Object.assign(error, { status: res.status, method, url, payload, detail, raw: detail, entry })
    throw error
  }

  if (ct.includes('application/json')) return res.json()
  return res
}

export const api = {
  get: (p) => request(p),
  post: (p, body) => request(p, {
    method: 'POST',
    headers: body instanceof FormData ? {} : { 'Content-Type': 'application/json' },
    body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
  }),
  patch: (p, body) => request(p, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}),
  }),
  put: (p, body) => request(p, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}),
  }),
  delete: (p) => request(p, { method: 'DELETE' }),
  form: (p, fd) => request(p, { method: 'POST', body: fd }),
}

export function fmtTime(sec) {
  if (sec == null || isNaN(sec)) return '00:00.0'
  const s = Math.max(0, Number(sec))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const r = (s % 60).toFixed(1).padStart(4, '0')
  return (h ? `${h}:` : '') + `${String(m).padStart(2, '0')}:${r}`
}
