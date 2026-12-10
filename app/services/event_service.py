from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.database import (
    AccountModel,
    EventModel,
    EventResponseModel,
    SessionModel,
)
from app.models.event import (
    MONEY_TYPES,
    EventType,
    EventValidationError,
    ParsedEvent,
)
from app.models.response import ack_response
from app.rule_engine.compiler import CompilationError
from app.services.analyst_service import process_analyst_verdict
from app.services.banking_service import process_money_event
from app.services.sequence_service import sequence_coordinator
from app.services.session_service import load_active_ruleset, save_compiled_ruleset
from app.utils.helpers import canonical_json, parse_dhaka_timestamp, payload_hash
from app.utils.money import to_decimal

logger = logging.getLogger("night_watch")


async def _check_duplicate_or_stale(
    db: AsyncSession,
    session_id: str,
    seq: int,
    ev_type: EventType,
    canon: str,
    p_hash: str,
) -> tuple[int, dict[str, Any]] | None:
    """Return stored/error response if duplicate, mismatch, unknown session, or stale."""
    resp_res = await db.execute(
        select(EventResponseModel).where(
            EventResponseModel.session_id == session_id,
            EventResponseModel.seq == seq,
        )
    )
    existing = resp_res.scalar_one_or_none()
    if existing is not None:
        if existing.payload_hash == p_hash and existing.canonical_payload == canon:
            return existing.http_status, existing.response_body
        return 409, {"error": "PAYLOAD_MISMATCH"}

    if ev_type != EventType.SESSION_START:
        sess_res = await db.execute(
            select(SessionModel).where(SessionModel.session_id == session_id)
        )
        sess = sess_res.scalar_one_or_none()
        if sess is None:
            return 400, {"error": "UNKNOWN_SESSION"}
        if seq < sess.next_expected_seq:
            return 409, {"error": "STALE_SEQ"}

    return None


