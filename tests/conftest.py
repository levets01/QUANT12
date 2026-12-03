"""Test fixtures. Synthetic data here is ISOLATED to tests and clearly marked synthetic=True."""

from __future__ import annotations

import time
from decimal import Decimal

import pytest

from backend.core.config import RiskLimits, Settings
from backend.database.engine import init_db
from backend.models import Candle, Quote


@pytest.fixture
def settings(tmp_path):
    return Settings(
        db_path=str(tmp_path / "test.db"), capital_inicial_cop="50000", cycle_interval_s=999,
        candle_limit=120, stale_quote_max_age_s=30.0, risk=RiskLimits(min_data_points=50),
    )


@pytest.fixture
def db(tmp_path):
    init_db(str(tmp_path / "test.db"))


def make_quote(symbol="BTCUSDT", bid="100.0", ask="100.1", bid_qty="10", ask_qty="10",
               age_s=0.0, synthetic=False) -> Quote:
    now = time.time()
    return Quote(symbol=symbol, bid=Decimal(bid), ask=Decimal(ask), bid_qty=Decimal(bid_qty),
                 ask_qty=Decimal(ask_qty), timestamp=now - age_s, received_at=now,
                 source="test", synthetic=synthetic)


def make_candles(symbol="BTCUSDT", n=200, start_price=100.0, drift=0.0, interval="1m",
                 volume="10", synthetic=True, base_time=1_700_000_000.0) -> list[Candle]:
    """Deterministic synthetic candles for ISOLATED TESTS ONLY (synthetic=True)."""
    candles = []
    price = start_price
    for i in range(n):
        o = price
        c = price * (1 + drift)
        h = max(o, c) * 1.001
        l = min(o, c) * 0.999
        t = base_time + i * 60
        candles.append(Candle(symbol=symbol, interval=interval, open_time=t, close_time=t + 59,
                              open=Decimal(str(o)), high=Decimal(str(h)), low=Decimal(str(l)),
                              close=Decimal(str(c)), volume=Decimal(volume), source="test", synthetic=synthetic))
        price = c
    return candles
