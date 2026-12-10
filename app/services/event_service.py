from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from app.models.event import (
    MONEY_IN_TYPES,
    MONEY_TYPES,
    EventType,
    EventValidationError,
    ParsedEvent,
)
from app.models.response import ack_response
from app.rule_engine.compiler import CompilationError, compile_ruleset
from app.rule_engine.evaluator import evaluate_ruleset
from app.services.session_store import AccountData, HoldData, SessionData, session_store
from app.utils.helpers import (
    canonical_json,
    dhaka_hour_key,
    parse_dhaka_timestamp,
    payload_hash,
)
from app.utils.money import to_decimal, to_int_taka

logger = logging.getLogger("night_watch")


def _process_analyst_verdict_mem(sess: SessionData, ref_seq: int, verdict: str) -> None:
    if verdict == "FRAUD":
        for ev in sess.events:
            if ev.get("seq") == ref_seq and ev.get("type") == "TRANSFER":
                cp_acc = ev.get("counterparty", {}).get("account_id")
                if cp_acc:
                    sess.confirmed_fraud_payees.add(cp_acc)
                break

    hold = sess.holds.get(ref_seq)
    if hold is None or hold.status != "OPEN":
        return

    sender = sess.accounts.get(hold.account_id)
    if sender is None:
        return

    if verdict == "FRAUD":
        sender.reserved_balance -= hold.amount
        hold.status = "FRAUD"
    elif verdict == "LEGIT":
        sender.reserved_balance -= hold.amount
        sender.balance -= hold.amount
        if (
            hold.event_type == "TRANSFER"
            and hold.rail == "INTERNAL"
            and hold.counterparty_account_id
            and hold.counterparty_account_id in sess.accounts
        ):
            sess.accounts[hold.counterparty_account_id].balance += hold.amount
        hold.status = "LEGIT"


def _process_money_event_mem(sess: SessionData, parsed: ParsedEvent) -> dict[str, Any]:
    raw = parsed.raw
    ev_type = parsed.type
    account_id = raw["account_id"]
    amount = to_decimal(raw["amount"])

    sender = sess.accounts.get(account_id)
    if sender is None:
        raise EventValidationError(400, "UNKNOWN_ACCOUNT", f"Unknown account_id: {account_id}")

    is_internal = ev_type == EventType.TRANSFER and raw.get("rail") == "INTERNAL"
    cp_acc_id = raw["counterparty"]["account_id"] if ev_type == EventType.TRANSFER else None
    receiver: AccountData | None = None
    if is_internal:
        receiver = sess.accounts.get(cp_acc_id or "")
        if receiver is None:
            raise EventValidationError(
                400,
                "UNKNOWN_ACCOUNT",
                f"Unknown INTERNAL counterparty account_id: {cp_acc_id}",
            )

    # Step 1: Money coming in (credited even into a frozen account)
    if ev_type in MONEY_IN_TYPES:
        sender.balance += amount
        return {
            "decision": "APPROVE",
            "reason_codes": ["NONE"],
            "matched_rules": [],
            "actions": [],
            "balance_after": to_int_taka(sender.available_balance),
            "explanation": f"APPROVE {ev_type.value} credit of {to_int_taka(amount)} Taka.",
        }

    # Step 2: Frozen account
    if sender.is_frozen:
        return {
            "decision": "DECLINE",
            "reason_codes": ["ACCOUNT_FROZEN"],
            "matched_rules": [],
            "actions": [],
            "balance_after": to_int_taka(sender.available_balance),
            "explanation": f"DECLINE {ev_type.value}: account {account_id} is frozen.",
        }

    # Step 3: Funds check
    avail = sender.available_balance
    if avail < amount:
        bal_int = to_int_taka(avail)
        return {
            "decision": "DECLINE",
            "reason_codes": ["INSUFFICIENT_FUNDS"],
            "matched_rules": [],
            "actions": [],
            "balance_after": bal_int,
            "explanation": f"DECLINE {ev_type.value}: available balance {bal_int} is less than {to_int_taka(amount)}.",
        }

    # Step 4: Rule engine
    if sess.active_ruleset is not None:
        eval_res = evaluate_ruleset(
            ruleset=sess.active_ruleset,
            event=raw,
            available_balance=to_int_taka(avail),
            history=sess.events,
            confirmed_fraud_payees=sess.confirmed_fraud_payees,
        )
        decision = eval_res.decision
        reason_codes = eval_res.reason_codes
        matched_rules = eval_res.matched_rules
        freeze_req = eval_res.freeze_requested
        facts = eval_res.facts
    else:
        decision = sess.active_default_decision
        reason_codes = [sess.active_default_reason]
        matched_rules = []
        freeze_req = False
        facts = {}

    # Step 5: Hold capacity (by Dhaka clock hour of ts)
    hour_key = dhaka_hour_key(parsed.ts)
    if decision == "HOLD":
        used = sess.holds_per_hour.get(hour_key, 0)
        if used >= sess.hold_capacity_per_hour:
            decision = "APPROVE"
            reason_codes = ["HOLD_CAPACITY_EXCEEDED"]

    # Step 6: Freeze
    actions: list[dict[str, str]] = []
    if decision == "DECLINE" and freeze_req:
        sender.is_frozen = True
        actions = [{"type": "FREEZE", "account_id": account_id}]

    # Step 7: Apply money effect & set balance_after
    if decision == "APPROVE":
        sender.balance -= amount
        if is_internal and receiver is not None:
            receiver.balance += amount
    elif decision == "HOLD":
        sender.reserved_balance += amount
        sess.holds_per_hour[hour_key] = sess.holds_per_hour.get(hour_key, 0) + 1
        sess.holds[parsed.seq] = HoldData(
            ref_seq=parsed.seq,
            event_type=ev_type.value,
            account_id=account_id,
            counterparty_account_id=cp_acc_id,
            rail=raw.get("rail"),
            amount=amount,
            dhaka_hour=hour_key,
            status="OPEN",
        )

    bal_after = to_int_taka(sender.available_balance)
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


