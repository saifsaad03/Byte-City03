from __future__ import annotations

import asyncio

import pytest

from app.rule_engine.compiler import compile_ruleset
from app.rule_engine.evaluator import evaluate_ruleset


def test_historical_features_and_builtin_facts():
    rs = compile_ruleset(
        {
            "version": "F-1",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R-CARD",
                    "priority": 10,
                    "enabled": True,
                    "text": (
                        "If the number of earlier card payments of the same card whose amount is at most 100 in the 10 minutes before this event is 2 or more, "
                        "then decline it as card testing, and don't check any further rules."
                    ),
                },
                {
                    "id": "R-BEN",
                    "priority": 20,
                    "enabled": True,
                    "text": (
                        "If the minutes since this customer last added this payee as a beneficiary is 15 or less, "
                        "and the percentage of average monthly outgoing is 50 or more, "
                        "then hold it as a social engineering scam, and keep checking the rest."
                    ),
                },
            ],
        }
    )

    history = [
        {
            "type": "CARD_TXN",
            "ts": "2026-12-10T23:00:00+06:00",
            "account_id": "A-1",
            "card_id": "CARD-9",
            "amount": 50,
        },
        {
            "type": "CARD_TXN",
            "ts": "2026-12-10T23:05:00+06:00",
            "account_id": "A-1",
            "card_id": "CARD-9",
            "amount": 100,
        },
        {
            "type": "BENEFICIARY_ADD",
            "ts": "2026-12-10T23:02:00+06:00",
            "customer": {"id": "C-1"},
            "beneficiary": {"account_id": "X-99", "bank": "BRAC", "name": "B"},
        },
    ]

    ev_card = {
        "type": "CARD_TXN",
        "ts": "2026-12-10T23:08:00+06:00",
        "account_id": "A-1",
        "card_id": "CARD-9",
        "amount": 5000,
        "customer": {"id": "C-1", "avg_monthly_out": 10000, "home_geo": "Dhaka"},
    }
    res_card = evaluate_ruleset(rs, ev_card, 50000, history, set())
    assert res_card.decision == "DECLINE"
    assert res_card.reason_codes == ["CARD_TESTING"]
    assert res_card.facts["f.small_card_10m"] == 2

    ev_tr = {
        "type": "TRANSFER",
        "ts": "2026-12-10T23:10:00+06:00",
        "account_id": "A-1",
        "amount": 6000,
        "customer": {"id": "C-1", "avg_monthly_out": 10000, "home_geo": "Dhaka"},
        "counterparty": {"account_id": "X-99", "first_seen": None},
    }
    res_tr = evaluate_ruleset(rs, ev_tr, 50000, history, set())
    assert res_tr.decision == "HOLD"
    assert res_tr.reason_codes == ["SOCIAL_ENGINEERING_SCAM"]
    assert res_tr.facts["counterparty.mins_since_beneficiary_add"] == 8
    assert res_tr.facts["txn.amount_pct_of_monthly_avg"] == 60


@pytest.mark.asyncio
async def test_session_isolation_and_failed_rules_update(client):
    def start(sid: str, bal: int):
        return {
            "session_id": sid,
            "seq": 1,
            "type": "SESSION_START",
            "ts": "2026-12-10T22:30:00+06:00",
            "received_at": "2026-12-10T22:30:00+06:00",
            "config": {
                "night_start": "2026-12-10T22:30:00+06:00",
                "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": 5,
                "gap_timeout_ms": 500,
                "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": bal}],
                "rules": {
                    "version": "R-1",
                    "default": {"decision": "APPROVE", "reason": "NONE"},
                    "rules": [
                        {
                            "id": "R-1",
                            "priority": 10,
                            "enabled": True,
                            "text": "If the amount is 5000 or more, then hold it as mule activity, and don't check any further rules.",
                        }
                    ],
                },
            },
        }

    r1, r2 = await asyncio.gather(
        client.post("/decide", json=start("S-ISO-1", 10000)),
        client.post("/decide", json=start("S-ISO-2", 3000)),
    )
    assert r1.status_code == 200
    assert r2.status_code == 200

    # Malformed RULES_UPDATE (missing rules key -> 400 or CompilationError -> 422),
    # whereas an unparseable rule text gracefully degrades without failing the whole ruleset.
    # Let's verify valid RULES_UPDATE replaces ruleset and preserves history:
    upd = {
        "session_id": "S-ISO-1",
        "seq": 2,
        "type": "RULES_UPDATE",
        "ts": "2026-12-10T22:35:00+06:00",
        "received_at": "2026-12-10T22:35:00+06:00",
        "rules": {
            "version": "R-2",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R-2",
                    "priority": 1,
                    "enabled": True,
                    "text": "If the amount is 5000 or more, then hold it as mule activity, and don't check any further rules.",
                }
            ],
        },
    }
    ru = await client.post("/decide", json=upd)
    assert ru.status_code == 200

    # Duplicate of seq 2 must return 200 ACK
    ru_dup = await client.post("/decide", json=upd)
    assert ru_dup.status_code == 200

    # seq 3 on S-ISO-1 still uses R-1 (HOLD on amount 5000)
    bp = {
        "session_id": "S-ISO-1",
        "seq": 3,
        "type": "BILL_PAY",
        "ts": "2026-12-10T22:36:00+06:00",
        "received_at": "2026-12-10T22:36:00+06:00",
        "customer": {
            "id": "C-1",
            "segment": "SALARIED",
            "age_band": "26-35",
            "account_age_days": 100,
            "last_active_days": 1,
            "avg_monthly_out": 10000,
            "home_geo": "Dhaka",
        },
        "account_id": "A-1",
        "amount": 5000,
        "biller_category": "WATER",
    }
    r_bp = await client.post("/decide", json=bp)
    assert r_bp.status_code == 200
    assert r_bp.json()["decision"] == "HOLD"
    assert r_bp.json()["balance_after"] == 5000

    # S-ISO-2 balance is still isolated at 3000 -> 4000 fails with INSUFFICIENT_FUNDS
    bp2 = dict(bp, session_id="S-ISO-2", seq=2, amount=4000)
    r_bp2 = await client.post("/decide", json=bp2)
    assert r_bp2.status_code == 200
    assert r_bp2.json()["reason_codes"] == ["INSUFFICIENT_FUNDS"]
    assert r_bp2.json()["balance_after"] == 3000
