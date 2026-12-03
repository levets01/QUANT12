"""Explicit NO_TRADE strategy + baseline."""

from __future__ import annotations

from backend.models import Candle, Quote, Signal, SignalSide
from backend.strategies.base import Strategy


class NoTradeStrategy(Strategy):
    name = "no_trade"
    version = "0.1.0"

    def generate(self, symbol, candles, quote, indicators=None) -> Signal:
        return Signal(symbol=symbol, side=SignalSide.NO_TRADE, strategy=self.name,
                      reasons=["no-trade baseline"], confidence=0.0)
