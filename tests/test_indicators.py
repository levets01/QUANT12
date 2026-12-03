"""Indicator correctness vs known reference values. Insufficient data -> None (N/D)."""

import math

import pytest

from backend.services import indicators as ind


def test_sma():
    assert ind.sma([1, 2, 3, 4, 5], 2) == [None, 1.5, 2.5, 3.5, 4.5]
    assert ind.sma([1, 2], 5) == [None, None]


def test_ema_seeded_with_sma():
    out = ind.ema([1, 2, 3, 4, 5], 3)
    assert out[0] is None and out[1] is None
    assert out[2] == pytest.approx(2.0)      # seed = SMA(1,2,3)
    # k=0.5; next = 4*0.5 + 2*0.5 = 3
    assert out[3] == pytest.approx(3.0)
    assert out[4] == pytest.approx(4.0)


def test_rsi_all_gains_100():
    rising = [float(i) for i in range(1, 30)]
    out = ind.rsi(rising, 14)
    assert out[-1] == pytest.approx(100.0)


def test_rsi_all_losses_0():
    falling = [float(i) for i in range(30, 1, -1)]
    out = ind.rsi(falling, 14)
    assert out[-1] == pytest.approx(0.0)


def test_rsi_insufficient_data():
    assert ind.rsi([1, 2, 3], 14) == [None, None, None]


def test_rsi_reference_value():
    # classic Wilder example subset; check bounded + monotonic behavior
    closes = [44.34, 44.09, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89,
              46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64, 46.21]
    out = ind.rsi(closes, 14)
    val = out[-1]
    assert 0 <= val <= 100
    assert val > 50  # net up over the window


def test_macd_shapes():
    closes = [math.sin(i / 5.0) + i * 0.01 for i in range(100)]
    m = ind.macd(closes)
    assert len(m["macd"]) == len(closes)
    assert m["macd"][-1] is not None
    assert m["signal"][-1] is not None
    assert m["histogram"][-1] is not None
    assert m["macd"][-1] - m["signal"][-1] == pytest.approx(m["histogram"][-1])


def test_macd_insufficient():
    m = ind.macd([1.0] * 5)
    assert m["signal"][-1] is None


def test_atr_basic():
    high = [10.0] * 20; low = [8.0] * 20; close = [9.0] * 20
    a = ind.atr(high, low, close, 14)
    assert a[-1] is not None
    # constant range 2 -> ATR ~2
    assert a[-1] == pytest.approx(2.0)


def test_atr_insufficient():
    assert ind.atr([1], [1], [1], 14) == [None]
