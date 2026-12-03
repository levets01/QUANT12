"""Technical indicators on real candle series. Pure functions. None = insufficient data (N/D).

Conventions match common references (EMA seeded with SMA; Wilder smoothing for RSI/ATR).
Inputs are sequences oldest->newest. No look-ahead: outputs at index i use data up to i only.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np


def sma(values: Sequence[float], period: int) -> list[float | None]:
    vals = [float(v) for v in values]
    out: list[float | None] = [None] * len(vals)
    if period <= 0:
        raise ValueError("period must be positive")
    if len(vals) < period:
        return out
    window_sum = sum(vals[:period])
    out[period - 1] = window_sum / period
    for i in range(period, len(vals)):
        window_sum += vals[i] - vals[i - period]
        out[i] = window_sum / period
    return out


def ema(values: Sequence[float], period: int) -> list[float | None]:
    vals = [float(v) for v in values]
    out: list[float | None] = [None] * len(vals)
    if period <= 0:
        raise ValueError("period must be positive")
    if len(vals) < period:
        return out
    k = 2.0 / (period + 1.0)
    seed = sum(vals[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, len(vals)):
        prev = vals[i] * k + prev * (1.0 - k)
        out[i] = prev
    return out


def last(values: list[float | None]) -> float | None:
    for v in reversed(values):
        if v is not None:
            return v
    return None


def rsi(closes: Sequence[float], period: int = 14) -> list[float | None]:
    """Wilder RSI. Needs period+1 closes for first value."""
    vals = [float(v) for v in closes]
    n = len(vals)
    out: list[float | None] = [None] * n
    if n < period + 1:
        return out
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        diff = vals[i] - vals[i - 1]
        gains[i] = max(diff, 0.0)
        losses[i] = max(-diff, 0.0)
    avg_gain = sum(gains[1 : period + 1]) / period
    avg_loss = sum(losses[1 : period + 1]) / period

    def _rsi(ag: float, al: float) -> float:
        if al == 0.0:
            return 100.0 if ag > 0 else 50.0
        rs = ag / al
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = _rsi(avg_gain, avg_loss)
    for i in range(period + 1, n):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        out[i] = _rsi(avg_gain, avg_loss)
    return out


def macd(closes: Sequence[float], fast: int = 12, slow: int = 26, signal: int = 9
          ) -> dict[str, list[float | None]]:
    vals = [float(v) for v in closes]
    n = len(vals)
    ema_fast = ema(vals, fast)
    ema_slow = ema(vals, slow)
    macd_line: list[float | None] = [None] * n
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            macd_line[i] = ema_fast[i] - ema_slow[i]
    # signal EMA computed over the defined portion of the macd line
    first = next((i for i, v in enumerate(macd_line) if v is not None), None)
    signal_line: list[float | None] = [None] * n
    histogram: list[float | None] = [None] * n
    if first is not None:
        macd_defined = [v for v in macd_line[first:] if v is not None]
        sig_defined = ema(macd_defined, signal)
        for j, s in enumerate(sig_defined):
            if s is not None:
                signal_line[first + j] = s
        for i in range(n):
            if macd_line[i] is not None and signal_line[i] is not None:
                histogram[i] = macd_line[i] - signal_line[i]
    return {"macd": macd_line, "signal": signal_line, "histogram": histogram}


def true_range(high: Sequence[float], low: Sequence[float], close: Sequence[float]) -> list[float]:
    h = [float(v) for v in high]; l = [float(v) for v in low]; c = [float(v) for v in close]
    n = len(c)
    tr = [0.0] * n
    for i in range(n):
        if i == 0:
            tr[i] = h[i] - l[i]
        else:
            tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    return tr


def atr(high: Sequence[float], low: Sequence[float], close: Sequence[float], period: int = 14) -> list[float | None]:
    """Wilder ATR."""
    tr = true_range(high, low, close)
    n = len(tr)
    out: list[float | None] = [None] * n
    if n < period + 1:
        return out
    # first ATR = simple average of TR[1..period]
    prev = sum(tr[1 : period + 1]) / period
    out[period] = prev
    for i in range(period + 1, n):
        prev = (prev * (period - 1) + tr[i]) / period
        out[i] = prev
    return out


def bollinger(closes: Sequence[float], period: int = 20, num_std: float = 2.0
             ) -> dict[str, list[float | None]]:
    vals = [float(v) for v in closes]
    n = len(vals)
    mid = sma(vals, period)
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    for i in range(period - 1, n):
        window = np.array(vals[i - period + 1 : i + 1])
        std = float(window.std(ddof=0))
        upper[i] = mid[i] + num_std * std
        lower[i] = mid[i] - num_std * std
    return {"middle": mid, "upper": upper, "lower": lower}


def vwap(prices: Sequence[float], volumes: Sequence[float]) -> float | None:
    p = np.array([float(v) for v in prices]); v = np.array([float(x) for x in volumes])
    if len(p) == 0 or v.sum() == 0:
        return None
    return float((p * v).sum() / v.sum())
