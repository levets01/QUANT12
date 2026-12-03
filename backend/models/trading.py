"""Trading contracts. Money is Decimal; serialized as string."""

from __future__ import annotations

import time
import uuid
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field, field_serializer

_MONEY_FIELDS = (
    "price", "qty", "quantity", "notional", "fee", "fee_usdt", "filled_qty", "remaining_qty",
    "avg_fill_price", "requested_qty", "requested_price", "stop_loss", "take_profit",
    "entry_price", "exit_price", "realized_pnl", "unrealized_pnl", "amount", "balance_after",
    "cash_usdt", "reserved_usdt", "positions_value_usdt", "equity_usdt", "equity_cop",
    "total_value_cop", "available_cop", "realized_pnl_usdt", "unrealized_pnl_usdt",
    "fees_paid_usdt", "rate", "amount_in", "amount_out", "estimated_cost",
    "exposure_usdt", "free_usdt", "mark_price",
)


def _ser_money(v):
    if v is None:
        return None
    if isinstance(v, Decimal):
        return format(v, "f")
    return str(v)


class SignalSide(str, Enum):
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"
    NO_TRADE = "no_trade"


class Signal(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ts: float = Field(default_factory=time.time)
    symbol: str
    side: SignalSide
    strategy: str
    confidence: float = 0.0              # [0,1]; not a probability claim, a self-rating
    reasons: list[str] = Field(default_factory=list)
    indicators: dict = Field(default_factory=dict)
    suggested_qty: Decimal | None = None
    suggested_notional_usdt: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    agent: str = "AG-10"

    @field_serializer("suggested_qty", "suggested_notional_usdt", "stop_loss", "take_profit")
    def _ser(self, v):
        return _ser_money(v)


class RiskVerdict(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    BLOCKED = "blocked"                  # systemic block (kill switch, stale data, ...)


class RiskDecision(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ts: float = Field(default_factory=time.time)
    symbol: str | None = None
    verdict: RiskVerdict
    reasons: list[str] = Field(default_factory=list)       # empty when approved
    checks_passed: list[str] = Field(default_factory=list)
    signal_id: str | None = None
    order_request_id: str | None = None
    approved_notional_usdt: Decimal | None = None
    agent: str = "AG-09"
    # non-forgeable in-process capability: only AG-09 creates approvals
    approval_token: str | None = None

    @field_serializer("approved_notional_usdt")
    def _ser(self, v):
        return _ser_money(v)


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(str, Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    DUPLICATE_BLOCKED = "duplicate_blocked"


class OrderRequest(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    client_order_id: str = Field(default_factory=lambda: "q12-" + uuid.uuid4().hex)  # idempotency key
    ts: float = Field(default_factory=time.time)
    symbol: str
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    qty: Decimal | None = None
    notional_usdt: Decimal | None = None
    limit_price: Decimal | None = None
    signal_id: str | None = None
    risk_decision_id: str | None = None
    approval_token: str | None = None
    strategy: str | None = None
    synthetic: bool = False              # paper order; ALWAYS true in this phase
    entry_reasons: list[str] = Field(default_factory=list)
    synthetic_note: str | None = None

    @field_serializer("qty", "notional_usdt", "limit_price")
    def _ser(self, v):
        return _ser_money(v)


class Fill(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ts: float = Field(default_factory=time.time)
    order_id: str
    symbol: str
    side: OrderSide
    qty: Decimal
    price: Decimal
    notional: Decimal
    fee: Decimal
    fee_currency: str = "USDT"
    slippage_bps: Decimal = Decimal(0)
    latency_ms: float = 0.0
    liquidity_source: str = "top_of_book+model"
    synthetic: bool = True               # simulated fill; never a real exchange fill

    @field_serializer("qty", "price", "notional", "fee", "slippage_bps")
    def _ser(self, v):
        return _ser_money(v)


class Order(BaseModel):
    id: str
    client_order_id: str
    ts_submitted: float
    symbol: str
    side: OrderSide
    order_type: OrderType
    requested_qty: Decimal
    requested_notional_usdt: Decimal | None = None
    limit_price: Decimal | None = None
    status: OrderStatus
    filled_qty: Decimal = Decimal(0)
    remaining_qty: Decimal = Decimal(0)
    avg_fill_price: Decimal | None = None
    fee_total: Decimal = Decimal(0)
    reject_reason: str | None = None
    signal_id: str | None = None
    risk_decision_id: str | None = None
    strategy: str | None = None
    synthetic: bool = True
    entry_reasons: list[str] = Field(default_factory=list)

    @field_serializer(
        "requested_qty", "requested_notional_usdt", "limit_price", "filled_qty",
        "remaining_qty", "avg_fill_price", "fee_total",
    )
    def _ser(self, v):
        return _ser_money(v)


class Trade(BaseModel):
    """A round-trip: entry + exit of a simulated position."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    symbol: str
    side: OrderSide                      # side of entry
    qty: Decimal
    entry_price: Decimal
    exit_price: Decimal
    entry_ts: float
    exit_ts: float
    entry_fee: Decimal
    exit_fee: Decimal
    realized_pnl: Decimal                # net of fees
    realized_pnl_pct: Decimal
    entry_reasons: list[str] = Field(default_factory=list)
    exit_reasons: list[str] = Field(default_factory=list)
    strategy: str | None = None
    synthetic: bool = True

    @field_serializer(
        "qty", "entry_price", "exit_price", "entry_fee", "exit_fee",
        "realized_pnl", "realized_pnl_pct",
    )
    def _ser(self, v):
        return _ser_money(v)


class FxRate(BaseModel):
    """Verifiable FX rate with provenance. Never assume USDT == USD or implicit COP value."""
    base: str
    quote: str
    rate: Decimal                        # 1 base = rate quote
    fetched_at: float
    source: str                          # provider name
    source_url: str | None = None
    source_timestamp: float | None = None
    estimated_cost_bps: Decimal = Decimal(0)
    synthetic: bool = False

    @field_serializer("rate", "estimated_cost_bps")
    def _ser(self, v):
        return _ser_money(v)


class Position(BaseModel):
    symbol: str
    qty: Decimal                         # base asset qty held
    avg_entry_price: Decimal
    opened_ts: float
    entry_fee_total: Decimal = Decimal(0)
    mark_price: Decimal | None = None
    strategy: str | None = None
    entry_reasons: list[str] = Field(default_factory=list)
    entry_order_id: str | None = None

    @field_serializer("qty", "avg_entry_price", "entry_fee_total", "mark_price")
    def _ser(self, v):
        return _ser_money(v)

    @property
    def notional(self) -> Decimal:
        px = self.mark_price if self.mark_price is not None else self.avg_entry_price
        return self.qty * px


class PortfolioSnapshot(BaseModel):
    ts: float = Field(default_factory=time.time)
    cash_usdt: Decimal
    reserved_usdt: Decimal = Decimal(0)
    positions_value_usdt: Decimal = Decimal(0)
    equity_usdt: Decimal
    realized_pnl_usdt: Decimal = Decimal(0)
    unrealized_pnl_usdt: Decimal = Decimal(0)
    fees_paid_usdt: Decimal = Decimal(0)
    exposure_usdt: Decimal = Decimal(0)
    usdt_cop_rate: Decimal | None = None
    equity_cop: Decimal | None = None
    total_value_cop: Decimal | None = None
    fx_source: str | None = None
    fx_ts: float | None = None
    initial_capital_cop: Decimal | None = None
    initial_capital_usdt: Decimal | None = None
    daily_pnl_usdt: Decimal = Decimal(0)
    open_positions: int = 0
    peak_equity_usdt: Decimal | None = None
    drawdown_pct: Decimal = Decimal(0)

    @field_serializer(
        "cash_usdt", "reserved_usdt", "positions_value_usdt", "equity_usdt",
        "realized_pnl_usdt", "unrealized_pnl_usdt", "fees_paid_usdt", "exposure_usdt",
        "usdt_cop_rate", "equity_cop", "total_value_cop", "initial_capital_cop", "initial_capital_usdt",
        "daily_pnl_usdt", "peak_equity_usdt", "drawdown_pct",
    )
    def _ser(self, v):
        return _ser_money(v)


class LedgerEntry(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ts: float = Field(default_factory=time.time)
    account: str                         # CASH / RESERVED / FEES / REALIZED_PNL / POSITIONS / FX_CONVERSION
    kind: str                            # e.g. initial_conversion, fee, buy, sell, reserve, release, pnl
    amount: Decimal                      # signed; positive = inflow to account
    currency: str = "USDT"
    balance_after: Decimal | None = None
    ref_order_id: str | None = None
    note: str = ""
    synthetic: bool = True

    @field_serializer("amount", "balance_after")
    def _ser(self, v):
        return _ser_money(v)
