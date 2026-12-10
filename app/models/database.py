from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JSONB_VARIANT = JSONB().with_variant(JSON(), "sqlite")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """SQLAlchemy declarative base."""


class SessionModel(Base):
    __tablename__ = "sessions"

    session_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    night_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    night_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hold_capacity_per_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    gap_timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    next_expected_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    active_ruleset_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    active_default_decision: Mapped[str] = mapped_column(
        String(16), nullable=False, default="APPROVE"
    )
    active_default_reason: Mapped[str] = mapped_column(
        String(64), nullable=False, default="NONE"
    )
    ended: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class AccountModel(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("session_id", "account_id", name="uq_accounts_session_account"),
        Index("ix_accounts_session_customer", "session_id", "customer_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("sessions.session_id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[str] = mapped_column(String(128), nullable=False)
    customer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    balance: Mapped[Decimal] = mapped_column(Numeric(24, 0), nullable=False)
    reserved_balance: Mapped[Decimal] = mapped_column(
        Numeric(24, 0), nullable=False, default=Decimal(0)
    )
    is_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class EventModel(Base):
    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_events_session_seq"),
        Index("ix_events_session_ts", "session_id", "ts"),
        Index("ix_events_session_type", "session_id", "event_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("sessions.session_id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    customer_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    card_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    device_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    counterparty_account_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(24, 0), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False)


class EventResponseModel(Base):
    __tablename__ = "event_responses"
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_event_responses_session_seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("sessions.session_id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_payload: Mapped[str] = mapped_column(Text, nullable=False)
    http_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class HoldModel(Base):
    __tablename__ = "holds"
    __table_args__ = (
        UniqueConstraint("session_id", "ref_seq", name="uq_holds_session_ref_seq"),
        Index("ix_holds_session_hour", "session_id", "dhaka_hour"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("sessions.session_id", ondelete="CASCADE"), nullable=False
    )
    ref_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    account_id: Mapped[str] = mapped_column(String(128), nullable=False)
    counterparty_account_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    rail: Mapped[str | None] = mapped_column(String(32), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(24, 0), nullable=False)
    dhaka_hour: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")


class ConfirmedFraudPayeeModel(Base):
    __tablename__ = "confirmed_fraud_payees"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "counterparty_account_id", name="uq_fraud_payee_session_cp"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("sessions.session_id", ondelete="CASCADE"), nullable=False
    )
    counterparty_account_id: Mapped[str] = mapped_column(String(128), nullable=False)


class RulesetModel(Base):
    __tablename__ = "rulesets"
    __table_args__ = (Index("ix_rulesets_session_active", "session_id", "is_active"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("sessions.session_id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    default_decision: Mapped[str] = mapped_column(String(16), nullable=False)
    default_reason: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_ruleset: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CompiledRuleModel(Base):
    __tablename__ = "compiled_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ruleset_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("rulesets.id", ondelete="CASCADE"), nullable=False
    )
    rule_id: Mapped[str] = mapped_column(String(128), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    stop: Mapped[bool] = mapped_column(Boolean, nullable=False)
    then_decision: Mapped[str] = mapped_column(String(16), nullable=False)
    then_reason: Mapped[str] = mapped_column(String(64), nullable=False)
    then_freeze: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    when_ast: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False)
    referenced_facts: Mapped[list[str]] = mapped_column(JSONB_VARIANT, nullable=False)
