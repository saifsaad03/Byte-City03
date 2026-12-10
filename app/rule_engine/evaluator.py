from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Any

from app.rule_engine.compiler import CompiledRule, CompiledRuleset
from app.rule_engine.fact_resolver import compute_fact
from app.rule_engine.keyword_mapper import ALL_GRADED_FACTS


@dataclass
class EvaluationResult:
    decision: str
    reason_codes: list[str]
    matched_rules: list[str]
    freeze_requested: bool
    facts: dict[str, Any]


def _is_int_not_bool(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _same_json_type(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    if isinstance(a, int) or isinstance(b, int):
        return _is_int_not_bool(a) and _is_int_not_bool(b)
    return type(a) is type(b)


def _eval_leaf(fact_val: Any, op: str, target: Any) -> bool:
    if op == "is_missing":
        return fact_val is None

    if fact_val is None:
        return False

    if op == "eq":
        return _same_json_type(fact_val, target) and fact_val == target

    if op == "neq":
        if not _same_json_type(fact_val, target):
            return False
        return fact_val != target

    if op in {"gt", "gte", "lt", "lte"}:
        if not (_is_int_not_bool(fact_val) and _is_int_not_bool(target)):
            return False
        if op == "gt":
            return fact_val > target
        if op == "gte":
            return fact_val >= target
        if op == "lt":
            return fact_val < target
        return fact_val <= target

    if op == "in":
        if not isinstance(target, list):
            return False
        return any(_same_json_type(fact_val, elem) and fact_val == elem for elem in target)

    if op == "not_in":
        if not isinstance(target, list):
            return False
        return not any(_same_json_type(fact_val, elem) and fact_val == elem for elem in target)

    if op == "contains_any":
        if not isinstance(fact_val, str) or not isinstance(target, list):
            return False
        norm_fact = unicodedata.normalize("NFC", fact_val).lower()
        for elem in target:
            if not isinstance(elem, str):
                continue
            norm_elem = unicodedata.normalize("NFC", elem).lower()
            if norm_elem in norm_fact:
                return True
        return False

    return False


def _eval_condition(node: dict[str, Any], fact_cache: dict[str, Any]) -> bool:
    if "fact" in node:
        return _eval_leaf(fact_cache.get(node["fact"]), node["op"], node.get("value"))
    if "all" in node:
        return all(_eval_condition(child, fact_cache) for child in node["all"])
    if "any" in node:
        return any(_eval_condition(child, fact_cache) for child in node["any"])
    if "not" in node:
        return not _eval_condition(node["not"], fact_cache)
    return False


def _collect_all_facts(node: dict[str, Any], out: set[str]) -> None:
    if "fact" in node:
        out.add(node["fact"])
    elif "all" in node:
        for c in node["all"]:
            _collect_all_facts(c, out)
    elif "any" in node:
        for c in node["any"]:
            _collect_all_facts(c, out)
    elif "not" in node:
        _collect_all_facts(node["not"], out)


_DECISION_RANK = {"APPROVE": 1, "HOLD": 2, "DECLINE": 3}


def evaluate_ruleset(
    ruleset: CompiledRuleset,
    event: dict[str, Any],
    available_balance: int,
    history: list[dict[str, Any]],
    confirmed_fraud_payees: set[str],
) -> EvaluationResult:
    """Evaluate enabled rules in priority/id order and compute all graded facts."""
    enabled_rules: list[CompiledRule] = [r for r in ruleset.rules if r.enabled]

    # Pre-compute every fact referenced by any enabled rule (for both evaluation and facts output)
    all_needed: set[str] = set()
    for r in enabled_rules:
        _collect_all_facts(r.when, all_needed)

    fact_cache: dict[str, Any] = {}
    for fname in sorted(all_needed):
        fact_cache[fname] = compute_fact(
            fname, event, available_balance, history, confirmed_fraud_payees
        )

    graded_facts: dict[str, Any] = {
        k: fact_cache[k] for k in sorted(all_needed) if k in ALL_GRADED_FACTS
    }

    matched_rules: list[str] = []
    matched_entries: list[tuple[str, str, bool]] = []

    for rule in enabled_rules:
        if _eval_condition(rule.when, fact_cache):
            matched_rules.append(rule.id)
            matched_entries.append((rule.decision, rule.reason, rule.freeze))
            if rule.stop:
                break

    if not matched_rules:
        final_decision = ruleset.default_decision
        final_reasons = [ruleset.default_reason]
        freeze_requested = False
    else:
        final_decision = max(
            (d for d, _, _ in matched_entries),
            key=lambda d: _DECISION_RANK.get(d, 0),
        )
        # Only reasons from matched rules whose decision equals the winning decision
        winning_reasons: list[str] = []
        for dec, rsn, _ in matched_entries:
            if dec == final_decision and rsn != "NONE" and rsn not in winning_reasons:
                winning_reasons.append(rsn)
        final_reasons = winning_reasons if winning_reasons else ["NONE"]
        freeze_requested = (
            final_decision == "DECLINE"
            and any(dec == "DECLINE" and frz for dec, _, frz in matched_entries)
        )

    return EvaluationResult(
        decision=final_decision,
        reason_codes=final_reasons,
        matched_rules=matched_rules,
        freeze_requested=freeze_requested,
        facts=graded_facts,
    )
