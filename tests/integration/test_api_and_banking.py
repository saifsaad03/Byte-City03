from __future__ import annotations

import asyncio
import copy

import pytest


def _session_start(sid: str = "S-100", gap_ms: int = 200, cap: int = 2, rules: list | None = None):
    return {
        "session_id": sid,
        "seq": 1,
        "type": "SESSION_START",
        "ts": "2026-12-10T22:30:00+06:00",
        "received_at": "2026-12-10T22:30:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:30:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": cap,
            "gap_timeout_ms": gap_ms,
            "accounts": [
                {"account_id": "A-1", "customer_id": "C-1", "balance": 10000},
                {"account_id": "A-2", "customer_id": "C-2", "balance": 5000},
            ],
            "rules": {
                "version": "R-1",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": rules or [],
            },
        },
    }


def _customer(cid: str = "C-1"):
    return {
        "id": cid,
        "segment": "SALARIED",
        "age_band": "26-35",
        "account_age_days": 500,
        "last_active_days": 1,
        "avg_monthly_out": 20000,
        "home_geo": "Dhaka",
    }


@pytest.mark.asyncio
async def test_health_and_validation_errors(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}

    # MALFORMED_JSON
    r = await client.post("/decide", content=b"{bad", headers={"Content-Type": "application/json"})
    assert r.status_code == 400
    assert r.json() == {"error": "MALFORMED_JSON"}

    # UNKNOWN_SESSION
    r = await client.post(
        "/decide",
        json={
            "session_id": "NO-SUCH",
            "seq": 2,
            "type": "SESSION_END",
            "ts": "2026-12-10T22:31:00+06:00",
            "received_at": "2026-12-10T22:31:00+06:00",
        },
    )
    assert r.status_code == 400
    assert r.json() == {"error": "UNKNOWN_SESSION"}

    # Start session
    r = await client.post("/decide", json=_session_start("S-VAL"))
    assert r.status_code == 200

    # 400 MISSING_FIELD should NOT consume seq 2
    r = await client.post(
        "/decide",
        json={
            "session_id": "S-VAL",
            "seq": 2,
            "type": "BILL_PAY",
            "ts": "2026-12-10T22:31:00+06:00",
            "received_at": "2026-12-10T22:31:00+06:00",
            "customer": _customer(),
            "account_id": "A-1",
            "amount": 100,
        },
    )
    assert r.status_code == 400
    assert r.json() == {"error": "MISSING_FIELD"}

    # Now valid seq 2 succeeds!
    r = await client.post(
        "/decide",
        json={
            "session_id": "S-VAL",
            "seq": 2,
            "type": "SALARY_CREDIT",
            "ts": "2026-12-10T22:32:00+06:00",
            "received_at": "2026-12-10T22:32:00+06:00",
            "customer": _customer(),
            "account_id": "A-1",
            "amount": 5000,
            "source": "Employer",
        },
    )
    assert r.status_code == 200
    assert r.json()["balance_after"] == 15000


@pytest.mark.asyncio
async def test_duplicate_mismatch_ooo_and_gap_timeout(client):
    await client.post("/decide", json=_session_start("S-SEQ", gap_ms=250))

    ev2 = {
        "session_id": "S-SEQ",
        "seq": 2,
        "type": "LOGIN",
        "ts": "2026-12-10T22:31:00+06:00",
        "received_at": "2026-12-10T22:31:00+06:00",
        "customer": _customer(),
        "device_id": "D-1",
        "geo": "Dhaka",
        "success": True,
    }
    r1 = await client.post("/decide", json=ev2)
    assert r1.status_code == 200

    # Exact duplicate
    r_dup = await client.post("/decide", json=ev2)
    assert r_dup.status_code == 200
    assert r_dup.json() == r1.json()

    # Payload mismatch
    ev2_bad = copy.deepcopy(ev2)
    ev2_bad["success"] = False
    r_mis = await client.post("/decide", json=ev2_bad)
    assert r_mis.status_code == 409
    assert r_mis.json() == {"error": "PAYLOAD_MISMATCH"}

    # Gap timeout: skip seq 3, send seq 4
    ev4 = {
        "session_id": "S-SEQ",
        "seq": 4,
        "type": "SESSION_END",
        "ts": "2026-12-10T22:35:00+06:00",
        "received_at": "2026-12-10T22:35:00+06:00",
    }
    r4 = await client.post("/decide", json=ev4)
    assert r4.status_code == 200

    # Late seq 3 -> 409 STALE_SEQ
    ev3_late = copy.deepcopy(ev2)
    ev3_late["seq"] = 3
    r3 = await client.post("/decide", json=ev3_late)
    assert r3.status_code == 409
    assert r3.json() == {"error": "STALE_SEQ"}


