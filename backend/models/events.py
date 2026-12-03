"""Event contracts. Every emitted event is real: nothing is fabricated."""

from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Severity(str, Enum):
    DEBUG = "debug"
    INFO = "info"
    SIGNAL = "signal"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class EventType(str, Enum):
    # system lifecycle
    SYSTEM_STARTED = "system_started"
    SYSTEM_STOPPED = "system_stopped"
    AGENT_STARTED = "agent_started"
    AGENT_STATE_CHANGED = "agent_state_changed"
    HEARTBEAT = "heartbeat"
    ERROR = "error"
    RECONNECT = "reconnect"
    # market data
    QUOTE_RECEIVED = "quote_received"
    CANDLE_CLOSED = "candle_closed"
    CANDLE_UPDATE = "candle_update"
    DATA_STALE = "data_stale"
    DATA_INVALID = "data_invalid"
    DATA_SOURCE_FAILED = "data_source_failed"
    ORDERBOOK_UPDATE = "orderbook_update"
    # analysis
    TECHNICAL_ANALYSIS = "technical_analysis"
    LIQUIDITY_ANALYSIS = "liquidity_analysis"
    ARBITRAGE_CHECK = "arbitrage_check"
    SENTIMENT_ANALYSIS = "sentiment_analysis"
    SENTIMENT_UNAVAILABLE = "sentiment_unavailable"
    NEWS_ITEM = "news_item"
    NEWS_UNAVAILABLE = "news_unavailable"
    FRAUD_CHECK = "fraud_check"
    # strategy & risk
    SIGNAL_DETECTED = "signal_detected"
    NO_TRADE = "no_trade"
    RISK_DECISION = "risk_decision"
    ORDER_REJECTED = "order_rejected"
    EMERGENCY_STOP = "emergency_stop"
    EMERGENCY_RESUMED = "emergency_resumed"
    KILL_SWITCH = "kill_switch"
    # capital & execution
    CAPITAL_UPDATE = "capital_update"
    FX_RATE = "fx_rate"
    FX_UNAVAILABLE = "fx_unavailable"
    ORDER_SUBMITTED = "order_submitted"
    ORDER_FILLED = "order_filled"
    ORDER_PARTIAL_FILL = "order_partial_fill"
    ORDER_CANCELLED = "order_cancelled"
    ORDER_DUPLICATE_BLOCKED = "order_duplicate_blocked"
    FEE_CHARGED = "fee_charged"
    POSITION_OPENED = "position_opened"
    POSITION_CLOSED = "position_closed"
    # audit
    PERFORMANCE_REPORT = "performance_report"
    DECISION_RECORDED = "decision_recorded"


class Event(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ts: float = Field(default_factory=time.time)
    type: EventType
    agent: str = "CORE"                      # agent id ("AG-01".."AG-12") or "CORE"
    severity: Severity = Severity.INFO
    message: str = ""
    symbol: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str | None = None

    def to_log_line(self) -> str:
        sym = f" {self.symbol}" if self.symbol else ""
        return f"{self.ts:.3f} [{self.severity.value.upper()}] [{self.agent}]{sym} {self.type.value}: {self.message}"
