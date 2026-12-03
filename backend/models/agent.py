"""Agent contracts."""

from __future__ import annotations

import time
from enum import Enum

from pydantic import BaseModel, Field


class AgentState(str, Enum):
    WAITING = "waiting"          # esperando
    ANALYZING = "analyzing"      # analizando
    COMPLETED = "completed"      # completado
    BLOCKED = "blocked"          # bloqueado
    DISCONNECTED = "disconnected"  # desconectado
    ERROR = "error"              # error


class AgentMetric(BaseModel):
    name: str
    value: float | str | None
    unit: str | None = None
    note: str | None = None


class AgentInfo(BaseModel):
    id: str                      # "AG-01" .. "AG-12"
    name: str
    role: str
    state: AgentState = AgentState.WAITING
    state_detail: str = ""
    last_activity_ts: float | None = None
    events_count: int = 0
    decisions_count: int = 0
    errors_count: int = 0
    metrics: list[AgentMetric] = Field(default_factory=list)
    last_events: list[dict] = Field(default_factory=list)
    last_decisions: list[dict] = Field(default_factory=list)
    implemented: bool = True     # honesty: partial vs full
    notes: str = ""

    def touch(self) -> None:
        self.last_activity_ts = time.time()
