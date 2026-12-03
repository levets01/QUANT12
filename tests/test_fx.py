"""FX: verifiable source, provenance, USDT!=USD, conversion cost, failure blocks. No assumptions."""

from decimal import Decimal

import pytest

from backend.exchanges.fx import FxService, FxUnavailable


class FakeAdapter:
    def __init__(self, prices): self.prices = prices
    async def get_price(self, symbol):
        if symbol not in self.prices:
            from backend.exchanges.binance import ExchangeError
            raise ExchangeError("invalid symbol")
        return Decimal(self.prices[symbol])


async def test_cop_to_usdt_uses_verified_rate_and_records_provenance():
    fx = FxService(adapter=FakeAdapter({"USDTCOP": "4000", "USDTUSD": "0.999"}), conversion_cost_bps=20)
    usdt, rate, cost = await fx.convert_cop_to_usdt(Decimal("50000"))
    assert rate.base == "USDT" and rate.quote == "COP"
    assert rate.rate == Decimal("4000")
    assert rate.source and rate.source_url and rate.fetched_at > 0
    assert rate.estimated_cost_bps == Decimal("20")
    # gross 12.5 USDT; cost reduces; estimated cost recorded
    assert usdt < Decimal("12.5") and cost > 0
    assert usdt + cost == pytest.approx(Decimal("12.5"), abs=Decimal("0.001"))


async def test_usdt_not_assumed_equal_usd():
    fx = FxService(adapter=FakeAdapter({"USDTCOP": "4000", "USDTUSD": "0.985"}))
    usd = await fx.usdt_usd_rate()
    assert usd.rate == Decimal("0.985")   # recorded, not forced to 1


async def test_fx_failure_blocks():
    fx = FxService(adapter=FakeAdapter({}))   # no symbols -> source fails
    with pytest.raises(FxUnavailable):
        await fx.convert_cop_to_usdt(Decimal("50000"))
    with pytest.raises(FxUnavailable):
        await fx.usdt_cop_rate()
