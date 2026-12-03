"""Strategy registry."""

from backend.strategies.base import Strategy
from backend.strategies.ema_rsi import EmaRsiStrategy
from backend.strategies.no_trade import NoTradeStrategy

STRATEGIES = {"ema_rsi": EmaRsiStrategy, "no_trade": NoTradeStrategy}


def get_strategy(name: str, params: dict | None = None) -> Strategy:
    cls = STRATEGIES.get(name, EmaRsiStrategy)
    if name == "no_trade":
        return cls()
    return cls(params) if params else cls()


__all__ = ["Strategy", "EmaRsiStrategy", "NoTradeStrategy", "get_strategy", "STRATEGIES"]
