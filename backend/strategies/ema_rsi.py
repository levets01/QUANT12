"""EMA crossover + RSI filter strategy. Conservative; NO_TRADE when data insufficient.

Rules (long-only, no leverage):
  BUY  if EMA9 crosses above EMA21 (or EMA9>EMA21 rising) AND RSI14 in [rsi_buy_low, rsi_buy_high]
       AND MACD histogram > 0 AND not overbought
  SELL if EMA9 crosses below EMA21 OR RSI14 >= rsi_sell (overbought exit) OR price < EMA21*trail
  Else NO_TRADE.
Confidence is a transparent self-rating, NOT a probability of profit.
"""

from __future__ import annotations

from backend.models import Candle, Quote, Signal, SignalSide
from backend.services import indicators as ind
from backend.strategies.base import Strategy


class EmaRsiStrategy(Strategy):
    name = "ema_rsi"
    version = "0.1.0"
    params = {
        "ema_fast": 9, "ema_slow": 21, "rsi_period": 14,
        "rsi_buy_low": 45.0, "rsi_buy_high": 70.0, "rsi_sell": 75.0,
        "min_candles": 50, "max_confidence": 0.85,
    }

    def __init__(self, params: dict | None = None):
        self.params = {**self.params, **(params or {})}

    def generate(self, symbol: str, candles: list[Candle], quote: Quote | None,
                 indicators: dict | None = None) -> Signal:
        p = self.params
        closes = [float(c.close) for c in candles]
        n = len(closes)
        if n < p["min_candles"]:
            return Signal(symbol=symbol, side=SignalSide.NO_TRADE, strategy=self.name,
                          reasons=[f"insufficient data {n} < {p['min_candles']} candles"], indicators={"n": n})

        ema_fast = ind.ema(closes, p["ema_fast"])
        ema_slow = ind.ema(closes, p["ema_slow"])
        rsi_series = ind.rsi(closes, p["rsi_period"])
        m = ind.macd(closes)

        f_now, s_now = ema_fast[-1], ema_slow[-1]
        f_prev, s_prev = ema_fast[-2], ema_slow[-2]
        rsi_now = rsi_series[-1]
        hist_now = m["histogram"][-1]
        hist_prev = m["histogram"][-2] if len(m["histogram"]) >= 2 else None
        price = closes[-1]

        snap = {
            "ema_fast": f_now, "ema_slow": s_now, "rsi_14": rsi_now,
            "macd_histogram": hist_now, "price": price,
            "ema_fast_prev": f_prev, "ema_slow_prev": s_prev,
        }

        # --- SELL / exit conditions (for an existing position; strategy only proposes) ---
        cross_down = f_prev is not None and s_prev is not None and f_prev >= s_prev and f_now < s_now
        overbought = rsi_now is not None and rsi_now >= p["rsi_sell"]
        if cross_down or overbought:
            reasons = []
            if cross_down:
                reasons.append(f"EMA{p['ema_fast']} crossed below EMA{p['ema_slow']}")
            if overbought:
                reasons.append(f"RSI14={rsi_now:.1f} >= {p['rsi_sell']} overbought exit")
            return Signal(symbol=symbol, side=SignalSide.SELL, strategy=self.name, confidence=0.6,
                          reasons=reasons, indicators=snap)

        # --- BUY conditions ---
        cross_up = f_prev is not None and s_prev is not None and f_prev <= s_prev and f_now > s_now
        trend_up = f_now is not None and s_now is not None and f_now > s_now
        rsi_ok = rsi_now is not None and p["rsi_buy_low"] <= rsi_now <= p["rsi_buy_high"]
        macd_ok = hist_now is not None and hist_now > 0
        macd_rising = hist_prev is None or hist_now >= hist_prev

        if (cross_up or trend_up) and rsi_ok and macd_ok:
            conf = 0.5
            reasons = []
            if cross_up:
                conf += 0.15; reasons.append(f"EMA{p['ema_fast']} crossed above EMA{p['ema_slow']}")
            else:
                reasons.append(f"EMA{p['ema_fast']} > EMA{p['ema_slow']} (uptrend)")
            if rsi_ok:
                reasons.append(f"RSI14={rsi_now:.1f} in [{p['rsi_buy_low']},{p['rsi_buy_high']}]")
            if macd_ok:
                conf += 0.1; reasons.append(f"MACD histogram={hist_now:.4f} > 0")
            if macd_rising:
                conf += 0.05; reasons.append("MACD histogram rising")
            return Signal(symbol=symbol, side=SignalSide.BUY, strategy=self.name,
                          confidence=min(conf, p["max_confidence"]), reasons=reasons, indicators=snap)

        reasons = []
        if not (cross_up or trend_up):
            reasons.append("no uptrend (EMA fast <= slow)")
        if not rsi_ok:
            reasons.append(f"RSI14={'N/D' if rsi_now is None else round(rsi_now,1)} outside buy band")
        if not macd_ok:
            reasons.append("MACD histogram <= 0")
        return Signal(symbol=symbol, side=SignalSide.NO_TRADE, strategy=self.name, confidence=0.0,
                      reasons=reasons or ["no conditions"], indicators=snap)
