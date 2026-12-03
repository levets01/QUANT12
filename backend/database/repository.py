"""Persistence helpers. All writes are transactional."""

from __future__ import annotations

import json
import time

from sqlalchemy import desc, select

from backend.database.engine import get_session
from backend.database.models import (
    Account, AgentDecisionRow, CandleRow, EventRow, EquitySnapshotRow, FillRow,
    FxRateRow, KV, LedgerRow, MarketQuote, OrderRow, PositionRow, TradeRow,
)
from backend.models import Event


def kv_get(key: str, default: str | None = None) -> str | None:
    with get_session() as s:
        row = s.get(KV, key)
        return row.value if row else default


def kv_set(key: str, value: str) -> None:
    with get_session() as s:
        row = s.get(KV, key)
        if row:
            row.value = value
        else:
            s.add(KV(key=key, value=value))
        s.commit()


def save_quote(q) -> None:
    with get_session() as s:
        s.add(MarketQuote(
            ts=q.timestamp, received_at=q.received_at, symbol=q.symbol,
            bid=str(q.bid), ask=str(q.ask),
            bid_qty=None if q.bid_qty is None else str(q.bid_qty),
            ask_qty=None if q.ask_qty is None else str(q.ask_qty),
            source=q.source, synthetic=1 if q.synthetic else 0,
        ))
        s.commit()


def save_candles(candles) -> None:
    if not candles:
        return
    with get_session() as s:
        for c in candles:
            existing = s.execute(
                select(CandleRow).where(
                    CandleRow.symbol == c.symbol, CandleRow.interval == c.interval,
                    CandleRow.open_time == c.open_time,
                )
            ).scalar_one_or_none()
            if existing:
                existing.high = str(c.high); existing.low = str(c.low); existing.close = str(c.close)
                existing.volume = str(c.volume)
                existing.quote_volume = None if c.quote_volume is None else str(c.quote_volume)
                existing.close_time = c.close_time
                continue
            s.add(CandleRow(
                symbol=c.symbol, interval=c.interval, open_time=c.open_time, close_time=c.close_time,
                open=str(c.open), high=str(c.high), low=str(c.low), close=str(c.close),
                volume=str(c.volume),
                quote_volume=None if c.quote_volume is None else str(c.quote_volume),
                source=c.source, synthetic=1 if c.synthetic else 0,
            ))
        s.commit()


def load_candles(symbol: str, interval: str, limit: int = 500) -> list[CandleRow]:
    with get_session() as s:
        rows = s.execute(
            select(CandleRow).where(CandleRow.symbol == symbol, CandleRow.interval == interval)
            .order_by(desc(CandleRow.open_time)).limit(limit)
        ).scalars().all()
    return sorted(rows, key=lambda r: r.open_time)


def save_event(ev: Event) -> None:
    with get_session() as s:
        if s.get(EventRow, ev.id):
            return
        s.add(EventRow(
            id=ev.id, ts=ev.ts, type=ev.type.value, agent=ev.agent, severity=ev.severity.value,
            message=ev.message, symbol=ev.symbol,
            data_json=json.dumps(ev.data, default=str), correlation_id=ev.correlation_id,
        ))
        s.commit()


def query_events(agent=None, severity=None, event_type=None, since_ts=None, until_ts=None, limit=200) -> list[EventRow]:
    with get_session() as s:
        stmt = select(EventRow).order_by(desc(EventRow.ts)).limit(limit)
        if agent:
            stmt = stmt.where(EventRow.agent == agent)
        if severity:
            stmt = stmt.where(EventRow.severity == severity)
        if event_type:
            stmt = stmt.where(EventRow.type == event_type)
        if since_ts is not None:
            stmt = stmt.where(EventRow.ts >= since_ts)
        if until_ts is not None:
            stmt = stmt.where(EventRow.ts <= until_ts)
        rows = s.execute(stmt).scalars().all()
    return list(reversed(rows))


def save_fx_rate(r) -> None:
    with get_session() as s:
        s.add(FxRateRow(
            base=r.base, quote=r.quote, rate=str(r.rate), fetched_at=r.fetched_at,
            source=r.source, source_url=r.source_url, source_timestamp=r.source_timestamp,
            estimated_cost_bps=str(r.estimated_cost_bps), synthetic=1 if r.synthetic else 0,
        ))
        s.commit()


def latest_fx_rate(base: str, quote: str) -> FxRateRow | None:
    with get_session() as s:
        return s.execute(
            select(FxRateRow).where(FxRateRow.base == base, FxRateRow.quote == quote)
            .order_by(desc(FxRateRow.fetched_at)).limit(1)
        ).scalar_one_or_none()


def save_ledger(entry) -> None:
    with get_session() as s:
        s.add(LedgerRow(
            id=entry.id, ts=entry.ts, account=entry.account, kind=entry.kind,
            amount=str(entry.amount), currency=entry.currency,
            balance_after=None if entry.balance_after is None else str(entry.balance_after),
            ref_order_id=entry.ref_order_id, note=entry.note, synthetic=1 if entry.synthetic else 0,
        ))
        s.commit()


def list_ledger(limit: int = 500) -> list[LedgerRow]:
    with get_session() as s:
        rows = s.execute(select(LedgerRow).order_by(desc(LedgerRow.ts)).limit(limit)).scalars().all()
    return list(reversed(rows))


