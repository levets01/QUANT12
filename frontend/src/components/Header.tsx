import { Pause, Play, Square, ShieldAlert, Wifi, WifiOff } from 'lucide-react'
import { QuantLogo } from './Logo'
import type { Status } from '../types'

const ND = 'N/D'
function fmtCop(v: number | string | null | undefined) { if (v == null) return ND; const n = Number(v); return isNaN(n) ? ND : n.toLocaleString('es-CO', { minimumFractionDigits: 0, maximumFractionDigits: 0 }) }
function fmtUsdt(v: number | string | null | undefined, d = 2) { if (v == null) return ND; const n = Number(v); return isNaN(n) ? ND : n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) }
function uptime(s: number) { const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.floor(s % 60); return `${h}h ${m}m ${sec}s` }

export function Header({ status, connected, onStart, onPause, onStop, onEmergency }: {
  status: Status | null; connected: string; onStart: () => void; onPause: () => void; onStop: () => void; onEmergency: () => void
}) {
  const p = status?.portfolio
  const netPnl = p ? Number(p.realized_pnl_usdt) + Number(p.unrealized_pnl_usdt) : null
  const initialUsdt = p?.initial_capital_usdt ? Number(p.initial_capital_usdt) : null
  const netPct = netPnl != null && initialUsdt ? (netPnl / initialUsdt) * 100 : null
  const netCop = p?.usdt_cop_rate && netPnl != null ? netPnl * Number(p.usdt_cop_rate) : null
  const totalCop = p?.total_value_cop != null ? Number(p.total_value_cop) : null
  const initialCop = p?.initial_capital_cop != null ? Number(p.initial_capital_cop) : (status ? Number(status.capital_inicial_cop) : null)
  const connOk = connected === 'open' && status?.fx_verified !== false && !status?.error

  return (
    <header className="card px-4 py-3 mb-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2 mr-2">
          <QuantLogo />
          <div><div className="font-semibold leading-tight">QUANT-12</div><div className="text-[11px] text-slate-500 -mt-0.5">Trading Desk</div></div>
        </div>
        <span className="px-2 py-0.5 rounded-md bg-amber-100 text-amber-800 text-xs font-semibold border border-amber-200">PAPER</span>
        <span className={`px-2 py-0.5 rounded-md text-xs font-medium border ${status?.running ? 'bg-emerald-100 text-emerald-800 border-emerald-200' : 'bg-slate-100 text-slate-600 border-slate-200'}`}>
          {status?.paused ? 'PAUSADO' : status?.running ? 'ACTIVO' : 'DETENIDO'}
        </span>
        {status?.kill_switch && <span className="px-2 py-0.5 rounded-md bg-red-100 text-red-800 text-xs font-semibold border border-red-200">KILL SWITCH</span>}

        <div className="flex-1" />

        <div className="flex items-center gap-1.5 text-xs">
          {connOk ? <Wifi size={14} className="text-emerald-600" /> : <WifiOff size={14} className="text-red-500" />}
          <span className={connOk ? 'text-emerald-700' : 'text-red-600'}>{connected === 'open' ? 'Conectado' : 'Sin conexión'}</span>
        </div>

        <div className="flex items-center gap-1">
          <button onClick={onStart} className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 flex items-center gap-1"><Play size={13} /> Iniciar</button>
          <button onClick={onPause} className="px-3 py-1.5 rounded-lg bg-slate-100 text-slate-700 text-xs font-medium hover:bg-slate-200 border border-slate-200 flex items-center gap-1"><Pause size={13} /> Pausar</button>
          <button onClick={onStop} className="px-3 py-1.5 rounded-lg bg-slate-100 text-slate-700 text-xs font-medium hover:bg-slate-200 border border-slate-200 flex items-center gap-1"><Square size={13} /> Detener</button>
          <button onClick={onEmergency} className="px-3 py-1.5 rounded-lg bg-red-600 text-white text-xs font-medium hover:bg-red-700 flex items-center gap-1"><ShieldAlert size={13} /> Emergencia</button>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 mt-3">
        <Metric label="Capital inicial" value={`${fmtCop(initialCop)} COP`} />
        <Metric label="Capital disponible" value={p ? `${fmtCop((Number(p.cash_usdt) - Number(p.reserved_usdt)) * Number(p.usdt_cop_rate ?? 0))} COP` : ND} sub={p ? `${fmtUsdt((Number(p.cash_usdt) - Number(p.reserved_usdt)).toFixed(2))} USDT` : ''} />
        <Metric label="Valor total" value={`${fmtCop(totalCop)} COP`} sub={p ? `${fmtUsdt(p.equity_usdt)} USDT` : ''} />
        <Metric label="Beneficio/Pérdida" value={netCop != null ? `${netCop >= 0 ? '+' : ''}${fmtCop(netCop.toFixed(0))} COP` : ND} sub={netPnl != null ? `${netPnl >= 0 ? '+' : ''}${fmtUsdt(netPnl.toFixed(2))} USDT` : ''} tone={netPnl == null ? 'flat' : netPnl >= 0 ? 'up' : 'down'} />
        <Metric label="Rentabilidad" value={netPct != null ? `${netPct >= 0 ? '+' : ''}${netPct.toFixed(2)}%` : ND} tone={netPct == null ? 'flat' : netPct >= 0 ? 'up' : 'down'} />
        <Metric label="Exposición" value={p ? `${fmtUsdt(p.exposure_usdt)} USDT` : ND} />
        <Metric label="Tiempo" value={status ? uptime(status.uptime_s) : ND} />
        <Metric label="FX USDTCOP" value={status?.usdt_cop_rate ? Number(status.usdt_cop_rate).toFixed(2) : ND} sub={status?.fx_verified ? 'verificada' : 'no verificada'} />
      </div>
    </header>
  )
}

function Metric({ label, value, sub, tone = 'flat' }: { label: string; value: string; sub?: string; tone?: 'up' | 'down' | 'flat' }) {
  const color = tone === 'up' ? 'text-emerald-700' : tone === 'down' ? 'text-red-600' : 'text-slate-900'
  return (
    <div className="rounded-lg bg-slate-50 border border-slate-100 px-2.5 py-1.5">
      <div className="text-[10px] uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mono text-sm font-semibold ${color} truncate`}>{value}</div>
      {sub && <div className="text-[10px] text-slate-400 mono truncate">{sub}</div>}
    </div>
  )
}
