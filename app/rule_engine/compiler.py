from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.rule_engine.keyword_mapper import ALL_GRADED_FACTS
from app.rule_engine.parser import RuleParseError, parse_rule_text


class CompilationError(Exception):
    """Raised when a ruleset cannot be compiled (HTTP 422 COMPILATION_FAILED)."""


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


def compile_ruleset(raw_ruleset: dict[str, Any]) -> CompiledRuleset:
    """Compile an English ruleset dict into a deterministic CompiledRuleset."""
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

            when_ast, outcome = parse_rule_text(text)
            facts_set: set[str] = set()
            _collect_facts(when_ast, facts_set)

            compiled_rules.append(
                CompiledRule(
                    id=rule_id,
                    priority=priority,
                    enabled=enabled,
                    when=when_ast,
                    decision=outcome.decision,
                    reason=outcome.reason,
                    freeze=outcome.freeze,
                    stop=outcome.stop,
                    referenced_facts=sorted(facts_set),
                )
            )

        # Sort by priority ascending, then id ascending code-point order
        compiled_rules.sort(key=lambda r: (r.priority, r.id))
        return CompiledRuleset(
            version=version,
            default_decision=default_decision,
            default_reason=default_reason,
            rules=compiled_rules,
        )
    except RuleParseError as exc:
        raise CompilationError(str(exc)) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise CompilationError(f"Malformed ruleset: {exc}") from exc
