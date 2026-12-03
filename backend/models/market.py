"""Market data contracts. All prices are strings (exact decimal) in serialization."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field, field_serializer


def _dec(v) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v))


class Quote(BaseModel):
    symbol: str
    bid: Decimal
    ask: Decimal
    bid_qty: Decimal | None = None
    ask_qty: Decimal | None = None
    timestamp: float                         # epoch seconds of exchange data
    received_at: float                       # epoch seconds when we received it
    source: str                              # e.g. "binance:bookTicker" / "binance:ws"
    synthetic: bool = False                  # True only in isolated tests

    @field_serializer("bid", "ask", "bid_qty", "ask_qty")
    def _ser(self, v):
        return None if v is None else format(v, "f")

    @property
    def spread(self) -> Decimal:
        return self.ask - self.bid

    @property
    def spread_pct(self) -> Decimal:
        mid = self.mid
        if mid == 0:
            return Decimal(0)
        return (self.ask - self.bid) / mid * 100

    @property
    def mid(self) -> Decimal:
        return (self.bid + self.ask) / 2

    def age_s(self, now: float) -> float:
        return max(0.0, now - self.timestamp)


class Candle(BaseModel):
    symbol: str
    interval: str
    open_time: float                         # epoch seconds
    close_time: float
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    quote_volume: Decimal | None = None
    trades: int | None = None
    closed: bool = True
    source: str = "binance:klines"
    synthetic: bool = False

    @field_serializer("open", "high", "low", "close", "volume", "quote_volume")
    def _ser(self, v):
        return None if v is None else format(v, "f")


class OrderBookLevel(BaseModel):
    price: Decimal
    quantity: Decimal

    @field_serializer("price", "quantity")
    def _ser(self, v):
        return format(v, "f")


class OrderBook(BaseModel):
    symbol: str
    bids: list[OrderBookLevel] = Field(default_factory=list)
    asks: list[OrderBookLevel] = Field(default_factory=list)
    timestamp: float
    source: str = "binance:depth"
    synthetic: bool = False


class SymbolInfo(BaseModel):
    """Exchange market constraints (LOT_SIZE / PRICE_FILTER / NOTIONAL)."""

    symbol: str
    base_asset: str
    quote_asset: str
    status: str = "TRADING"
    min_qty: Decimal = Decimal("0")
    max_qty: Decimal | None = None
    step_size: Decimal = Decimal("0")
    tick_size: Decimal = Decimal("0")
    min_notional: Decimal = Decimal("0")
    source: str = "binance:exchangeInfo"

    @field_serializer("min_qty", "max_qty", "step_size", "tick_size", "min_notional")
    def _ser(self, v):
        return None if v is None else format(v, "f")
