export type AgentState = 'waiting' | 'analyzing' | 'completed' | 'blocked' | 'disconnected' | 'error'
export interface AgentMetric { name: string; value: number | string | null; unit?: string | null; note?: string | null }
export interface AgentInfo {
  id: string; name: string; role: string; state: AgentState; state_detail: string
  last_activity_ts: number | null; events_count: number; decisions_count: number; errors_count: number
  metrics: AgentMetric[]; last_events: any[]; last_decisions: any[]; implemented: boolean; notes: string
}
export interface QuantEvent {
  id: string; ts: number; type: string; agent: string; severity: string
  message: string; symbol: string | null; data: any; correlation_id: string | null
}
export interface PortfolioSnapshot {
  ts: number; cash_usdt: string; reserved_usdt: string; positions_value_usdt: string; equity_usdt: string
  realized_pnl_usdt: string; unrealized_pnl_usdt: string; fees_paid_usdt: string; exposure_usdt: string
  usdt_cop_rate: string | null; equity_cop: string | null; total_value_cop: string | null
  fx_source: string | null; fx_ts: number | null; initial_capital_cop: string | null; initial_capital_usdt: string | null
  daily_pnl_usdt: string; open_positions: number; peak_equity_usdt: string | null; drawdown_pct: string
}
export interface Status {
  app: string; mode: string; paper: boolean; real_orders: boolean; running: boolean; paused: boolean
  kill_switch: boolean; kill_switch_reason: string | null
  capital_cop: string; capital_inicial_cop: string; capital_disponible_cop: string | null
  agents: Record<string, string>; agents_detail: AgentInfo[]; error: string | null; quote: any
  uptime_s: number; started_ts: number | null; cycle: number; last_cycle_ts: number | null
  fx_verified: boolean; fx_source: string | null; usdt_cop_rate: string | null; symbols: string[]; portfolio: PortfolioSnapshot
}
export interface Candle { time: number; open: number; high: number; low: number; close: number; volume: number }
