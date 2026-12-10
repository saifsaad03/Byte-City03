from __future__ import annotations

import asyncio
import time
from typing import Dict


class SequenceCoordinator:
    """In-process async wakeup coordinator and per-session mutex for out-of-order events."""

    def __init__(self) -> None:
        self._conditions: Dict[str, asyncio.Condition] = {}
        self._locks: Dict[str, asyncio.Lock] = {}
        self._guard = asyncio.Lock()

    async def get_session_lock(self, session_id: str) -> asyncio.Lock:
        async with self._guard:
            lock = self._locks.get(session_id)
            if lock is None:
                lock = asyncio.Lock()
                self._locks[session_id] = lock
            return lock

    async def get_condition(self, session_id: str) -> asyncio.Condition:
        async with self._guard:
            cond = self._conditions.get(session_id)
            if cond is None:
                cond = asyncio.Condition()
                self._conditions[session_id] = cond
            return cond

    async def notify(self, session_id: str) -> None:
        cond = await self.get_condition(session_id)
        async with cond:
            cond.notify_all()

    async def wait_until(
        self,
        session_id: str,
        check_fn,
        timeout_ms: int,
    ) -> None:
        """Wait until check_fn() returns True or timeout_ms elapses without holding DB locks."""
        cond = await self.get_condition(session_id)
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        async with cond:
            while True:
                if await check_fn():
                    return
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return
                try:
                    await asyncio.wait_for(cond.wait(), timeout=remaining)
                except asyncio.TimeoutError:
                    return


sequence_coordinator = SequenceCoordinator()
