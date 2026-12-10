from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    status: str = "ok"


class ActionItem(BaseModel):
    type: str
    account_id: str


class ErrorResponse(BaseModel):
    error: str


class DecideResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    decision: str
    reason_codes: list[str]
    matched_rules: list[str]
    actions: list[ActionItem]
    balance_after: int | None = None
    facts: dict[str, Any] | None = None
    explanation: str | None = None


def ack_response() -> dict[str, Any]:
    """Exact response required for non-money events."""
    return {
        "decision": "ACK",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": [],
    }
