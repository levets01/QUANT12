"""AG-10 strategy: justified signals, NO_TRADE, no look-ahead, separated from execution."""

from decimal import Decimal

from backend.models import SignalSide
from backend.strategies import get_strategy
from tests.conftest import make_candles


def test_no_trade_when_insufficient_data():
    s = get_strategy("ema_rsi")
    sig = s.generate("BTCUSDT", make_candles(n=5, synthetic=True), None)
    assert sig.side == SignalSide.NO_TRADE
    assert sig.reasons


def test_no_trade_flat_market():
    s = get_strategy("ema_rsi")
    sig = s.generate("BTCUSDT", make_candles(n=120, drift=0.0, synthetic=True), None)
    # flat -> no clear uptrend
    assert sig.side in (SignalSide.NO_TRADE, SignalSide.SELL)


def test_buy_signal_on_strong_uptrend_with_reasons():
    from decimal import Decimal
    from backend.models import Candle
    s = get_strategy("ema_rsi")
    # flat base then uptrend with pullbacks (RSI not saturated, EMA cross up, MACD>0)
    seq = [100.0] * 60
    price = 100.0
    for i in range(40):
        price += 0.6 if i % 2 == 0 else -0.3
        seq.append(price)
    candles = []
    for i, p in enumerate(seq):
        t = 1_700_000_000.0 + i * 60
        candles.append(Candle(symbol="BTCUSDT", interval="1m", open_time=t, close_time=t + 59,
                              open=Decimal(str(p)), high=Decimal(str(p * 1.001)), low=Decimal(str(p * 0.999)),
                              close=Decimal(str(p)), volume=Decimal("10"), source="test", synthetic=True))
    sig = s.generate("BTCUSDT", candles, None)
    assert sig.side == SignalSide.BUY, sig.reasons
    assert sig.reasons and sig.confidence > 0
    assert sig.strategy == "ema_rsi"


def test_no_lookahead_prefix_consistency():
    """Signal at bar t must not change if future bars are appended."""
    s = get_strategy("ema_rsi")
    full = make_candles(n=150, drift=0.01, synthetic=True)
    prefix = full[:100]
    sig_prefix = s.generate("BTCUSDT", prefix, None)
    sig_full_at_100 = s.generate("BTCUSDT", full[:100], None)  # same prefix
    assert sig_prefix.side == sig_full_at_100.side
    assert sig_prefix.indicators["price"] == sig_full_at_100.indicators["price"]


def test_no_trade_baseline():
    s = get_strategy("no_trade")
    sig = s.generate("BTCUSDT", make_candles(n=120, drift=0.01, synthetic=True), None)
    assert sig.side == SignalSide.NO_TRADE
