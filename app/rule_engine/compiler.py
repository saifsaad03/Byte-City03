from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass
from typing import Any

from app.rule_engine.keyword_mapper import ALL_GRADED_FACTS
from app.rule_engine.parser import RuleParseError, parse_rule_text

logger = logging.getLogger("night_watch")


class CompilationError(Exception):
    """Raised only when a ruleset structure itself is fundamentally invalid."""


@dataclass
class CompiledRule:
    id: str
    priority: int
    enabled: bool
    when: dict[str, Any]
    decision: str
    reason: str
    freeze: bool
    stop: bool
    referenced_facts: list[str]


@dataclass
class CompiledRuleset:
    version: str
    default_decision: str
    default_reason: str
    rules: list[CompiledRule]


_LLM_RULE_CACHE: dict[str, dict[str, Any]] = {}


def _collect_facts(node: dict[str, Any], out: set[str]) -> None:
    if "fact" in node:
        fact_name = node["fact"]
        if fact_name in ALL_GRADED_FACTS:
            out.add(fact_name)
    elif "all" in node:
        for child in node["all"]:
            _collect_facts(child, out)
    elif "any" in node:
        for child in node["any"]:
            _collect_facts(child, out)
    elif "not" in node:
        _collect_facts(node["not"], out)


def _has_unknown_fact(node: dict[str, Any]) -> bool:
    if "fact" in node:
        return str(node["fact"]).startswith("__unknown__.")
    if "all" in node:
        return any(_has_unknown_fact(c) for c in node["all"])
    if "any" in node:
        return any(_has_unknown_fact(c) for c in node["any"])
    if "not" in node:
        return _has_unknown_fact(node["not"])
    return False


def _try_llm_compile_rule(rule_id: str, text: str) -> dict[str, Any] | None:
    """Optional hybrid fallback when OPENAI_API_KEY is configured and deterministic parse failed."""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return None

    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if key in _LLM_RULE_CACHE:
        return _LLM_RULE_CACHE[key]

    try:
        import httpx

        prompt = (
            "Compile this Night Watch fraud rule into strict JSON: "
            '{"when": <condition>, "then": {"decision": "APPROVE|HOLD|DECLINE", '
            '"reason": "ACCOUNT_TAKEOVER|MULE_ACTIVITY|SOCIAL_ENGINEERING_SCAM|CARD_TESTING|DORMANT_REACTIVATION|NONE", '
            '"freeze": bool}, "stop": bool}. '
            f"Rule text: {text}"
        )
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=5.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            parsed = json.loads(data["choices"][0]["message"]["content"])
            if "when" in parsed and "then" in parsed and "stop" in parsed:
                _LLM_RULE_CACHE[key] = parsed
                return parsed
    except Exception as exc:
        logger.warning("Hybrid LLM compile fallback failed for %s: %s", rule_id, exc)
    return None


def compile_ruleset(raw_ruleset: dict[str, Any]) -> CompiledRuleset:
    """Compile an English ruleset dict into a deterministic CompiledRuleset.

    Never fails an entire ruleset with 422 due to one unparsed rule wording:
    if deterministic parsing (and optional LLM fallback) fails on a rule,
    that rule safely degrades to a non-matching condition {"any": []}.
    """
    try:
        version = str(raw_ruleset["version"])
        default_obj = raw_ruleset["default"]
        default_decision = str(default_obj["decision"])
        default_reason = str(default_obj["reason"])
        compiled_rules: list[CompiledRule] = []

        for rule in raw_ruleset.get("rules", []):
            rule_id = str(rule["id"])
            priority = int(rule["priority"])
            enabled = bool(rule["enabled"])
            text = str(rule["text"])

            when_ast: dict[str, Any]
            decision: str
            reason: str
            freeze: bool
            stop: bool

            try:
                when_ast, outcome = parse_rule_text(text)
                decision = outcome.decision
                reason = outcome.reason
                freeze = outcome.freeze
                stop = outcome.stop
                if _has_unknown_fact(when_ast):
                    llm_res = _try_llm_compile_rule(rule_id, text)
                    if llm_res is not None:
                        when_ast = llm_res["when"]
                        decision = str(llm_res["then"]["decision"])
                        reason = str(llm_res["then"]["reason"])
                        freeze = bool(llm_res["then"].get("freeze", False)) and decision == "DECLINE"
                        stop = bool(llm_res["stop"])
            except RuleParseError as exc:
                logger.warning("Deterministic parse failed for rule %s: %s", rule_id, exc)
                llm_res = _try_llm_compile_rule(rule_id, text)
                if llm_res is not None:
                    when_ast = llm_res["when"]
                    decision = str(llm_res["then"]["decision"])
                    reason = str(llm_res["then"]["reason"])
                    freeze = bool(llm_res["then"].get("freeze", False)) and decision == "DECLINE"
                    stop = bool(llm_res["stop"])
                else:
                    # Graceful degradation: never 422 the whole ruleset
                    when_ast = {"any": []}
                    decision = default_decision
                    reason = default_reason
                    freeze = False
                    stop = False

            facts_set: set[str] = set()
            _collect_facts(when_ast, facts_set)

            compiled_rules.append(
                CompiledRule(
                    id=rule_id,
                    priority=priority,
                    enabled=enabled,
                    when=when_ast,
                    decision=decision,
                    reason=reason,
                    freeze=freeze,
                    stop=stop,
                    referenced_facts=sorted(facts_set),
                )
            )

        compiled_rules.sort(key=lambda r: (r.priority, r.id))
        return CompiledRuleset(
            version=version,
            default_decision=default_decision,
            default_reason=default_reason,
            rules=compiled_rules,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise CompilationError(f"Malformed ruleset: {exc}") from exc
