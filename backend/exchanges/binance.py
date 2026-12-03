"""Binance public market data adapter (no credentials, no order placement).

Verified endpoints (2026-12-03, live check):
  GET /api/v3/ticker/bookTicker   -> bidPrice/askPrice/bidQty/askQty strings
  GET /api/v3/ticker/price        -> price string
  GET /api/v3/klines              -> array kline arrays
  GET /api/v3/depth               -> bids/asks string pairs
  GET /api/v3/exchangeInfo        -> symbols + filters (PRICE_FILTER/LOT_SIZE/NOTIONAL)
  WS  wss://stream.binance.com:9443/stream?streams=...  (bookTicker + kline; reconnect w/ backoff)

Anything failing validation raises ExchangeError. No synthetic prices are ever produced here.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from decimal import Decimal
from typing import AsyncIterator

import httpx

from backend.exchanges.base import ExchangeAdapter
from backend.exchanges.rate_limiter import AsyncRateLimiter
from backend.models import Candle, OrderBook, OrderBookLevel, Quote, SymbolInfo

logger = logging.getLogger("quant12.binance")


class ExchangeError(Exception):
    pass


def _d(v) -> Decimal:
    return Decimal(str(v))


class BinanceAdapter(ExchangeAdapter):
    name = "binance"

    def __init__(
        self,
        rest_base: str = "https://api.binance.com",
        ws_base: str = "wss://stream.binance.com:9443",
        timeout_s: float = 10.0,
        max_retries: int = 3,
        retry_backoff_s: float = 1.0,
        requests_per_second: float = 5.0,
    ):
        self.rest_base = rest_base.rstrip("/")
        self.ws_base = ws_base.rstrip("/")
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.retry_backoff_s = retry_backoff_s
        self._limiter = AsyncRateLimiter(requests_per_second)
        self._client = httpx.AsyncClient(
            base_url=self.rest_base, timeout=httpx.Timeout(timeout_s),
            headers={"User-Agent": "QUANT-12-paper/0.2"},
        )
        self._symbol_info_cache: dict[str, tuple[float, SymbolInfo]] = {}

    async def close(self) -> None:
        await self._client.aclose()

    async def _get_json(self, path: str, params: dict | None = None):
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            await self._limiter.acquire()
            try:
                resp = await self._client.get(path, params=params)
                if resp.status_code in (418, 429):
                    retry_after = float(resp.headers.get("Retry-After", self.retry_backoff_s))
                    logger.warning("binance rate limited (%s); backing off %.1fs", resp.status_code, retry_after)
                    await asyncio.sleep(min(retry_after, 30.0))
                    continue
                if resp.status_code >= 500:
                    raise ExchangeError(f"binance {resp.status_code} on {path}")
                resp.raise_for_status()
                return resp.json()
            except (httpx.HTTPError, ExchangeError) as e:
                last_exc = e
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_backoff_s * (2 ** attempt))
        raise ExchangeError(f"GET {path} failed after {self.max_retries + 1} attempts: {last_exc}")

    # ---- market data ---------------------------------------------------
    async def get_quote(self, symbol: str) -> Quote:
        symbol = symbol.upper()
        raw = await self._get_json("/api/v3/ticker/bookTicker", {"symbol": symbol})
        try:
            bid = _d(raw["bidPrice"]); ask = _d(raw["askPrice"])
            bid_qty = _d(raw["bidQty"]); ask_qty = _d(raw["askQty"])
        except (KeyError, ValueError, TypeError) as e:
            raise ExchangeError(f"invalid bookTicker payload for {symbol}: {raw!r}") from e
        if not (bid > 0 and ask > 0 and ask >= bid):
            raise ExchangeError(f"non-sane quote for {symbol}: bid={bid} ask={ask}")
        now = time.time()
        # Binance bookTicker has no exchange timestamp; data received now. We record both.
        return Quote(
            symbol=symbol, bid=bid, ask=ask, bid_qty=bid_qty, ask_qty=ask_qty,
            timestamp=now, received_at=now, source=f"{self.name}:bookTicker", synthetic=False,
        )

    async def get_price(self, symbol: str) -> Decimal:
        raw = await self._get_json("/api/v3/ticker/price", {"symbol": symbol.upper()})
        try:
            price = _d(raw["price"])
        except (KeyError, ValueError, TypeError) as e:
            raise ExchangeError(f"invalid ticker/price payload for {symbol}: {raw!r}") from e
        if price <= 0:
            raise ExchangeError(f"non-positive price for {symbol}: {price}")
        return price

    async def get_candles(self, symbol: str, interval: str, limit: int) -> list[Candle]:
        symbol = symbol.upper()
        raw = await self._get_json(
            "/api/v3/klines", {"symbol": symbol, "interval": interval, "limit": min(limit, 1000)},
        )
        if not isinstance(raw, list):
            raise ExchangeError(f"invalid klines payload for {symbol}: {raw!r}")
        candles: list[Candle] = []
        for k in raw:
            try:
                candles.append(Candle(
                    symbol=symbol, interval=interval,
                    open_time=k[0] / 1000.0, open=_d(k[1]), high=_d(k[2]), low=_d(k[3]),
                    close=_d(k[4]), volume=_d(k[5]), close_time=k[6] / 1000.0,
                    quote_volume=_d(k[7]), trades=int(k[8]),
                    closed=True, source=f"{self.name}:klines", synthetic=False,
                ))
            except (ValueError, TypeError, IndexError, KeyError) as e:
                raise ExchangeError(f"invalid kline row for {symbol}: {k!r}") from e
        candles.sort(key=lambda c: c.open_time)
        return candles

    async def get_order_book(self, symbol: str, limit: int = 20) -> OrderBook:
        symbol = symbol.upper()
        raw = await self._get_json("/api/v3/depth", {"symbol": symbol, "limit": limit})
        try:
            bids = [OrderBookLevel(price=_d(p), quantity=_d(q)) for p, q in raw["bids"]]
            asks = [OrderBookLevel(price=_d(p), quantity=_d(q)) for p, q in raw["asks"]]
        except (KeyError, ValueError, TypeError) as e:
            raise ExchangeError(f"invalid depth payload for {symbol}") from e
        return OrderBook(symbol=symbol, bids=bids, asks=asks, timestamp=time.time(),
                         source=f"{self.name}:depth", synthetic=False)

    async def get_symbol_info(self, symbol: str, cache_ttl_s: float = 300.0) -> SymbolInfo:
        symbol = symbol.upper()
        cached = self._symbol_info_cache.get(symbol)
        if cached and time.time() - cached[0] < cache_ttl_s:
            return cached[1]
        raw = await self._get_json("/api/v3/exchangeInfo", {"symbol": symbol})
        try:
            sym = raw["symbols"][0]
            filters = {f["filterType"]: f for f in sym.get("filters", [])}
            price_filter = filters.get("PRICE_FILTER", {})
            lot = filters.get("LOT_SIZE", {})
            notional = filters.get("NOTIONAL", filters.get("MIN_NOTIONAL", {}))
            info = SymbolInfo(
                symbol=sym["symbol"], base_asset=sym["baseAsset"], quote_asset=sym["quoteAsset"],
                status=sym.get("status", "UNKNOWN"),
                min_qty=_d(lot.get("minQty", "0")), max_qty=_d(lot["maxQty"]) if lot.get("maxQty") else None,
                step_size=_d(lot.get("stepSize", "0")), tick_size=_d(price_filter.get("tickSize", "0")),
                min_notional=_d(notional.get("minNotional", "0")), source=f"{self.name}:exchangeInfo",
            )
        except (KeyError, ValueError, TypeError, IndexError) as e:
            raise ExchangeError(f"invalid exchangeInfo payload for {symbol}") from e
        self._symbol_info_cache[symbol] = (time.time(), info)
        return info

    # ---- websocket streams (public; controlled reconnection) -----------
    async def stream_quotes(self, symbols: list[str]) -> AsyncIterator[Quote]:
        import websockets

        streams = "/".join(f"{s.lower()}@bookTicker" for s in symbols)
        url = f"{self.ws_base}/stream?streams={streams}"
        backoff = self.retry_backoff_s
        while True:
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=20, open_timeout=self.timeout_s) as ws:
                    backoff = self.retry_backoff_s
                    logger.info("binance ws quotes connected: %s", streams)
                    async for raw_msg in ws:
                        try:
                            msg = json.loads(raw_msg)
                            data = msg.get("data", msg)
                            bid = _d(data["b"]); ask = _d(data["a"])
                            symbol = data["s"]
                            if not (bid > 0 and ask > 0 and ask >= bid):
                                continue
                            now = time.time()
                            yield Quote(
                                symbol=symbol, bid=bid, ask=ask,
                                bid_qty=_d(data.get("B", "0")), ask_qty=_d(data.get("A", "0")),
                                timestamp=now, received_at=now,
                                source=f"{self.name}:ws.bookTicker", synthetic=False,
                            )
                        except (KeyError, ValueError, TypeError):
                            continue
            except asyncio.CancelledError:
                raise
            except Exception as e:  # reconnect with controlled backoff
                logger.warning("binance ws quotes error: %s; reconnecting in %.1fs", e, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60.0)

    async def stream_candles(self, symbols: list[str], interval: str) -> AsyncIterator[Candle]:
        import websockets

        streams = "/".join(f"{s.lower()}@kline_{interval}" for s in symbols)
        url = f"{self.ws_base}/stream?streams={streams}"
        backoff = self.retry_backoff_s
        while True:
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=20, open_timeout=self.timeout_s) as ws:
                    backoff = self.retry_backoff_s
                    async for raw_msg in ws:
                        try:
                            msg = json.loads(raw_msg)
                            data = msg.get("data", msg)
                            k = data["k"]
                            yield Candle(
                                symbol=data["s"], interval=interval,
                                open_time=k["t"] / 1000.0, close_time=k["T"] / 1000.0,
                                open=_d(k["o"]), high=_d(k["h"]), low=_d(k["l"]), close=_d(k["c"]),
                                volume=_d(k["v"]), quote_volume=_d(k["q"]), trades=int(k["n"]),
                                closed=bool(k["x"]), source=f"{self.name}:ws.kline", synthetic=False,
                            )
                        except (KeyError, ValueError, TypeError):
                            continue
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning("binance ws klines error: %s; reconnecting in %.1fs", e, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60.0)
