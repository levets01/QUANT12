import { useEffect, useState } from 'react'
import { api } from '../services/api'
import type { PortfolioSnapshot } from '../types'

const ND = 'N/D'
function num(v: any, d = 2) { if (v == null || v === '') return ND; const n = Number(v); return isNaN(n) ? ND : n.toFixed(d) }
function money(v: any, d = 2) { if (v == null || v === '') return ND; const n = Number(v); return isNaN(n) ? ND : n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) }

export function FinancialPanel({ snapshot }: { snapshot: PortfolioSnapshot | null }) {
  const [orders, setOrders] = useState<any[]>([])
  const [trades, setTrades] = useState<any[]>([])
  const [perf, setPerf] = useState<any>(null)
  const [equity, setEquity] = useState<any[]>([])
  const [tab, setTab] = useState<'open' | 'closed' | 'orders'>('closed')

  useEffect(() => {
    const load = () => {
      api.orders().then(setOrders).catch(() => {})
      api.trades().then(setTrades).catch(() => {})
      api.performance().then(setPerf).catch(() => {})
      api.equity().then(setEquity).catch(() => {})
    }
    load(); const t = setInterval(load, 8000); return () => clearInterval(t)
  }, [])

  const openOrders = orders.filter(o => o.status === 'submitted' || o.status === 'pending' || o.status === 'partially_filled')
  const closedTrades = trades
  const wins = closedTrades.filter(t => Number(t.realized_pnl) > 0).length

  return (
    <div className="card p-3">
      <h2 className="text-sm font-semibold mb-2">Actividad financiera</h2>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-3">
        <Kpi label="P&L neto" value={perf ? `${num(perf.net_pnl_usdt)} USDT` : ND} tone={perf && Number(perf.net_pnl_usdt) >= 0 ? 'up' : 'down'} />
        <Kpi label="Rentabilidad" value={perf?.net_return_pct != null ? `${num(perf.net_return_pct)}%` : ND} />
        <Kpi label="Comisiones" value={perf ? `${num(perf.fees_paid_usdt, 4)} USDT` : ND} />
        <Kpi label="Drawdown máx." value={perf?.max_drawdown_pct != null ? `${num(perf.max_drawdown_pct)}%` : ND} />
        <Kpi label="Tasa de aciertos" value={perf?.win_rate_pct != null ? `${num(perf.win_rate_pct, 1)}%` : ND} />
        <Kpi label="Profit factor" value={perf?.profit_factor != null ? num(perf.profit_factor) : ND} />
        <Kpi label="Exposición" value={snapshot ? `${num(snapshot.exposure_usdt)} USDT` : ND} />
        <Kpi label="Operaciones" value={`${closedTrades.length} cerradas · ${openOrders.length} abiertas`} />
      </div>

      <div className="flex gap-1 mb-2 text-[11px]">
        <Tab on={tab === 'closed'} onClick={() => setTab('closed')} label={`Cerradas (${closedTrades.length})`} />
        <Tab on={tab === 'open'} onClick={() => setTab('open')} label={`Abiertas (${openOrders.length})`} />
        <Tab on={tab === 'orders'} onClick={() => setTab('orders')} label={`Órdenes (${orders.length})`} />
      </div>

      <div className="max-h-56 overflow-y-auto rounded border border-slate-100">
        <table className="w-full text-[11px] mono">
          <thead className="bg-slate-50 text-slate-500 sticky top-0"><tr>{(tab === 'closed'
            ? ['Símbolo', 'Lado', 'Cant', 'Entrada', 'Salida', 'P&L', 'Motivos']
            : tab === 'open' ? ['Símbolo', 'Lado', 'Cant', 'Estado', 'Precio'] : ['Símbolo', 'Lado', 'Tipo', 'Cant', 'Estado', 'Motivo']).map(h => <th key={h} className="text-left font-medium px-2 py-1">{h}</th>)}</tr></thead>
          <tbody>
            {tab === 'closed' ? (closedTrades.length === 0 ? <Empty n={7} /> : closedTrades.slice().reverse().map(t => (
              <tr key={t.id} className="border-t border-slate-100">
                <td className="px-2 py-1">{t.symbol}</td><td className="px-2 py-1">{t.side}</td><td className="px-2 py-1">{num(t.qty, 6)}</td>
                <td className="px-2 py-1">{num(t.entry_price, 4)}</td><td className="px-2 py-1">{num(t.exit_price, 4)}</td>
                <td className={`px-2 py-1 ${Number(t.realized_pnl) >= 0 ? 'text-emerald-600' : 'text-red-600'}`}>{num(t.realized_pnl, 4)}</td>
                <td className="px-2 py-1 text-slate-500 max-w-[160px] truncate" title={[...(t.entry_reasons || []), ...(t.exit_reasons || [])].join('; ')}>{(t.exit_reasons || []).slice(0, 1).join('; ') || ND}</td>
              </tr>))) : null}
            {tab === 'open' ? (openOrders.length === 0 ? <Empty n={5} /> : openOrders.map(o => (
              <tr key={o.id} className="border-t border-slate-100"><td className="px-2 py-1">{o.symbol}</td><td className="px-2 py-1">{o.side}</td><td className="px-2 py-1">{num(o.filled_qty, 6)}</td><td className="px-2 py-1">{o.status}</td><td className="px-2 py-1">{num(o.avg_fill_price, 4)}</td></tr>))) : null}
            {tab === 'orders' ? (orders.length === 0 ? <Empty n={6} /> : orders.slice().reverse().map(o => (
              <tr key={o.id} className="border-t border-slate-100"><td className="px-2 py-1">{o.symbol}</td><td className="px-2 py-1">{o.side}</td><td className="px-2 py-1">{o.order_type}</td><td className="px-2 py-1">{num(o.requested_qty, 6)}</td><td className="px-2 py-1">{o.status}</td><td className="px-2 py-1 text-slate-500 max-w-[140px] truncate">{o.reject_reason || (o.entry_reasons || []).slice(0, 1).join('; ') || ND}</td></tr>))) : null}
          </tbody>
        </table>
      </div>

      <div className="mt-3"><div className="text-[11px] uppercase text-slate-400 mb-1">Historial de capital (USDT)</div>
        <EquitySpark data={equity} />
      </div>
      <div className="text-[10px] text-slate-400 mt-2">{wins} aciertos. N/D = no disponible / datos insuficientes. Paper trading simulado.</div>
    </div>
  )
}

