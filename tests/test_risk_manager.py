"""AG-09 risk: independent veto, all checks, kill switch, approval token."""

from decimal import Decimal

import pytest

from backend.agents.risk_manager import RiskContext, RiskManager
from backend.core.config import RiskLimits
from backend.core.money import D
from backend.models import OrderRequest, OrderSide, PortfolioSnapshot, RiskVerdict, SymbolInfo
from tests.conftest import make_candles, make_quote

SYMBOL_INFO = SymbolInfo(symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT", status="TRADING",
                         min_qty=Decimal("0.00001"), step_size=Decimal("0.00001"), tick_size=Decimal("0.01"),
                         min_notional=Decimal("5"))


def snap(**kw):
    base = dict(cash_usdt=Decimal("1000"), reserved_usdt=Decimal("0"), positions_value_usdt=Decimal("0"),
                equity_usdt=Decimal("1000"), realized_pnl_usdt=Decimal("0"), unrealized_pnl_usdt=Decimal("0"),
                exposure_usdt=Decimal("0"), initial_capital_usdt=Decimal("1000"), initial_capital_cop=Decimal("50000"),
                daily_pnl_usdt=Decimal("0"), open_positions=0, drawdown_pct=Decimal("0"))
    base.update(kw)
    return PortfolioSnapshot(**base)


def ctx(**kw):
    base = dict(now=1_700_000_100.0, quote=make_quote(age_s=0.0), quote_age_s=0.0,
                candles=make_candles(n=100), order_book=None, symbol_info=SYMBOL_INFO, snapshot=snap(),
                kill_switch=False, system_ok=True, system_errors=[], fx_verified=True, data_source_ok=True,
                estimated_slippage_bps=Decimal("1"), estimated_fee_usdt=Decimal("0.01"), held_qty=Decimal("0"))
    base.update(kw)
    return RiskContext(**base)


def order(qty="0.01", side=OrderSide.BUY, symbol="BTCUSDT"):
    return OrderRequest(symbol=symbol, side=side, qty=Decimal(qty))


async def test_approves_clean_order(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    d = await rm.evaluate(None, order(qty="0.1"), ctx())
    assert d.verdict == RiskVerdict.APPROVED, d.reasons
    assert d.approval_token
    assert "capital_available" in d.checks_passed
    assert "max_position_pct_ok" in d.checks_passed


async def test_kill_switch_blocks(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    d = await rm.evaluate(None, order(), ctx(kill_switch=True))
    assert d.verdict != RiskVerdict.APPROVED
    assert any("kill switch" in r for r in d.reasons)
    assert d.approval_token is None


async def test_stale_data_blocks(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    d = await rm.evaluate(None, order(), ctx(quote=make_quote(age_s=999), quote_age_s=999))
    assert d.verdict != RiskVerdict.APPROVED
    assert any("stale" in r for r in d.reasons)


async def test_insufficient_capital_blocks(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    d = await rm.evaluate(None, order(qty="100"), ctx(snapshot=snap(cash_usdt=Decimal("1"), equity_usdt=Decimal("1"))))
    assert d.verdict != RiskVerdict.APPROVED
    assert any("capital" in r or "notional" in r or "exposure" in r for r in d.reasons)


async def test_min_notional_blocks(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    d = await rm.evaluate(None, order(qty="0.0001"), ctx())  # ~0.01 USDT < 5 min
    assert d.verdict != RiskVerdict.APPROVED
    assert any("min notional" in r or "notional" in r for r in d.reasons)


async def test_insufficient_history_blocks(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    d = await rm.evaluate(None, order(), ctx(candles=make_candles(n=5)))
    assert d.verdict != RiskVerdict.APPROVED
    assert any("insufficient history" in r for r in d.reasons)


async def test_fx_unverified_blocks(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50, require_verified_fx=True))
    d = await rm.evaluate(None, order(), ctx(fx_verified=False))
    assert d.verdict != RiskVerdict.APPROVED
    assert any("FX" in r or "fx" in r for r in d.reasons)


async def test_system_error_blocks(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    d = await rm.evaluate(None, order(), ctx(system_ok=False, system_errors=["boom"]))
    assert d.verdict != RiskVerdict.APPROVED


async def test_no_shorting(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    d = await rm.evaluate(None, order(qty="1", side=OrderSide.SELL), ctx(held_qty=Decimal("0.5")))
    assert d.verdict != RiskVerdict.APPROVED
    assert any("no shorting" in r for r in d.reasons)


async def test_max_position_pct(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50, max_position_pct=0.10))
    d = await rm.evaluate(None, order(qty="1000"), ctx())  # huge vs equity 1000
    assert d.verdict != RiskVerdict.APPROVED


async def test_approval_token_cannot_be_forged(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    o = order(qty="0.1")
    d = await rm.evaluate(None, o, ctx())
    assert d.verdict == RiskVerdict.APPROVED
    # forge attempt: wrong token
    forged = o.model_copy(update={"risk_decision_id": d.id, "approval_token": "deadbeef"})
    assert not rm.verify_approval(forged, d)
    # correct wiring
    good = o.model_copy(update={"risk_decision_id": d.id, "approval_token": d.approval_token})
    assert rm.verify_approval(good, d)
    # wrong order id
    wrong_order = good.model_copy(update={"risk_decision_id": "nope"})
    assert not rm.verify_approval(wrong_order, d)


async def test_agent_cannot_override_verdict(db):
    rm = RiskManager(limits=RiskLimits(min_data_points=50))
    d = await rm.evaluate(None, order(qty="0.1"), ctx(kill_switch=True))
    # nothing in the API lets a caller flip verdict; re-verify still fails
    assert not rm.verify_approval(order(), d.model_copy(update={"verdict": RiskVerdict.APPROVED, "approval_token": "x"}))
