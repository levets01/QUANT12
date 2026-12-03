const BASE = ''
async function getJSON<T>(url: string): Promise<T> {
  const r = await fetch(BASE + url)
  if (!r.ok) throw new Error(`${r.status} ${url}`)
  return r.json() as Promise<T>
}
async function post(url: string): Promise<any> {
  const r = await fetch(BASE + url, { method: 'POST' })
  if (!r.ok) throw new Error(`${r.status} ${url}`)
  return r.json().catch(() => ({}))
}
export const api = {
  status: () => getJSON<any>('/api/status'),
  agents: () => getJSON<any[]>('/api/agents'),
  events: (params: Record<string, string | number> = {}) => {
    const q = new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)]))
    return getJSON<any[]>(`/api/events?${q.toString()}`)
  },
  candles: (symbol: string, interval: string, limit = 200) =>
    getJSON<any[]>(`/api/candles?symbol=${symbol}&interval=${interval}&limit=${limit}`),
  orders: () => getJSON<any[]>('/api/orders'),
  trades: () => getJSON<any[]>('/api/trades'),
  performance: () => getJSON<any>('/api/performance'),
  equity: () => getJSON<any[]>('/api/equity'),
  ledger: () => getJSON<any[]>('/api/ledger'),
  config: () => getJSON<any>('/api/config'),
  start: () => post('/api/start'),
  pause: () => post('/api/pause'),
  resume: () => post('/api/resume'),
  stop: () => post('/api/stop'),
  emergencyStop: () => post('/api/emergency-stop'),
  emergencyResume: () => post('/api/emergency-resume'),
}
