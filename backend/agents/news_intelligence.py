"""AG-06 — News Intelligence.

Collects relevant events from public authorized sources, recording provenance + date.
No source configured -> reports UNAVAILABLE. NEVER fabricates news.
"""

from __future__ import annotations

from backend.core.agent_base import BaseAgent
from backend.core.event_bus import EventBus
from backend.models import AgentState, EventType, Severity

AGENT_ID = "AG-06"


class NewsIntelligence(BaseAgent):
    id = AGENT_ID
    name = "News Intelligence"
    role = "Recopilar acontecimientos relevantes de fuentes públicas autorizadas; registrar procedencia y fecha."

    def __init__(self, bus: EventBus | None = None):
        super().__init__(bus)
        self.sources: list[str] = []          # configured authorized public sources (none by default)
        self.items: list[dict] = []           # collected items with provenance

    async def collect(self, symbol: str) -> dict:
        await self.set_state(AgentState.ANALYZING, f"scanning news {symbol}")
        if not self.sources:
            result = {"symbol": symbol, "available": False, "verdict": "UNAVAILABLE",
                      "reason": "no authorized public news source configured", "n_items": 0, "items": []}
            self.record_decision("news_unavailable", symbol, result, [result["reason"]])
            await self.emit(EventType.NEWS_UNAVAILABLE, "news intelligence not available (no source)",
                            severity=Severity.INFO, symbol=symbol, data=result)
            await self.set_state(AgentState.WAITING, "no source")
            return result
        # sources would be polled here; only real fetched items are recorded with provenance
        result = {"symbol": symbol, "available": True, "n_items": len(self.items), "items": self.items[-20:]}
        await self.emit(EventType.NEWS_ITEM, f"{len(self.items)} news items", symbol=symbol, data=result)
        await self.set_state(AgentState.COMPLETED, "news collected")
        return result

    def add_item(self, text: str, source: str, ts: float, url: str | None = None, symbol: str | None = None) -> None:
        """Only called with real, fetched items + provenance."""
        self.items.append({"text": text, "source": source, "ts": ts, "url": url, "symbol": symbol})
