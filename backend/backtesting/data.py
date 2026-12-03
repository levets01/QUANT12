"""Historical data for backtesting. REAL data only (Binance klines); cached in SQLite."""

from __future__ import annotations

from backend.database import repository
from backend.exchanges.binance import BinanceAdapter
from backend.models import Candle


async def fetch_history(symbol: str, interval: str, total: int, rest_base: str = "https://api.binance.com",
                        use_cache: bool = True) -> list[Candle]:
    """Fetch `total` real candles. Pages backwards. Falls back to SQLite cache if source fails."""
    adapter = BinanceAdapter(rest_base=rest_base)
    candles: list[Candle] = []
    try:
        # Binance klines max 1000/request; page by endTime
        end_time_ms: int | None = None
        remaining = total
        while remaining > 0:
            batch = min(1000, remaining)
            params = {"symbol": symbol.upper(), "interval": interval, "limit": batch}
            if end_time_ms is not None:
                params["endTime"] = end_time_ms
            raw = await adapter._get_json("/api/v3/klines", params)
            if not raw:
                break
            page = _parse(symbol, interval, raw)
            candles = page + candles
            remaining -= len(page)
            end_time_ms = int(raw[0][0]) - 1
            if len(page) < batch:
                break
        candles.sort(key=lambda c: c.open_time)
        # de-dup
        seen = {}
        for c in candles:
            seen[c.open_time] = c
        result = sorted(seen.values(), key=lambda c: c.open_time)[-total:]
        if result:
            repository.save_candles(result)
        return result
    except Exception:
        if use_cache:
            rows = repository.load_candles(symbol, interval, total)
            return _from_rows(rows, symbol, interval)
        raise
    finally:
        await adapter.close()


def _parse(symbol: str, interval: str, raw: list) -> list[Candle]:
    from decimal import Decimal
    out = []
    for k in raw:
        out.append(Candle(
            symbol=symbol.upper(), interval=interval, open_time=k[0] / 1000.0,
            open=Decimal(str(k[1])), high=Decimal(str(k[2])), low=Decimal(str(k[3])), close=Decimal(str(k[4])),
            volume=Decimal(str(k[5])), close_time=k[6] / 1000.0, quote_volume=Decimal(str(k[7])),
            trades=int(k[8]), source="binance:klines", synthetic=False,
        ))
    return out


def _from_rows(rows, symbol: str, interval: str) -> list[Candle]:
    from decimal import Decimal
    return [Candle(
        symbol=symbol, interval=interval, open_time=r.open_time, close_time=r.close_time,
        open=Decimal(r.open), high=Decimal(r.high), low=Decimal(r.low), close=Decimal(r.close),
        volume=Decimal(r.volume), quote_volume=Decimal(r.quote_volume) if r.quote_volume else None,
        source=r.source, synthetic=bool(r.synthetic),
    ) for r in rows]
