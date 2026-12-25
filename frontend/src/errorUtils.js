export async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch { /* fall back below */ }
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.setAttribute('readonly', '')
    ta.style.position = 'fixed'
    ta.style.top = '-1000px'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    return ok
  } catch {
    return false
  }
}

export function errorReport(err) {
  if (!err) return ''
  try {
    return JSON.stringify({
      time: err.time || new Date().toISOString(),
      method: err.method || null,
      url: err.url || null,
      status: err.status ?? null,
      message: err.message || String(err),
      detail: err.detail ?? null,
      payload: err.payload ?? null,
    }, null, 2)
  } catch {
    return String(err)
  }
}
