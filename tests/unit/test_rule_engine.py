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
    # Both phrasings of R-ATO-02 must produce the exact same AST
    assert compiled1.rules[0].when == compiled2.rules[0].when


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
    assert res.matched_rules == ["R-MEMO"]
    assert res.decision == "HOLD"
    assert res.reason_codes == ["SOCIAL_ENGINEERING_SCAM"]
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


def test_multiple_matched_rules_strictest_decision_and_reason_filtering():
    rs = compile_ruleset(
        {
            "version": "MULTI-1",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R1",
                    "priority": 10,
                    "enabled": True,
                    "text": "If the amount is 100 or more, then hold it as an account takeover, and keep checking the rest.",
                },
                {
                    "id": "R2",
                    "priority": 20,
                    "enabled": True,
                    "text": "If the amount is 100 or more, then decline it as mule activity, and keep checking the rest.",
                },
                {
                    "id": "R3",
                    "priority": 30,
                    "enabled": True,
                    "text": "If the amount is 100 or more, then decline it as card testing, and don't check any further rules.",
                },
                {
                    "id": "R4",
                    "priority": 40,
                    "enabled": True,
                    "text": "If the amount is 100 or more, then approve it with no fraud reason, and keep checking the rest.",
                },
            ],
        }
    )
    ev = {
        "type": "CARD_TXN",
        "ts": "2026-12-10T23:20:00+06:00",
        "account_id": "A-1",
        "amount": 500,
        "customer": {"id": "C-1", "avg_monthly_out": 10000, "home_geo": "Dhaka"},
    }
    res = evaluate_ruleset(rs, ev, 50000, [], set())
    assert res.matched_rules == ["R1", "R2", "R3"]
    assert res.decision == "DECLINE"
    # R1's ACCOUNT_TAKEOVER (HOLD) must be excluded; R4 skipped by R3's stop=true
    assert res.reason_codes == ["MULE_ACTIVITY", "CARD_TESTING"]


def test_large_64bit_integers_and_unicode_nfc():
    rs = compile_ruleset(
        {
            "version": "LARGE-1",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R-BIG",
                    "priority": 1,
                    "enabled": True,
                    "text": (
                        "If the amount is 9000000000000 or more, "
                        'and the memo contains any of these, ignoring case: "Café", '
                        "then hold it as mule activity, and don't check any further rules."
                    ),
                }
            ],
        }
    )
    # NFD decomposed 'Cafe\u0301' should match NFC 'Café'
    ev = {
        "type": "MFS_CASHOUT",
        "ts": "2026-12-10T23:20:00+06:00",
        "account_id": "A-1",
        "amount": 9500000000000,
        "memo": "payment at cafe\u0301",
        "customer": {"id": "C-1", "avg_monthly_out": 10000, "home_geo": "Dhaka"},
    }
    res = evaluate_ruleset(rs, ev, 99999999999999, [], set())
    assert res.matched_rules == ["R-BIG"]
    assert res.decision == "HOLD"


def test_random_and_exhaustive_feature_phrasings():
    rs = compile_ruleset(
        {
            "version": "EXHAUSTIVE-1",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R-F1",
                    "priority": 1,
                    "enabled": True,
                    "text": (
                        "If the number of different MFS agents among earlier MFS cash-outs of the same account in the 90 minutes before this event is 2 or more, "
                        "then hold it for the analysts as mule activity, and keep checking the rest."
                    ),
                },
                {
                    "id": "R-F2",
                    "priority": 2,
                    "enabled": True,
                    "text": (
                        "If the sum of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 30 minutes before this event including this event is 25000 or more, "
                        "then decline it as an account takeover, and don't check any further rules."
                    ),
                },
                {
                    "id": "R-F3",
                    "priority": 3,
                    "enabled": True,
                    "text": (
                        "If the number of different payers among earlier transfers to the same payee in the 60 minutes before this event is 3 or more, "
                        "then hold it as mule activity, and keep checking the rest."
                    ),
                },
                {
                    "id": "R-F4",
                    "priority": 4,
                    "enabled": True,
                    "text": (
                        "If the customer's device was changed 15 minutes ago or less, "
                        "and the Dhaka hour is 23, "
                        "then hold it as a dormant reactivation, and keep checking the rest."
                    ),
                },
            ],
        }
    )
    assert rs.rules[0].when == {"fact": "f.agents_90m", "op": "gte", "value": 2}
    assert rs.rules[1].when == {"fact": "f.out_sum_30m_inc", "op": "gte", "value": 25000}
    assert rs.rules[2].when == {"fact": "f.payers_60m", "op": "gte", "value": 3}
    assert rs.rules[3].when == {
        "all": [
            {"fact": "f.mins_since_device_change", "op": "lte", "value": 15},
            {"fact": "txn.hour", "op": "eq", "value": 23},
        ]
    }