async def handle_decide(
    session_factory: async_sessionmaker[AsyncSession],
    parsed: ParsedEvent,
) -> tuple[int, dict[str, Any]]:
    """Process one validated event with OOO gap waiting, duplicate replay, and atomic DB tx."""
    session_id = parsed.session_id
    seq = parsed.seq
    ev_type = parsed.type
    raw = parsed.raw
    # Exclude received_at from duplicate/mismatch comparison per official spec
    dup_comparable = {k: v for k, v in raw.items() if k != "received_at"}
    canon = canonical_json(dup_comparable)
    p_hash = payload_hash(dup_comparable)

    # 1. Fast pre-check (no lock held)
    gap_timeout_ms = 1500
    need_wait = False
    async with session_factory() as db:
        early = await _check_duplicate_or_stale(db, session_id, seq, ev_type, canon, p_hash)
        if early is not None:
            return early
        if ev_type != EventType.SESSION_START:
            sess_res = await db.execute(
                select(SessionModel).where(SessionModel.session_id == session_id)
            )
            sess = sess_res.scalar_one_or_none()
            if sess is not None and seq > sess.next_expected_seq:
                need_wait = True
                gap_timeout_ms = sess.gap_timeout_ms

    # 2. Out-of-order wait WITHOUT holding any DB transaction
    if need_wait:
        async def _is_my_turn() -> bool:
            async with session_factory() as check_db:
                r = await check_db.execute(
                    select(SessionModel.next_expected_seq).where(
                        SessionModel.session_id == session_id
                    )
                )
                nxt = r.scalar_one_or_none()
                return nxt is None or seq <= nxt

        await sequence_coordinator.wait_until(session_id, _is_my_turn, gap_timeout_ms)

    # 3. Atomic processing transaction (per-session lock + PostgreSQL FOR UPDATE)
    session_lock = await sequence_coordinator.get_session_lock(session_id)
    async with session_lock:
        async with session_factory() as db:
            async with db.begin():
                if ev_type == EventType.SESSION_START:
                    resp_res = await db.execute(
                        select(EventResponseModel).where(
                            EventResponseModel.session_id == session_id,
                            EventResponseModel.seq == seq,
                        )
                    )
                    existing = resp_res.scalar_one_or_none()
                    if existing is not None:
                        if existing.payload_hash == p_hash and existing.canonical_payload == canon:
                            return existing.http_status, existing.response_body
                        return 409, {"error": "PAYLOAD_MISMATCH"}

                    cfg = raw["config"]
                    sess = SessionModel(
                        session_id=session_id,
                        night_start=parse_dhaka_timestamp(cfg["night_start"]),
                        night_end=parse_dhaka_timestamp(cfg["night_end"]),
                        hold_capacity_per_hour=int(cfg["hold_capacity_per_hour"]),
                        gap_timeout_ms=int(cfg["gap_timeout_ms"]),
                        next_expected_seq=2,
                        active_ruleset_version=str(cfg["rules"]["version"]),
                        active_default_decision=str(cfg["rules"]["default"]["decision"]),
                        active_default_reason=str(cfg["rules"]["default"]["reason"]),
                        ended=False,
                    )
                    db.add(sess)
                    await db.flush()

                    for acc in cfg["accounts"]:
                        db.add(
                            AccountModel(
                                session_id=session_id,
                                account_id=acc["account_id"],
                                customer_id=acc["customer_id"],
                                balance=to_decimal(acc["balance"]),
                                reserved_balance=to_decimal(0),
                                is_frozen=False,
                            )
                        )

                    try:
                        await save_compiled_ruleset(db, session_id, seq, cfg["rules"])
                        status_code, body = 200, ack_response()
                    except CompilationError as exc:
                        logger.warning("SESSION_START rule compilation failed: %s", exc)
                        status_code, body = 422, {"error": "COMPILATION_FAILED"}

                    db.add(
                        EventModel(
                            session_id=session_id,
                            seq=seq,
                            event_type=ev_type.value,
                            ts=parsed.ts,
                            payload=raw,
                        )
                    )
                    db.add(
                        EventResponseModel(
                            session_id=session_id,
                            seq=seq,
                            payload_hash=p_hash,
                            canonical_payload=canon,
                            http_status=status_code,
                            response_body=body,
                        )
                    )
                else:
                    sess_res = await db.execute(
                        select(SessionModel)
                        .where(SessionModel.session_id == session_id)
                        .with_for_update()
                    )
                    sess = sess_res.scalar_one_or_none()
                    if sess is None:
                        return 400, {"error": "UNKNOWN_SESSION"}

                    resp_res = await db.execute(
                        select(EventResponseModel).where(
                            EventResponseModel.session_id == session_id,
                            EventResponseModel.seq == seq,
                        )
                    )
                    existing = resp_res.scalar_one_or_none()
                    if existing is not None:
                        if existing.payload_hash == p_hash and existing.canonical_payload == canon:
                            return existing.http_status, existing.response_body
                        return 409, {"error": "PAYLOAD_MISMATCH"}

                    if seq < sess.next_expected_seq:
                        return 409, {"error": "STALE_SEQ"}

                    status_code = 200
                    if ev_type in MONEY_TYPES:
                        hist_res = await db.execute(
                            select(EventModel)
                            .where(EventModel.session_id == session_id)
                            .order_by(EventModel.seq.asc())
                        )
                        history = [e.payload for e in hist_res.scalars().all()]
                        ruleset = await load_active_ruleset(
                            db, session_id, sess.active_ruleset_version
                        )
                        body = await process_money_event(
                            db=db,
                            session_id=session_id,
                            seq=seq,
                            ev_type=ev_type,
                            ts=parsed.ts,
                            raw_event=raw,
                            hold_capacity_per_hour=sess.hold_capacity_per_hour,
                            ruleset=ruleset,
                            default_decision=sess.active_default_decision,
                            default_reason=sess.active_default_reason,
                            history=history,
                        )
                    elif ev_type == EventType.RULES_UPDATE:
                        try:
                            await save_compiled_ruleset(db, session_id, seq, raw["rules"])
                            body = ack_response()
                        except CompilationError as exc:
                            logger.warning("RULES_UPDATE compilation failed: %s", exc)
                            status_code = 422
                            body = {"error": "COMPILATION_FAILED"}
                    elif ev_type == EventType.ANALYST_VERDICT:
                        await process_analyst_verdict(
                            db=db,
                            session_id=session_id,
                            ref_seq=int(raw["ref_seq"]),
                            verdict=str(raw["verdict"]),
                        )
                        body = ack_response()
                    elif ev_type == EventType.SESSION_END:
                        sess.ended = True
                        body = ack_response()
                    else:
                        body = ack_response()

                    cust_id = raw.get("customer", {}).get("id") if isinstance(raw.get("customer"), dict) else None
                    cp_acc = raw.get("counterparty", {}).get("account_id") if isinstance(raw.get("counterparty"), dict) else None
                    amt = to_decimal(raw["amount"]) if "amount" in raw and raw["amount"] is not None else None

                    db.add(
                        EventModel(
                            session_id=session_id,
                            seq=seq,
                            event_type=ev_type.value,
                            ts=parsed.ts,
                            customer_id=cust_id,
                            account_id=raw.get("account_id"),
                            card_id=raw.get("card_id"),
                            device_id=raw.get("device_id"),
                            counterparty_account_id=cp_acc,
                            amount=amt,
                            payload=raw,
                        )
                    )
                    db.add(
                        EventResponseModel(
                            session_id=session_id,
                            seq=seq,
                            payload_hash=p_hash,
                            canonical_payload=canon,
                            http_status=status_code,
                            response_body=body,
                        )
                    )
                    sess.next_expected_seq = seq + 1

    # 4. Wake any OOO waiters for this session
    await sequence_coordinator.notify(session_id)
    return status_code, body
