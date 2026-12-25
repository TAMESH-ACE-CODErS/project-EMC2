export function validateUrl(raw) {
  const value = (raw || '').trim()
  if (!value) return 'Paste a YouTube, stream or direct video URL to continue.'
  if (/\s/.test(value)) return 'URL contains whitespace — remove spaces and try again.'
  let u
  try {
    u = new URL(value)
  } catch {
    return 'Invalid URL — include https:// and a full host name (example: https://youtube.com/watch?v=...).'
  }
  if (!['http:', 'https:'].includes(u.protocol)) {
    return 'URL must start with http:// or https://.'
  }
  if (!u.hostname || (!u.hostname.includes('.') && u.hostname !== 'localhost')) {
    return 'URL is missing a valid host name.'
  }
  return ''
}
