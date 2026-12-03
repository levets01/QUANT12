"""Money handling. All monetary math uses Decimal; floats are never used for money."""

from __future__ import annotations

from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP, InvalidOperation

USDT = "USDT"
COP = "COP"
USD = "USD"

# Satoshi-style precision for crypto; USDT on-chain precision is 6 but Binance spot uses 8.
CRYPTO_QUANTUM = Decimal("0.00000001")
FIAT_QUANTUM = Decimal("0.01")
BPS_DENOMINATOR = Decimal("10000")


def D(value) -> Decimal:
    """Convert anything numeric-ish to Decimal safely (never via float arithmetic on strings)."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise TypeError("bool is not a valid money value")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        # Convert through repr to avoid binary float noise; callers should prefer strings.
        return Decimal(repr(value))
    if isinstance(value, str):
        s = value.strip()
        if s == "":
            raise InvalidOperation("empty string is not a valid money value")
        return Decimal(s)
    raise TypeError(f"cannot convert {type(value)!r} to Decimal")


def quantize_crypto(value: Decimal) -> Decimal:
    return D(value).quantize(CRYPTO_QUANTUM, rounding=ROUND_HALF_UP)


def quantize(value: Decimal, quantum: Decimal) -> Decimal:
    return D(value).quantize(D(quantum), rounding=ROUND_HALF_UP)


def quantize_fiat(value: Decimal) -> Decimal:
    return D(value).quantize(FIAT_QUANTUM, rounding=ROUND_HALF_UP)


def round_down_to_step(value: Decimal, step: Decimal) -> Decimal:
    """Floor `value` to a multiple of `step` (exchange lot-size rules)."""
    value = D(value)
    step = D(step)
    if step <= 0:
        return value
    return (value / step).to_integral_value(rounding=ROUND_DOWN) * step


def bps_to_factor(bps: Decimal | int | str) -> Decimal:
    """Convert basis points to a multiplicative factor, e.g. 10 bps -> 0.001."""
    return D(bps) / BPS_DENOMINATOR


def money_str(value: Decimal, quantum: Decimal = CRYPTO_QUANTUM) -> str:
    """Serialize money as a plain string to avoid float representation issues."""
    return format(D(value).quantize(quantum, rounding=ROUND_HALF_UP), "f")
