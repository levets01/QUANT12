"""AG-08 — Capital Manager.

Balance, exposure, reserves, fees, position sizing. ALL money math in Decimal.
Initial capital is configurable virtual COP; converted to USDT only via a verifiable,
provenance-recorded FX rate. If no verifiable rate exists, the account stays uninitialized
and trading is blocked. No leverage, no borrowing, no derivatives. State persisted in SQLite.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.core.money import COP, D, USDT, money_str, quantize, quantize_crypto, quantize_fiat
from backend.database import repository
from backend.database.models import Account
from backend.exchanges.fx import FxService, FxUnavailable
from backend.models import (
    EventType, FxRate, LedgerEntry, OrderSide, PortfolioSnapshot, Position, Severity, Trade,
)
from backend.services.ledger import (
    ACCOUNT_CASH, ACCOUNT_FEES, ACCOUNT_FX_CONVERSION, ACCOUNT_REALIZED_PNL,
    ACCOUNT_RESERVED, Ledger,
)

AGENT_ID = "AG-08"


@dataclass
class Lot:
    qty: Decimal
    entry_price: Decimal
    entry_fee: Decimal
    entry_ts: float
    entry_order_id: str | None = None
    entry_reasons: list[str] = field(default_factory=list)
    strategy: str | None = None


class CapitalManager(BaseAgent):
    id = AGENT_ID
    name = "Capital Manager"
    role = "Administrar saldo, exposición, reservas, comisiones y tamaño de posiciones (Decimal)."

    def __init__(self, bus: EventBus | None = None, fx: FxService | None = None,
                 initial_capital_cop: str = "50000", reinvest: bool = True, synthetic: bool = True):
        super().__init__(bus)
        self.fx = fx
        self.initial_capital_cop = D(initial_capital_cop)
        self.initial_capital_usdt = Decimal(0)
        self.reinvest = reinvest
        self.synthetic = synthetic
        self.cash_usdt = Decimal(0)
        self.reserved_usdt = Decimal(0)
        self.realized_pnl_usdt = Decimal(0)
        self.fees_paid_usdt = Decimal(0)
        self.lots: dict[str, list[Lot]] = {}
        self.marks: dict[str, Decimal] = {}
        self.initialized = False
        self.fx_source: str | None = None
        self.fx_rate: Decimal | None = None
        self.fx_ts: float | None = None
        self.ledger = Ledger()
        self.kill_switch = False
        self.kill_switch_reason: str | None = None
        self.day_start_equity_usdt: Decimal | None = None
        self.day_start_ts: float | None = None
        self.peak_equity_usdt: Decimal | None = None

    # ---- initialization -------------------------------------------------
    async def initialize(self) -> bool:
        """Restore persisted state, or create account converting COP->USDT via verified FX."""
        acc = repository.get_account()
        if acc is not None:
            self.cash_usdt = D(acc.cash_usdt)
            self.reserved_usdt = D(acc.reserved_usdt)
            self.realized_pnl_usdt = D(acc.realized_pnl_usdt)
            self.fees_paid_usdt = D(acc.fees_paid_usdt)
            self.initial_capital_cop = D(acc.initial_capital_cop)
            self.initial_capital_usdt = D(acc.initial_capital_usdt)
            self.fx_source = acc.fx_source
            self.fx_rate = D(acc.fx_rate) if acc.fx_rate else None
            self.fx_ts = acc.fx_ts
            self.kill_switch = bool(acc.kill_switch)
            self.kill_switch_reason = acc.kill_switch_reason
            self.reinvest = bool(acc.reinvest)
            self.day_start_equity_usdt = D(acc.day_start_equity_usdt) if acc.day_start_equity_usdt else None
            self.day_start_ts = acc.day_start_ts
            self.peak_equity_usdt = D(acc.peak_equity_usdt) if acc.peak_equity_usdt else None
            self._restore_positions()
            self.initialized = True
            await self.emit(EventType.CAPITAL_UPDATE, "account restored from SQLite",
                            data={"cash_usdt": money_str(self.cash_usdt)})
            return True

        # fresh account: convert COP -> USDT with verified FX
        if self.fx is None:
            await self.emit(EventType.FX_UNAVAILABLE, "no FX service; cannot convert initial capital",
                            severity=Severity.ERROR)
            return False
        try:
            usdt, rate, est_cost = await self.fx.convert_cop_to_usdt(self.initial_capital_cop)
        except FxUnavailable as e:
            await self.emit(EventType.FX_UNAVAILABLE, f"initial COP->USDT conversion blocked: {e}",
                            severity=Severity.ERROR)
            return False
        usdt = quantize_crypto(usdt)
        self.initial_capital_usdt = usdt
        self.cash_usdt = usdt
        self.fx_source = f"{rate.source} {rate.source_url or ''}".strip()
        self.fx_rate = rate.rate
        self.fx_ts = rate.fetched_at
        repository.save_fx_rate(rate)
        repository.save_ledger(LedgerEntry(
            account=ACCOUNT_FX_CONVERSION, kind="initial_conversion_cop_to_usdt",
            amount=usdt, currency=USDT, balance_after=usdt, synthetic=self.synthetic,
            note=(f"{money_str(self.initial_capital_cop, Decimal('0.01'))} COP -> {money_str(usdt)} USDT "
                  f"@ {rate.rate} COP/USDT source={rate.source} fetched_at={rate.fetched_at} "
                  f"estimated_conversion_cost_usdt={money_str(est_cost)}"),
        ))
        repository.save_ledger(LedgerEntry(
            account=ACCOUNT_CASH, kind="initial_deposit", amount=usdt, currency=USDT,
            balance_after=usdt, synthetic=self.synthetic, note="converted virtual capital",
        ))
        self.day_start_equity_usdt = usdt
        self.day_start_ts = time.time()
        self.peak_equity_usdt = usdt
        self.initialized = True
        self.persist()
        await self.emit(EventType.CAPITAL_UPDATE,
                        f"initial {money_str(self.initial_capital_cop, Decimal('0.01'))} COP -> "
                        f"{money_str(usdt)} USDT via {rate.source}",
                        data={"rate": str(rate.rate), "source": rate.source, "url": rate.source_url,
                              "fetched_at": rate.fetched_at, "estimated_cost_usdt": money_str(est_cost)})
        return True

    def _restore_positions(self) -> None:
        self.lots = {}
        for row in repository.get_positions():
            reasons = json.loads(row.entry_reasons_json or "[]")
            self.lots[row.symbol] = [Lot(
                qty=D(row.qty), entry_price=D(row.avg_entry_price), entry_fee=D(row.entry_fee_total),
                entry_ts=row.opened_ts, entry_order_id=row.entry_order_id,
                entry_reasons=reasons, strategy=row.strategy,
            )]
            if row.mark_price:
                self.marks[row.symbol] = D(row.mark_price)

    # ---- persistence ----------------------------------------------------
    def persist(self) -> None:
        acc = repository.get_account()
        now = time.time()
        repository.upsert_account(Account(
            id=1, cash_usdt=money_str(self.cash_usdt), reserved_usdt=money_str(self.reserved_usdt),
            realized_pnl_usdt=money_str(self.realized_pnl_usdt), fees_paid_usdt=money_str(self.fees_paid_usdt),
            initial_capital_cop=money_str(self.initial_capital_cop, Decimal("0.01")),
            initial_capital_usdt=money_str(self.initial_capital_usdt),
            fx_source=self.fx_source, fx_rate=None if self.fx_rate is None else str(self.fx_rate),
            fx_ts=self.fx_ts, kill_switch=1 if self.kill_switch else 0,
            kill_switch_reason=self.kill_switch_reason, reinvest=1 if self.reinvest else 0,
            day_start_equity_usdt=None if self.day_start_equity_usdt is None else money_str(self.day_start_equity_usdt),
            day_start_ts=self.day_start_ts,
            peak_equity_usdt=None if self.peak_equity_usdt is None else money_str(self.peak_equity_usdt),
            created_ts=acc.created_ts if acc else now, updated_ts=now,
        ))
        rows = []
        for symbol, lots in self.lots.items():
            qty = sum((l.qty for l in lots), Decimal(0))
            if qty <= 0:
                continue
            cost = sum((l.qty * l.entry_price for l in lots), Decimal(0))
            fee = sum((l.entry_fee for l in lots), Decimal(0))
            opened = min(l.entry_ts for l in lots)
            rows.append(dict(
                symbol=symbol, qty=money_str(qty), avg_entry_price=money_str(cost / qty),
                opened_ts=opened, entry_fee_total=money_str(fee),
                mark_price=None if symbol not in self.marks else money_str(self.marks[symbol]),
                strategy=lots[0].strategy, entry_reasons_json=json.dumps(lots[0].entry_reasons),
                entry_order_id=lots[0].entry_order_id,
            ))
        repository.replace_positions(rows)

    # ---- reserves -------------------------------------------------------
    def available_usdt(self) -> Decimal:
        return quantize_crypto(max(Decimal(0), self.cash_usdt - self.reserved_usdt))

    async def reserve(self, amount: Decimal, ref: str) -> bool:
        amount = quantize_crypto(amount)
        if amount <= 0 or amount > self.available_usdt():
            return False
        self.reserved_usdt += amount
        repository.save_ledger(LedgerEntry(account=ACCOUNT_RESERVED, kind="reserve", amount=amount,
                                           balance_after=self.reserved_usdt, ref_order_id=ref,
                                           note="order margin reserved", synthetic=self.synthetic))
        self.persist()
        return True

    async def release(self, amount: Decimal, ref: str, kind: str = "release") -> None:
        amount = quantize_crypto(amount)
        self.reserved_usdt = quantize_crypto(max(Decimal(0), self.reserved_usdt - amount))
        repository.save_ledger(LedgerEntry(account=ACCOUNT_RESERVED, kind=kind, amount=-amount,
                                           balance_after=self.reserved_usdt, ref_order_id=ref,
                                           synthetic=self.synthetic))
        self.persist()

    # ---- positions ------------------------------------------------------
    def position_qty(self, symbol: str) -> Decimal:
        return sum((l.qty for l in self.lots.get(symbol, [])), Decimal(0))

    def avg_entry(self, symbol: str) -> Decimal | None:
        lots = self.lots.get(symbol, [])
        qty = sum((l.qty for l in lots), Decimal(0))
        if qty <= 0:
            return None
        return sum((l.qty * l.entry_price for l in lots), Decimal(0)) / qty

    def positions(self) -> list[Position]:
        out = []
        for symbol, lots in self.lots.items():
            qty = sum((l.qty for l in lots), Decimal(0))
            if qty <= 0:
                continue
            cost = sum((l.qty * l.entry_price for l in lots), Decimal(0))
            out.append(Position(
                symbol=symbol, qty=qty, avg_entry_price=cost / qty, opened_ts=min(l.entry_ts for l in lots),
                entry_fee_total=sum((l.entry_fee for l in lots), Decimal(0)),
                mark_price=self.marks.get(symbol), strategy=lots[0].strategy,
                entry_reasons=lots[0].entry_reasons, entry_order_id=lots[0].entry_order_id,
            ))
        return out

    def open_position_count(self) -> int:
        return len([p for p in self.positions() if p.qty > 0])

    def set_mark(self, symbol: str, price: Decimal) -> None:
        self.marks[symbol] = D(price)

    def positions_value_usdt(self) -> Decimal:
        total = Decimal(0)
        for p in self.positions():
            mark = self.marks.get(p.symbol, p.avg_entry_price)
            total += p.qty * mark
        return quantize_crypto(total)

    def exposure_usdt(self) -> Decimal:
        return self.positions_value_usdt()

    def equity_usdt(self) -> Decimal:
        return quantize_crypto(self.cash_usdt + self.positions_value_usdt())

    def unrealized_pnl_usdt(self) -> Decimal:
        total = Decimal(0)
        for p in self.positions():
            mark = self.marks.get(p.symbol, p.avg_entry_price)
            total += p.qty * mark - p.qty * p.avg_entry_price
        return quantize_crypto(total)

    # ---- snapshot -------------------------------------------------------
    async def snapshot(self, usdt_cop_rate: Decimal | None = None, fx_source: str | None = None,
                       fx_ts: float | None = None) -> PortfolioSnapshot:
        equity = self.equity_usdt()
        rate = usdt_cop_rate if usdt_cop_rate is not None else self.fx_rate
        equity_cop = quantize_fiat(equity * rate) if rate else None
        snap = PortfolioSnapshot(
            cash_usdt=self.cash_usdt, reserved_usdt=self.reserved_usdt,
            positions_value_usdt=self.positions_value_usdt(), equity_usdt=equity,
            realized_pnl_usdt=self.realized_pnl_usdt, unrealized_pnl_usdt=self.unrealized_pnl_usdt(),
            fees_paid_usdt=self.fees_paid_usdt, exposure_usdt=self.exposure_usdt(),
            usdt_cop_rate=rate, equity_cop=equity_cop, total_value_cop=equity_cop,
            fx_source=fx_source or self.fx_source, fx_ts=fx_ts or self.fx_ts,
            initial_capital_cop=self.initial_capital_cop, initial_capital_usdt=self.initial_capital_usdt,
        )
        # track day start + peak (ground truth equity)
        today = time.time()
        if self.day_start_ts is None or today - self.day_start_ts > 86400:
            self.day_start_equity_usdt = equity
            self.day_start_ts = today
        self.peak_equity_usdt = equity if self.peak_equity_usdt is None else max(self.peak_equity_usdt, equity)
        snap.daily_pnl_usdt = self.daily_pnl_usdt()
        snap.open_positions = self.open_position_count()
        snap.peak_equity_usdt = self.peak_equity_usdt
        snap.drawdown_pct = self.drawdown_pct()
        return snap

    def daily_pnl_usdt(self) -> Decimal:
        if self.day_start_equity_usdt is None:
            return Decimal(0)
        return quantize_crypto(self.equity_usdt() - self.day_start_equity_usdt)

    def drawdown_pct(self) -> Decimal:
        peak = self.peak_equity_usdt
        if not peak or peak <= 0:
            return Decimal(0)
        return quantize((peak - self.equity_usdt()) / peak * 100, Decimal("0.0001"))

    # ---- execution application (called by AG-11 via orchestrator) -------
    async def apply_buy(self, symbol: str, qty: Decimal, price: Decimal, fee: Decimal,
                        order_id: str, reasons: list[str], strategy: str | None, ts: float | None = None) -> None:
        qty = D(qty); price = D(price); fee = D(fee)
        cost = quantize_crypto(qty * price)
        self.cash_usdt = quantize_crypto(self.cash_usdt - cost - fee)
        self.fees_paid_usdt = quantize_crypto(self.fees_paid_usdt + fee)
        self.lots.setdefault(symbol, []).append(Lot(
            qty=qty, entry_price=price, entry_fee=fee, entry_ts=ts or time.time(),
            entry_order_id=order_id, entry_reasons=list(reasons), strategy=strategy,
        ))
        self.marks[symbol] = price
        repository.save_ledger(LedgerEntry(account=ACCOUNT_CASH, kind="buy", amount=-(cost + fee),
                                           balance_after=self.cash_usdt, ref_order_id=order_id,
                                           synthetic=self.synthetic, note=f"buy {qty} {symbol} @ {price}"))
        if fee > 0:
            repository.save_ledger(LedgerEntry(account=ACCOUNT_FEES, kind="fee", amount=-fee,
                                               balance_after=self.fees_paid_usdt, ref_order_id=order_id,
                                               synthetic=self.synthetic, note="taker fee (quote currency)"))
        self.persist()
        await self.emit(EventType.FEE_CHARGED, f"fee {money_str(fee)} USDT on buy", symbol=symbol,
                        data={"fee": money_str(fee), "order_id": order_id}, severity=Severity.INFO)
        await self.emit(EventType.POSITION_OPENED, f"position +{money_str(qty)} {symbol} @ {price}",
                        symbol=symbol, data={"qty": money_str(qty), "price": str(price)})
        await self.emit(EventType.CAPITAL_UPDATE, f"cash={money_str(self.cash_usdt)} USDT",
                        data={"cash_usdt": money_str(self.cash_usdt)})

    async def apply_sell(self, symbol: str, qty: Decimal, price: Decimal, fee: Decimal,
                         order_id: str, reasons: list[str], ts: float | None = None) -> Decimal:
        """Returns realized PnL delta (net of fees). FIFO."""
        qty = D(qty); price = D(price); fee = D(fee)
        proceeds = quantize_crypto(qty * price)
        self.cash_usdt = quantize_crypto(self.cash_usdt + proceeds - fee)
        self.fees_paid_usdt = quantize_crypto(self.fees_paid_usdt + fee)
        realized_delta = Decimal(0)
        remaining = qty
        lots = self.lots.get(symbol, [])
        while remaining > 0 and lots:
            lot = lots[0]
            take = min(remaining, lot.qty)
            entry_fee_alloc = lot.entry_fee * (take / lot.qty) if lot.qty > 0 else Decimal(0)
            seg_proceeds = take * price
            seg_fee = fee * (take / qty) if qty > 0 else Decimal(0)
            seg_cost = take * lot.entry_price + entry_fee_alloc
            seg_realized = quantize_crypto(seg_proceeds - seg_fee - seg_cost)
            realized_delta += seg_realized
            # emit round-trip trade per FIFO segment
            trade = Trade(
                symbol=symbol, side=OrderSide.BUY, qty=take, entry_price=lot.entry_price, exit_price=price,
                entry_ts=lot.entry_ts, exit_ts=ts or time.time(), entry_fee=entry_fee_alloc,
                exit_fee=seg_fee, realized_pnl=seg_realized,
                realized_pnl_pct=quantize(seg_realized / seg_cost * 100, Decimal("0.0001")) if seg_cost > 0 else Decimal(0),
                entry_reasons=lot.entry_reasons, exit_reasons=list(reasons), strategy=lot.strategy,
                synthetic=self.synthetic,
            )
            repository.save_trade(trade)
            lot.qty -= take
            lot.entry_fee -= entry_fee_alloc
            remaining -= take
            if lot.qty <= 0:
                lots.pop(0)
        if not lots:
            self.lots.pop(symbol, None)
        realized_delta = quantize_crypto(realized_delta)
        self.realized_pnl_usdt = quantize_crypto(self.realized_pnl_usdt + realized_delta)
        self.marks[symbol] = price
        repository.save_ledger(LedgerEntry(account=ACCOUNT_CASH, kind="sell", amount=proceeds - fee,
                                           balance_after=self.cash_usdt, ref_order_id=order_id,
                                           synthetic=self.synthetic, note=f"sell {qty} {symbol} @ {price}"))
        if fee > 0:
            repository.save_ledger(LedgerEntry(account=ACCOUNT_FEES, kind="fee", amount=-fee,
                                               balance_after=self.fees_paid_usdt, ref_order_id=order_id,
                                               synthetic=self.synthetic, note="taker fee (quote currency)"))
        repository.save_ledger(LedgerEntry(account=ACCOUNT_REALIZED_PNL, kind="realized_pnl",
                                           amount=realized_delta, balance_after=self.realized_pnl_usdt,
                                           ref_order_id=order_id, synthetic=self.synthetic))
        self.persist()
        await self.emit(EventType.FEE_CHARGED, f"fee {money_str(fee)} USDT on sell", symbol=symbol,
                        data={"fee": money_str(fee), "order_id": order_id})
        await self.emit(EventType.POSITION_CLOSED if self.position_qty(symbol) <= 0 else EventType.CAPITAL_UPDATE,
                        f"realized delta {money_str(realized_delta)} USDT", symbol=symbol,
                        data={"realized_delta": money_str(realized_delta)})
        await self.emit(EventType.CAPITAL_UPDATE, f"cash={money_str(self.cash_usdt)} USDT",
                        data={"cash_usdt": money_str(self.cash_usdt)})
        return realized_delta

    # ---- kill switch ----------------------------------------------------
    async def engage_kill_switch(self, reason: str, agent: str = AGENT_ID) -> None:
        self.kill_switch = True
        self.kill_switch_reason = reason
        self.persist()
        ev = EventType.EMERGENCY_STOP
        await self.emit(ev, f"KILL SWITCH ENGAGED: {reason}", severity=Severity.CRITICAL,
                        data={"reason": reason, "triggered_by": agent})

    async def release_kill_switch(self, agent: str = "admin") -> None:
        self.kill_switch = False
        self.kill_switch_reason = None
        self.persist()
        await self.emit(EventType.EMERGENCY_RESUMED, "kill switch released", severity=Severity.WARNING,
                        data={"released_by": agent})
