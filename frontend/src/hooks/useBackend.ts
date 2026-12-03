import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../services/api'
import { connectWs } from '../services/ws'
import type { QuantEvent, Status } from '../types'

const MAX_EVENTS = 800

export function useBackend() {
  const [status, setStatus] = useState<Status | null>(null)
  const [events, setEvents] = useState<QuantEvent[]>([])
  const [connected, setConnected] = useState<'open' | 'closed' | 'error'>('closed')
  const [lastEventAt, setLastEventAt] = useState<number | null>(null)
  const seen = useRef<Set<string>>(new Set())

  const pushEvent = useCallback((ev: QuantEvent) => {
    if (!ev || !ev.id || seen.current.has(ev.id)) return
    seen.current.add(ev.id)
    if (seen.current.size > 5000) seen.current = new Set([...seen.current].slice(-2000))
    setEvents(prev => [...prev, ev].slice(-MAX_EVENTS))
    setLastEventAt(Date.now())
  }, [])

  const refreshStatus = useCallback(async () => {
    try { const s = await api.status(); setStatus(s) } catch { /* keep last */ }
  }, [])

  useEffect(() => {
    refreshStatus()
    const t = setInterval(refreshStatus, 4000)
    return () => clearInterval(t)
  }, [refreshStatus])

  useEffect(() => {
    // seed recent events
    api.events({ limit: 100 }).then(evs => evs.forEach(pushEvent)).catch(() => {})
    const close = connectWs(pushEvent, setConnected)
    return close
  }, [pushEvent])

  return { status, events, connected, lastEventAt, refreshStatus, setEvents }
}