async def handle_decide_memory(parsed: ParsedEvent) -> tuple[int, dict[str, Any]]:
    """Process one validated event in memory with OOO gap waiting, duplicate replay, and lock safety."""
    session_id = parsed.session_id
    seq = parsed.seq
    ev_type = parsed.type
    raw = parsed.raw

    dup_comparable = {k: v for k, v in raw.items() if k != "received_at"}
    canon = canonical_json(dup_comparable)
    p_hash = payload_hash(dup_comparable)

    if ev_type == EventType.SESSION_START:
        cfg = raw["config"]

        def _make_session() -> SessionData:
            s = SessionData(
                session_id=session_id,
                night_start=parse_dhaka_timestamp(cfg["night_start"]),
                night_end=parse_dhaka_timestamp(cfg["night_end"]),
                hold_capacity_per_hour=int(cfg["hold_capacity_per_hour"]),
                gap_timeout_ms=int(cfg["gap_timeout_ms"]),
                next_expected_seq=1,
                active_default_decision=str(cfg["rules"]["default"]["decision"]),
                active_default_reason=str(cfg["rules"]["default"]["reason"]),
            )
            for acc in cfg["accounts"]:
                s.accounts[acc["account_id"]] = AccountData(
                    account_id=acc["account_id"],
                    customer_id=acc["customer_id"],
                    balance=to_decimal(acc["balance"]),
                )
            return s

        sess, _ = await session_store.get_or_create(session_id, _make_session)
    else:
        sess = await session_store.get(session_id)
        if sess is None:
            return 400, {"error": "UNKNOWN_SESSION"}

    # Check duplicate / mismatch / stale / OOO wait
    async with sess.cond:
        if seq in sess.responses:
            old_hash, old_canon, old_status, old_body = sess.responses[seq]
            if old_hash == p_hash and old_canon == canon:
                return old_status, old_body
            return 409, {"error": "PAYLOAD_MISMATCH"}

        if seq < sess.next_expected_seq:
            return 409, {"error": "STALE_SEQ"}

        if seq > sess.next_expected_seq:
            deadline = time.monotonic() + (sess.gap_timeout_ms / 1000.0)
            while seq > sess.next_expected_seq and seq not in sess.responses:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    await asyncio.wait_for(sess.cond.wait(), timeout=remaining)
                except asyncio.TimeoutError:
                    break

    # Acquire per-session processing lock
    async with sess.lock:
        if seq in sess.responses:
            old_hash, old_canon, old_status, old_body = sess.responses[seq]
            if old_hash == p_hash and old_canon == canon:
                return old_status, old_body
            return 409, {"error": "PAYLOAD_MISMATCH"}

        if seq < sess.next_expected_seq:
            return 409, {"error": "STALE_SEQ"}

        status_code = 200
        if ev_type == EventType.SESSION_START:
            try:
                compiled = compile_ruleset(raw["config"]["rules"])
                sess.active_ruleset = compiled
                sess.active_raw_ruleset = raw["config"]["rules"]
                body = ack_response()
            except CompilationError as exc:
                logger.warning("SESSION_START rule compilation failed: %s", exc)
                status_code = 422
                body = {"error": "COMPILATION_FAILED"}
        elif ev_type == EventType.RULES_UPDATE:
            try:
                compiled = compile_ruleset(raw["rules"])
                sess.active_ruleset = compiled
                sess.active_raw_ruleset = raw["rules"]
                sess.active_default_decision = compiled.default_decision
                sess.active_default_reason = compiled.default_reason
                body = ack_response()
            except CompilationError as exc:
                logger.warning("RULES_UPDATE compilation failed: %s", exc)
                status_code = 422
                body = {"error": "COMPILATION_FAILED"}
        elif ev_type in MONEY_TYPES:
            body = _process_money_event_mem(sess, parsed)
        elif ev_type == EventType.ANALYST_VERDICT:
            _process_analyst_verdict_mem(sess, int(raw["ref_seq"]), str(raw["verdict"]))
            body = ack_response()
        elif ev_type == EventType.SESSION_END:
            sess.ended = True
            body = ack_response()
        else:
            body = ack_response()

        # Store valid event in history (with pre-parsed _ts_dt for ultra-fast feature resolution)
        ev_copy = dict(raw)
        ev_copy["_ts_dt"] = parsed.ts
        sess.events.append(ev_copy)
        sess.responses[seq] = (p_hash, canon, status_code, body)
        sess.next_expected_seq = seq + 1

    async with sess.cond:
        sess.cond.notify_all()

    return status_code, body
