"""SQLAlchemy ORM models. Money stored as exact decimal strings."""

from __future__ import annotations

from sqlalchemy import Float, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class KV(Base):
    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class MarketQuote(Base):
    __tablename__ = "market_quotes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[float] = mapped_column(Float, index=True)
    received_at: Mapped[float] = mapped_column(Float)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    bid: Mapped[str] = mapped_column(String(64))
    ask: Mapped[str] = mapped_column(String(64))
    bid_qty: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ask_qty: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(64))
    synthetic: Mapped[int] = mapped_column(Integer, default=0)


class CandleRow(Base):
    __tablename__ = "candles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    interval: Mapped[str] = mapped_column(String(16))
    open_time: Mapped[float] = mapped_column(Float, index=True)
    close_time: Mapped[float] = mapped_column(Float)
    open: Mapped[str] = mapped_column(String(64))
    high: Mapped[str] = mapped_column(String(64))
    low: Mapped[str] = mapped_column(String(64))
    close: Mapped[str] = mapped_column(String(64))
    volume: Mapped[str] = mapped_column(String(64))
    quote_volume: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(64))
    synthetic: Mapped[int] = mapped_column(Integer, default=0)


class EventRow(Base):
    __tablename__ = "events"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ts: Mapped[float] = mapped_column(Float, index=True)
    type: Mapped[str] = mapped_column(String(64), index=True)
    agent: Mapped[str] = mapped_column(String(16), index=True)
    severity: Mapped[str] = mapped_column(String(16), index=True)
    message: Mapped[str] = mapped_column(Text)
    symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    data_json: Mapped[str] = mapped_column(Text, default="{}")
    correlation_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class FxRateRow(Base):
    __tablename__ = "fx_rates"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    base: Mapped[str] = mapped_column(String(8))
    quote: Mapped[str] = mapped_column(String(8))
    rate: Mapped[str] = mapped_column(String(64))
    fetched_at: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(128))
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_timestamp: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_cost_bps: Mapped[str] = mapped_column(String(64), default="0")
    synthetic: Mapped[int] = mapped_column(Integer, default=0)


class Account(Base):
    __tablename__ = "account"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    cash_usdt: Mapped[str] = mapped_column(String(64))
    reserved_usdt: Mapped[str] = mapped_column(String(64), default="0")
    realized_pnl_usdt: Mapped[str] = mapped_column(String(64), default="0")
    fees_paid_usdt: Mapped[str] = mapped_column(String(64), default="0")
    initial_capital_cop: Mapped[str] = mapped_column(String(64))
    initial_capital_usdt: Mapped[str] = mapped_column(String(64))
    fx_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    fx_rate: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fx_ts: Mapped[float | None] = mapped_column(Float, nullable=True)
    kill_switch: Mapped[int] = mapped_column(Integer, default=0)
    kill_switch_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reinvest: Mapped[int] = mapped_column(Integer, default=1)
    day_start_equity_usdt: Mapped[str | None] = mapped_column(String(64), nullable=True)
    day_start_ts: Mapped[float | None] = mapped_column(Float, nullable=True)
    peak_equity_usdt: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_ts: Mapped[float] = mapped_column(Float)
    updated_ts: Mapped[float] = mapped_column(Float)


class PositionRow(Base):
    __tablename__ = "positions"
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    qty: Mapped[str] = mapped_column(String(64))
    avg_entry_price: Mapped[str] = mapped_column(String(64))
    opened_ts: Mapped[float] = mapped_column(Float)
    entry_fee_total: Mapped[str] = mapped_column(String(64), default="0")
    mark_price: Mapped[str | None] = mapped_column(String(64), nullable=True)
    strategy: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entry_reasons_json: Mapped[str] = mapped_column(Text, default="[]")
    entry_order_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class LedgerRow(Base):
    __tablename__ = "ledger_entries"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ts: Mapped[float] = mapped_column(Float, index=True)
    account: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(32))
    amount: Mapped[str] = mapped_column(String(64))
    currency: Mapped[str] = mapped_column(String(8), default="USDT")
    balance_after: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ref_order_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    synthetic: Mapped[int] = mapped_column(Integer, default=1)


