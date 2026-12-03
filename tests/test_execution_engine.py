"""AG-11 simulated execution: bid/ask, fees, slippage, partial fills, lot/min, latency, rejection, no-duplicates."""

from decimal import Decimal

import pytest

from backend.agents.capital_manager import CapitalManager
from backend.agents.execution_engine import ExecutionEngine
from backend.agents.risk_manager import RiskManager
from backend.core.config import RiskLimits
from backend.database import repository
from backend.models import OrderBook, OrderBookLevel, OrderRequest, OrderSide, OrderStatus, SymbolInfo
from backend.models.trading import RiskDecision, RiskVerdict
from tests.conftest import make_quote

INFO = SymbolInfo(symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT", status="TRADING",
                  min_qty=Decimal("0.00001"), step_size=Decimal("0.00001"), tick_size=Decimal("0.01"),
                  min_notional=Decimal("5"))


def approved_order(**kw):
    kw.setdefault("qty", Decimal("1"))
    kw.setdefault("synthetic", True)
    return OrderRequest(symbol="BTCUSDT", side=OrderSide.BUY, **kw)


def approval(order, token="tok"):
    return RiskDecision(symbol="BTCUSDT", verdict=RiskVerdict.APPROVED, agent="AG-09",
                        order_request_id=order.id, approval_token=token)


async def make_engine(db, capital=None, **kw):
    rm = RiskManager(limits=RiskLimits(min_data_points=1))
    eng = ExecutionEngine(capital=capital, risk=rm, fee_bps_taker=kw.pop("fee_bps_taker", 10.0),
                          slippage_bps=kw.pop("slippage_bps", 0.0), latency_ms=kw.pop("latency_ms", 1), **kw)
    return eng, rm


async def test_fill_uses_ask_for_buy_with_slippage_and_fee(db):
    cap = CapitalManager(initial_capital_cop="50000", synthetic=True)
    cap.initialized = True; cap.cash_usdt = Decimal("10000"); cap.initial_capital_usdt = Decimal("10000")
    eng, rm = await make_engine(db, cap, slippage_bps=10.0)  # 10 bps
    order = approved_order(qty=Decimal("1"))
    order.risk_decision_id = order.id  # placeholder; set properly below
    dec = RiskDecision(symbol="BTCUSDT", verdict=RiskVerdict.APPROVED, agent="AG-09",
                       order_request_id=order.id, approval_token="tok")
    order.risk_decision_id = dec.id; order.approval_token = "tok"
    q = make_quote(bid="99.99", ask="100.00")
    o = await eng.execute(order, dec, q, INFO, None, now=q.timestamp)
    assert o.status in (OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED)
    assert o.synthetic is True
    # buy pays ask + slippage; ask=100, slip 10bps -> ~100.10
    assert float(o.avg_fill_price) == pytest.approx(100.10, abs=0.02)
    # fee ~0.1% of notional
    assert float(o.fee_total) == pytest.approx(float(o.avg_fill_price) * 0.001, abs=0.01)
    # capital reduced
    assert cap.cash_usdt < Decimal("10000")


async def test_duplicate_order_blocked(db):
    eng, rm = await make_engine(db)
    order = approved_order(qty=Decimal("0.001"))
    dec = RiskDecision(symbol="BTCUSDT", verdict=RiskVerdict.APPROVED, agent="AG-09",
                       order_request_id=order.id, approval_token="tok")
    order.risk_decision_id = dec.id; order.approval_token = "tok"
    q = make_quote(bid="100", ask="100.1", bid_qty="1000", ask_qty="1000")
    first = await eng.execute(order, dec, q, INFO, None, now=q.timestamp)
    assert first.status != OrderStatus.DUPLICATE_BLOCKED
    second = await eng.execute(order, dec, q, INFO, None, now=q.timestamp)
    assert second.status == OrderStatus.DUPLICATE_BLOCKED


async def test_partial_fill_capped_by_liquidity(db):
    eng, rm = await make_engine(db)
    order = approved_order(qty=Decimal("10"))
    dec = RiskDecision(symbol="BTCUSDT", verdict=RiskVerdict.APPROVED, agent="AG-09",
                       order_request_id=order.id, approval_token="tok")
    order.risk_decision_id = dec.id; order.approval_token = "tok"
    book = OrderBook(symbol="BTCUSDT", bids=[OrderBookLevel(price=Decimal("100"), quantity=Decimal("100"))],
                     asks=[OrderBookLevel(price=Decimal("100.1"), quantity=Decimal("0.5"))], timestamp=0)
    q = make_quote(bid="100", ask="100.1")
    o = await eng.execute(order, dec, q, INFO, book, now=q.timestamp)
    assert o.status == OrderStatus.PARTIALLY_FILLED
    assert o.filled_qty <= Decimal("0.5")
    assert o.remaining_qty > 0


async def test_lot_size_rounding_and_min_qty(db):
    eng, rm = await make_engine(db)
    order = approved_order(qty=Decimal("0.000001"))  # below min qty
    dec = RiskDecision(symbol="BTCUSDT", verdict=RiskVerdict.APPROVED, agent="AG-09",
                       order_request_id=order.id, approval_token="tok")
    order.risk_decision_id = dec.id; order.approval_token = "tok"
    q = make_quote(bid="100", ask="100.1", bid_qty="100", ask_qty="100")
    o = await eng.execute(order, dec, q, INFO, None, now=q.timestamp)
    assert o.status == OrderStatus.REJECTED


async def test_min_notional_reject(db):
    eng, rm = await make_engine(db)
    order = approved_order(qty=Decimal("0.001"))  # ~0.1 USDT < min notional 5
    dec = RiskDecision(symbol="BTCUSDT", verdict=RiskVerdict.APPROVED, agent="AG-09",
                       order_request_id=order.id, approval_token="tok")
    order.risk_decision_id = dec.id; order.approval_token = "tok"
    q = make_quote(bid="100", ask="100.1", bid_qty="100", ask_qty="100")
    o = await eng.execute(order, dec, q, INFO, None, now=q.timestamp)
    assert o.status == OrderStatus.REJECTED
    assert "notional" in (o.reject_reason or "")


async def test_no_approval_token_rejected(db):
    eng, rm = await make_engine(db)
    order = approved_order(qty=Decimal("1"))
    dec = RiskDecision(symbol="BTCUSDT", verdict=RiskVerdict.APPROVED, agent="AG-09",
                       order_request_id=order.id, approval_token="tok")
    order.risk_decision_id = dec.id; order.approval_token = "WRONG"
    q = make_quote(bid="100", ask="100.1", bid_qty="100", ask_qty="100")
    o = await eng.execute(order, dec, q, INFO, None, now=q.timestamp)
    assert o.status == OrderStatus.REJECTED
    assert "approval" in (o.reject_reason or "")


async def test_rejected_verdict_rejected(db):
    eng, rm = await make_engine(db)
    order = approved_order(qty=Decimal("1"))
    dec = RiskDecision(symbol="BTCUSDT", verdict=RiskVerdict.REJECTED, agent="AG-09", order_request_id=order.id)
    order.risk_decision_id = dec.id
    q = make_quote(bid="100", ask="100.1", bid_qty="100", ask_qty="100")
    o = await eng.execute(order, dec, q, INFO, None, now=q.timestamp)
    assert o.status == OrderStatus.REJECTED
