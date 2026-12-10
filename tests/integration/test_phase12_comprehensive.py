from __future__ import annotations

import asyncio
import copy

import pytest


def _cust(cid: str = "C-900"):
    return {
        "id": cid,
        "segment": "BUSINESS",
        "age_band": "36-45",
        "account_age_days": 300,
        "last_active_days": 5,
        "avg_monthly_out": 50000,
        "home_geo": "Chattogram",
    }


def _start(sid: str, bal: int = 100000, rules: list | None = None, cap: int = 3):
    return {
        "session_id": sid,
        "seq": 1,
        "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00",
        "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": cap,
            "gap_timeout_ms": 300,
            "accounts": [{"account_id": "A-900", "customer_id": "C-900", "balance": bal}],
            "rules": {
                "version": "V1",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": rules or [],
            },
        },
    }


@pytest.mark.asyncio
async def test_duplicate_ignores_received_at_and_replays_after_updates(client):
    await client.post(
        "/decide",
        json=_start(
            "S-DUP-REC",
            bal=50000,
            rules=[
                {
                    "id": "R-H",
                    "priority": 1,
                    "enabled": True,
                    "text": "If the amount is 10000 or more, then hold it as mule activity, and don't check any further rules.",
                }
            ],
        ),
    )

    tx = {
        "session_id": "S-DUP-REC",
        "seq": 2,
        "type": "MFS_CASHOUT",
        "ts": "2026-12-10T22:05:00+06:00",
        "received_at": "2026-12-10T22:05:01+06:00",
        "customer": _cust(),
        "account_id": "A-900",
        "amount": 12000,
        "agent_id": "AG-1",
        "geo": "Chattogram",
        "memo": "cash",
    }
    r1 = await client.post("/decide", json=tx)
    assert r1.status_code == 200
    assert r1.json()["decision"] == "HOLD"
    assert r1.json()["balance_after"] == 38000

    # Update ruleset & resolve hold
    await client.post(
        "/decide",
        json={
            "session_id": "S-DUP-REC",
            "seq": 3,
            "type": "RULES_UPDATE",
            "ts": "2026-12-10T22:06:00+06:00",
            "received_at": "2026-12-10T22:06:00+06:00",
            "rules": {
                "version": "V2",
                "default": {"decision": "DECLINE", "reason": "NONE"},
                "rules": [],
            },
        },
    )
    await client.post(
        "/decide",
        json={
            "session_id": "S-DUP-REC",
            "seq": 4,
            "type": "ANALYST_VERDICT",
            "ts": "2026-12-10T22:07:00+06:00",
            "received_at": "2026-12-10T22:07:00+06:00",
            "ref_seq": 2,
            "verdict": "FRAUD",
        },
    )

    # Send duplicate of seq 2 with a DIFFERENT received_at -> must replay exact original response!
    tx_dup = copy.deepcopy(tx)
    tx_dup["received_at"] = "2026-12-10T22:15:00+06:00"
    r_dup = await client.post("/decide", json=tx_dup)
    assert r_dup.status_code == 200
    assert r_dup.json() == r1.json()


@pytest.mark.asyncio
async def test_422_consumes_seq_and_preserves_previous_rules(client):
    await client.post(
        "/decide",
        json=_start(
            "S-422",
            bal=20000,
            rules=[
                {
                    "id": "R-ORIG",
                    "priority": 1,
                    "enabled": True,
                    "text": "If the amount is 5000 or more, then hold it as card testing, and don't check any further rules.",
                }
            ],
        ),
    )

    bad_upd = {
        "session_id": "S-422",
        "seq": 2,
        "type": "RULES_UPDATE",
        "ts": "2026-12-10T22:05:00+06:00",
        "received_at": "2026-12-10T22:05:00+06:00",
        "rules": {
            "version": "V-BAD",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [{"id": "R-BAD", "priority": 1, "enabled": True, "text": "unparseable nonsense"}],
        },
    }
    r_bad = await client.post("/decide", json=bad_upd)
    assert r_bad.status_code == 422
    assert r_bad.json() == {"error": "COMPILATION_FAILED"}

    # Duplicate of 422 replays 422
    r_bad_dup = await client.post("/decide", json=bad_upd)
    assert r_bad_dup.status_code == 422

    # seq 3 uses previous valid ruleset (R-ORIG)
    r3 = await client.post(
        "/decide",
        json={
            "session_id": "S-422",
            "seq": 3,
            "type": "BILL_PAY",
            "ts": "2026-12-10T22:06:00+06:00",
            "received_at": "2026-12-10T22:06:00+06:00",
            "customer": _cust(),
            "account_id": "A-900",
            "amount": 5000,
            "biller_category": "WATER",
        },
    )
    assert r3.status_code == 200
    assert r3.json()["decision"] == "HOLD"
    assert r3.json()["matched_rules"] == ["R-ORIG"]


