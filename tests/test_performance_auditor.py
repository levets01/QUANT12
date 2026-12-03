"""AG-12 performance: reproducible, recorded-data-only, N/D when insufficient."""

from decimal import Decimal

from backend.agents.performance_auditor import PerformanceAuditor
from backend.database.engine import init_db


def test_report_nd_when_no_trades(tmp_path):
    init_db(str(tmp_path / "t.db"))
    a = PerformanceAuditor()
    r = a.compute_report(Decimal("1000"), Decimal("1000"))
    assert r["n_closed_trades"] == 0
    assert r["win_rate_pct"] is None          # N/D
    assert r["profit_factor"] is None         # N/D
    assert r["max_drawdown_pct"] is None      # N/D (no curve)
    assert r["reproducible"] is True
    assert r["source"] == "recorded_sqlite_data_only"
    assert Decimal(r["net_pnl_usdt"]) == Decimal("0")


def test_metrics_from_recorded_trades(tmp_path):
    init_db(str(tmp_path / "t.db"))
    from backend.database import repository
    from backend.models import OrderSide, Trade
    # two wins, one loss recorded
    for pnl, sym in [("10", "BTCUSDT"), ("5", "ETHUSDT"), ("-3", "BTCUSDT")]:
        repository.save_trade(Trade(symbol=sym, side=OrderSide.BUY, qty=Decimal("1"), entry_price=Decimal("100"),
                                    exit_price=Decimal("100"), entry_ts=0, exit_ts=1, entry_fee=Decimal("0.1"),
                                    exit_fee=Decimal("0.1"), realized_pnl=Decimal(pnl), realized_pnl_pct=Decimal("0"),
                                    strategy="ema_rsi", synthetic=True))
    a = PerformanceAuditor()
    r = a.compute_report(Decimal("1000"), Decimal("1012"), usdt_cop_rate=Decimal("4000"))
    assert r["n_closed_trades"] == 3
    assert r["n_wins"] == 2 and r["n_losses"] == 1
    assert r["win_rate_pct"] == round(2 / 3 * 100, 2)
    # profit factor = gross_win/gross_loss = 15/3 = 5
    assert r["profit_factor"] == 5.0
    assert r["per_strategy"]["ema_rsi"]["n_closed"] == 3
    assert r["fees_paid_usdt"] == "0.60000000"
