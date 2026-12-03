"""Base class for all 12 agents. Independent modules; verifiable responsibilities."""

from __future__ import annotations

import time
from collections import deque
from typing import Any

from backend.core.event_bus import EventBus
from backend.models import AgentInfo, AgentMetric, AgentState, Event, EventType, Severity

MAX_KEEP = 100


def _jsonable(v):
    import json
    try:
        json.dumps(v)
        return v
    except Exception:
        return json.loads(json.dumps(v, default=str))


class BaseAgent:
    id: str = "AG-00"
    name: str = "agent"
    role: str = ""
    implemented: bool = True
    notes: str = ""

    def __init__(self, bus: EventBus | None = None):
        self.bus = bus
        self.state = AgentState.WAITING
        self.state_detail = ""
        self.last_activity_ts: float | None = None
        self.events_count = 0
        self.decisions_count = 0
        self.errors_count = 0
        self._last_events: deque[dict] = deque(maxlen=MAX_KEEP)
        self._last_decisions: deque[dict] = deque(maxlen=MAX_KEEP)
        self._metrics: dict[str, AgentMetric] = {}

    # ---- lifecycle -----------------------------------------------------
    async def start(self) -> None:
        await self.set_state(AgentState.WAITING, "started")
        if self.bus:
            await self.bus.publish(Event(
                type=EventType.AGENT_STARTED, agent=self.id,
                message=f"{self.id} {self.name} started", severity=Severity.INFO,
            ))

    # ---- state ---------------------------------------------------------
    async def set_state(self, state: AgentState, detail: str = "") -> None:
        prev = self.state
        self.state = state
        self.state_detail = detail
        self.last_activity_ts = time.time()
        if self.bus and prev != state:
            await self.bus.publish(Event(
                type=EventType.AGENT_STATE_CHANGED, agent=self.id,
                message=f"{self.id} {prev.value} -> {state.value}: {detail}",
                severity=Severity.INFO,
                data={"from": prev.value, "to": state.value, "detail": detail},
            ))

    # ---- event + decision recording ------------------------------------
    async def emit(
        self,
        type: EventType,
        message: str,
        severity: Severity = Severity.INFO,
        symbol: str | None = None,
        data: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> Event:
        ev = Event(
            type=type, agent=self.id, message=message, severity=severity,
            symbol=symbol, data=data or {}, correlation_id=correlation_id,
        )
        self.events_count += 1
        self.last_activity_ts = ev.ts
        self._last_events.append(ev.model_dump(mode="json"))
        if self.bus:
            await self.bus.publish(ev)
        return ev

    def record_decision(self, kind: str, symbol: str | None, detail: dict[str, Any], reasons: list[str]) -> None:
        self.decisions_count += 1
        self.last_activity_ts = time.time()
        self._last_decisions.append({
            "ts": self.last_activity_ts, "kind": kind, "symbol": symbol,
            "detail": detail, "reasons": reasons,
        })
        # AG-12 audit: persist every agent decision for reproducible reports.
        try:
            from backend.database import repository
            repository.save_agent_decision(self.id, kind, symbol, _jsonable(detail), reasons, self.last_activity_ts)
        except Exception:
            pass  # decision recording must never break the agent pipeline

    def set_metric(self, name: str, value: float | str | None, unit: str | None = None, note: str | None = None) -> None:
        self._metrics[name] = AgentMetric(name=name, value=value, unit=unit, note=note)

    def metrics(self) -> list[AgentMetric]:
        return list(self._metrics.values())

    def info(self) -> AgentInfo:
        return AgentInfo(
            id=self.id, name=self.name, role=self.role, state=self.state,
            state_detail=self.state_detail, last_activity_ts=self.last_activity_ts,
            events_count=self.events_count, decisions_count=self.decisions_count,
            errors_count=self.errors_count, metrics=self.metrics(),
            last_events=list(self._last_events)[-10:],
            last_decisions=list(self._last_decisions)[-10:],
            implemented=self.implemented, notes=self.notes,
        )

    async def fail(self, message: str, exc: Exception | None = None) -> None:
        self.errors_count += 1
        await self.set_state(AgentState.ERROR, message)
        await self.emit(EventType.ERROR, message, severity=Severity.ERROR,
                        data={"exception": repr(exc)} if exc else {})
