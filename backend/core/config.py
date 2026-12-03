"""Configuration. All knobs are env-driven (QUANT12_*); defaults are conservative.

No secrets are stored in code. Paper trading is hard-wired ON; there is no real-order mode.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

TRUE_VALUES = {"1", "true", "yes", "on"}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in TRUE_VALUES


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_str(name: str, default: str) -> str:
    raw = os.environ.get(name)
    return default if raw is None or raw.strip() == "" else raw.strip()


@dataclass(frozen=True)
class RiskLimits:
    """AG-09 hard limits. Independent of any other agent; nothing can relax them at runtime."""

    max_position_pct: float = 0.40          # max notional per order vs equity (no leverage; still capped)
    max_total_exposure_pct: float = 0.50    # max total open exposure vs equity
    max_daily_loss_pct: float = 0.05        # halt trading for the day beyond this
    max_drawdown_pct: float = 0.15          # emergency halt beyond this
    max_open_positions: int = 3
    min_order_notional_usdt: str = "5.0"    # also enforced from exchange filters
    max_slippage_bps: float = 50.0
    max_spread_pct: float = 0.5             # reject if spread too wide
    min_data_points: int = 50               # min candles for strategy/technical analysis
    max_stale_age_s: float = 30.0           # quote older than this -> blocked
    max_quote_age_for_trade_s: float = 10.0
    fee_bps_taker: float = 10.0
    fee_bps_maker: float = 10.0
    reserve_pct: float = 0.0                # keep this fraction of equity uninvested
    require_verified_fx: bool = True        # block if COP->USDT source unavailable

    @classmethod
    def from_env(cls) -> "RiskLimits":
        return cls(
            max_position_pct=_env_float("QUANT12_MAX_POSITION_PCT", cls.max_position_pct),
            max_total_exposure_pct=_env_float("QUANT12_MAX_TOTAL_EXPOSURE_PCT", cls.max_total_exposure_pct),
            max_daily_loss_pct=_env_float("QUANT12_MAX_DAILY_LOSS_PCT", cls.max_daily_loss_pct),
            max_drawdown_pct=_env_float("QUANT12_MAX_DRAWDOWN_PCT", cls.max_drawdown_pct),
            max_open_positions=_env_int("QUANT12_MAX_OPEN_POSITIONS", cls.max_open_positions),
            min_order_notional_usdt=_env_str("QUANT12_MIN_ORDER_NOTIONAL_USDT", cls.min_order_notional_usdt),
            max_slippage_bps=_env_float("QUANT12_MAX_SLIPPAGE_BPS", cls.max_slippage_bps),
            max_spread_pct=_env_float("QUANT12_MAX_SPREAD_PCT", cls.max_spread_pct),
            min_data_points=_env_int("QUANT12_MIN_DATA_POINTS", cls.min_data_points),
            max_stale_age_s=_env_float("QUANT12_MAX_STALE_AGE_S", cls.max_stale_age_s),
            max_quote_age_for_trade_s=_env_float("QUANT12_MAX_QUOTE_AGE_FOR_TRADE_S", cls.max_quote_age_for_trade_s),
            fee_bps_taker=_env_float("QUANT12_FEE_BPS_TAKER", cls.fee_bps_taker),
            fee_bps_maker=_env_float("QUANT12_FEE_BPS_MAKER", cls.fee_bps_maker),
            reserve_pct=_env_float("QUANT12_RESERVE_PCT", cls.reserve_pct),
            require_verified_fx=_env_bool("QUANT12_REQUIRE_VERIFIED_FX", cls.require_verified_fx),
        )


@dataclass(frozen=True)
class Settings:
    app_name: str = "QUANT-12 Trading Desk"
    mode: str = "PAPER"                     # hard-wired; no live trading in this phase
    host: str = "127.0.0.1"                 # listen on localhost by default (security)
    port: int = 8000

    capital_inicial_cop: str = "50000"      # configurable virtual initial capital
    account_currency: str = "USDT"
    display_currency: str = "COP"

    symbols: tuple[str, ...] = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
    candle_interval: str = "1m"
    candle_limit: int = 200
    quote_poll_interval_s: float = 5.0
    cycle_interval_s: float = 10.0
    stale_quote_max_age_s: float = 30.0

    market_source: str = "binance"
    binance_rest_base: str = "https://api.binance.com"
    binance_ws_base: str = "wss://stream.binance.com:9443"
    use_websocket: bool = True
    http_timeout_s: float = 10.0
    max_retries: int = 3
    retry_backoff_s: float = 1.0
    requests_per_second: float = 5.0

    fx_cop_usdt_symbol: str = "USDTCOP"     # verified: exists on Binance spot
    fx_usdt_usd_symbol: str = "USDTUSD"     # verified: exists on Binance spot
    fx_provider_name: str = "Binance spot ticker"
    conversion_cost_bps: float = 20.0       # estimated COP<->USDT conversion cost, recorded
    fx_max_age_s: float = 120.0

    fee_bps_taker: float = 10.0
    fee_bps_maker: float = 10.0
    slippage_bps: float = 5.0
    execution_latency_ms: int = 50
    reinvest: bool = True                   # reinversión simulada configurable

    strategy_name: str = "ema_rsi"
    db_path: str = "quant.db"               # SQLite; preserves existing quant.db history
    logs_dir: str = "logs"

    admin_token: str | None = None          # if set, admin endpoints require X-Admin-Token
    allow_loopback_admin: bool = True       # loopback callers may admin when no token set

    risk: RiskLimits = field(default_factory=RiskLimits.from_env)

    @classmethod
    def from_env(cls) -> "Settings":
        symbols_raw = _env_str("QUANT12_SYMBOLS", ",".join(cls.symbols))
        symbols = tuple(s.strip().upper() for s in symbols_raw.split(",") if s.strip())
        return cls(
            host=_env_str("QUANT12_HOST", cls.host),
            port=_env_int("QUANT12_PORT", cls.port),
            capital_inicial_cop=_env_str("QUANT12_CAPITAL_INICIAL_COP", cls.capital_inicial_cop),
            account_currency=_env_str("QUANT12_ACCOUNT_CURRENCY", cls.account_currency),
            display_currency=_env_str("QUANT12_DISPLAY_CURRENCY", cls.display_currency),
            symbols=symbols or cls.symbols,
            candle_interval=_env_str("QUANT12_CANDLE_INTERVAL", cls.candle_interval),
            candle_limit=_env_int("QUANT12_CANDLE_LIMIT", cls.candle_limit),
            quote_poll_interval_s=_env_float("QUANT12_QUOTE_POLL_INTERVAL_S", cls.quote_poll_interval_s),
            cycle_interval_s=_env_float("QUANT12_CYCLE_INTERVAL_S", cls.cycle_interval_s),
            stale_quote_max_age_s=_env_float("QUANT12_STALE_QUOTE_MAX_AGE_S", cls.stale_quote_max_age_s),
            market_source=_env_str("QUANT12_MARKET_SOURCE", cls.market_source),
            binance_rest_base=_env_str("QUANT12_BINANCE_REST_BASE", cls.binance_rest_base),
            binance_ws_base=_env_str("QUANT12_BINANCE_WS_BASE", cls.binance_ws_base),
            use_websocket=_env_bool("QUANT12_USE_WEBSOCKET", cls.use_websocket),
            http_timeout_s=_env_float("QUANT12_HTTP_TIMEOUT_S", cls.http_timeout_s),
            max_retries=_env_int("QUANT12_MAX_RETRIES", cls.max_retries),
            retry_backoff_s=_env_float("QUANT12_RETRY_BACKOFF_S", cls.retry_backoff_s),
            requests_per_second=_env_float("QUANT12_REQUESTS_PER_SECOND", cls.requests_per_second),
            fx_cop_usdt_symbol=_env_str("QUANT12_FX_COP_USDT_SYMBOL", cls.fx_cop_usdt_symbol),
            fx_usdt_usd_symbol=_env_str("QUANT12_FX_USDT_USD_SYMBOL", cls.fx_usdt_usd_symbol),
            conversion_cost_bps=_env_float("QUANT12_CONVERSION_COST_BPS", cls.conversion_cost_bps),
            fx_max_age_s=_env_float("QUANT12_FX_MAX_AGE_S", cls.fx_max_age_s),
            fee_bps_taker=_env_float("QUANT12_FEE_BPS_TAKER", cls.fee_bps_taker),
            fee_bps_maker=_env_float("QUANT12_FEE_BPS_MAKER", cls.fee_bps_maker),
            slippage_bps=_env_float("QUANT12_SLIPPAGE_BPS", cls.slippage_bps),
            execution_latency_ms=_env_int("QUANT12_EXECUTION_LATENCY_MS", cls.execution_latency_ms),
            reinvest=_env_bool("QUANT12_REINVEST", cls.reinvest),
            strategy_name=_env_str("QUANT12_STRATEGY", cls.strategy_name),
            db_path=_env_str("QUANT12_DB_PATH", cls.db_path),
            logs_dir=_env_str("QUANT12_LOGS_DIR", cls.logs_dir),
            admin_token=os.environ.get("QUANT12_ADMIN_TOKEN") or None,
            allow_loopback_admin=_env_bool("QUANT12_ALLOW_LOOPBACK_ADMIN", cls.allow_loopback_admin),
            risk=RiskLimits.from_env(),
        )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings.from_env()
    return _settings


def reset_settings() -> None:
    global _settings
    _settings = None
