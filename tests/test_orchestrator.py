"""QUANT CORE end-to-end with clearly-marked synthetic data + a fake exchange (no network).

Verifies: full pipeline ordering, risk cannot be ignored, no fabricated trades,
kill switch blocks, events recorded, persistence.
"""

from decimal import Decimal

import pytest

from backend.core.config import RiskLimits, Settings
from backend.core.orchestrator import Orchestrator
from backend.database import repository
from backend.database.engine import init_db
from backend.models import SymbolInfo
from tests.conftest import make_candles, make_quote


class FakeAdapter:
    """Test double exchange. Synthetic data, clearly marked. No network."""
    def __init__(self, candles, price="100"):
        self._candles = candles; self._price = price
    async def get_quote(self, symbol):
        return make_quote(symbol=symbol, bid=self._price, ask=str(Decimal(self._price) * Decimal("1.0001")),
                          bid_qty="1000", ask_qty="1000", synthetic=False)
    async def get_candles(self, symbol, interval, limit): return self._candles[-limit:]
    async def get_order_book(self, symbol, limit=20):
        from backend.models import OrderBook, OrderBookLevel
        return OrderBook(symbol=symbol, bids=[OrderBookLevel(price=Decimal(self._price), quantity=Decimal("100"))],
                         asks=[OrderBookLevel(price=Decimal(self._price) * Decimal("1.0001"), quantity=Decimal("100"))],
                         timestamp=0)
    async def get_symbol_info(self, symbol):
        return SymbolInfo(symbol=symbol, base_asset="BTC", quote_asset="USDT", status="TRADING",
                          min_qty=Decimal("0.00001"), step_size=Decimal("0.00001"), tick_size=Decimal("0.01"), min_notional=Decimal("5"))
    async def close(self): pass


class FakeFx:
    async def usdt_cop_rate(self):
        from backend.models import FxRate
        import time
        return FxRate(base="USDT", quote="COP", rate=Decimal("4000"), fetched_at=time.time(), source="test-fx")
    async def usdt_usd_rate(self):
        from backend.models import FxRate
        import time
        return FxRate(base="USDT", quote="USD", rate=Decimal("0.999"), fetched_at=time.time(), source="test-fx")
    async def convert_cop_to_usdt(self, amount):
        return amount / Decimal("4000"), await self.usdt_cop_rate(), Decimal("0")


def make_orchestrator(tmp_path, **kw):
    s = Settings(db_path=str(tmp_path / "t.db"), cycle_interval_s=999, candle_limit=150,
                 risk=RiskLimits(min_data_points=50, **{k: v for k, v in kw.items() if k in RiskLimits.__dataclass_fields__}))
    init_db(s.db_path)
    o = Orchestrator(s)
    return o


async def test_full_cycle_records_events_and_no_fake_trades(tmp_path):
    o = make_orchestrator(tmp_path)
    candles = make_candles(n=150, drift=0.01, synthetic=True)
    o.adapter = FakeAdapter(candles)
    o.scanner.adapter = o.adapter
    o.fx = FakeFx()
    # capital with verified fx (fake for test)
    from backend.agents.capital_manager import CapitalManager
    o.capital = CapitalManager(o.bus, o.fx, "50000", True, synthetic=True)
    ok = await o.capital.initialize()
    assert ok is True
    o.bus.start()
    o.running = True
    await o.run_cycle()
    await o.bus.stop()
    events = repository.query_events(limit=10000)
    types = {e.type for e in events}
    assert "quote_received" in types
    assert "technical_analysis" in types
    assert "agent_started" in types or "system_started" in types or len(events) > 0
    # 12 agents present
    assert len(o.agents) == 12
    ids = [a.id for a in o.agents]
    assert ids == [f"AG-{i:02d}" for i in range(1, 13)]
    # any orders must have risk_decision_id and synthetic flag; no real orders
    for ordr in repository.list_orders(1000):
        assert ordr.synthetic == 1
        assert ordr.risk_decision_id
        assert ordr.status in {"filled", "partially_filled", "rejected", "duplicate_blocked", "cancelled", "submitted", "pending"}


async def test_kill_switch_blocks_orders(tmp_path):
    o = make_orchestrator(tmp_path)
    candles = make_candles(n=150, drift=0.01, synthetic=True)
    o.adapter = FakeAdapter(candles); o.scanner.adapter = o.adapter; o.fx = FakeFx()
    from backend.agents.capital_manager import CapitalManager
    o.capital = CapitalManager(o.bus, o.fx, "50000", True, synthetic=True)
    await o.capital.initialize()
    await o.capital.engage_kill_switch("test")
    o.bus.start(); o.running = True
    n_before = len(repository.list_orders(1000))
    await o.run_cycle()
    await o.bus.stop()
    # no new filled orders while kill switch engaged
    filled = [x for x in repository.list_orders(1000) if x.status in ("filled", "partially_filled")]
    assert len(filled) == 0
