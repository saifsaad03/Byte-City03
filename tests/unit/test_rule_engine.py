from __future__ import annotations

import pytest

from app.rule_engine.compiler import CompilationError, compile_ruleset
from app.rule_engine.evaluator import evaluate_ruleset


def test_compile_night0_rules_both_phrasings():
    raw_r1 = {
        "version": "R-1",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {
                "id": "R-ATO-02",
                "priority": 10,
                "enabled": True,
                "text": (
                    "If the customer's SIM was swapped 60 minutes ago or less, "
                    "and it's a transfer to a payee they have never paid before, "
                    "and on top of both of those either the amount is 50000 Taka or more "
                    "or the account has already sent 1 or more outgoing payments "
                    "(transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, "
                    "then decline it as an account takeover, freeze the account, and don't check any further rules."
                ),
            }
        ],
    }
    compiled1 = compile_ruleset(raw_r1)
    assert len(compiled1.rules) == 1
    r = compiled1.rules[0]
    assert r.decision == "DECLINE"
    assert r.reason == "ACCOUNT_TAKEOVER"
    assert r.freeze is True
    assert r.stop is True

    raw_r2 = {
        "version": "R-2",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {
                "id": "R-ATO-02",
                "priority": 10,
                "enabled": True,
                "text": (
                    "Decline it as an account takeover and freeze the account when three things come together: "
                    "the customer's latest SIM swap was 60 minutes ago or less, "
                    "it's a transfer to a payee this customer has never paid before, "
                    "and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment "
                    "(a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. "
                    "Once that matches, don't check any further rules."
                ),
            },
            {
                "id": "R-ATO-03",
                "priority": 20,
                "enabled": True,
                "text": (
                    "If the customer has failed to log in 2 or more times in the 45 minutes before this event, "
                    "and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, "
                    "and keep checking the rest."
                ),
            },
        ],
    }
    compiled2 = compile_ruleset(raw_r2)
    assert len(compiled2.rules) == 2
    assert compiled2.rules[1].decision == "HOLD"
    assert compiled2.rules[1].stop is False


def test_strict_types_missing_and_operators():
    rs = compile_ruleset(
        {
            "version": "T-1",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R-TYPE",
                    "priority": 1,
                    "enabled": True,
                    "text": (
                        "If whether the payee is new equals the number 1, "
                        "then hold it as an account takeover, and keep checking the rest."
                    ),
                },
                {
                    "id": "R-MEMO",
                    "priority": 2,
                    "enabled": True,
                    "text": (
                        'If the memo contains any of these, ignoring case: "Bonus", "Gift", '
                        "then hold it as a social engineering scam, and don't check any further rules."
                    ),
                },
                {
                    "id": "R-DIS",
                    "priority": 3,
                    "enabled": False,
                    "text": (
                        "If the available balance is 100000 or more, "
                        "then decline it as mule activity, and don't check any further rules."
                    ),
                },
            ],
        }
    )

    ev = {
        "type": "TRANSFER",
        "ts": "2026-12-10T23:20:00+06:00",
        "account_id": "A-1",
        "amount": 5000,
        "memo": "INVEST BONUS",
        "customer": {"id": "C-1", "avg_monthly_out": 10000, "home_geo": "Dhaka"},
        "counterparty": {"account_id": "X-1", "first_seen": None},
    }
    res = evaluate_ruleset(rs, ev, 50000, [], set())
    # R-TYPE must NOT match because boolean True != int 1
    assert res.matched_rules == ["R-MEMO"]
    assert res.decision == "HOLD"
    assert res.reason_codes == ["SOCIAL_ENGINEERING_SCAM"]
    # Disabled rule's account.balance must NOT be in facts; event.memo must NOT be in facts
    assert res.facts == {"counterparty.is_new": True}


def test_priority_tie_breaking_and_compilation_error():
    rs = compile_ruleset(
        {
            "version": "T-2",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R-B",
                    "priority": 10,
                    "enabled": True,
                    "text": 'If the transfer rail is "NPSB", then hold it as mule activity, and keep checking the rest.',
                },
                {
                    "id": "R-A",
                    "priority": 10,
                    "enabled": True,
                    "text": 'If the transfer rail is "NPSB", then hold it as account takeover, and keep checking the rest.',
                },
            ],
        }
    )
    assert [r.id for r in rs.rules] == ["R-A", "R-B"]

    with pytest.raises(CompilationError):
        compile_ruleset(
            {
                "version": "BAD",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [
                    {
                        "id": "R-BAD",
                        "priority": 1,
                        "enabled": True,
                        "text": "This is completely invalid rule text without outcome.",
                    }
                ],
            }
        )
