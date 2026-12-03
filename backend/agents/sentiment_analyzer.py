"""AG-05 — Sentiment Analyzer.

Evaluates sentiment ONLY from verifiable sources. With no verified source configured
it reports analysis NOT AVAILABLE. Never fabricates sentiment. No LLM inventing data.
Simple transparent lexicon scoring over provided, provenance-tracked text items.
"""

from __future__ import annotations

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.models import AgentState, EventType, Severity

AGENT_ID = "AG-05"

_POSITIVE = {"bullish", "surge", "rally", "gain", "gains", "up", "high", "record", "adoption",
             "approval", "approved", "growth", "profit", "optimistic", "breakout", "strong"}
_NEGATIVE = {"bearish", "crash", "dump", "loss", "losses", "down", "low", "ban", "banned",
             "hack", "exploit", "fraud", "scam", "lawsuit", "sell-off", "selloff", "weak",
             "fear", "liquidation", "default", "investigation"}


class SentimentAnalyzer(BaseAgent):
    id = AGENT_ID
    name = "Sentiment Analyzer"
    role = "Evaluar sentimiento con fuentes verificables; informar si no está disponible."

    def __init__(self, bus: EventBus | None = None):
        super().__init__(bus)
        self.verified_sources: list[str] = []   # configured verifiable source adapters

    async def analyze(self, symbol: str, items: list[dict] | None = None) -> dict:
        """items: provenance-tracked text items [{text, source, ts, url}]. Empty -> unavailable."""
        await self.set_state(AgentState.ANALYZING, f"sentiment {symbol}")
        items = items or []
        verified = [i for i in items if i.get("source") and i.get("text")]
        if not verified and not self.verified_sources:
            result = {"symbol": symbol, "available": False, "verdict": "UNAVAILABLE",
                      "reason": "no verifiable sentiment source configured", "score": None, "n_items": 0}
            self.record_decision("sentiment_unavailable", symbol, result, [result["reason"]])
            await self.emit(EventType.SENTIMENT_UNAVAILABLE, "sentiment analysis not available (no verified source)",
                            severity=Severity.INFO, symbol=symbol, data=result)
            await self.set_state(AgentState.WAITING, "no source")
            return result
        scores = [_lexicon_score(i["text"]) for i in verified]
        score = sum(scores) / len(scores) if scores else 0.0
        result = {"symbol": symbol, "available": True, "score": round(score, 4), "n_items": len(verified),
                  "sources": sorted({i["source"] for i in verified}),
                  "verdict": "POSITIVE" if score > 0.1 else "NEGATIVE" if score < -0.1 else "NEUTRAL",
                  "method": "transparent_lexicon_over_verified_items"}
        self.record_decision("sentiment_analysis", symbol, result, [])
        await self.emit(EventType.SENTIMENT_ANALYSIS, f"sentiment {result['verdict']} score={score:.3f}",
                        severity=Severity.INFO, symbol=symbol, data=result)
        await self.set_state(AgentState.COMPLETED, result["verdict"])
        return result


def _lexicon_score(text: str) -> float:
    words = {w.strip(".,!?;:()\"'").lower() for w in text.split()}
    pos = len(words & _POSITIVE); neg = len(words & _NEGATIVE)
    if pos + neg == 0:
        return 0.0
    return (pos - neg) / (pos + neg)
