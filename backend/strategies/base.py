"""Strategy contract. Strategy logic is fully separated from execution."""

from __future__ import annotations

from abc import ABC, abstractmethod

from backend.models import Candle, Quote, Signal


class Strategy(ABC):
    name: str = "base"
    version: str = "0.1.0"
    params: dict = {}

    @abstractmethod
    def generate(self, symbol: str, candles: list[Candle], quote: Quote | None,
                 indicators: dict | None = None) -> Signal:
        """Return a Signal. Only past data may be used (no look-ahead). NO_TRADE allowed."""
        ...

    def default_params(self) -> dict:
        return dict(self.params)
