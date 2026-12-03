"""AG-07 — Fraud Detector.

Identifies risk indicators: price spikes, volume anomalies, concentration, manipulation
signs. NEVER claims an asset is completely safe. Outputs risk flags + confidence, not safety.
"""

from __future__ import annotations

import statistics

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.models import AgentState, Candle, EventType, Quote, Severity

AGENT_ID = "AG-07"


class FraudDetector(BaseAgent):
    id = AGENT_ID
    name = "Fraud Detector"
    role = "Identificar indicadores de riesgo, manipulación, concentración y posibles fraudes; nunca afirmar seguridad total."

    def __init__(self, bus: EventBus | None = None, spike_z: float = 4.0, volume_z: float = 5.0):
        super().__init__(bus)
        self.spike_z = spike_z
        self.volume_z = volume_z

    async def analyze(self, symbol: str, candles: list[Candle], quote: Quote | None = None,
                      concentration_pct: float | None = None) -> dict:
        await self.set_state(AgentState.ANALYZING, f"fraud scan {symbol}")
        flags: list[str] = []
        closes = [float(c.close) for c in candles]
        vols = [float(c.volume) for c in candles]

        if len(closes) >= 20:
            rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes)) if closes[i - 1] > 0]
            if len(rets) >= 10:
                mu = statistics.mean(rets); sd = statistics.pstdev(rets)
                if sd > 0 and abs(rets[-1] - mu) / sd > self.spike_z:
                    flags.append(f"price spike z={abs(rets[-1]-mu)/sd:.1f}")
            v_mu = statistics.mean(vols[:-1] or vols); v_sd = statistics.pstdev(vols[:-1] or vols)
            if v_sd > 0 and vols[-1] > v_mu + self.volume_z * v_sd:
                flags.append(f"volume anomaly z={(vols[-1]-v_mu)/v_sd:.1f}")
        if quote is not None and float(quote.spread_pct) > 1.0:
            flags.append(f"abnormally wide spread {float(quote.spread_pct):.2f}%")
        if concentration_pct is not None and concentration_pct > 50.0:
            flags.append(f"asset concentration {concentration_pct:.1f}% > 50%")
        # stale/low-liquidity
        if len(candles) >= 5 and sum(vols[-5:]) == 0:
            flags.append("no recent volume")

        result = {
            "symbol": symbol, "risk_flags": flags, "n_flags": len(flags),
            "verdict": "ELEVATED_RISK" if flags else "NO_FLAGS_DETECTED",
            # explicit honesty:
            "safe": None, "note": "absence of flags != proof of safety; not a guarantee",
        }
        self.record_decision("fraud_check", symbol, result, flags)
        await self.emit(EventType.FRAUD_CHECK, f"fraud scan {'flags=' + str(flags) if flags else 'no flags'}",
                        severity=Severity.WARNING if flags else Severity.INFO, symbol=symbol, data=result)
        await self.set_state(AgentState.COMPLETED, result["verdict"])
        return result
