"""AG-01 — Market Scanner.

Collects quotes, candles, volume, market data. Validates sanity + freshness.
Detects stale data. Handles controlled reconnection. NEVER fabricates prices;
on source failure it reports the failure and marks data unavailable.
"""

from __future__ import annotations

import time

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.exchanges.base import ExchangeAdapter
from backend.exchanges.binance import ExchangeError
from backend.models import AgentState, Candle, EventType, OrderBook, Quote, Severity, SymbolInfo

AGENT_ID = "AG-01"


class MarketScanner(BaseAgent):
    id = AGENT_ID
    name = "Market Scanner"
    role = "Recopilar cotizaciones, velas, volumen y datos del mercado; detectar datos desactualizados; reconectar."

    def __init__(self, bus: EventBus | None, adapter: ExchangeAdapter,
                 stale_quote_max_age_s: float = 30.0, source_name: str = "binance"):
        super().__init__(bus)
        self.adapter = adapter
        self.stale_quote_max_age_s = stale_quote_max_age_s
        self.source_name = source_name
        self.last_quote_ts: dict[str, float] = {}
        self.consecutive_failures = 0
        self.last_error: str | None = None
        self.healthy = True

    async def get_quote(self, symbol: str) -> Quote | None:
        await self.set_state(AgentState.ANALYZING, f"fetching {symbol}")
        try:
            q = await self.adapter.get_quote(symbol)
            self.consecutive_failures = 0
            self.last_error = None
            self.healthy = True
            self.last_quote_ts[symbol] = q.timestamp
            await self.set_state(AgentState.COMPLETED, "quote received")
            await self.emit(EventType.QUOTE_RECEIVED, f"bid={q.bid} ask={q.ask} spread={q.spread_pct:.4f}%",
                            symbol=symbol, data=q.model_dump(mode="json"))
            self.set_metric("last_quote_age_s", 0.0)
            return q
        except ExchangeError as e:
            return await self._fail(symbol, str(e))
        except Exception as e:  # defensive
            return await self._fail(symbol, f"unexpected: {e!r}")

    async def _fail(self, symbol: str, err: str) -> None:
        self.consecutive_failures += 1
        self.last_error = err
        self.healthy = False
        await self.set_state(AgentState.ERROR, err)
        await self.emit(EventType.DATA_SOURCE_FAILED, f"market data source failed for {symbol}: {err}",
                        severity=Severity.ERROR, symbol=symbol, data={"error": err, "failures": self.consecutive_failures})
        if self.consecutive_failures in (1, 3, 10):
            await self.emit(EventType.RECONNECT, f"scheduling controlled reconnect attempt #{self.consecutive_failures}",
                            severity=Severity.WARNING, symbol=symbol)
        return None

    async def get_candles(self, symbol: str, interval: str, limit: int) -> list[Candle]:
        try:
            candles = await self.adapter.get_candles(symbol, interval, limit)
            await self.emit(EventType.CANDLE_UPDATE, f"{len(candles)} candles {interval}", symbol=symbol,
                            data={"count": len(candles), "interval": interval})
            return candles
        except Exception as e:
            await self.emit(EventType.DATA_SOURCE_FAILED, f"candles failed {symbol}: {e}",
                            severity=Severity.ERROR, symbol=symbol)
            return []

    async def get_order_book(self, symbol: str, limit: int = 20) -> OrderBook | None:
        try:
            return await self.adapter.get_order_book(symbol, limit)
        except Exception as e:
            await self.emit(EventType.DATA_SOURCE_FAILED, f"order book failed {symbol}: {e}",
                            severity=Severity.WARNING, symbol=symbol)
            return None

    async def get_symbol_info(self, symbol: str) -> SymbolInfo | None:
        try:
            return await self.adapter.get_symbol_info(symbol)
        except Exception as e:
            await self.emit(EventType.DATA_SOURCE_FAILED, f"symbol info failed {symbol}: {e}",
                            severity=Severity.WARNING, symbol=symbol)
            return None

    def quote_age_s(self, symbol: str, now: float | None = None) -> float | None:
        ts = self.last_quote_ts.get(symbol)
        if ts is None:
            return None
        return max(0.0, (now or time.time()) - ts)

    async def check_freshness(self, symbol: str, quote: Quote | None, now: float | None = None) -> bool:
        now = now or time.time()
        if quote is None:
            return False
        age = quote.age_s(now)
        if age > self.stale_quote_max_age_s:
            await self.emit(EventType.DATA_STALE, f"stale quote age {age:.1f}s > {self.stale_quote_max_age_s}s",
                            severity=Severity.WARNING, symbol=symbol, data={"age_s": age})
            return False
        return True
