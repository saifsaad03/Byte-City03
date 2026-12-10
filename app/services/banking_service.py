from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import AccountModel, ConfirmedFraudPayeeModel, HoldModel
from app.models.event import MONEY_IN_TYPES, EventType, EventValidationError
from app.rule_engine.compiler import CompiledRuleset
from app.rule_engine.evaluator import evaluate_ruleset
from app.utils.helpers import dhaka_hour_key
from app.utils.money import to_decimal, to_int_taka


def available_balance_decimal(account: AccountModel) -> Decimal:
    """Return Decimal available balance (balance - reserved_balance)."""
    return to_decimal(account.balance) - to_decimal(account.reserved_balance)


async def process_money_event(
    db: AsyncSession,
    session_id: str,
    seq: int,
    ev_type: EventType,
    ts: datetime,
    raw_event: dict[str, Any],
    hold_capacity_per_hour: int,
    ruleset: CompiledRuleset | None,
    default_decision: str,
    default_reason: str,
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    """Execute the official 7-step Bank Decision Pipeline with Decimal precision."""
    account_id = raw_event["account_id"]
    amount = to_decimal(raw_event["amount"])

    cp_acc_id: str | None = None
    is_internal = (
        ev_type == EventType.TRANSFER and raw_event.get("rail") == "INTERNAL"
    )
    if ev_type == EventType.TRANSFER:
        cp_acc_id = raw_event["counterparty"]["account_id"]

    # Lock accounts in deterministic order to avoid deadlocks on INTERNAL transfers
    acc_ids_to_lock = [account_id]
    if is_internal and cp_acc_id and cp_acc_id != account_id:
        acc_ids_to_lock.append(cp_acc_id)
    acc_ids_to_lock.sort()

    res = await db.execute(
        select(AccountModel)
        .where(
            AccountModel.session_id == session_id,
            AccountModel.account_id.in_(acc_ids_to_lock),
        )
        .order_by(AccountModel.account_id.asc())
        .with_for_update()
    )
    locked_accounts = {a.account_id: a for a in res.scalars().all()}

    sender = locked_accounts.get(account_id)
    if sender is None:
        raise EventValidationError(400, "UNKNOWN_ACCOUNT", f"Unknown account_id: {account_id}")

    receiver: AccountModel | None = None
    if is_internal:
        receiver = locked_accounts.get(cp_acc_id or "")
        if receiver is None:
            raise EventValidationError(
                400, "UNKNOWN_ACCOUNT", f"Unknown INTERNAL counterparty account_id: {cp_acc_id}"
            )

    # Step 1: Money coming in (credited even into a frozen account)
    if ev_type in MONEY_IN_TYPES:
        sender.balance = to_decimal(sender.balance) + amount
        bal_after = to_int_taka(available_balance_decimal(sender))
        return {
            "decision": "APPROVE",
            "reason_codes": ["NONE"],
            "matched_rules": [],
            "actions": [],
            "balance_after": bal_after,
            "explanation": f"APPROVE {ev_type.value} credit of {to_int_taka(amount)} Taka.",
        }

    # Step 2: Frozen account
    if sender.is_frozen:
        bal_after = to_int_taka(available_balance_decimal(sender))
        return {
            "decision": "DECLINE",
            "reason_codes": ["ACCOUNT_FROZEN"],
            "matched_rules": [],
            "actions": [],
            "balance_after": bal_after,
            "explanation": f"DECLINE {ev_type.value}: account {account_id} is frozen.",
        }

    # Step 3: Funds check
    avail = available_balance_decimal(sender)
    if avail < amount:
        bal_after = to_int_taka(avail)
        return {
            "decision": "DECLINE",
            "reason_codes": ["INSUFFICIENT_FUNDS"],
            "matched_rules": [],
            "actions": [],
            "balance_after": bal_after,
            "explanation": f"DECLINE {ev_type.value}: available balance {bal_after} is less than {to_int_taka(amount)}.",
        }

    # Step 4: Rule engine
    fraud_res = await db.execute(
        select(ConfirmedFraudPayeeModel.counterparty_account_id).where(
            ConfirmedFraudPayeeModel.session_id == session_id
        )
    )
    confirmed_fraud_payees = set(fraud_res.scalars().all())

    if ruleset is not None:
        eval_res = evaluate_ruleset(
            ruleset=ruleset,
            event=raw_event,
            available_balance=to_int_taka(avail),
            history=history,
            confirmed_fraud_payees=confirmed_fraud_payees,
        )
        decision = eval_res.decision
        reason_codes = eval_res.reason_codes
        matched_rules = eval_res.matched_rules
        freeze_req = eval_res.freeze_requested
        facts = eval_res.facts
    else:
        decision = default_decision
        reason_codes = [default_reason]
        matched_rules = []
        freeze_req = False
        facts = {}

    # Step 5: Hold capacity (by Dhaka clock hour of ts)
    hour_key = dhaka_hour_key(ts)
    if decision == "HOLD":
        cnt_res = await db.execute(
            select(func.count(HoldModel.id)).where(
                HoldModel.session_id == session_id,
                HoldModel.dhaka_hour == hour_key,
            )
        )
        used_capacity = int(cnt_res.scalar_one() or 0)
        if used_capacity >= hold_capacity_per_hour:
            decision = "APPROVE"
            reason_codes = ["HOLD_CAPACITY_EXCEEDED"]

    # Step 6: Freeze
    actions: list[dict[str, str]] = []
    if decision == "DECLINE" and freeze_req:
        sender.is_frozen = True
        actions = [{"type": "FREEZE", "account_id": account_id}]

    # Step 7: Apply money effect & set balance_after
    if decision == "APPROVE":
        sender.balance = to_decimal(sender.balance) - amount
        if is_internal and receiver is not None:
            receiver.balance = to_decimal(receiver.balance) + amount
    elif decision == "HOLD":
        sender.reserved_balance = to_decimal(sender.reserved_balance) + amount
        db.add(
            HoldModel(
                session_id=session_id,
                ref_seq=seq,
                event_type=ev_type.value,
                account_id=account_id,
                counterparty_account_id=cp_acc_id,
                rail=raw_event.get("rail"),
                amount=amount,
                dhaka_hour=hour_key,
                status="OPEN",
            )
        )

    bal_after = to_int_taka(available_balance_decimal(sender))
    facts_str = ", ".join(
        f"{k}={'null' if v is None else ('true' if v is True else ('false' if v is False else v))}"
        for k, v in facts.items()
    )
    rules_str = ",".join(matched_rules) if matched_rules else "default"
    reasons_str = ",".join(reason_codes)
    explanation = (
        f"{decision} by {rules_str} ({reasons_str})"
        + (f"; facts: {facts_str}." if facts_str else ".")
    )

    return {
        "decision": decision,
        "reason_codes": reason_codes,
        "matched_rules": matched_rules,
        "actions": actions,
        "balance_after": bal_after,
        "facts": facts,
        "explanation": explanation,
    }
