"""QUANT CORE — central async orchestrator.

Flow per cycle (per symbol):
  1. receive real market data (AG-01)
  2. validate quality + freshness
  3. distribute to agents (AG-02..AG-08 analyses)
  4. collect results
  5. evaluate signal (AG-10)
  6. consult risk (AG-09) — CANNOT be ignored
  7. approve/reject simulated order
  8. execute simulated order (AG-11) applying capital (AG-08)
  9. record decision (AG-12)
 10. update dashboard via event bus + WS
 11. repeat automatically

No real orders. No random data. On any data-source failure, dependent operations are blocked.
"""

from __future__ import annotations

import asyncio
import logging
import time
from decimal import Decimal

from backend.agents.arbitrage_detector import ArbitrageDetector
from backend.agents.capital_manager import CapitalManager
from backend.agents.execution_engine import ExecutionEngine
from backend.agents.fraud_detector import FraudDetector
from backend.agents.liquidity_analyzer import LiquidityAnalyzer
from backend.agents.market_scanner import MarketScanner
from backend.agents.news_intelligence import NewsIntelligence
from backend.agents.performance_auditor import PerformanceAuditor
from backend.agents.risk_manager import RiskContext, RiskManager
from backend.agents.sentiment_analyzer import SentimentAnalyzer
from backend.agents.strategy_engine import StrategyEngine
from backend.agents.technical_analyst import TechnicalAnalyst
from backend.core.config import Settings
from backend.core.event_bus import EventBus
from backend.core.money import D, money_str, quantize_crypto
from backend.database import repository
from backend.exchanges.binance import BinanceAdapter
from backend.exchanges.fx import FxService, FxUnavailable
from backend.models import (
    AgentState, EventType, OrderRequest, OrderSide, Quote, Severity, Signal, SignalSide,
)

logger = logging.getLogger("quant12.core")

CORE = "CORE"


