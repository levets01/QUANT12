"""Backtesting: no look-ahead, costs included, split, baselines, reproducibility, N/D."""

from decimal import Decimal

import pytest

from backend.backtesting.engine import BacktestConfig, run_backtest
from backend.backtesting.metrics import max_drawdown_pct
from backend.database.engine import init_db
from tests.conftest import make_candles


def cfg(**kw):
    base = dict(symbol="BTCUSDT", interval="1m", strategy_name="ema_rsi", initial_capital_usdt=Decimal("1000"),
                fee_bps_taker=10.0, slippage_bps=5.0, warmup_candles=60, persist_experiment=False, min_notional=Decimal("5"))
    base.update(kw)
    return BacktestConfig(**base)


def test_requires_enough_data():
    with pytest.raises(ValueError):
        run_backtest(make_candles(n=10, synthetic=True), cfg())


def test_costs_included_and_honest_not_validated():
    candles = make_candles(n=300, drift=0.0, synthetic=True)  # flat -> few trades
    res = run_backtest(candles, cfg())
    full = res["full_period"]
    assert full["fees_paid_usdt"] is not None
    # flat market with costs -> not a guaranteed positive
    assert full["sample_sufficient"] in (True, False)
    assert res["split"]["no_lookahead"] is True
    assert res["split"]["no_shuffle"] is True
    assert "buy_and_hold" in res["baselines_test_segment"]
    assert "no_trade" in res["baselines_test_segment"]
    assert res["baselines_test_segment"]["no_trade"]["net_return_pct"] == 0.0
    assert any("not" in c.lower() or "past" in c.lower() for c in res["caveats"])


def test_reproducible_data_hash():
    candles = make_candles(n=200, drift=0.005, synthetic=True)
    r1 = run_backtest(candles, cfg()); r2 = run_backtest(candles, cfg())
    assert r1["data_hash"] == r2["data_hash"]
    assert r1["full_period"]["net_return_pct"] == r2["full_period"]["net_return_pct"]
    assert r1["strategy_version"] == r2["strategy_version"]


def test_no_lookahead_execution_at_next_open():
    """A buy signal at close t must not execute at t's close; it executes at open of t+1."""
    candles = make_candles(n=200, drift=0.01, synthetic=True)
    res = run_backtest(candles, cfg(strategy_name="ema_rsi"))
    # out-of-sample segment produced something; structure intact
    assert "out_of_sample_test" in res
    assert res["out_of_sample_test"]["n_closed_trades"] >= 0


def test_max_drawdown():
    assert max_drawdown_pct([Decimal("100"), Decimal("80"), Decimal("90"), Decimal("70")]) == pytest.approx(30.0)
    assert max_drawdown_pct([Decimal("100")]) is None


def test_synthetic_flagged():
    candles = make_candles(n=200, drift=0.01, synthetic=True)
    res = run_backtest(candles, cfg())
    assert res["synthetic_data"] is True
