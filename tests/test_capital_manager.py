"""AG-08 capital: Decimal invariants, FIFO realized PnL, fees, reserves, persistence, kill switch, FX block."""

from decimal import Decimal

import pytest

from backend.agents.capital_manager import CapitalManager
from backend.core.money import D
from backend.database import repository


async def test_buy_sell_accounting_fees_realized(db):
    cap = CapitalManager(initial_capital_cop="50000", synthetic=True)
    cap.initialized = True
    cap.cash_usdt = Decimal("1000"); cap.initial_capital_usdt = Decimal("1000")
    start = cap.cash_usdt
    # buy 1 @ 100 fee 0.1
    await cap.apply_buy("BTCUSDT", Decimal("1"), Decimal("100"), Decimal("0.1"), "o1", ["test"], "ema_rsi")
    assert cap.cash_usdt == Decimal("1000") - Decimal("100") - Decimal("0.1")
    assert cap.position_qty("BTCUSDT") == Decimal("1")
    assert cap.fees_paid_usdt == Decimal("0.1")
    # mark up to 110 -> unrealized +10
    cap.set_mark("BTCUSDT", Decimal("110"))
    assert cap.unrealized_pnl_usdt() == Decimal("10")
    assert cap.equity_usdt() == Decimal("1000") - Decimal("100") - Decimal("0.1") + Decimal("110")
    # sell 1 @ 110 fee 0.11
    realized = await cap.apply_sell("BTCUSDT", Decimal("1"), Decimal("110"), Decimal("0.11"), "o2", ["exit"])
    # proceeds 110 - fee .11 - cost (100 + .1) = 9.79
    assert realized == Decimal("9.79"), realized
    assert cap.position_qty("BTCUSDT") == Decimal("0")
    assert cap.realized_pnl_usdt == Decimal("9.79")
    # total fees .1 + .11 = .21 ; equity = 1000 + 9.79 = 1009.79
    assert cap.fees_paid_usdt == Decimal("0.21")
    assert cap.cash_usdt == Decimal("1009.79"), cap.cash_usdt
    # no positions -> equity == cash
    assert cap.equity_usdt() == cap.cash_usdt
    # trade persisted
    trades = repository.list_trades(100)
    assert len(trades) == 1 and D(trades[0].realized_pnl) == Decimal("9.79")


async def test_fifo_partial_fills(db):
    cap = CapitalManager(synthetic=True); cap.initialized = True; cap.cash_usdt = Decimal("10000")
    await cap.apply_buy("ETHUSDT", Decimal("1"), Decimal("100"), Decimal("0"), "o1", [], None)
    await cap.apply_buy("ETHUSDT", Decimal("1"), Decimal("200"), Decimal("0"), "o2", [], None)
    # sell 1 @ 300 -> FIFO closes first lot (entry 100) -> realized +200
    realized = await cap.apply_sell("ETHUSDT", Decimal("1"), Decimal("300"), Decimal("0"), "o3", [])
    assert realized == Decimal("200")
    assert cap.position_qty("ETHUSDT") == Decimal("1")
    assert cap.avg_entry("ETHUSDT") == Decimal("200")


async def test_reserve_release(db):
    cap = CapitalManager(synthetic=True); cap.initialized = True; cap.cash_usdt = Decimal("100")
    assert await cap.reserve(Decimal("50"), "o1") is True
    assert cap.available_usdt() == Decimal("50")
    assert await cap.reserve(Decimal("60"), "o2") is False  # only 50 available
    await cap.release(Decimal("50"), "o1")
    assert cap.available_usdt() == Decimal("100")


async def test_persistence_across_restart(db):
    cap = CapitalManager(synthetic=True); cap.initialized = True; cap.cash_usdt = Decimal("1000"); cap.initial_capital_usdt = Decimal("1000"); cap.initial_capital_cop = Decimal("50000")
    await cap.apply_buy("BTCUSDT", Decimal("1"), Decimal("100"), Decimal("0.1"), "o1", ["r"], "s")
    cap.persist()
    # simulate restart
    cap2 = CapitalManager(synthetic=True)
    ok = await cap2.initialize()  # restores from DB (account exists)
    assert ok is True
    assert cap2.cash_usdt == cap.cash_usdt
    assert cap2.position_qty("BTCUSDT") == Decimal("1")
    assert cap2.fees_paid_usdt == Decimal("0.1")


async def test_kill_switch_persisted(db):
    cap = CapitalManager(synthetic=True); cap.initialized = True; cap.cash_usdt = Decimal("100"); cap.initial_capital_usdt = Decimal("100"); cap.initial_capital_cop = Decimal("50000")
    cap.persist()
    await cap.engage_kill_switch("test reason")
    assert cap.kill_switch is True
    cap2 = CapitalManager(synthetic=True)
    await cap2.initialize()
    assert cap2.kill_switch is True and cap2.kill_switch_reason == "test reason"
    await cap2.release_kill_switch("admin")
    assert cap2.kill_switch is False


async def test_no_fake_capital_when_fx_unavailable(db):
    class BrokenFx:
        async def convert_cop_to_usdt(self, amount):
            from backend.exchanges.fx import FxUnavailable
            raise FxUnavailable("source down")
    cap = CapitalManager(fx=BrokenFx(), initial_capital_cop="50000", synthetic=True)
    ok = await cap.initialize()
    assert ok is False
    assert cap.initialized is False
    assert cap.cash_usdt == Decimal("0")   # no fabricated capital
    assert repository.get_account() is None
