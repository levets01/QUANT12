"""Async event bus. Publishers emit real events; subscribers (persistence, WS, agents) consume."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Awaitable, Callable

from backend.models import Event, EventType

logger = logging.getLogger("quant12.event_bus")

Subscriber = Callable[[Event], Awaitable[None]]


class EventBus:
    def __init__(self, history_size: int = 5000):
        self._subscribers: dict[str | None, list[Subscriber]] = defaultdict(list)
        self._history: list[Event] = []
        self._history_size = history_size
        self._lock = asyncio.Lock()
        self._queue: asyncio.Queue[Event] = asyncio.Queue()
        self._running = False
        self._worker: asyncio.Task | None = None

    def subscribe(self, subscriber: Subscriber, event_type: EventType | None = None) -> None:
        self._subscribers[event_type.value if event_type else None].append(subscriber)

    async def publish(self, event: Event) -> None:
        async with self._lock:
            self._history.append(event)
            if len(self._history) > self._history_size:
                del self._history[: len(self._history) - self._history_size]
        await self._queue.put(event)

    def publish_nowait(self, event: Event) -> None:
        self._history.append(event)
        if len(self._history) > self._history_size:
            del self._history[: len(self._history) - self._history_size]
        self._queue.put_nowait(event)

    async def _dispatch(self, event: Event) -> None:
        targets = list(self._subscribers.get(None, [])) + list(
            self._subscribers.get(event.type.value, [])
        )
        for sub in targets:
            try:
                await sub(event)
            except Exception:  # a failing subscriber must not break the pipeline
                logger.exception("subscriber failed for event %s", event.type.value)

    async def _worker_loop(self) -> None:
        while self._running:
            event = await self._queue.get()
            await self._dispatch(event)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._worker = asyncio.create_task(self._worker_loop())

    async def stop(self) -> None:
        self._running = False
        if self._worker:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None
        # drain remaining events synchronously so nothing is lost
        while not self._queue.empty():
            event = self._queue.get_nowait()
            await self._dispatch(event)

    def history(
        self,
        agent: str | None = None,
        severity: str | None = None,
        event_type: str | None = None,
        since_ts: float | None = None,
        until_ts: float | None = None,
        limit: int = 200,
    ) -> list[Event]:
        out = []
        for e in reversed(self._history):
            if agent and e.agent != agent:
                continue
            if severity and e.severity.value != severity:
                continue
            if event_type and e.type.value != event_type:
                continue
            if since_ts is not None and e.ts < since_ts:
                continue
            if until_ts is not None and e.ts > until_ts:
                continue
            out.append(e)
            if len(out) >= limit:
                break
        out.reverse()
        return out
