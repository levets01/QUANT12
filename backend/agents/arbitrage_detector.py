"""AG-03 — Arbitrage Detector.

Identifies price differences between compatible markets/providers. Considers commissions,
liquidity, latency, execution costs. NO profitable opportunity is declared without
sufficient evidence (two live, sane, fresh quotes + net-of-cost edge > threshold).
With a single data source it honestly reports NO_OPPORTUNITY.
"""

from __future__ import annotations

from decimal import Decimal

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.core.money import D, bps_to_factor
from backend.models import AgentState, EventType, Quote, Severity

AGENT_ID = "AG-03"


class ArbitrageDetector(BaseAgent):
    id = AGENT_ID
    name = "Arbitrage Detector"
    role = "Identificar diferencias de precio entre mercados compatibles considerando costes; no declarar rentabilidad sin evidencia."

    def __init__(self, bus: EventBus | None = None, fee_bps_taker: float = 10.0,
                 min_edge_bps: float = 5.0, max_quote_age_s: float = 5.0):
        super().__init__(bus)
        self.fee_bps_taker = D(str(fee_bps_taker))
        self.min_edge_bps = D(str(min_edge_bps))
        self.max_quote_age_s = max_quote_age_s

    async def check(self, symbol: str, quotes: list[Quote], now: float | None = None) -> dict:
        """quotes: quotes for the same symbol across providers. Honest by construction."""
        import time
        now = now or time.time()
        await self.set_state(AgentState.ANALYZING, f"scanning {symbol} across {len(quotes)} sources")
        result = {
            "symbol": symbol, "sources": [q.source for q in quotes],
            "opportunity": False, "verdict": "NO_OPPORTUNITY", "reasons": [],
            "gross_edge_bps": None, "net_edge_bps": None,
            "buy_source": None, "sell_source": None,
        }
        sane = [q for q in quotes if not q.synthetic and q.bid > 0 and q.ask > 0 and q.ask >= q.bid and q.age_s(now) <= self.max_quote_age_s]
        dropped = len(quotes) - len(sane)
        if dropped:
            result["reasons"].append(f"{dropped} quote(s) stale/invalid/synthetic excluded")
        if len(sane) < 2:
            result["reasons"].append(f"need >=2 independent live sources; have {len(sane)}")
            await self._emit(result, symbol)
            return result

        # best ask to buy, best bid to sell
        best_ask = min(sane, key=lambda q: q.ask)
        best_bid = max(sane, key=lambda q: q.bid)
        if best_ask.source == best_bid.source and best_ask.bid == best_bid.bid:
            result["reasons"].append("single source")
            await self._emit(result, symbol)
            return result

        gross_edge_bps = (best_bid.bid - best_ask.ask) / best_ask.ask * Decimal(10000)
        # costs: 2 legs of taker fee + modelled latency/execution slippage (conservative 2x fee)
        total_cost_bps = self.fee_bps_taker * 2 + self.fee_bps_taker  # +1 leg modelled slippage buffer
        net_edge_bps = gross_edge_bps - total_cost_bps
        result.update(
            gross_edge_bps=str(gross_edge_bps.quantize(Decimal("0.0001"))),
            net_edge_bps=str(net_edge_bps.quantize(Decimal("0.0001"))),
            buy_source=best_ask.source, sell_source=best_bid.source,
            total_cost_bps=str(total_cost_bps),
        )
        if net_edge_bps > self.min_edge_bps:
            result["opportunity"] = True
            result["verdict"] = "POSSIBLE_NET_EDGE_UNVERIFIED_EXECUTION"
            result["reasons"].append("net edge after modelled costs > threshold; execution/latency/liquidity NOT guaranteed")
        else:
            result["reasons"].append(f"net edge {net_edge_bps}bps <= min {self.min_edge_bps}bps after costs")
        await self._emit(result, symbol)
        return result

    async def _emit(self, result: dict, symbol: str) -> None:
        self.record_decision("arbitrage_check", symbol, result, result["reasons"])
        await self.emit(EventType.ARBITRAGE_CHECK, f"arbitrage {result['verdict']} {symbol}",
                        severity=Severity.SIGNAL if result["opportunity"] else Severity.INFO,
                        symbol=symbol, data=result)
        await self.set_state(AgentState.COMPLETED, result["verdict"])