function EquitySpark({ data }: { data: any[] }) {
  if (data.length < 2) return <div className="text-[11px] text-slate-400 mono">N/D (sin historial suficiente)</div>
  const vals = data.map(d => Number(d.equity_usdt)).filter(v => isFinite(v))
  const min = Math.min(...vals), max = Math.max(...vals), range = max - min || 1
  const w = 280, h = 48
  const pts = vals.map((v, i) => `${(i / (vals.length - 1)) * w},${h - ((v - min) / range) * h}`).join(' ')
  const up = vals[vals.length - 1] >= vals[0]
  return <svg width={w} height={h} className="block"><polyline points={pts} fill="none" stroke={up ? '#10b981' : '#ef4444'} strokeWidth={1.5} /></svg>
}

function Kpi({ label, value, tone }: { label: string; value: string; tone?: 'up' | 'down' }) {
  return <div className="rounded-lg bg-slate-50 border border-slate-100 px-2 py-1.5"><div className="text-[10px] uppercase text-slate-500">{label}</div><div className={`mono text-sm font-semibold ${tone === 'up' ? 'text-emerald-700' : tone === 'down' ? 'text-red-600' : 'text-slate-900'}`}>{value}</div></div>
}
function Tab({ on, onClick, label }: { on: boolean; onClick: () => void; label: string }) { return <button onClick={onClick} className={`px-2 py-1 rounded ${on ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600'}`}>{label}</button> }
function Empty({ n }: { n: number }) { return <tr><td colSpan={n} className="px-2 py-3 text-center text-slate-400">N/D — sin operaciones registradas</td></tr> }
