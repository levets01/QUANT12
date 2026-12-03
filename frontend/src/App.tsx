import { useMemo, useState } from 'react'
import { useBackend } from './hooks/useBackend'
import { api } from './services/api'
import { Header } from './components/Header'
import { AgentNetwork } from './components/AgentNetwork'
import { AgentDetail } from './components/AgentDetail'
import { CandleChart } from './components/CandleChart'
import { Terminal } from './components/Terminal'
import { FinancialPanel } from './components/FinancialPanel'

export default function App() {
  const { status, events, connected, refreshStatus } = useBackend()
  const [selected, setSelected] = useState<string | null>(null)
  const agents = status?.agents_detail ?? []
  const agentIds = useMemo(() => agents.map(a => a.id), [agents])

  // simulated order markers from real recorded order events
  const markers = useMemo(() => {
    const out: { time: number; side: string; symbol: string }[] = []
    for (const e of events) {
      if ((e.type === 'order_filled' || e.type === 'order_partial_fill') && e.data?.fill) {
        out.push({ time: e.data.fill.ts ?? e.ts, side: e.data.fill.side, symbol: e.symbol || e.data.fill.symbol })
      }
    }
    return out
  }, [events])

  const symbols = status?.symbols?.length ? status.symbols : ['BTCUSDT', 'ETHUSDT', 'SOLUSDT']
  const selectedAgent = agents.find(a => a.id === selected) ?? null

  async function act(fn: () => Promise<any>) { try { await fn(); await refreshStatus() } catch { /* surfaced via status */ } }

  return (
    <div className="min-h-full p-3 sm:p-4 max-w-[1600px] mx-auto">
      <Header status={status} connected={connected}
        onStart={() => act(api.start)} onPause={() => act(api.pause)} onStop={() => act(api.stop)} onEmergency={() => act(api.emergencyStop)} />

      {status?.kill_switch && (
        <div className="mb-3 px-3 py-2 rounded-lg bg-red-50 border border-red-200 text-red-800 text-sm flex items-center justify-between">
          <span>Interruptor de emergencia activo: {status.kill_switch_reason || ''}. No se ejecutan operaciones.</span>
          <button onClick={() => act(api.emergencyResume)} className="text-xs px-2 py-1 rounded bg-red-600 text-white">Reanudar</button>
        </div>
      )}
      {status?.error && <div className="mb-3 px-3 py-2 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-sm">{status.error}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 mb-3">
        <div className="lg:col-span-2 min-h-[460px]"><AgentNetwork agents={agents} events={events} selectedId={selected} onSelect={setSelected} /></div>
        <div className="space-y-3"><AgentDetail agent={selectedAgent} onClose={() => setSelected(null)} /></div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 mb-3">
        <CandleChart symbols={symbols} markers={markers} />
        <Terminal events={events} agents={agentIds} />
      </div>

      <FinancialPanel snapshot={status?.portfolio ?? null} />

      <footer className="text-center text-[11px] text-slate-400 mt-4">
        QUANT-12 Trading Desk · Modo PAPER · sin órdenes reales · datos de mercado reales · N/D = no disponible
      </footer>
    </div>
  )
}
