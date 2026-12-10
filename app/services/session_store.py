from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.rule_engine.compiler import CompiledRuleset


@dataclass
class AccountData:
    account_id: str
    customer_id: str
    balance: Decimal
    reserved_balance: Decimal = Decimal(0)
    is_frozen: bool = False

    @property
    def available_balance(self) -> Decimal:
        return self.balance - self.reserved_balance


@dataclass
class HoldData:
    ref_seq: int
    event_type: str
    account_id: str
    counterparty_account_id: str | None
    rail: str | None
    amount: Decimal
    dhaka_hour: str
    status: str = "OPEN"  # OPEN, FRAUD, LEGIT


@dataclass
class SessionData:
    session_id: str
    night_start: datetime
    night_end: datetime
    hold_capacity_per_hour: int
    gap_timeout_ms: int
    next_expected_seq: int = 1
    ended: bool = False
    active_default_decision: str = "APPROVE"
    active_default_reason: str = "NONE"
    active_ruleset: CompiledRuleset | None = None
    active_raw_ruleset: dict[str, Any] | None = None
    accounts: dict[str, AccountData] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    responses: dict[int, tuple[str, str, int, dict[str, Any]]] = field(default_factory=dict)
    holds: dict[int, HoldData] = field(default_factory=dict)
    holds_per_hour: dict[str, int] = field(default_factory=dict)
    confirmed_fraud_payees: set[str] = field(default_factory=set)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    cond: asyncio.Condition = field(default_factory=asyncio.Condition)


class InMemorySessionStore:
    """Thread/async-safe isolated in-memory store for all banking nights."""

    def __init__(self) -> None:
        self._sessions: dict[str, SessionData] = {}
        self._guard = asyncio.Lock()

    async def get(self, session_id: str) -> SessionData | None:
        async with self._guard:
            return self._sessions.get(session_id)

    async def get_or_create(self, session_id: str, factory_fn) -> tuple[SessionData, bool]:
        async with self._guard:
            existing = self._sessions.get(session_id)
            if existing is not None:
                return existing, False
            created = factory_fn()
            self._sessions[session_id] = created
            return created, True

    async def clear(self) -> None:
        async with self._guard:
            self._sessions.clear()


session_store = InMemorySessionStore()