class Orchestrator:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.bus = EventBus()
        adapter = BinanceAdapter(
            rest_base=settings.binance_rest_base, ws_base=settings.binance_ws_base,
            timeout_s=settings.http_timeout_s, max_retries=settings.max_retries,
            retry_backoff_s=settings.retry_backoff_s, requests_per_second=settings.requests_per_second,
        )
        self.adapter = adapter
        self.fx = FxService(
            adapter=adapter, provider_name=settings.fx_provider_name,
            cop_usdt_symbol=settings.fx_cop_usdt_symbol, usdt_usd_symbol=settings.fx_usdt_usd_symbol,
            conversion_cost_bps=settings.conversion_cost_bps, max_age_s=settings.fx_max_age_s,
            rest_base=settings.binance_rest_base,
        )
        # ---- 12 agents ----
        self.scanner = MarketScanner(self.bus, adapter, settings.stale_quote_max_age_s, settings.market_source)      # AG-01
        self.technical = TechnicalAnalyst(self.bus, settings.risk.min_data_points)                                    # AG-02
        self.arbitrage = ArbitrageDetector(self.bus, settings.fee_bps_taker, rest_min_edge(settings))                 # AG-03
        self.liquidity = LiquidityAnalyzer(self.bus, settings.slippage_bps)                                           # AG-04
        self.sentiment = SentimentAnalyzer(self.bus)                                                                  # AG-05
        self.news = NewsIntelligence(self.bus)                                                                        # AG-06
        self.fraud = FraudDetector(self.bus)                                                                          # AG-07
        self.capital = CapitalManager(self.bus, self.fx, settings.capital_inicial_cop, settings.reinvest)              # AG-08
        self.risk = RiskManager(self.bus, settings.risk)                                                               # AG-09
        self.strategy = StrategyEngine(self.bus, settings.strategy_name)                                               # AG-10
        self.execution = ExecutionEngine(                                                                             # AG-11
            self.bus, self.capital, self.risk, settings.fee_bps_taker, settings.slippage_bps,
            settings.execution_latency_ms, synthetic=True,
        )
        self.auditor = PerformanceAuditor(self.bus)                                                                   # AG-12
        self.agents = [
            self.scanner, self.technical, self.arbitrage, self.liquidity, self.sentiment, self.news,
            self.fraud, self.capital, self.risk, self.strategy, self.execution, self.auditor,
        ]

        self.running = False
        self.paused = False
        self.started_ts: float | None = None
        self._task: asyncio.Task | None = None
        self._cycle = 0
        self.system_errors: list[str] = []
        self.fx_verified = False
        self.usdt_cop_rate: Decimal | None = None
        self.fx_source: str | None = None
        self.fx_ts: float | None = None
        self.last_cycle_ts: float | None = None
        self._candle_cache: dict[str, list] = {}
        self._candle_ts: dict[str, float] = {}

        # AG-12 audits everything; events persisted for reproducible reports.
        self.bus.subscribe(self.auditor.on_event)
        self.bus.subscribe(self._persist_event)

    # ------------------------------------------------------------------
    def _emit_core(self, type: EventType, message: str, severity=Severity.INFO, symbol=None, data=None):
        return self.bus.publish(_mk_event(type, message, severity, symbol, data))

    async def _persist_event(self, event) -> None:
        try:
            repository.save_event(event)
        except Exception:
            logger.exception("failed to persist event %s", event.id)

    # ------------------------------------------------------------------
    async def start(self) -> bool:
        if self.running:
            return True
        # capital must initialize with verified FX; else we stay blocked (no fake capital)
        if not self.capital.initialized:
            ok = await self.capital.initialize()
            if not ok:
                await self._emit_core(EventType.ERROR, "capital initialization failed; trading blocked", Severity.ERROR)
                # still allow start in blocked state? No: refuse to run autonomous trading.
                return False
        self.running = True
        self.paused = False
        self.started_ts = time.time()
        self.bus.start()
        for agent in self.agents:
            await agent.start()
        await self._emit_core(EventType.SYSTEM_STARTED, "QUANT CORE started; PAPER mode; no real orders")
        self._task = asyncio.create_task(self._loop())
        return True

    async def pause(self) -> None:
        self.paused = True
        for agent in self.agents:
            await agent.set_state(AgentState.WAITING, "paused")
        await self._emit_core(EventType.SYSTEM_STOPPED, "paused")

    async def resume(self) -> None:
        self.paused = False
        await self._emit_core(EventType.SYSTEM_STARTED, "resumed")

    async def stop(self) -> None:
        self.running = False
        self.paused = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        for agent in self.agents:
            await agent.set_state(AgentState.WAITING, "stopped")
        await self._emit_core(EventType.SYSTEM_STOPPED, "QUANT CORE stopped")
        await self.bus.stop()
        await self.adapter.close()

    # ------------------------------------------------------------------
    async def emergency_stop(self, reason: str = "manual emergency stop", agent: str = "admin") -> None:
        await self.capital.engage_kill_switch(reason, agent)

    async def release_emergency(self, agent: str = "admin") -> None:
        await self.capital.release_kill_switch(agent)

    # ------------------------------------------------------------------
    async def _loop(self) -> None:
        while self.running:
            try:
                if not self.paused:
                    await self.run_cycle()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.system_errors.append(repr(e))
                self.system_errors = self.system_errors[-20:]
                logger.exception("cycle error")
                await self._emit_core(EventType.ERROR, f"cycle error: {e!r}", Severity.ERROR)
            await asyncio.sleep(self.settings.cycle_interval_s)

    async def run_cycle(self) -> None:
        self._cycle += 1
        cycle_id = f"cycle-{self._cycle}"
        # ---- FX verification (never assume USDT==USD or COP value) ----
        try:
            rate = await self.fx.usdt_cop_rate()
            usdt_usd = await self.fx.usdt_usd_rate()
            self.usdt_cop_rate = rate.rate
            self.fx_source = rate.source + (f" {rate.source_url}" if rate.source_url else "")
            self.fx_ts = rate.fetched_at
            self.fx_verified = True
            repository.save_fx_rate(rate); repository.save_fx_rate(usdt_usd)
            await self._emit_core(EventType.FX_RATE, f"USDTCOP={rate.rate} USDTUSD={usdt_usd.rate}",
                                  symbol=None, data={"usdt_cop": str(rate.rate), "usdt_usd": str(usdt_usd.rate),
                                                     "source": rate.source, "fetched_at": rate.fetched_at})
        except FxUnavailable as e:
            self.fx_verified = False
            await self._emit_core(EventType.FX_UNAVAILABLE, f"FX verification failed: {e}; trading blocked", Severity.ERROR)

        # refresh capital snapshot once per cycle
        snap = await self.capital.snapshot(self.usdt_cop_rate, self.fx_source, self.fx_ts)
        system_ok = not self.system_errors and self.scanner.healthy

        for symbol in self.settings.symbols:
            try:
                await self._process_symbol(symbol, cycle_id, snap, system_ok)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.system_errors.append(f"{symbol}: {e!r}")
                self.system_errors = self.system_errors[-20:]
                await self._emit_core(EventType.ERROR, f"error processing {symbol}: {e!r}", Severity.ERROR, symbol)

        # persist equity snapshot (real recorded data)
        snap = await self.capital.snapshot(self.usdt_cop_rate, self.fx_source, self.fx_ts)
        repository.save_equity_snapshot(money_str(snap.equity_usdt), money_str(snap.cash_usdt),
                                        money_str(snap.positions_value_usdt),
                                        None if snap.equity_cop is None else money_str(snap.equity_cop, Decimal("0.01")))
        self.capital.persist()
        self.last_cycle_ts = time.time()
        await self._emit_core(EventType.HEARTBEAT, f"cycle {self._cycle} complete", data=snap.model_dump(mode="json"))

    async def _process_symbol(self, symbol: str, cycle_id: str, snap, system_ok: bool) -> None:
        now = time.time()
        quote = await self.scanner.get_quote(symbol)
        fresh = await self.scanner.check_freshness(symbol, quote, now)
        if quote is None:
            return  # data source failed; nothing dependent proceeds
        self.capital.set_mark(symbol, quote.mid)

        # candles (cache; refresh ~1x per interval)
        candles = await self._get_candles(symbol)
        order_book = await self.scanner.get_order_book(symbol, 20)
        symbol_info = await self.scanner.get_symbol_info(symbol)

        # ---- analysis fan-out (independent agents) ----
        tech = await self.technical.analyze(symbol, candles)                                            # AG-02
        arb = await self.arbitrage.check(symbol, [quote], now)                                          # AG-03 (single source honest)
        # volume from candles for liquidity
        volume_24h = sum((c.volume for c in candles[-1440:]), Decimal(0)) if candles else None
        liq = await self.liquidity.analyze(symbol, quote, order_book, volume_24h)                        # AG-04
        await self.sentiment.analyze(symbol)                                                             # AG-05
        await self.news.collect(symbol)                                                                  # AG-06
        held_qty = self.capital.position_qty(symbol)
        concentration = None
        equity = snap.equity_usdt
        if equity > 0 and held_qty > 0:
            concentration = float((held_qty * quote.mid / equity * 100))
        await self.fraud.analyze(symbol, candles, quote, concentration)                                  # AG-07

        # ---- strategy (AG-10) ----
        signal = await self.strategy.evaluate(symbol, candles, quote, tech)                              # AG-10

        # ---- build order + risk (AG-09) ----
        order, reserved = await self._maybe_build_order(signal, symbol, quote, symbol_info, snap, held_qty)
        if order is None:
            return

        slip_bps = None
        if liq.get("estimated_slippage_buy_bps"):
            slip_bps = D(liq["estimated_slippage_buy_bps"]) if order.side == OrderSide.BUY else D(liq["estimated_slippage_sell_bps"])
        est_fee = None
        notional_est = (order.qty or Decimal(0)) * (quote.ask if order.side == OrderSide.BUY else quote.bid)
        est_fee = quantize_crypto(notional_est * D(str(self.settings.fee_bps_taker)) / Decimal(10000))

        ctx = RiskContext(
            now=now, quote=quote, quote_age_s=quote.age_s(now), candles=candles, order_book=order_book,
            symbol_info=symbol_info, snapshot=await self.capital.snapshot(self.usdt_cop_rate, self.fx_source, self.fx_ts),
            kill_switch=self.capital.kill_switch, system_ok=system_ok, system_errors=self.system_errors[-5:],
            fx_verified=self.fx_verified, data_source_ok=self.scanner.healthy and fresh,
            estimated_slippage_bps=slip_bps, estimated_fee_usdt=est_fee, held_qty=held_qty,
        )
        decision = await self.risk.evaluate(signal, order, ctx)                                          # AG-09 independent veto

        if decision.verdict.value != "approved":
            if reserved > 0:
                await self.capital.release(reserved, order.id, "release_rejected")
            await self._emit_core(EventType.ORDER_REJECTED, f"order rejected {symbol}", Severity.WARNING, symbol,
                                  decision.model_dump(mode="json"))
            return

        # reserve capital for buys (we already reserved; keep reserved during execution)
        order.risk_decision_id = decision.id
        order.approval_token = decision.approval_token
        order.synthetic = True

        exec_quote = quote
        try:
            exec_quote = await self.scanner.adapter.get_quote(symbol) or quote  # fresh price at execution
        except Exception:
            exec_quote = quote

        result = await self.execution.execute(order, decision, exec_quote, symbol_info, order_book, now)   # AG-11
        if reserved > 0:
            await self.capital.release(reserved, order.id, "release_after_fill")
        # AG-12 records everything via event subscription; persist capital
        self.capital.persist()

    async def _maybe_build_order(self, signal: Signal, symbol: str, quote: Quote, symbol_info,
                                 snap, held_qty: Decimal):
        """Translate a signal into a simulated OrderRequest + reserve capital. Returns (order, reserved)."""
        side: OrderSide | None = None
        if signal.side == SignalSide.BUY:
            side = OrderSide.BUY
        elif signal.side == SignalSide.SELL and held_qty > 0:
            side = OrderSide.SELL
        else:
            await self._emit_core(EventType.NO_TRADE, f"no actionable order {symbol} ({signal.side.value})", symbol=symbol)
            return None, Decimal(0)

        price = quote.ask if side == OrderSide.BUY else quote.bid
        if price <= 0:
            return None, Decimal(0)

        if side == OrderSide.SELL:
            qty = held_qty
        else:
            equity = snap.equity_usdt
            base = equity if self.settings.reinvest else snap.initial_capital_usdt or equity
            max_notional = base * D(str(self.settings.risk.max_position_pct))
            remaining_exposure = base * D(str(self.settings.risk.max_total_exposure_pct)) - snap.exposure_usdt
            available = snap.cash_usdt - snap.reserved_usdt
            reserve_keep = base * D(str(self.settings.risk.reserve_pct))
            notional_cap = min(max_notional, remaining_exposure, available - reserve_keep)
            # scale by confidence, conservative floor; but never shrink below exchange min if cap allows
            scaled = notional_cap * D(str(min(max(signal.confidence, 0.1), 1.0)))
            min_notional = symbol_info.min_notional if symbol_info else Decimal(0)
            min_req = max(D(str(self.settings.risk.min_order_notional_usdt)), min_notional or Decimal(0))
            notional = max(scaled, min_req) if notional_cap >= min_req else scaled
            notional = min(notional, notional_cap)
            if notional < min_req or notional <= 0:
                await self._emit_core(EventType.ORDER_REJECTED, f"insufficient sizing {notional} < {min_req}",
                                      Severity.WARNING, symbol=symbol)
                return None, Decimal(0)
            qty = notional / price
            step = symbol_info.step_size if symbol_info else Decimal(0)
            if step > 0:
                from backend.core.money import round_down_to_step
                qty = round_down_to_step(qty, step)
                # bump one lot-step if rounding-down pushed notional under exchange min, while staying within cap
                if qty > 0 and qty * price < min_req and (qty + step) * price <= notional_cap + Decimal("0.00000001"):
                    qty = qty + step
            if qty <= 0:
                return None, Decimal(0)

        order = OrderRequest(
            symbol=symbol, side=side, qty=qty, signal_id=signal.id, strategy=signal.strategy,
            entry_reasons=list(signal.reasons), synthetic=True,
        )
        reserved = Decimal(0)
        if side == OrderSide.BUY:
            est_fee = quantize_crypto(qty * price * D(str(self.settings.fee_bps_taker)) / Decimal(10000))
            reserve_amount = quantize_crypto(qty * price + est_fee)
            ok = await self.capital.reserve(reserve_amount, order.id)
            if not ok:
                await self._emit_core(EventType.ORDER_REJECTED, f"could not reserve {reserve_amount}",
                                      Severity.WARNING, symbol=symbol)
                return None, Decimal(0)
            reserved = reserve_amount
        return order, reserved

    async def _get_candles(self, symbol: str):
        interval = self.settings.candle_interval
        now = time.time()
        cached = self._candle_cache.get(symbol)
        if cached and now - self._candle_ts.get(symbol, 0) < 15:
            return cached
        candles = await self.scanner.get_candles(symbol, interval, self.settings.candle_limit)
        if candles:
            self._candle_cache[symbol] = candles
            self._candle_ts[symbol] = now
            repository.save_candles(candles)
        return self._candle_cache.get(symbol, [])

    # ---- introspection --------------------------------------------------
    def agents_info(self):
        return [a.info() for a in self.agents]

    def uptime_s(self) -> float:
        return 0.0 if not self.started_ts else time.time() - self.started_ts


def rest_min_edge(settings: Settings) -> float:
    return 5.0


def _mk_event(type, message, severity, symbol, data):
    from backend.models import Event
    return Event(type=type, agent=CORE, message=message, severity=severity, symbol=symbol, data=data or {})
