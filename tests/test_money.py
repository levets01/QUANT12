"""Decimal money tests."""

from decimal import Decimal

import pytest

from backend.core.money import D, money_str, quantize_crypto, round_down_to_step, bps_to_factor


def test_D_from_string_no_float_noise():
    assert D("0.1") + D("0.2") == D("0.3")
    assert D("1e-8") == Decimal("0.00000001")


def test_D_rejects_bool_and_empty():
    with pytest.raises(TypeError):
        D(True)
    with pytest.raises(Exception):
        D("")


def test_round_down_to_step_lot_size():
    assert round_down_to_step(Decimal("0.123456789"), Decimal("0.00001")) == Decimal("0.12345")
    assert round_down_to_step(Decimal("1.9999"), Decimal("1")) == Decimal("1")
    assert round_down_to_step(Decimal("0.000001"), Decimal("0.00001")) == Decimal("0")


def test_bps_to_factor():
    assert bps_to_factor(10) == Decimal("0.001")
    assert bps_to_factor(10000) == Decimal("1")


def test_money_str_exact():
    assert money_str(Decimal("1.000000005")) == "1.00000001"  # half up at 1e-8
    assert money_str(Decimal("50000"), Decimal("0.01")) == "50000.00"
