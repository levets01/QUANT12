"""Exchange adapter contract. Independent adapters per provider. Public data only; no keys."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import AsyncIterator

from backend.models import Candle, OrderBook, Quote, SymbolInfo


class ExchangeAdapter(ABC):
    name: str

    @abstractmethod
    async def get_quote(self, symbol: str) -> Quote: ...

    @abstractmethod
    async def get_candles(self, symbol: str, interval: str, limit: int) -> list[Candle]: ...

    @abstractmethod
    async def get_order_book(self, symbol: str, limit: int = 20) -> OrderBook: ...

    @abstractmethod
    async def get_symbol_info(self, symbol: str) -> SymbolInfo: ...

    @abstractmethod
    def stream_quotes(self, symbols: list[str]) -> AsyncIterator[Quote]: ...

    @abstractmethod
    def stream_candles(self, symbols: list[str], interval: str) -> AsyncIterator[Candle]: ...

    @abstractmethod
    async def close(self) -> None: ...