@pytest.mark.asyncio
async def test_concurrent_requests_no_double_spend(client):
    await client.post("/decide", json=_start("S-CONC", bal=7000))

    async def send_bill(seq_num: int):
        return await client.post(
            "/decide",
            json={
                "session_id": "S-CONC",
                "seq": seq_num,
                "type": "BILL_PAY",
                "ts": f"2026-12-10T22:0{seq_num}:00+06:00",
                "received_at": f"2026-12-10T22:0{seq_num}:01+06:00",
                "customer": _cust(),
                "account_id": "A-900",
                "amount": 3000,
                "biller_category": "ELECTRICITY",
            },
        )

    responses = await asyncio.gather(*(send_bill(s) for s in [2, 3, 4, 5, 6]))
    decisions = [r.json()["decision"] for r in responses]
    reasons = [r.json()["reason_codes"] for r in responses]
    assert decisions.count("APPROVE") == 2
    assert decisions.count("DECLINE") == 3
    assert reasons.count(["INSUFFICIENT_FUNDS"]) == 3
    assert responses[-1].json()["balance_after"] == 1000


@pytest.mark.asyncio
async def test_all_15_event_types_and_inspect_endpoint(client):
    sid = "S-ALL-15"
    await client.post("/decide", json=_start(sid, bal=10000))

    events = [
        {"session_id": sid, "seq": 2, "type": "LOGIN", "ts": "2026-12-10T22:01:00+06:00", "received_at": "2026-12-10T22:01:00+06:00", "customer": _cust(), "device_id": "D1", "geo": "Dhaka", "success": True},
        {"session_id": sid, "seq": 3, "type": "SIM_SWAP", "ts": "2026-12-10T22:02:00+06:00", "received_at": "2026-12-10T22:02:00+06:00", "customer": _cust()},
        {"session_id": sid, "seq": 4, "type": "DEVICE_CHANGE", "ts": "2026-12-10T22:03:00+06:00", "received_at": "2026-12-10T22:03:00+06:00", "customer": _cust(), "old_device_id": "D1", "new_device_id": "D2"},
        {"session_id": sid, "seq": 5, "type": "PASSWORD_RESET", "ts": "2026-12-10T22:04:00+06:00", "received_at": "2026-12-10T22:04:00+06:00", "customer": _cust(), "device_id": "D2", "method": "SMS_OTP"},
        {"session_id": sid, "seq": 6, "type": "BENEFICIARY_ADD", "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00", "customer": _cust(), "beneficiary": {"account_id": "X-1", "bank": "DBBL", "name": "B1"}},
        {"session_id": sid, "seq": 7, "type": "SALARY_CREDIT", "ts": "2026-12-10T22:06:00+06:00", "received_at": "2026-12-10T22:06:00+06:00", "customer": _cust(), "account_id": "A-900", "amount": 5000, "source": "Corp"},
        {"session_id": sid, "seq": 8, "type": "REMITTANCE_IN", "ts": "2026-12-10T22:07:00+06:00", "received_at": "2026-12-10T22:07:00+06:00", "customer": _cust(), "account_id": "A-900", "amount": 2000, "source_country": "UAE"},
        {"session_id": sid, "seq": 9, "type": "CARD_TXN", "ts": "2026-12-10T22:08:00+06:00", "received_at": "2026-12-10T22:08:00+06:00", "customer": _cust(), "account_id": "A-900", "amount": 1000, "card_id": "C1", "merchant": {"id": "M1", "category": "GROCERY", "country": "BD"}, "entry_mode": "POS"},
        {"session_id": sid, "seq": 10, "type": "BILL_PAY", "ts": "2026-12-10T22:09:00+06:00", "received_at": "2026-12-10T22:09:00+06:00", "customer": _cust(), "account_id": "A-900", "amount": 500, "biller_category": "GAS"},
        {"session_id": sid, "seq": 11, "type": "MFS_CASHOUT", "ts": "2026-12-10T22:10:00+06:00", "received_at": "2026-12-10T22:10:00+06:00", "customer": _cust(), "account_id": "A-900", "amount": 500, "agent_id": "AG1", "geo": "Dhaka"},
        {"session_id": sid, "seq": 12, "type": "TRANSFER", "ts": "2026-12-10T22:11:00+06:00", "received_at": "2026-12-10T22:11:00+06:00", "customer": _cust(), "account_id": "A-900", "amount": 1000, "rail": "NPSB", "device_id": "D2", "geo": "Dhaka", "counterparty": {"account_id": "X-1", "bank": "DBBL", "name": "B1", "first_seen": "2026-12-01"}},
        {"session_id": sid, "seq": 13, "type": "RULES_UPDATE", "ts": "2026-12-10T22:12:00+06:00", "received_at": "2026-12-10T22:12:00+06:00", "rules": {"version": "V2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}},
        {"session_id": sid, "seq": 14, "type": "ANALYST_VERDICT", "ts": "2026-12-10T22:13:00+06:00", "received_at": "2026-12-10T22:13:00+06:00", "ref_seq": 12, "verdict": "LEGIT"},
        {"session_id": sid, "seq": 15, "type": "SESSION_END", "ts": "2026-12-10T22:14:00+06:00", "received_at": "2026-12-10T22:14:00+06:00"},
    ]
    for ev in events:
        r = await client.post("/decide", json=ev)
        assert r.status_code == 200

    insp = await client.get(f"/tester/session/{sid}/inspect")
    assert insp.status_code == 200
    body = insp.json()
    assert body["ended"] is True
    assert body["next_expected_seq"] == 16
    assert body["accounts"][0]["balance"] == 14000
