"""AG-10 — Strategy Engine. Evaluates quantitative strategies; emits justified signals.

Strategy logic fully separated from execution. NO_TRADE when conditions insufficient.
Every signal is persisted (AG-12). The Risk Manager (AG-09) still independently vets.
"""

from __future__ import annotations

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.models import AgentState, Candle, EventType, Quote, Severity, Signal, SignalSide
from backend.strategies import get_strategy

AGENT_ID = "AG-10"


class StrategyEngine(BaseAgent):
    id = AGENT_ID
    name = "Strategy Engine"
    role = "Evaluar estrategias cuantitativas y generar señales justificadas; NO_TRADE si no hay condiciones; separar estrategia de ejecución."

    def __init__(self, bus: EventBus | None = None, strategy_name: str = "ema_rsi", params: dict | None = None):
        super().__init__(bus)
        self.strategy = get_strategy(strategy_name, params)
        self.strategy_name = self.strategy.name

    async def evaluate(self, symbol: str, candles: list[Candle], quote: Quote | None,
                       indicators: dict | None = None) -> Signal:
        await self.set_state(AgentState.ANALYZING, f"evaluating {symbol}")
        signal = self.strategy.generate(symbol, candles, quote, indicators)
        self.record_decision("signal", symbol, signal.model_dump(mode="json"), signal.reasons)
        if signal.side == SignalSide.NO_TRADE:
            await self.emit(EventType.NO_TRADE, f"NO_TRADE {symbol}: {'; '.join(signal.reasons)}",
                            symbol=symbol, data=signal.model_dump(mode="json"))
        else:
            await self.emit(EventType.SIGNAL_DETECTED,
                            f"{signal.side.value.upper()} {symbol} conf={signal.confidence:.2f}: {'; '.join(signal.reasons)}",
                            severity=Severity.SIGNAL, symbol=symbol, data=signal.model_dump(mode="json"))
        await self.set_state(AgentState.COMPLETED, signal.side.value)
        return signal
