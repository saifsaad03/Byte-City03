from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import (
    AccountModel,
    ConfirmedFraudPayeeModel,
    EventModel,
    HoldModel,
)
from app.utils.money import to_decimal


async def process_analyst_verdict(
    db: AsyncSession,
    session_id: str,
    ref_seq: int,
    verdict: str,
) -> None:
    """Resolve an open HOLD and/or mark a TRANSFER payee as confirmed fraud."""
    # 1. Check if ref_seq corresponds to an earlier TRANSFER (for confirmed_fraud)
    if verdict == "FRAUD":
        ev_res = await db.execute(
            select(EventModel).where(
                EventModel.session_id == session_id,
                EventModel.seq == ref_seq,
                EventModel.event_type == "TRANSFER",
            )
        )
        ref_ev = ev_res.scalar_one_or_none()
        if ref_ev is not None and ref_ev.counterparty_account_id:
            existing_cp = await db.execute(
                select(ConfirmedFraudPayeeModel).where(
                    ConfirmedFraudPayeeModel.session_id == session_id,
                    ConfirmedFraudPayeeModel.counterparty_account_id
                    == ref_ev.counterparty_account_id,
                )
            )
            if existing_cp.scalar_one_or_none() is None:
                db.add(
                    ConfirmedFraudPayeeModel(
                        session_id=session_id,
                        counterparty_account_id=ref_ev.counterparty_account_id,
                    )
                )

    # 2. Check if ref_seq has an OPEN hold
    hold_res = await db.execute(
        select(HoldModel)
        .where(HoldModel.session_id == session_id, HoldModel.ref_seq == ref_seq)
        .with_for_update()
    )
    hold = hold_res.scalar_one_or_none()
    if hold is None or hold.status != "OPEN":
        return

    # Lock affected account(s)
    acc_ids = [hold.account_id]
    is_internal_legit = (
        verdict == "LEGIT"
        and hold.event_type == "TRANSFER"
        and hold.rail == "INTERNAL"
        and hold.counterparty_account_id is not None
    )
    if is_internal_legit and hold.counterparty_account_id != hold.account_id:
        acc_ids.append(hold.counterparty_account_id)
    acc_ids.sort()

    acc_res = await db.execute(
        select(AccountModel)
        .where(
            AccountModel.session_id == session_id,
            AccountModel.account_id.in_(acc_ids),
        )
        .order_by(AccountModel.account_id.asc())
        .with_for_update()
    )
    accounts = {a.account_id: a for a in acc_res.scalars().all()}
    sender = accounts.get(hold.account_id)
    if sender is None:
        return

    amount = to_decimal(hold.amount)
    if verdict == "FRAUD":
        # Release reservation back to sender's available balance
        sender.reserved_balance = to_decimal(sender.reserved_balance) - amount
        hold.status = "FRAUD"
    elif verdict == "LEGIT":
        # Capture reservation into final debit
        sender.reserved_balance = to_decimal(sender.reserved_balance) - amount
        sender.balance = to_decimal(sender.balance) - amount
        if is_internal_legit and hold.counterparty_account_id in accounts:
            recv = accounts[hold.counterparty_account_id]
            recv.balance = to_decimal(recv.balance) + amount
        hold.status = "LEGIT"