def save_order(o) -> None:
    with get_session() as s:
        row = s.get(OrderRow, o.id)
        payload = dict(
            client_order_id=o.client_order_id, ts_submitted=o.ts_submitted, symbol=o.symbol,
            side=o.side.value, order_type=o.order_type.value, requested_qty=str(o.requested_qty),
            requested_notional_usdt=None if o.requested_notional_usdt is None else str(o.requested_notional_usdt),
            limit_price=None if o.limit_price is None else str(o.limit_price), status=o.status.value,
            filled_qty=str(o.filled_qty), remaining_qty=str(o.remaining_qty),
            avg_fill_price=None if o.avg_fill_price is None else str(o.avg_fill_price),
            fee_total=str(o.fee_total), reject_reason=o.reject_reason, signal_id=o.signal_id,
            risk_decision_id=o.risk_decision_id, strategy=o.strategy, synthetic=1 if o.synthetic else 0,
            entry_reasons_json=json.dumps(o.entry_reasons),
        )
        if row:
            for k, v in payload.items():
                setattr(row, k, v)
        else:
            s.add(OrderRow(id=o.id, **payload))
        s.commit()


def order_by_client_id(client_order_id: str) -> OrderRow | None:
    with get_session() as s:
        return s.execute(select(OrderRow).where(OrderRow.client_order_id == client_order_id)).scalar_one_or_none()


def list_orders(limit: int = 500) -> list[OrderRow]:
    with get_session() as s:
        rows = s.execute(select(OrderRow).order_by(desc(OrderRow.ts_submitted)).limit(limit)).scalars().all()
    return list(reversed(rows))


def save_fill(f) -> None:
    with get_session() as s:
        s.add(FillRow(
            id=f.id, ts=f.ts, order_id=f.order_id, symbol=f.symbol, side=f.side.value,
            qty=str(f.qty), price=str(f.price), notional=str(f.notional), fee=str(f.fee),
            fee_currency=f.fee_currency, slippage_bps=str(f.slippage_bps), latency_ms=f.latency_ms,
            synthetic=1 if f.synthetic else 0,
        ))
        s.commit()


def list_fills(limit: int = 500) -> list[FillRow]:
    with get_session() as s:
        rows = s.execute(select(FillRow).order_by(desc(FillRow.ts)).limit(limit)).scalars().all()
    return list(reversed(rows))


def save_trade(t) -> None:
    with get_session() as s:
        s.add(TradeRow(
            id=t.id, symbol=t.symbol, side=t.side.value, qty=str(t.qty),
            entry_price=str(t.entry_price), exit_price=str(t.exit_price),
            entry_ts=t.entry_ts, exit_ts=t.exit_ts, entry_fee=str(t.entry_fee), exit_fee=str(t.exit_fee),
            realized_pnl=str(t.realized_pnl), realized_pnl_pct=str(t.realized_pnl_pct),
            entry_reasons_json=json.dumps(t.entry_reasons), exit_reasons_json=json.dumps(t.exit_reasons),
            strategy=t.strategy, synthetic=1 if t.synthetic else 0,
        ))
        s.commit()


def list_trades(limit: int = 1000) -> list[TradeRow]:
    with get_session() as s:
        rows = s.execute(select(TradeRow).order_by(desc(TradeRow.exit_ts)).limit(limit)).scalars().all()
    return list(reversed(rows))


def save_agent_decision(agent: str, kind: str, symbol, detail: dict, reasons: list[str], ts: float | None = None) -> None:
    with get_session() as s:
        s.add(AgentDecisionRow(
            ts=ts or time.time(), agent=agent, kind=kind, symbol=symbol,
            detail_json=json.dumps(detail, default=str), reasons_json=json.dumps(reasons),
        ))
        s.commit()


def save_equity_snapshot(equity_usdt: str, cash_usdt: str, positions_value_usdt: str, equity_cop: str | None, ts: float | None = None) -> None:
    with get_session() as s:
        s.add(EquitySnapshotRow(
            ts=ts or time.time(), equity_usdt=equity_usdt, cash_usdt=cash_usdt,
            positions_value_usdt=positions_value_usdt, equity_cop=equity_cop,
        ))
        s.commit()


def list_equity_snapshots(limit: int = 1000) -> list[EquitySnapshotRow]:
    with get_session() as s:
        rows = s.execute(select(EquitySnapshotRow).order_by(EquitySnapshotRow.ts).limit(limit)).scalars().all()
    return list(rows)


def save_experiment(row: ExperimentRow) -> None:
    with get_session() as s:
        s.add(row)
        s.commit()


# ---- account + positions -------------------------------------------------
def get_account() -> Account | None:
    with get_session() as s:
        acc = s.get(Account, 1)
        if acc:
            s.expunge(acc)
        return acc


def upsert_account(acc: Account) -> None:
    with get_session() as s:
        db_acc = s.get(Account, 1)
        if db_acc is None:
            s.add(acc)
        else:
            for k in (
                "cash_usdt", "reserved_usdt", "realized_pnl_usdt", "fees_paid_usdt",
                "initial_capital_cop", "initial_capital_usdt", "fx_source", "fx_rate", "fx_ts",
                "kill_switch", "kill_switch_reason", "reinvest", "day_start_equity_usdt",
                "day_start_ts", "peak_equity_usdt", "updated_ts",
            ):
                setattr(db_acc, k, getattr(acc, k))
        s.commit()


def get_positions() -> list[PositionRow]:
    with get_session() as s:
        rows = s.execute(select(PositionRow)).scalars().all()
        for r in rows:
            s.expunge(r)
        return list(rows)


def replace_positions(positions: list[dict]) -> None:
    with get_session() as s:
        s.query(PositionRow).delete()
        for p in positions:
            s.add(PositionRow(**p))
        s.commit()