@pytest.mark.asyncio
async def test_banking_hold_capacity_freeze_internal_and_verdict(client):
    rules = [
        {
            "id": "R-HOLD",
            "priority": 10,
            "enabled": True,
            "text": "If the amount is 2000 or more, then hold it as mule activity, and don't check any further rules.",
        },
        {
            "id": "R-FREEZE",
            "priority": 20,
            "enabled": True,
            "text": "If the amount is 1500, then decline it as card testing, freeze the account, and don't check any further rules.",
        },
    ]
    await client.post("/decide", json=_session_start("S-BANK", cap=1, rules=rules))

    # seq 2: INTERNAL transfer 3000 -> HOLD (uses 1/1 capacity in hour 22)
    r2 = await client.post(
        "/decide",
        json={
            "session_id": "S-BANK",
            "seq": 2,
            "type": "TRANSFER",
            "ts": "2026-12-10T22:40:00+06:00",
            "received_at": "2026-12-10T22:40:00+06:00",
            "customer": _customer("C-1"),
            "account_id": "A-1",
            "amount": 3000,
            "rail": "INTERNAL",
            "device_id": "D-1",
            "geo": "Dhaka",
            "counterparty": {
                "account_id": "A-2",
                "bank": "Byte City Bank",
                "name": "User 2",
                "first_seen": None,
            },
        },
    )
    assert r2.status_code == 200
    assert r2.json()["decision"] == "HOLD"
    assert r2.json()["balance_after"] == 7000

    # seq 3: another HOLD in hour 22 -> HOLD_CAPACITY_EXCEEDED -> APPROVE
    r3 = await client.post(
        "/decide",
        json={
            "session_id": "S-BANK",
            "seq": 3,
            "type": "BILL_PAY",
            "ts": "2026-12-10T22:45:00+06:00",
            "received_at": "2026-12-10T22:45:00+06:00",
            "customer": _customer("C-1"),
            "account_id": "A-1",
            "amount": 2000,
            "biller_category": "ELECTRICITY",
        },
    )
    assert r3.status_code == 200
    assert r3.json()["decision"] == "APPROVE"
    assert r3.json()["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert r3.json()["balance_after"] == 5000

    # seq 4: ANALYST_VERDICT LEGIT on seq 2 -> A-2 gets +3000 (total 8000)
    r4 = await client.post(
        "/decide",
        json={
            "session_id": "S-BANK",
            "seq": 4,
            "type": "ANALYST_VERDICT",
            "ts": "2026-12-10T22:46:00+06:00",
            "received_at": "2026-12-10T22:46:00+06:00",
            "ref_seq": 2,
            "verdict": "LEGIT",
        },
    )
    assert r4.status_code == 200

    # seq 5: A-1 triggers R-FREEZE (amount 1500) -> DECLINE + FREEZE
    r5 = await client.post(
        "/decide",
        json={
            "session_id": "S-BANK",
            "seq": 5,
            "type": "BILL_PAY",
            "ts": "2026-12-10T22:47:00+06:00",
            "received_at": "2026-12-10T22:47:00+06:00",
            "customer": _customer("C-1"),
            "account_id": "A-1",
            "amount": 1500,
            "biller_category": "GAS",
        },
    )
    assert r5.status_code == 200
    assert r5.json()["decision"] == "DECLINE"
    assert r5.json()["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]

    # seq 6: A-1 frozen -> ACCOUNT_FROZEN
    r6 = await client.post(
        "/decide",
        json={
            "session_id": "S-BANK",
            "seq": 6,
            "type": "BILL_PAY",
            "ts": "2026-12-10T22:48:00+06:00",
            "received_at": "2026-12-10T22:48:00+06:00",
            "customer": _customer("C-1"),
            "account_id": "A-1",
            "amount": 100,
            "biller_category": "GAS",
        },
    )
    assert r6.status_code == 200
    assert r6.json()["reason_codes"] == ["ACCOUNT_FROZEN"]

    # seq 7: A-2 sends 7500 (proving A-2 received the 3000 from LEGIT verdict: 5000+3000=8000 >= 7500)
    r7 = await client.post(
        "/decide",
        json={
            "session_id": "S-BANK",
            "seq": 7,
            "type": "BILL_PAY",
            "ts": "2026-12-10T22:49:00+06:00",
            "received_at": "2026-12-10T22:49:00+06:00",
            "customer": _customer("C-2"),
            "account_id": "A-2",
            "amount": 7500,
            "biller_category": "INTERNET",
        },
    )
    assert r7.status_code == 200
    assert r7.json()["balance_after"] == 500


@pytest.mark.asyncio
async def test_ui_routes_accessible(client):
    for path in ["/tester", "/tester/style.css", "/tester/app.js", "/tester/night0"]:
        r = await client.get(path)
        assert r.status_code == 200
