"""CLI: python -m backend.backtesting.run SYMBOL [interval] [n_candles] [strategy]."""

from __future__ import annotations

import asyncio
import json
import sys

from backend.backtesting.data import fetch_history
from backend.backtesting.engine import BacktestConfig, run_backtest
from backend.core.config import get_settings
from backend.database.engine import init_db


async def main() -> None:
    settings = get_settings()
    init_db(settings.db_path)
    symbol = sys.argv[1] if len(sys.argv) > 1 else "BTCUSDT"
    interval = sys.argv[2] if len(sys.argv) > 2 else "1m"
    total = int(sys.argv[3]) if len(sys.argv) > 3 else 1500
    strategy = sys.argv[4] if len(sys.argv) > 4 else "ema_rsi"
    candles = await fetch_history(symbol, interval, total, settings.binance_rest_base)
    if not candles:
        print("no historical data available; cannot backtest", file=sys.stderr)
        sys.exit(1)
    cfg = BacktestConfig(symbol=symbol, interval=interval, strategy_name=strategy,
                         fee_bps_taker=settings.fee_bps_taker, slippage_bps=settings.slippage_bps)
    result = run_backtest(candles, cfg)
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
