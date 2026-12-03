"""AG-04 — Liquidity Analyzer. Spread, order-book depth, volume, estimated slippage."""

from __future__ import annotations

from decimal import Decimal

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.core.money import D
from backend.models import AgentState, EventType, OrderBook, Quote, Severity

AGENT_ID = "AG-04"


class LiquidityAnalyzer(BaseAgent):
    id = AGENT_ID
    name = "Liquidity Analyzer"
    role = "Analizar spread, profundidad del libro de órdenes, volumen y deslizamiento estimado."

    def __init__(self, bus: EventBus | None = None, slippage_bps_assumed: float = 5.0):
        super().__init__(bus)
        self.slippage_bps_assumed = D(str(slippage_bps_assumed))

    def estimate_slippage_bps(self, order_book: OrderBook | None, side: str, qty: Decimal,
                              fallback_price: Decimal | None = None) -> Decimal:
        """Walk the book to estimate VWAP slippage for `qty`. Falls back to assumed bps if no book."""
        qty = D(qty)
        if order_book is None or qty <= 0:
            return self.slippage_bps_assumed
        levels = order_book.asks if side == "buy" else order_book.bids
        if not levels:
            return self.slippage_bps_assumed
        ref = levels[0].price
        if ref <= 0:
            return self.slippage_bps_assumed
        remaining = qty
        cost = Decimal(0)
        filled = Decimal(0)
        for lvl in levels:
            take = min(remaining, lvl.quantity)
            cost += take * lvl.price
            filled += take
            remaining -= take
            if remaining <= 0:
                break
        if filled <= 0:
            return self.slippage_bps_assumed
        vwap = cost / filled
        slip = abs(vwap - ref) / ref * Decimal(10000)
        if remaining > 0:
            slip += Decimal(50)  # insufficient depth penalty
        return slip.quantize(Decimal("0.0001"))

    async def analyze(self, symbol: str, quote: Quote | None, order_book: OrderBook | None,
                      volume_24h: Decimal | None = None, qty_for_slippage: Decimal | None = None) -> dict:
        await self.set_state(AgentState.ANALYZING, f"analyzing liquidity {symbol}")
        spread_pct = float(quote.spread_pct) if quote else None
        top_bid_qty = order_book.bids[0].quantity if order_book and order_book.bids else (quote.bid_qty if quote else None)
        top_ask_qty = order_book.asks[0].quantity if order_book and order_book.asks else (quote.ask_qty if quote else None)
        depth_bid = sum((l.quantity for l in order_book.bids[:10]), Decimal(0)) if order_book else None
        depth_ask = sum((l.quantity for l in order_book.asks[:10]), Decimal(0)) if order_book else None
        qty = qty_for_slippage or (top_ask_qty or Decimal("1"))
        slip_buy = self.estimate_slippage_bps(order_book, "buy", qty)
        slip_sell = self.estimate_slippage_bps(order_book, "sell", qty)
        result = {
            "symbol": symbol,
            "spread_pct": spread_pct,
            "top_bid_qty": None if top_bid_qty is None else str(top_bid_qty),
            "top_ask_qty": None if top_ask_qty is None else str(top_ask_qty),
            "depth_bid_10": None if depth_bid is None else str(depth_bid),
            "depth_ask_10": None if depth_ask is None else str(depth_ask),
            "volume_24h": None if volume_24h is None else str(volume_24h),
            "order_book_available": order_book is not None,
            "estimated_slippage_buy_bps": str(slip_buy),
            "estimated_slippage_sell_bps": str(slip_sell),
            "slippage_source": "order_book_walk" if order_book else "assumed_bps_fallback",
        }
        self.record_decision("liquidity_analysis", symbol, result, [] if order_book else ["no order book; assumed slippage"])
        await self.emit(EventType.LIQUIDITY_ANALYSIS,
                        f"spread={spread_pct} depth_bid={depth_bid} slip_buy={slip_buy}bps",
                        severity=Severity.INFO if order_book else Severity.WARNING, symbol=symbol, data=result)
        await self.set_state(AgentState.COMPLETED, "liquidity analyzed")
        return result
