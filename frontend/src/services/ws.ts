export type WsHandler = (ev: any) => void
export function connectWs(onEvent: WsHandler, onStatus: (s: 'open' | 'closed' | 'error') => void): () => void {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  const host = location.host
  let ws: WebSocket | null = null
  let closed = false
  let retry = 1000
  function open() {
    try { ws = new WebSocket(`${proto}://${host}/ws`) } catch { onStatus('error'); return }
    ws.onopen = () => { onStatus('open'); retry = 1000 }
    ws.onclose = () => { onStatus('closed'); if (!closed) setTimeout(open, Math.min(retry, 15000)); retry = Math.min(retry * 2, 15000) }
    ws.onerror = () => onStatus('error')
    ws.onmessage = (m) => { try { const d = JSON.parse(m.data); if (d.type !== 'ping') onEvent(d) } catch { /* ignore */ } }
  }
  open()
  return () => { closed = true; ws?.close() }
}
