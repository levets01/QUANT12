"""Backtesting engine. Real historical data. NO look-ahead. Costs always included.

Rules:
  - chronological iteration; a signal at the CLOSE of bar t is executed at the OPEN of bar t+1
  - commissions + slippage applied on both sides; min notional/lot respected
  - train/validation/test split by time (no shuffling)
  - baselines: buy-and-hold and no-trade
  - experiment params + version + data provenance recorded (reproducible)
  - no synthetic data unless explicitly flagged (tests only)
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass
from decimal import Decimal

from backend.backtesting.metrics import max_drawdown_pct, sharpe_like
from backend.core.money import D, quantize_crypto, round_down_to_step
from backend.database import repository
from backend.database.models import ExperimentRow
from backend.models import Candle, SignalSide
from backend.strategies import get_strategy

BACKTEST_VERSION = "0.1.0"


@dataclass
class BacktestConfig:
    symbol: str
    interval: str = "1m"
    strategy_name: str = "ema_rsi"
    strategy_params: dict | None = None
    initial_capital_usdt: Decimal = Decimal("1000")
    fee_bps_taker: float = 10.0
    slippage_bps: float = 5.0
    position_pct: float = 0.10            # fraction of equity per trade (no leverage)
    train_pct: float = 0.6
    validation_pct: float = 0.2
    # test_pct = remainder
    step_size: Decimal = Decimal("0.00001")
    min_notional: Decimal = Decimal("5")
    warmup_candles: int = 60
    persist_experiment: bool = True


def _hash_candles(candles: list[Candle]) -> str:
    h = hashlib.sha256()
    for c in candles:
        h.update(f"{c.open_time},{c.open},{c.high},{c.low},{c.close},{c.volume}".encode())
    return h.hexdigest()[:16]


def _simulate(candles: list[Candle], strategy, cfg: BacktestConfig, allow_trade: bool = True) -> dict:
    """Chronological simulation. Signal at close t -> execute at open t+1. No look-ahead."""
    fee_factor = D(str(cfg.fee_bps_taker)) / Decimal(10000)
    slip_factor = D(str(cfg.slippage_bps)) / Decimal(10000)
    cash = D(cfg.initial_capital_usdt)
    qty_held = Decimal(0)
    entry_price = Decimal(0)
    entry_fee = Decimal(0)
    fees_total = Decimal(0)
    trades: list[dict] = []
    equity_curve: list[Decimal] = [cash]
    returns: list[float] = []
    n = len(candles)
    history: list[Candle] = []

    pending_signal = None
    for i in range(cfg.warmup_candles, n):
        bar = candles[i]
        # 1) execute pending signal from previous bar at THIS bar's open (no look-ahead)
        if pending_signal is not None and allow_trade:
            exec_price_base = D(bar.open)
            if pending_signal == SignalSide.BUY and qty_held == 0 and cash > 0:
                exec_price = exec_price_base * (1 + slip_factor)
                notional_cap = (cash + qty_held * exec_price) * D(str(cfg.position_pct))
                spendable = min(cash, notional_cap)
                buy_qty = round_down_to_step(spendable / exec_price, cfg.step_size)
                notional = buy_qty * exec_price
                fee = notional * fee_factor
                if notional >= cfg.min_notional and buy_qty > 0 and cash >= notional + fee:
                    cash -= notional + fee
                    fees_total += fee
                    qty_held = buy_qty; entry_price = exec_price; entry_fee = fee
            elif pending_signal == SignalSide.SELL and qty_held > 0:
                exec_price = exec_price_base * (1 - slip_factor)
                proceeds = qty_held * exec_price
                fee = proceeds * fee_factor
                cash += proceeds - fee
                fees_total += fee
                pnl = proceeds - fee - (qty_held * entry_price + entry_fee)
                trades.append({"entry_price": str(entry_price), "exit_price": str(exec_price),
                               "qty": str(qty_held), "pnl_usdt": str(pnl.quantize(Decimal("0.00000001"))),
                               "exit_ts": bar.open_time})
                qty_held = Decimal(0)
            pending_signal = None

        # 2) generate signal at CLOSE of bar t using only history up to and incl. t
        history.append(bar)
        sig = strategy.generate(bar.symbol, list(history), None, None)
        if sig.side in (SignalSide.BUY, SignalSide.SELL):
            pending_signal = sig.side

        # 3) mark-to-market equity at close
        equity = cash + qty_held * D(bar.close)
        if len(equity_curve) and equity_curve[-1] > 0:
            returns.append(float(equity / equity_curve[-1] - 1))
        equity_curve.append(equity)

    # close any open position at last close for reporting (no pending execution after end)
    if qty_held > 0:
        last_close = D(candles[-1].close)
        proceeds = qty_held * last_close * (1 - slip_factor)
        fee = proceeds * fee_factor
        cash += proceeds - fee
        fees_total += fee
        pnl = proceeds - fee - (qty_held * entry_price + entry_fee)
        trades.append({"entry_price": str(entry_price), "exit_price": str(last_close * (1 - slip_factor)),
                       "qty": str(qty_held), "pnl_usdt": str(pnl.quantize(Decimal("0.00000001"))),
                       "exit_ts": candles[-1].close_time, "forced_close_at_end": True})
        equity_curve.append(cash)
        qty_held = Decimal(0)

    final_equity = cash + qty_held * D(candles[-1].close)
    initial = D(cfg.initial_capital_usdt)
    n_closed = len(trades)
    wins = [t for t in trades if D(t["pnl_usdt"]) > 0]
    losses = [t for t in trades if D(t["pnl_usdt"]) < 0]
    gross_win = sum((D(t["pnl_usdt"]) for t in wins), Decimal(0))
    gross_loss = -sum((D(t["pnl_usdt"]) for t in losses), Decimal(0))
    return {
        "final_equity_usdt": money(final_equity),
        "net_pnl_usdt": money(final_equity - initial),
        "net_return_pct": pct(final_equity - initial, initial),
        "fees_paid_usdt": money(fees_total),
        "n_closed_trades": n_closed,
        "win_rate_pct": round(len(wins) / n_closed * 100, 2) if n_closed else None,
        "profit_factor": round(float(gross_win / gross_loss), 4) if n_closed and gross_loss > 0 else None,
        "max_drawdown_pct": max_drawdown_pct(equity_curve),
        "sharpe_like": sharpe_like(returns),
        "sample_sufficient": n_closed >= 20,   # honesty: not "validated" on a few trades
        "trades": trades,
    }


def _baseline_buy_hold(candles: list[Candle], cfg: BacktestConfig, start_idx: int) -> dict:
    if start_idx >= len(candles) - 1:
        return {"net_return_pct": None}
    initial = D(cfg.initial_capital_usdt)
    slip = D(str(cfg.slippage_bps)) / Decimal(10000); fee = D(str(cfg.fee_bps_taker)) / Decimal(10000)
    buy_px = D(candles[start_idx].open) * (1 + slip)
    qty = round_down_to_step(initial / buy_px, cfg.step_size)
    spent = qty * buy_px; entry_fee = spent * fee
    cash = initial - spent - entry_fee
    exit_px = D(candles[-1].close) * (1 - slip)
    proceeds = qty * exit_px; exit_fee = proceeds * fee
    final = cash + proceeds - exit_fee
    curve = [initial + (qty * D(candles[i].close) + cash - initial) for i in range(start_idx, len(candles))]
    return {"net_return_pct": pct(final - initial, initial), "net_pnl_usdt": money(final - initial),
            "max_drawdown_pct": max_drawdown_pct(curve), "fees_paid_usdt": money(entry_fee + exit_fee)}


def _baseline_no_trade(candles: list[Candle], cfg: BacktestConfig) -> dict:
    return {"net_return_pct": 0.0, "net_pnl_usdt": "0.00000000", "max_drawdown_pct": 0.0, "fees_paid_usdt": "0.00000000"}


def run_backtest(candles: list[Candle], cfg: BacktestConfig) -> dict:
    if len(candles) < cfg.warmup_candles + 10:
        raise ValueError(f"not enough candles {len(candles)} for warmup {cfg.warmup_candles}")
    strategy = get_strategy(cfg.strategy_name, cfg.strategy_params)

    n = len(candles)
    train_end = cfg.warmup_candles + int((n - cfg.warmup_candles) * cfg.train_pct)
    val_end = train_end + int((n - cfg.warmup_candles) * cfg.validation_pct)

    # out-of-sample evaluation on test segment; signals warmup uses only past data within segment
    test_segment = candles[max(cfg.warmup_candles, val_end - cfg.warmup_candles):]
    full = _simulate(candles, strategy, cfg)                       # full-period (informational)
    test = _simulate(test_segment, strategy, cfg)                  # out-of-sample test segment
    bh_start = max(cfg.warmup_candles, val_end - cfg.warmup_candles)

    result = {
        "strategy": cfg.strategy_name, "strategy_version": strategy.version, "strategy_params": strategy.params,
        "backtest_version": BACKTEST_VERSION, "symbol": cfg.symbol, "interval": cfg.interval,
        "n_candles": n, "data_start": candles[0].open_time, "data_end": candles[-1].close_time,
        "data_source": candles[0].source, "synthetic_data": candles[0].synthetic,
        "data_hash": _hash_candles(candles),
        "costs": {"fee_bps_taker": cfg.fee_bps_taker, "slippage_bps": cfg.slippage_bps,
                  "position_pct": cfg.position_pct, "step_size": str(cfg.step_size), "min_notional": str(cfg.min_notional)},
        "split": {"train_pct": cfg.train_pct, "validation_pct": cfg.validation_pct,
                  "test_pct": round(1 - cfg.train_pct - cfg.validation_pct, 4),
                  "warmup_candles": cfg.warmup_candles, "no_shuffle": True, "no_lookahead": True},
        "initial_capital_usdt": money(D(cfg.initial_capital_usdt)),
        "full_period": _strip(full), "out_of_sample_test": _strip(test),
        "baselines_test_segment": {
            "buy_and_hold": _baseline_buy_hold(candles, cfg, bh_start),
            "no_trade": _baseline_no_trade(candles, cfg),
        },
        "caveats": ["Past performance != future results.", "Simulated fills; real execution has more slippage/latency.",
                    "NOT proof of sustainable net profitability.", "N/D = insufficient data."],
    }
    if cfg.persist_experiment:
        _persist_experiment(result, cfg)
    return result


def _persist_experiment(result: dict, cfg: BacktestConfig) -> None:
    try:
        repository.save_experiment(ExperimentRow(
            id=uuid.uuid4().hex, ts=time.time(), name=f"backtest_{cfg.strategy_name}", version=BACKTEST_VERSION,
            params_json=json.dumps({"strategy_params": strategy_params(result), "costs": result["costs"],
                                    "split": result["split"], "config": {"symbol": cfg.symbol, "interval": cfg.interval}}, default=str),
            data_json=json.dumps({k: result[k] for k in ("data_source", "data_hash", "n_candles", "data_start", "data_end", "synthetic_data")}, default=str),
            results_json=json.dumps({"out_of_sample_test": result["out_of_sample_test"], "baselines_test_segment": result["baselines_test_segment"]}, default=str),
            synthetic_data=1 if result["synthetic_data"] else 0,
        ))
    except Exception:
        pass


def strategy_params(result: dict) -> dict:
    return result.get("strategy_params", {})


def _strip(sim: dict) -> dict:
    out = {k: v for k, v in sim.items() if k != "trades"}
    out["n_trades_detail"] = len(sim.get("trades", []))
    return out


def money(v: Decimal) -> str:
    return format(quantize_crypto(D(v)), "f")


def pct(num: Decimal, den: Decimal) -> float | None:
    if den == 0:
        return None
    return round(float(num / den * 100), 4)
