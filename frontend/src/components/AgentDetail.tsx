import type { AgentInfo } from '../types'
import { STATE_COLORS, STATE_LABELS } from './AgentNetwork'

export function AgentDetail({ agent, onClose }: { agent: AgentInfo | null; onClose: () => void }) {
  if (!agent) return (
    <div className="card p-4 text-sm text-slate-500">Selecciona un agente en la red para ver sus decisiones, actividad, métricas y últimos eventos.</div>
  )
  return (
    <div className="card p-4 text-sm">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="w-3 h-3 rounded-full" style={{ background: STATE_COLORS[agent.state] }} />
          <span className="font-semibold">{agent.id} · {agent.name}</span>
        </div>
        <button onClick={onClose} className="text-slate-400 hover:text-slate-700 text-xs">cerrar</button>
      </div>
      <div className="text-xs text-slate-500 mt-1">{agent.role}</div>
      <div className="mt-2 inline-block px-2 py-0.5 rounded text-[11px] font-medium" style={{ background: STATE_COLORS[agent.state] + '22', color: STATE_COLORS[agent.state] }}>
        {STATE_LABELS[agent.state]}{agent.state_detail ? ` · ${agent.state_detail}` : ''}
      </div>
      <div className="grid grid-cols-3 gap-2 mt-3 text-center">
        <Stat n={agent.events_count} l="eventos" /><Stat n={agent.decisions_count} l="decisiones" /><Stat n={agent.errors_count} l="errores" />
      </div>
      {agent.metrics.length > 0 && (
        <div className="mt-3"><div className="text-[11px] uppercase text-slate-400 mb-1">Métricas</div>
          <div className="space-y-1">{agent.metrics.map((m, i) => <div key={i} className="flex justify-between mono text-xs"><span className="text-slate-500">{m.name}</span><span>{m.value == null ? 'N/D' : String(m.value)}{m.unit ? ' ' + m.unit : ''}</span></div>)}</div>
        </div>
      )}
      <div className="mt-3"><div className="text-[11px] uppercase text-slate-400 mb-1">Últimas decisiones</div>
        <div className="max-h-32 overflow-y-auto space-y-1">{agent.last_decisions.length === 0 ? <div className="text-xs text-slate-400">N/D</div> : agent.last_decisions.slice().reverse().map((d, i) => (
          <div key={i} className="text-[11px] border border-slate-100 rounded p-1.5"><span className="font-medium">{d.kind}</span>{d.symbol ? ` · ${d.symbol}` : ''}{d.reasons?.length ? <div className="text-slate-500">{d.reasons.slice(0, 3).join('; ')}</div> : null}</div>
        ))}</div>
      </div>
      <div className="mt-3"><div className="text-[11px] uppercase text-slate-400 mb-1">Últimos eventos</div>
        <div className="max-h-32 overflow-y-auto space-y-1">{agent.last_events.length === 0 ? <div className="text-xs text-slate-400">N/D</div> : agent.last_events.slice().reverse().map((e, i) => (
          <div key={i} className="text-[11px]"><span className="mono text-slate-400">{new Date(e.ts * 1000).toLocaleTimeString()}</span> <span className="font-medium">{e.type}</span> <span className="text-slate-600">{e.message}</span></div>
        ))}</div>
      </div>
      {!agent.implemented && <div className="mt-2 text-[11px] text-amber-700">Parcialmente implementado.</div>}
    </div>
  )
}
function Stat({ n, l }: { n: number; l: string }) { return <div className="rounded bg-slate-50 border border-slate-100 py-1.5"><div className="mono font-semibold">{n}</div><div className="text-[10px] text-slate-400">{l}</div></div> }
