"""FX provider. Verifiable rates only; provenance recorded; failure -> block.

We NEVER assume USDT == USD, and we never invent a COP/USDT rate.
Sources (verified to exist on Binance spot, 2026-12-03):
  USDTCOP -> COP per 1 USDT      (COP/USDT pairing)
  USDTUSD -> USD per 1 USDT      (stablecoin de-peg check)

Converting COP -> USDT uses the COP-per-USDT rate (buying USDT costs COP);
conservative side + estimated conversion cost (bps) applied and recorded.
"""

from __future__ import annotations

import time
from decimal import Decimal

from backend.exchanges.binance import BinanceAdapter, ExchangeError
from backend.models import FxRate


class FxUnavailable(Exception):
    pass


class FxService:
    def __init__(self, adapter: BinanceAdapter, provider_name: str = "Binance spot ticker",
                 cop_usdt_symbol: str = "USDTCOP", usdt_usd_symbol: str = "USDTUSD",
                 conversion_cost_bps: float = 20.0, max_age_s: float = 120.0,
                 rest_base: str = "https://api.binance.com"):
        self.adapter = adapter
        self.provider_name = provider_name
        self.cop_usdt_symbol = cop_usdt_symbol
        self.usdt_usd_symbol = usdt_usd_symbol
        self.conversion_cost_bps = Decimal(str(conversion_cost_bps))
        self.max_age_s = max_age_s
        self.rest_base = rest_base

    def _url(self, symbol: str) -> str:
        return f"{self.rest_base}/api/v3/ticker/price?symbol={symbol}"

    async def usdt_cop_rate(self) -> FxRate:
        """1 USDT = rate COP. Raises FxUnavailable on any failure."""
        try:
            rate = await self.adapter.get_price(self.cop_usdt_symbol)
        except ExchangeError as e:
            raise FxUnavailable(f"COP/USDT source unavailable ({self.cop_usdt_symbol}): {e}") from e
        if rate <= 0:
            raise FxUnavailable(f"non-positive {self.cop_usdt_symbol} rate: {rate}")
        return FxRate(
            base="USDT", quote="COP", rate=rate, fetched_at=time.time(),
            source=self.provider_name, source_url=self._url(self.cop_usdt_symbol),
            estimated_cost_bps=self.conversion_cost_bps, synthetic=False,
        )

    async def usdt_usd_rate(self) -> FxRate:
        """Stablecoin check: 1 USDT = rate USD. Recorded; NOT assumed to be exactly 1."""
        try:
            rate = await self.adapter.get_price(self.usdt_usd_symbol)
        except ExchangeError as e:
            raise FxUnavailable(f"USDT/USD source unavailable ({self.usdt_usd_symbol}): {e}") from e
        if rate <= 0:
            raise FxUnavailable(f"non-positive {self.usdt_usd_symbol} rate: {rate}")
        return FxRate(
            base="USDT", quote="USD", rate=rate, fetched_at=time.time(),
            source=self.provider_name, source_url=self._url(self.usdt_usd_symbol),
            estimated_cost_bps=Decimal(0), synthetic=False,
        )

    async def convert_cop_to_usdt(self, amount_cop: Decimal) -> tuple[Decimal, FxRate, Decimal]:
        """Return (usdt_amount, rate, estimated_cost_usdt). Raises FxUnavailable."""
        rate = await self.usdt_cop_rate()
        if amount_cop < 0:
            raise ValueError("negative amount")
        cost_factor = Decimal(1) + rate.estimated_cost_bps / Decimal(10000)
        # buying USDT with COP: pay extra COP for conversion cost; record estimated cost in USDT
        usdt_gross = amount_cop / rate.rate
        usdt_net = usdt_gross / cost_factor
        estimated_cost = usdt_gross - usdt_net
        return usdt_net, rate, estimated_cost

    def convert_usdt_to_cop(self, amount_usdt: Decimal, rate: FxRate) -> Decimal:
        return amount_usdt * rate.rate