class OrderRow(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    client_order_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    ts_submitted: Mapped[float] = mapped_column(Float)
    symbol: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(8))
    order_type: Mapped[str] = mapped_column(String(16))
    requested_qty: Mapped[str] = mapped_column(String(64))
    requested_notional_usdt: Mapped[str | None] = mapped_column(String(64), nullable=True)
    limit_price: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(24))
    filled_qty: Mapped[str] = mapped_column(String(64), default="0")
    remaining_qty: Mapped[str] = mapped_column(String(64), default="0")
    avg_fill_price: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fee_total: Mapped[str] = mapped_column(String(64), default="0")
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    signal_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    risk_decision_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    strategy: Mapped[str | None] = mapped_column(String(64), nullable=True)
    synthetic: Mapped[int] = mapped_column(Integer, default=1)
    entry_reasons_json: Mapped[str] = mapped_column(Text, default="[]")


class FillRow(Base):
    __tablename__ = "fills"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ts: Mapped[float] = mapped_column(Float, index=True)
    order_id: Mapped[str] = mapped_column(String(32), index=True)
    symbol: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(8))
    qty: Mapped[str] = mapped_column(String(64))
    price: Mapped[str] = mapped_column(String(64))
    notional: Mapped[str] = mapped_column(String(64))
    fee: Mapped[str] = mapped_column(String(64))
    fee_currency: Mapped[str] = mapped_column(String(8), default="USDT")
    slippage_bps: Mapped[str] = mapped_column(String(64), default="0")
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    synthetic: Mapped[int] = mapped_column(Integer, default=1)


class TradeRow(Base):
    __tablename__ = "trades"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(8))
    qty: Mapped[str] = mapped_column(String(64))
    entry_price: Mapped[str] = mapped_column(String(64))
    exit_price: Mapped[str] = mapped_column(String(64))
    entry_ts: Mapped[float] = mapped_column(Float)
    exit_ts: Mapped[float] = mapped_column(Float)
    entry_fee: Mapped[str] = mapped_column(String(64))
    exit_fee: Mapped[str] = mapped_column(String(64))
    realized_pnl: Mapped[str] = mapped_column(String(64))
    realized_pnl_pct: Mapped[str] = mapped_column(String(64))
    entry_reasons_json: Mapped[str] = mapped_column(Text, default="[]")
    exit_reasons_json: Mapped[str] = mapped_column(Text, default="[]")
    strategy: Mapped[str | None] = mapped_column(String(64), nullable=True)
    synthetic: Mapped[int] = mapped_column(Integer, default=1)


class AgentDecisionRow(Base):
    __tablename__ = "agent_decisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[float] = mapped_column(Float, index=True)
    agent: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detail_json: Mapped[str] = mapped_column(Text, default="{}")
    reasons_json: Mapped[str] = mapped_column(Text, default="[]")


class EquitySnapshotRow(Base):
    __tablename__ = "equity_snapshots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[float] = mapped_column(Float, index=True)
    equity_usdt: Mapped[str] = mapped_column(String(64))
    cash_usdt: Mapped[str] = mapped_column(String(64))
    positions_value_usdt: Mapped[str] = mapped_column(String(64))
    equity_cop: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ExperimentRow(Base):
    __tablename__ = "experiments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ts: Mapped[float] = mapped_column(Float)
    name: Mapped[str] = mapped_column(String(128))
    version: Mapped[str] = mapped_column(String(32))
    params_json: Mapped[str] = mapped_column(Text)
    data_json: Mapped[str] = mapped_column(Text)
    results_json: Mapped[str] = mapped_column(Text)
    synthetic_data: Mapped[int] = mapped_column(Integer, default=0)