def test_all_nine_parser_bug_fixes():
    rs = compile_ruleset(
        {
            "version": "BUGFIX-1",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R-15M",
                    "priority": 1,
                    "enabled": True,
                    "text": (
                        "Whenever the number of earlier card payments of the same card in the 15 minutes before this event is 3 or more, "
                        "hold it as card testing, and keep checking the rest."
                    ),
                },
                {
                    "id": "R-MINS",
                    "priority": 2,
                    "enabled": True,
                    "text": (
                        "When the time since the latest earlier login of the same customer is 10 minutes or less, "
                        "and the time since the customer last added this payee as a beneficiary is 30 minutes or less, "
                        "hold it as a social engineering scam, and keep checking the rest."
                    ),
                },
                {
                    "id": "R-AGE-SHORTHAND",
                    "priority": 3,
                    "enabled": True,
                    "text": (
                        "Where the account age is 7 or less, "
                        "and the customer is aged 60 or more, "
                        "and it was sent by RTGS, "
                        "hold it as a dormant reactivation, and keep checking the rest."
                    ),
                },
                {
                    "id": "R-LIST-COMMA",
                    "priority": 4,
                    "enabled": True,
                    "text": (
                        'In case the transfer rail is one of "NPSB", "BEFTN", '
                        'and the memo contains any of these, ignoring case: "a", "b", '
                        "and elderly customers are involved, "
                        "decline it as a social engineering scam, and don't check any further rules."
                    ),
                },
            ],
        }
    )

    assert rs.rules[0].when == {"fact": "f.card_txn_15m", "op": "gte", "value": 3}
    assert rs.rules[1].when == {
        "all": [
            {"fact": "f.mins_since_login", "op": "lte", "value": 10},
            {"fact": "counterparty.mins_since_beneficiary_add", "op": "lte", "value": 30},
        ]
    }
    assert rs.rules[2].when == {
        "all": [
            {"fact": "event.customer.account_age_days", "op": "lte", "value": 7},
            {"fact": "event.customer.age_band", "op": "eq", "value": "60+"},
            {"fact": "event.rail", "op": "eq", "value": "RTGS"},
        ]
    }
    assert rs.rules[3].when == {
        "all": [
            {"fact": "event.rail", "op": "in", "value": ["NPSB", "BEFTN"]},
            {"fact": "event.memo", "op": "contains_any", "value": ["a", "b"]},
            {"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"},
        ]
    }


def test_empty_lists_and_nested_not_all_any():
    rs = compile_ruleset(
        {
            "version": "EMPTY-1",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R-EMPTY",
                    "priority": 1,
                    "enabled": True,
                    "text": (
                        "If the transfer rail is one of an empty list of values, which is never true, "
                        "and it is not the case that the amount is less than 1000, "
                        "then hold it as mule activity, and keep checking the rest."
                    ),
                }
            ],
        }
    )
    assert rs.rules[0].when == {
        "all": [
            {"fact": "event.rail", "op": "in", "value": []},
            {"not": {"fact": "event.amount", "op": "lt", "value": 1000}},
        ]
    }
