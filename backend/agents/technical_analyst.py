"""AG-02 — Technical Analyst. RSI, EMA, MACD, ATR (+ Bollinger) on real historical candles.

Insufficient data -> N/D (None), never fabricated. No look-ahead.
"""

from __future__ import annotations

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.models import AgentState, Candle, EventType, Severity
from backend.services import indicators as ind

AGENT_ID = "AG-02"

MIN_DATA_POINTS = 50


class TechnicalAnalyst(BaseAgent):
    id = AGENT_ID
    name = "Technical Analyst"
    role = "Calcular RSI, EMA, MACD, ATR y otros indicadores con datos históricos reales."

    def __init__(self, bus: EventBus | None = None, min_data_points: int = MIN_DATA_POINTS):
        super().__init__(bus)
        self.min_data_points = min_data_points

    def compute(self, candles: list[Candle]) -> dict:
        """Return indicator snapshot; values are None (N/D) when insufficient data."""
        n = len(candles)
        closes = [float(c.close) for c in candles]
        highs = [float(c.high) for c in candles]
        lows = [float(c.low) for c in candles]
        volumes = [float(c.volume) for c in candles]

        result = {
            "symbol": candles[0].symbol if candles else None,
            "n_candles": n,
            "sufficient_data": n >= self.min_data_points,
            "close": closes[-1] if closes else None,
            "ema_9": None, "ema_21": None, "ema_50": None, "ema_200": None,
            "rsi_14": None, "macd": None, "macd_signal": None, "macd_histogram": None,
            "atr_14": None, "atr_pct": None, "sma_20": None,
            "volume": volumes[-1] if volumes else None,
            "volume_sma_20": None,
            "trend": None,
        }
        if n >= 9:
            result["ema_9"] = ind.last(ind.ema(closes, 9))
        if n >= 21:
            result["ema_21"] = ind.last(ind.ema(closes, 21))
        if n >= 50:
            result["ema_50"] = ind.last(ind.ema(closes, 50))
        if n >= 200:
            result["ema_200"] = ind.last(ind.ema(closes, 200))
        if n >= 15:
            result["rsi_14"] = ind.last(ind.rsi(closes, 14))
            atr_series = ind.atr(highs, lows, closes, 14)
            result["atr_14"] = ind.last(atr_series)
            if result["atr_14"] is not None and closes[-1]:
                result["atr_pct"] = result["atr_14"] / closes[-1] * 100.0
        if n >= 35:
            m = ind.macd(closes)
            result["macd"] = ind.last(m["macd"])
            result["macd_signal"] = ind.last(m["signal"])
            result["macd_histogram"] = ind.last(m["histogram"])
        if n >= 20:
            result["sma_20"] = ind.last(ind.sma(closes, 20))
            vsma = ind.last(ind.sma(volumes, 20))
            result["volume_sma_20"] = vsma
        # trend classification (only if we have enough data)
        if result["ema_9"] is not None and result["ema_21"] is not None:
            result["trend"] = "up" if result["ema_9"] > result["ema_21"] else "down" if result["ema_9"] < result["ema_21"] else "flat"
        return result

    async def analyze(self, symbol: str, candles: list[Candle]) -> dict:
        await self.set_state(AgentState.ANALYZING, f"analyzing {symbol}")
        result = self.compute(candles)
        self.record_decision("technical_analysis", symbol, result, [] if result["sufficient_data"] else ["insufficient data -> N/D"])
        severity = Severity.INFO if result["sufficient_data"] else Severity.WARNING
        msg = (f"rsi14={_fmt(result['rsi_14'])} ema9={_fmt(result['ema_9'])} ema21={_fmt(result['ema_21'])} "
               f"macd={_fmt(result['macd'])} atr={_fmt(result['atr_14'])} trend={result['trend']}")
        await self.emit(EventType.TECHNICAL_ANALYSIS, msg, severity=severity, symbol=symbol, data=result)
        await self.set_state(AgentState.COMPLETED, "analysis done" if result["sufficient_data"] else "N/D insufficient data")
        return result


def _fmt(v) -> str:
    return "N/D" if v is None else f"{v:.4f}"
