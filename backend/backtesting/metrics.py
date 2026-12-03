"""Performance metrics for backtests. N/D (None) when insufficient data."""

from __future__ import annotations

from decimal import Decimal


def max_drawdown_pct(equity_curve: list[Decimal]) -> float | None:
    if len(equity_curve) < 2:
        return None
    peak = equity_curve[0]; max_dd = Decimal(0)
    for v in equity_curve:
        peak = max(peak, v)
        if peak > 0:
            max_dd = max(max_dd, (peak - v) / peak * 100)
    return float(max_dd.quantize(Decimal("0.0001")))


def sharpe_like(returns: list[float], periods_per_year: float | None = None) -> float | None:
    """Sharpe-like ratio = mean/std of per-period returns. NOT annualized unless
    `periods_per_year` is explicitly provided; no risk-free rate; not a guarantee."""
    if len(returns) < 2:
        return None
    n = len(returns)
    mu = sum(returns) / n
    var = sum((r - mu) ** 2 for r in returns) / (n - 1)
    sd = var ** 0.5
    if sd == 0:
        return None
    base = mu / sd
    if periods_per_year:
        return round(base * (periods_per_year ** 0.5), 4)
    return round(base, 4)
