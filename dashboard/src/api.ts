function computeBase(): string {
  const raw = (import.meta as any).env?.VITE_API_URL as string | undefined
  let base = raw && raw.trim() ? raw.trim() : 'http://127.0.0.1:8000'
  base = base.replace(/\/+$/, '')
  return base
}

export const API_BASE = computeBase()

export async function get<T>(path: string): Promise<T> {
  const p = path.startsWith('/') ? path : `/${path}`
  const url = `${API_BASE}${p}`
  const res = await fetch(url)
  if (!res.ok) {
    console.error('API GET failed', { url, status: res.status, statusText: res.statusText })
    throw new Error(`HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}
