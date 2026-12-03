import { useMemo, useState } from 'react'
import type { QuantEvent } from '../types'

const SEVERITIES = ['debug', 'info', 'signal', 'warning', 'error', 'critical']
const SEV_COLOR: Record<string, string> = { debug: '#94a3b8', info: '#334155', signal: '#6366f1', warning: '#f97316', error: '#ef4444', critical: '#dc2626' }

export function Terminal({ events, agents }: { events: QuantEvent[]; agents: string[] }) {
  const [agent, setAgent] = useState('')
  const [severity, setSeverity] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [query, setQuery] = useState('')

  const filtered = useMemo(() => {
    const f = from ? new Date(from).getTime() / 1000 : null
    const t = to ? new Date(to).getTime() / 1000 + 86400 : null
    return events.filter(e =>
      (!agent || e.agent === agent) && (!severity || e.severity === severity) &&
      (f == null || e.ts >= f) && (t == null || e.ts <= t) &&
      (!query || (e.message + ' ' + e.type + ' ' + (e.symbol || '')).toLowerCase().includes(query.toLowerCase()))
    ).slice(-300).reverse()
  }, [events, agent, severity, from, to, query])

  return (
    <div className="card p-3 flex flex-col h-full">
      <div className="flex items-center justify-between mb-2"><h2 className="text-sm font-semibold">Terminal en directo</h2><span className="text-[10px] text-slate-400 mono">{filtered.length} eventos</span></div>
      <div className="flex flex-wrap gap-1.5 mb-2">
        <select value={agent} onChange={e => setAgent(e.target.value)} className="text-[11px] border border-slate-200 rounded px-1.5 py-1 bg-white"><option value="">Todos los agentes</option><option value="CORE">CORE</option>{agents.map(a => <option key={a} value={a}>{a}</option>)}</select>
        <select value={severity} onChange={e => setSeverity(e.target.value)} className="text-[11px] border border-slate-200 rounded px-1.5 py-1 bg-white"><option value="">Toda severidad</option>{SEVERITIES.map(s => <option key={s} value={s}>{s}</option>)}</select>
        <input type="date" value={from} onChange={e => setFrom(e.target.value)} className="text-[11px] border border-slate-200 rounded px-1.5 py-1" title="desde" />
        <input type="date" value={to} onChange={e => setTo(e.target.value)} className="text-[11px] border border-slate-200 rounded px-1.5 py-1" title="hasta" />
        <input value={query} onChange={e => setQuery(e.target.value)} placeholder="buscar…" className="text-[11px] border border-slate-200 rounded px-1.5 py-1 flex-1 min-w-[80px]" />
      </div>
      <div className="flex-1 min-h-[300px] max-h-[460px] overflow-y-auto rounded-lg bg-slate-950 p-2 mono text-[11px] leading-relaxed">
        {filtered.length === 0 ? <div className="text-slate-500">Sin eventos reales todavía.</div> : filtered.map(e => (
          <div key={e.id} className="whitespace-pre-wrap break-words">
            <span className="text-slate-500">{new Date(e.ts * 1000).toLocaleTimeString()}</span>{' '}
            <span style={{ color: SEV_COLOR[e.severity] || '#94a3b8' }}>[{e.severity}]</span>{' '}
            <span className="text-indigo-300">[{e.agent}]</span>{' '}
            <span className="text-emerald-300">{e.type}</span>{' '}
            <span className="text-slate-200">{e.message}</span>{e.symbol ? <span className="text-slate-400"> {e.symbol}</span> : null}
          </div>
        ))}
      </div>
    </div>
  )
}
