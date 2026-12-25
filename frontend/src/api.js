const BASE = ''

async function request(path, opts = {}) {
  const res = await fetch(BASE + path, opts)
  const ct = res.headers.get('content-type') || ''
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    if (ct.includes('application/json')) {
      try { detail = (await res.json()).detail || detail } catch {}
    } else {
      try { detail = (await res.text()).slice(0, 300) } catch {}
    }
    throw new Error(detail)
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
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  }),
  put: (p, body) => request(p, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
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
