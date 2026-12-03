"""AG-11 — Execution Engine. SIMULATED orders only. Hard line: no real money, no live orders.

Models: bid/ask, commissions, slippage, partial fills, quantity constraints (LOT_SIZE,
min notional, tick size), latency, rejections. NO DUPLICATE ORDERS (idempotency key,
checked in-memory AND against SQLite). Requires a valid AG-09 approval token; cannot be
bypassed by any agent or model. Every order/fill is persisted for audit (AG-12).
"""

from __future__ import annotations

import asyncio
import time
from decimal import Decimal

from backend.agents.capital_manager import CapitalManager
from backend.agents.risk_manager import RiskManager
from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.core.money import D, bps_to_factor, money_str, quantize, quantize_crypto, round_down_to_step
from backend.database import repository
from backend.models import (
    AgentState, EventType, Fill, Order, OrderBook, OrderRequest, OrderSide, OrderStatus, OrderType,
    Quote, RiskDecision, RiskVerdict, Severity, SymbolInfo,
)

AGENT_ID = "AG-11"


class ExecutionEngine(BaseAgent):
    id = AGENT_ID
    name = "Execution Engine"
    role = "Ejecutar órdenes exclusivamente simuladas; modelar costes y rechazos; evitar duplicados."

    def __init__(self, bus: EventBus | None = None, capital: CapitalManager | None = None,
                 risk: RiskManager | None = None, fee_bps_taker: float = 10.0,
                 slippage_bps: float = 5.0, latency_ms: int = 50, synthetic: bool = True):
        super().__init__(bus)
        self.capital = capital
        self.risk = risk
        self.fee_bps_taker = D(str(fee_bps_taker))
        self.slippage_bps = D(str(slippage_bps))
        self.latency_ms = latency_ms
        self.synthetic = synthetic
        self._seen_client_ids: set[str] = set()

    async def execute(
        self,
        order: OrderRequest,
        risk_decision: RiskDecision,
        quote: Quote,
        symbol_info: SymbolInfo | None,
        order_book: OrderBook | None = None,
        now: float | None = None,
    ) -> Order:
        t0 = time.perf_counter()
        now = now or time.time()
        symbol = order.symbol

        async def reject(reason: str, status: OrderStatus = OrderStatus.REJECTED) -> Order:
            o = Order(
                id=order.id, client_order_id=order.client_order_id, ts_submitted=order.ts,
                symbol=symbol, side=order.side, order_type=order.order_type,
                requested_qty=order.qty or Decimal(0), requested_notional_usdt=order.notional_usdt,
                limit_price=order.limit_price, status=status, filled_qty=Decimal(0),
                remaining_qty=order.qty or Decimal(0), reject_reason=reason,
                signal_id=order.signal_id, risk_decision_id=order.risk_decision_id,
                strategy=order.strategy, synthetic=True,
            )
            repository.save_order(o)
            self.record_decision("order_rejected", symbol, o.model_dump(mode="json"), [reason])
            await self.emit(EventType.ORDER_REJECTED, f"order rejected: {reason}",
                            severity=Severity.WARNING, symbol=symbol, data=o.model_dump(mode="json"))
            return o

        # ---- duplicate prevention --------------------------------------
        if order.client_order_id in self._seen_client_ids or repository.order_by_client_id(order.client_order_id):
            await self.emit(EventType.ORDER_DUPLICATE_BLOCKED, f"duplicate order blocked: {order.client_order_id}",
                            severity=Severity.WARNING, symbol=symbol)
            return await reject(f"duplicate client_order_id {order.client_order_id}", OrderStatus.DUPLICATE_BLOCKED)

        # ---- risk approval re-verification (cannot be bypassed) --------
        if self.risk is not None and not self.risk.verify_approval(order, risk_decision):
            return await reject("no valid AG-09 approval token for this order", OrderStatus.REJECTED)
        if risk_decision.verdict != RiskVerdict.APPROVED:
            return await reject(f"risk verdict {risk_decision.verdict.value}", OrderStatus.REJECTED)

        # ---- data re-validation at execution time ----------------------
        if quote.synthetic:
            return await reject("synthetic quote in production path", OrderStatus.REJECTED)
        if not (quote.bid > 0 and quote.ask > 0 and quote.ask >= quote.bid):
            return await reject("invalid quote", OrderStatus.REJECTED)
        if symbol_info is not None and symbol_info.status != "TRADING":
            return await reject(f"symbol {symbol} not TRADING", OrderStatus.REJECTED)

        self._seen_client_ids.add(order.client_order_id)
        await self.set_state(AgentState.ANALYZING, "executing")
        await self.emit(EventType.ORDER_SUBMITTED, f"{order.side.value} {order.qty} {symbol} (simulated)",
                        severity=Severity.INFO, symbol=symbol, data=order.model_dump(mode="json"))

        # ---- latency model ---------------------------------------------
        if self.latency_ms > 0:
            await asyncio.sleep(self.latency_ms / 1000.0)
        latency_ms = (time.perf_counter() - t0) * 1000.0

        # ---- price + slippage + liquidity model ------------------------
        step = symbol_info.step_size if symbol_info else Decimal(0)
        min_qty = symbol_info.min_qty if symbol_info else Decimal(0)
        min_notional = symbol_info.min_notional if symbol_info else Decimal(0)
        tick = symbol_info.tick_size if symbol_info else Decimal(0)

        requested_qty = order.qty or Decimal(0)
        if requested_qty <= 0 and order.notional_usdt is not None:
            base_px = quote.ask if order.side == OrderSide.BUY else quote.bid
            requested_qty = order.notional_usdt / base_px if base_px > 0 else Decimal(0)

        qty_rounded = round_down_to_step(requested_qty, step) if step > 0 else requested_qty
        if qty_rounded <= 0 or (min_qty > 0 and qty_rounded < min_qty):
            return await reject(f"qty {requested_qty} -> {qty_rounded} below min {min_qty}/step {step}")

        # slippage applied against us
        slip_factor = bps_to_factor(self.slippage_bps)
        if order.side == OrderSide.BUY:
            base_price = quote.ask
            fill_price = base_price * (1 + slip_factor)
        else:
            base_price = quote.bid
            fill_price = base_price * (1 - slip_factor)
        if tick > 0:
            fill_price = (fill_price / tick).to_integral_value(rounding="ROUND_HALF_UP") * tick
        if fill_price <= 0:
            return await reject("non-positive fill price")

        # partial fill model: available top-of-book + modeled depth limits what can fill
        available_qty = None
        if order_book is not None:
            levels = order_book.asks if order.side == OrderSide.BUY else order_book.bids
            available_qty = sum((l.quantity for l in levels[:5]), Decimal(0))
        elif order.side == OrderSide.BUY and quote.ask_qty is not None:
            available_qty = quote.ask_qty
        elif order.side == OrderSide.SELL and quote.bid_qty is not None:
            available_qty = quote.bid_qty

        filled_qty = qty_rounded
        liquidity_note = "top_of_book+model"
        if available_qty is not None and available_qty > 0 and filled_qty > available_qty:
            filled_qty = round_down_to_step(available_qty, step) if step > 0 else available_qty
            liquidity_note = f"partial_fill_capped_by_liquidity {available_qty}"
        if filled_qty <= 0:
            return await reject("no liquidity at top of book for any quantity")

        # min notional re-check on what would actually fill
        notional = quantize_crypto(filled_qty * fill_price)
        if min_notional > 0 and notional < min_notional:
            return await reject(f"filled notional {notional} < min notional {min_notional}")

        fee = quantize_crypto(notional * self.fee_bps_taker / Decimal(10000))
        partial = filled_qty < qty_rounded
        status = OrderStatus.PARTIALLY_FILLED if partial else OrderStatus.FILLED

        # realized slippage vs base price, in bps
        if base_price > 0:
            slip_bps = quantize(abs(fill_price - base_price) / base_price * Decimal(10000), Decimal("0.0001"))
        else:
            slip_bps = Decimal(0)

        fill = Fill(
            ts=time.time(), order_id=order.id, symbol=symbol, side=order.side,
            qty=filled_qty, price=fill_price, notional=notional, fee=fee, fee_currency="USDT",
            slippage_bps=slip_bps, latency_ms=round(latency_ms, 3), liquidity_source=liquidity_note,
            synthetic=True,
        )

        o = Order(
            id=order.id, client_order_id=order.client_order_id, ts_submitted=order.ts,
            symbol=symbol, side=order.side, order_type=order.order_type, requested_qty=qty_rounded,
            requested_notional_usdt=order.notional_usdt, limit_price=order.limit_price, status=status,
            filled_qty=filled_qty, remaining_qty=quantize_crypto(qty_rounded - filled_qty),
            avg_fill_price=fill_price, fee_total=fee, signal_id=order.signal_id,
            risk_decision_id=order.risk_decision_id, strategy=order.strategy, synthetic=True,
            entry_reasons=list(order.entry_reasons),
        )
        repository.save_order(o)
        repository.save_fill(fill)

        # ---- capital application ---------------------------------------
        if self.capital is not None:
            reasons = list(order.entry_reasons)
            if order.side == OrderSide.BUY:
                await self.capital.apply_buy(symbol, filled_qty, fill_price, fee, order.id, reasons, order.strategy, fill.ts)
            else:
                await self.capital.apply_sell(symbol, filled_qty, fill_price, fee, order.id, reasons, fill.ts)

        await self.emit(
            EventType.ORDER_PARTIAL_FILL if partial else EventType.ORDER_FILLED,
            f"{'PARTIAL ' if partial else ''}FILLED {filled_qty}/{qty_rounded} {symbol} @ {fill_price} "
            f"fee={money_str(fee)} slip={slip_bps}bps (simulated)",
            severity=Severity.INFO, symbol=symbol,
            data={"order": o.model_dump(mode="json"), "fill": fill.model_dump(mode="json")},
        )
        await self.set_state(AgentState.COMPLETED, "filled")
        self.record_decision("order_filled", symbol, o.model_dump(mode="json"), ["simulated fill"])
        return o
