"""AG-12 — Performance Auditor.

Records decisions + results of ALL agents. Computes net return, losses, fees, drawdown,
per-strategy performance. Reproducible reports built EXCLUSIVELY from recorded data.
Metrics are N/D (None) when there isn't enough data. Nothing is fabricated.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from decimal import Decimal

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.core.money import D, money_str
from backend.database import repository
from backend.database.models import TradeRow
from backend.models import AgentState, Event, EventType

AGENT_ID = "AG-12"
ND = None  # N/D marker


class PerformanceAuditor(BaseAgent):
    id = AGENT_ID
    name = "Performance Auditor"
    role = "Registrar decisiones y resultados; calcular rentabilidad neta, comisiones, drawdown y rendimiento por estrategia; informes reproducibles."

    def __init__(self, bus: EventBus | None = None):
        super().__init__(bus)
        self._reports: list[dict] = []

    async def on_event(self, event: Event) -> None:
        """Subscribed to ALL events; persists agent decisions for audit."""
        if event.type == EventType.DECISION_RECORDED:
            repository.save_agent_decision(event.agent, event.data.get("kind", "decision"),
                                           event.symbol, event.data.get("detail", {}), event.data.get("reasons", []), event.ts)

    async def audit_decision(self, agent: str, kind: str, symbol: str | None, detail: dict, reasons: list[str]) -> None:
        repository.save_agent_decision(agent, kind, symbol, detail, reasons)
        self.events_count += 1

    def _max_drawdown_pct(self, equity_curve: list[Decimal]) -> float | None:
        if len(equity_curve) < 2:
            return ND
        peak = equity_curve[0]; max_dd = Decimal(0)
        for v in equity_curve:
            peak = max(peak, v)
            if peak > 0:
                max_dd = max(max_dd, (peak - v) / peak * 100)
        return float(max_dd.quantize(Decimal("0.0001")))

    def compute_report(self, initial_capital_usdt: Decimal, current_equity_usdt: Decimal,
                       equity_curve: list[Decimal] | None = None,
                       usdt_cop_rate: Decimal | None = None, reproducible_meta: dict | None = None) -> dict:
        trades = repository.list_trades(100000)
        orders = repository.list_orders(100000)
        fees_paid = sum((D(t.exit_fee) + D(t.entry_fee) for t in trades), Decimal(0))
        realized = sum((D(t.realized_pnl) for t in trades), Decimal(0))
        n_closed = len(trades)
        wins = [t for t in trades if D(t.realized_pnl) > 0]
        losses = [t for t in trades if D(t.realized_pnl) < 0]
        gross_win = sum((D(t.realized_pnl) for t in wins), Decimal(0))
        gross_loss = -sum((D(t.realized_pnl) for t in losses), Decimal(0))
        win_rate = (len(wins) / n_closed * 100) if n_closed else ND
        profit_factor = (float(gross_win / gross_loss)) if n_closed and gross_loss > 0 else (ND if not n_closed or gross_loss == 0 else float("inf") if gross_win > 0 else ND)
        if profit_factor == float("inf"):
            profit_factor = ND  # no losses yet but not enough evidence; report N/D honestly with note

        equity_curve = equity_curve or []
        max_dd = self._max_drawdown_pct(equity_curve)
        initial = D(initial_capital_usdt); equity = D(current_equity_usdt)
        net_pnl = equity - initial
        net_return_pct = float((net_pnl / initial * 100).quantize(Decimal("0.0001"))) if initial > 0 else ND

        # per-strategy
        per_strategy = defaultdict(lambda: {"n": 0, "wins": 0, "realized_pnl_usdt": Decimal(0), "fees_usdt": Decimal(0)})
        for t in trades:
            key = t.strategy or "unknown"
            per_strategy[key]["n"] += 1
            per_strategy[key]["wins"] += 1 if D(t.realized_pnl) > 0 else 0
            per_strategy[key]["realized_pnl_usdt"] += D(t.realized_pnl)
            per_strategy[key]["fees_usdt"] += D(t.entry_fee) + D(t.exit_fee)
        per_strategy_out = {
            k: {"n_closed": v["n"],
                "win_rate_pct": round(v["wins"] / v["n"] * 100, 2) if v["n"] else ND,
                "realized_pnl_usdt": money_str(v["realized_pnl_usdt"]),
                "fees_usdt": money_str(v["fees_usdt"])}
            for k, v in per_strategy.items()
        }

        snaps = repository.list_equity_snapshots(100000)
        curve = [D(s.equity_usdt) for s in snaps] + ([equity] if not snaps else [])

        report = {
            "reproducible": True,
            "generated_ts": time.time(),
            "source": "recorded_sqlite_data_only",
            "meta": reproducible_meta or {},
            "currency": "USDT",
            "initial_capital_usdt": money_str(initial),
            "current_equity_usdt": money_str(equity),
            "net_pnl_usdt": money_str(net_pnl),
            "net_return_pct": net_return_pct,
            "net_pnl_cop": money_str(net_pnl * usdt_cop_rate, Decimal("0.01")) if usdt_cop_rate else ND,
            "realized_pnl_usdt": money_str(realized),
            "unrealized_pnl_usdt": money_str(net_pnl - realized),
            "fees_paid_usdt": money_str(fees_paid),
            "n_orders": len(orders),
            "n_closed_trades": n_closed,
            "n_wins": len(wins),
            "n_losses": len(losses),
            "win_rate_pct": round(win_rate, 2) if win_rate is not ND else ND,
            "profit_factor": round(profit_factor, 4) if profit_factor not in (ND, float("inf")) else ND,
            "max_drawdown_pct": max_dd,
            "avg_win_usdt": money_str(gross_win / len(wins)) if wins else ND,
            "avg_loss_usdt": money_str(-gross_loss / len(losses)) if losses else ND,
            "per_strategy": per_strategy_out,
            "note": ("N/D = no disponible / insufficient recorded data. Net figures already net of modelled fees + slippage. "
                     "This is simulated paper trading; no realized real-money results."),
        }
        return report

    async def generate_report(self, initial_capital_usdt: Decimal, current_equity_usdt: Decimal,
                              usdt_cop_rate: Decimal | None = None, meta: dict | None = None) -> dict:
        snaps = repository.list_equity_snapshots(100000)
        curve = [D(s.equity_usdt) for s in snaps]
        report = self.compute_report(initial_capital_usdt, current_equity_usdt, curve, usdt_cop_rate, meta)
        self._reports.append(report)
        self.record_decision("performance_report", None, {"net_return_pct": report["net_return_pct"], "n_closed_trades": report["n_closed_trades"]}, [])
        await self.emit(EventType.PERFORMANCE_REPORT, "performance report generated",
                        data={"net_return_pct": report["net_return_pct"], "n_closed_trades": report["n_closed_trades"]})
        await self.set_state(AgentState.COMPLETED, "report ready")
        return report
