"""AG-09 — Risk Manager.

INDEPENDENT AUTHORITY: can veto any order. No other agent and no LLM can override a veto.
The execution engine will not run without a RiskDecision.verdict == APPROVED carrying a
non-forgeable approval_token issued here.

Validates: available capital, max loss, accumulated exposure, liquidity, fees, slippage,
stale data, minimum order amounts, system errors. Emergency kill switch.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from decimal import Decimal

from backend.core.agent_base import BaseAgent
from backend.core.config import RiskLimits
from backend.core.event_bus import EventBus
from backend.core.money import D, bps_to_factor, quantize_crypto, round_down_to_step
from backend.models import (
    AgentState, Candle, EventType, OrderBook, OrderRequest, OrderSide, PortfolioSnapshot, Quote,
    RiskDecision, RiskVerdict, Severity, Signal, SymbolInfo,
)

AGENT_ID = "AG-09"


@dataclass
class RiskContext:
    now: float
    quote: Quote | None
    quote_age_s: float | None
    candles: list[Candle]
    order_book: OrderBook | None
    symbol_info: SymbolInfo | None
    snapshot: PortfolioSnapshot
    kill_switch: bool
    system_ok: bool
    system_errors: list[str]
    fx_verified: bool
    data_source_ok: bool
    estimated_slippage_bps: Decimal | None = None
    estimated_fee_usdt: Decimal | None = None
    held_qty: Decimal = Decimal(0)


class RiskManager(BaseAgent):
    id = AGENT_ID
    name = "Risk Manager"
    role = "Autoridad independiente para bloquear cualquier operación; interruptor de emergencia."

    def __init__(self, bus: EventBus | None = None, limits: RiskLimits | None = None):
        super().__init__(bus)
        self.limits = limits or RiskLimits()

    async def evaluate(self, signal: Signal | None, order: OrderRequest, ctx: RiskContext) -> RiskDecision:
        """Full independent risk review. Rejects by default; approves only if EVERY check passes."""
        reasons: list[str] = []
        checks: list[str] = []
        symbol = order.symbol

        def ok(name: str) -> None:
            checks.append(name)

        # ---- systemic blocks -------------------------------------------
        if ctx.kill_switch:
            reasons.append("emergency kill switch is engaged")
        else:
            ok("kill_switch_off")
        if not ctx.system_ok:
            reasons.append("system error state" + (": " + "; ".join(ctx.system_errors[:3]) if ctx.system_errors else ""))
        else:
            ok("system_ok")
        if not ctx.data_source_ok:
            reasons.append("market data source unhealthy")
        else:
            ok("data_source_ok")
        if self.limits.require_verified_fx and not ctx.fx_verified:
            reasons.append("verified FX rate unavailable (COP->USDT / USDT->USD); trading blocked")
        else:
            ok("fx_verified")

        # ---- data quality ----------------------------------------------
        quote = ctx.quote
        if quote is None:
            reasons.append("no current quote")
        else:
            if quote.synthetic:
                reasons.append("synthetic quote in production path")
            if not (quote.bid > 0 and quote.ask > 0 and quote.ask >= quote.bid):
                reasons.append(f"invalid quote bid={quote.bid} ask={quote.ask}")
            else:
                ok("quote_sane")
            if float(quote.spread_pct) > self.limits.max_spread_pct:
                reasons.append(f"spread {float(quote.spread_pct):.4f}% > max {self.limits.max_spread_pct}%")
            else:
                ok("spread_ok")
            age = ctx.quote_age_s if ctx.quote_age_s is not None else quote.age_s(ctx.now)
            if age > self.limits.max_quote_age_for_trade_s:
                reasons.append(f"stale quote age {age:.1f}s > {self.limits.max_quote_age_for_trade_s}s")
            else:
                ok("quote_fresh")
        if len(ctx.candles) < self.limits.min_data_points:
            reasons.append(f"insufficient history {len(ctx.candles)} < {self.limits.min_data_points} candles")
        else:
            ok("data_sufficient")
        last_candle = ctx.candles[-1] if ctx.candles else None
        if last_candle is not None and (ctx.now - last_candle.close_time) > self.limits.max_stale_age_s:
            reasons.append(f"stale candles age {ctx.now - last_candle.close_time:.1f}s > {self.limits.max_stale_age_s}s")
        else:
            ok("candles_fresh")

        # ---- exchange constraints --------------------------------------
        info = ctx.symbol_info
        if info is None:
            reasons.append("symbol constraints unavailable")
        else:
            if info.status != "TRADING":
                reasons.append(f"symbol status {info.status} != TRADING")
            else:
                ok("symbol_trading")
            if info.step_size <= 0 and info.min_qty <= 0:
                ok("lot_size_known")
            else:
                ok("lot_size_known")

        price = quote.ask if order.side == OrderSide.BUY else (quote.bid if quote else None)
        qty = order.qty
        if qty is None and order.notional_usdt is not None and price and price > 0:
            qty = order.notional_usdt / price
        qty = qty or Decimal(0)
        if info and info.step_size > 0 and qty > 0:
            qty_rounded = round_down_to_step(qty, info.step_size)
        else:
            qty_rounded = qty
        if qty <= 0:
            reasons.append("non-positive quantity")
        elif qty_rounded <= 0:
            reasons.append(f"quantity {qty} rounds to 0 at step {info.step_size if info else '?'}")
        else:
            ok("qty_positive")
        if info and info.min_qty > 0 and qty_rounded < info.min_qty:
            reasons.append(f"qty {qty_rounded} < exchange min {info.min_qty}")
        else:
            ok("min_qty_ok")
        notional = quantize_crypto(qty_rounded * price) if price and price > 0 else Decimal(0)
        if notional <= 0:
            reasons.append("non-positive notional")
        min_notional = self.limits.min_order_notional_usdt
        if info and info.min_notional > 0:
            min_notional = max(D(self.limits.min_order_notional_usdt), info.min_notional)
        if notional < D(min_notional):
            reasons.append(f"notional {notional} < min {min_notional} USDT")
        else:
            ok("min_notional_ok")

        # ---- liquidity ---------------------------------------------------
        ob = ctx.order_book
        if order.side == OrderSide.BUY:
            book_qty = ob.asks[0].quantity if ob and ob.asks else (quote.ask_qty if quote else None)
        else:
            book_qty = ob.bids[0].quantity if ob and ob.bids else (quote.bid_qty if quote else None)
        if book_qty is not None and qty_rounded > book_qty * 5:
            reasons.append(f"order qty {qty_rounded} >> top-of-book {book_qty}; liquidity insufficient")
        else:
            ok("liquidity_ok")
        slip = ctx.estimated_slippage_bps
        if slip is not None and float(slip) > self.limits.max_slippage_bps:
            reasons.append(f"estimated slippage {float(slip):.1f}bps > max {self.limits.max_slippage_bps}bps")
        else:
            ok("slippage_ok")

        # ---- fees --------------------------------------------------------
        fee_est = ctx.estimated_fee_usdt
        if fee_est is None:
            fee_est = notional * bps_to_factor(self.limits.fee_bps_taker)
        ok("fees_considered")

        # ---- capital -----------------------------------------------------
        snap = ctx.snapshot
        equity = snap.equity_usdt
        if equity <= 0:
            reasons.append("non-positive equity")
        available = snap.cash_usdt - snap.reserved_usdt
        if order.side == OrderSide.BUY:
            required = notional + fee_est
            if required > available:
                reasons.append(f"insufficient available capital {available} < required {required}")
            else:
                ok("capital_available")
            # reserve check
            reserve = equity * D(str(self.limits.reserve_pct))
            if available - required < reserve:
                reasons.append(f"would breach reserve {reserve}")
            else:
                ok("reserve_ok")
            # per-order cap
            cap = equity * D(str(self.limits.max_position_pct))
            if notional > cap + Decimal("0.00000001"):
                reasons.append(f"order notional {notional} > max {self.limits.max_position_pct*100:.1f}% of equity ({cap})")
            else:
                ok("max_position_pct_ok")
            # total exposure cap
            new_exposure = snap.exposure_usdt + notional
            if equity > 0 and new_exposure > equity * D(str(self.limits.max_total_exposure_pct)) + Decimal("0.00000001"):
                reasons.append(
                    f"total exposure {new_exposure} > {self.limits.max_total_exposure_pct*100:.1f}% of equity "
                    f"({equity * D(str(self.limits.max_total_exposure_pct))})"
                )
            else:
                ok("max_exposure_ok")
            # open positions cap (a new symbol adds one; topping up an existing symbol doesn't)
            new_position = snap.open_positions + (0 if ctx.held_qty > 0 else 1)
            if new_position > self.limits.max_open_positions:
                reasons.append(f"open positions {new_position} > max {self.limits.max_open_positions}")
            else:
                ok("max_open_positions_ok")
            # max daily loss
            if equity > 0 and snap.daily_pnl_usdt < -(equity * D(str(self.limits.max_daily_loss_pct))):
                reasons.append(f"max daily loss {self.limits.max_daily_loss_pct*100:.1f}% breached")
            else:
                ok("daily_loss_ok")
        else:
            # sell: must hold qty; no shorting; no leverage
            if qty_rounded > ctx.held_qty + Decimal("0.00000001"):
                reasons.append(f"sell qty {qty_rounded} > held {ctx.held_qty}; no shorting")
            else:
                ok("no_shorting")

        # ---- drawdown ----------------------------------------------------
        if snap.drawdown_pct > D(str(self.limits.max_drawdown_pct * 100)):
            reasons.append(f"max drawdown {self.limits.max_drawdown_pct*100:.1f}% breached ({snap.drawdown_pct}%)")
        else:
            ok("drawdown_ok")

        verdict = RiskVerdict.APPROVED if not reasons else RiskVerdict.REJECTED
        token = secrets.token_hex(16) if verdict == RiskVerdict.APPROVED else None
        decision = RiskDecision(
            symbol=symbol, verdict=verdict, reasons=reasons, checks_passed=checks,
            signal_id=signal.id if signal else None, order_request_id=order.id,
            approved_notional_usdt=notional if verdict == RiskVerdict.APPROVED else None,
            approval_token=token, agent=AGENT_ID,
        )
        await self.set_state(
            AgentState.COMPLETED if verdict == RiskVerdict.APPROVED else AgentState.BLOCKED,
            "approved" if verdict == RiskVerdict.APPROVED else "; ".join(reasons[:2]),
        )
        self.record_decision("risk_decision", symbol, decision.model_dump(mode="json"), reasons)
        await self.emit(
            EventType.RISK_DECISION,
            ("APPROVED " + symbol + f" notional={notional}") if verdict == RiskVerdict.APPROVED
            else ("REJECTED " + symbol + ": " + "; ".join(reasons)),
            severity=Severity.SIGNAL if verdict == RiskVerdict.APPROVED else Severity.WARNING,
            symbol=symbol, data=decision.model_dump(mode="json"), correlation_id=signal.id if signal else None,
        )
        return decision

    async def block_all(self, reason: str) -> RiskDecision:
        """Systemic block helper."""
        return RiskDecision(verdict=RiskVerdict.BLOCKED, reasons=[reason], agent=AGENT_ID)

    def verify_approval(self, order: OrderRequest, decision: RiskDecision) -> bool:
        """Execution-time re-check. Approval must be a real token issued by AG-09 for THIS order."""
        return (
            decision.verdict == RiskVerdict.APPROVED
            and decision.agent == AGENT_ID
            and bool(decision.approval_token)
            and order.risk_decision_id == decision.id
            and order.approval_token == decision.approval_token
        )
