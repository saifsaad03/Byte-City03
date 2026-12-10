"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-10 19:00:00

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")

    op.create_table(
        "sessions",
        sa.Column("session_id", sa.String(length=128), primary_key=True),
        sa.Column("night_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("night_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hold_capacity_per_hour", sa.Integer(), nullable=False),
        sa.Column("gap_timeout_ms", sa.Integer(), nullable=False),
        sa.Column("next_expected_seq", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("active_ruleset_version", sa.String(length=64), nullable=True),
        sa.Column(
            "active_default_decision",
            sa.String(length=16),
            nullable=False,
            server_default="APPROVE",
        ),
        sa.Column(
            "active_default_reason",
            sa.String(length=64),
            nullable=False,
            server_default="NONE",
        ),
        sa.Column("ended", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.String(length=128),
            sa.ForeignKey("sessions.session_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("account_id", sa.String(length=128), nullable=False),
        sa.Column("customer_id", sa.String(length=128), nullable=False),
        sa.Column("balance", sa.Numeric(precision=24, scale=0), nullable=False),
        sa.Column(
            "reserved_balance",
            sa.Numeric(precision=24, scale=0),
            nullable=False,
            server_default="0",
        ),
        sa.Column("is_frozen", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("session_id", "account_id", name="uq_accounts_session_account"),
    )
    op.create_index("ix_accounts_session_customer", "accounts", ["session_id", "customer_id"])

    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.String(length=128),
            sa.ForeignKey("sessions.session_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("customer_id", sa.String(length=128), nullable=True),
        sa.Column("account_id", sa.String(length=128), nullable=True),
        sa.Column("card_id", sa.String(length=128), nullable=True),
        sa.Column("device_id", sa.String(length=128), nullable=True),
        sa.Column("counterparty_account_id", sa.String(length=128), nullable=True),
        sa.Column("amount", sa.Numeric(precision=24, scale=0), nullable=True),
        sa.Column("payload", json_type, nullable=False),
        sa.UniqueConstraint("session_id", "seq", name="uq_events_session_seq"),
    )
    op.create_index("ix_events_session_ts", "events", ["session_id", "ts"])
    op.create_index("ix_events_session_type", "events", ["session_id", "event_type"])

    op.create_table(
        "event_responses",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.String(length=128),
            sa.ForeignKey("sessions.session_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("canonical_payload", sa.Text(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=False),
        sa.Column("response_body", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("session_id", "seq", name="uq_event_responses_session_seq"),
    )

    op.create_table(
        "holds",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.String(length=128),
            sa.ForeignKey("sessions.session_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ref_seq", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("account_id", sa.String(length=128), nullable=False),
        sa.Column("counterparty_account_id", sa.String(length=128), nullable=True),
        sa.Column("rail", sa.String(length=32), nullable=True),
        sa.Column("amount", sa.Numeric(precision=24, scale=0), nullable=False),
        sa.Column("dhaka_hour", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="OPEN"),
        sa.UniqueConstraint("session_id", "ref_seq", name="uq_holds_session_ref_seq"),
    )
    op.create_index("ix_holds_session_hour", "holds", ["session_id", "dhaka_hour"])

    op.create_table(
        "confirmed_fraud_payees",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.String(length=128),
            sa.ForeignKey("sessions.session_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("counterparty_account_id", sa.String(length=128), nullable=False),
        sa.UniqueConstraint(
            "session_id", "counterparty_account_id", name="uq_fraud_payee_session_cp"
        ),
    )

    op.create_table(
        "rulesets",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.String(length=128),
            sa.ForeignKey("sessions.session_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("default_decision", sa.String(length=16), nullable=False),
        sa.Column("default_reason", sa.String(length=64), nullable=False),
        sa.Column("raw_ruleset", json_type, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_rulesets_session_active", "rulesets", ["session_id", "is_active"])

    op.create_table(
        "compiled_rules",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "ruleset_id",
            sa.Integer(),
            sa.ForeignKey("rulesets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rule_id", sa.String(length=128), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("stop", sa.Boolean(), nullable=False),
        sa.Column("then_decision", sa.String(length=16), nullable=False),
        sa.Column("then_reason", sa.String(length=64), nullable=False),
        sa.Column("then_freeze", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("when_ast", json_type, nullable=False),
        sa.Column("referenced_facts", json_type, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("compiled_rules")
    op.drop_index("ix_rulesets_session_active", table_name="rulesets")
    op.drop_table("rulesets")
    op.drop_table("confirmed_fraud_payees")
    op.drop_index("ix_holds_session_hour", table_name="holds")
    op.drop_table("holds")
    op.drop_table("event_responses")
    op.drop_index("ix_events_session_type", table_name="events")
    op.drop_index("ix_events_session_ts", table_name="events")
    op.drop_table("events")
    op.drop_index("ix_accounts_session_customer", table_name="accounts")
    op.drop_table("accounts")
    op.drop_table("sessions")
