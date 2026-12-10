from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.rule_engine.keyword_mapper import map_phrase_to_fact
from app.rule_engine.lexer import extract_quoted_strings, restore_string


class RuleParseError(Exception):
    """Raised when an English rule text cannot be parsed."""


@dataclass
class ParsedOutcome:
    decision: str
    reason: str
    freeze: bool
    stop: bool


_DECISION_PATTERNS = [
    (re.compile(r"\bapprove\s+it\b", re.I), "APPROVE"),
    (re.compile(r"\bhold\s+it(?:\s+for\s+the\s+analysts)?\b", re.I), "HOLD"),
    (re.compile(r"\bdecline\s+it\b", re.I), "DECLINE"),
]

_REASON_PATTERNS = [
    (re.compile(r"\bas\s+(?:an?\s+)?account\s+takeover\b", re.I), "ACCOUNT_TAKEOVER"),
    (re.compile(r"\bas\s+mule\s+activity\b", re.I), "MULE_ACTIVITY"),
    (re.compile(r"\bas\s+(?:a\s+)?social\s+engineering\s+scam\b", re.I), "SOCIAL_ENGINEERING_SCAM"),
    (re.compile(r"\bas\s+card\s+testing\b", re.I), "CARD_TESTING"),
    (re.compile(r"\bas\s+(?:a\s+)?dormant\s+reactivation\b", re.I), "DORMANT_REACTIVATION"),
    (re.compile(r"\bwith\s+no\s+fraud\s+reason\b", re.I), "NONE"),
]


def parse_outcome_and_split_condition(text: str) -> tuple[str, ParsedOutcome]:
    """Extract outcome (decision, reason, freeze, stop) and return (condition_text, outcome)."""
    decision: str | None = None
    for pat, dec in _DECISION_PATTERNS:
        if pat.search(text):
            decision = dec
            break
    if decision is None:
        raise RuleParseError("Missing or unrecognized decision in rule text")

    reason: str | None = None
    for pat, rsn in _REASON_PATTERNS:
        if pat.search(text):
            reason = rsn
            break
    if reason is None:
        raise RuleParseError("Missing or unrecognized fraud reason in rule text")

    freeze = bool(re.search(r"\bfreeze\s+the\s+account\b", text, re.I))
    if freeze and decision != "DECLINE":
        raise RuleParseError("Freeze is only valid on DECLINE rules")

    if re.search(r"\bdon'?t\s+check\s+any\s+further\s+rules\b|\bdo\s+not\s+check\s+any\s+further\s+rules\b", text, re.I):
        stop = True
    elif re.search(r"\bkeep\s+checking\s+the\s+rest\b", text, re.I):
        stop = False
    else:
        raise RuleParseError("Missing stop/continue instruction in rule text")

    # Extract condition text depending on whether rule is "If <cond>, then <outcome>" or "<outcome> when <cond>"
    cond_text = text.strip()
    # Remove trailing stop sentence if present
    cond_text = re.sub(
        r"\.?\s*(?:Once\s+that\s+matches,\s*)?(?:and\s+)?(?:don'?t|do\s+not)\s+check\s+any\s+further\s+rules\.?\s*$",
        "",
        cond_text,
        flags=re.I,
    )
    cond_text = re.sub(
        r"\.?\s*(?:and\s+)?keep\s+checking\s+the\s+rest\.?\s*$",
        "",
        cond_text,
        flags=re.I,
    )

    # Case 1: "If <cond>, then <outcome>..." or "If <cond>, approve/hold/decline it..."
    m_if = re.match(r"^\s*If\s+(.+?),\s*(?:then\s+)?(?:approve|hold|decline)\s+it\b", cond_text, flags=re.I | re.S)
    if m_if:
        return m_if.group(1).strip(), ParsedOutcome(decision, reason, freeze, stop)

    # Case 2: "<outcome> when <cond>"
    m_when = re.search(r"\bwhen\s+(?:three\s+things\s+come\s+together:\s*|all\s+of\s+these:\s*|any\s+one\s+of\s+these:\s*)?(.+)$", cond_text, flags=re.I | re.S)
    if m_when:
        prefix = cond_text[: m_when.start()].strip()
        if re.search(r"\bwhen\s+three\s+things\s+come\s+together:\s*", cond_text, re.I):
            inner = m_when.group(1).strip()
            return f"all of these: {inner}", ParsedOutcome(decision, reason, freeze, stop)
        if re.search(r"\bwhen\s+all\s+of\s+these:\s*", cond_text, re.I):
            return f"all of these: {m_when.group(1).strip()}", ParsedOutcome(decision, reason, freeze, stop)
        if re.search(r"\bwhen\s+any\s+one\s+of\s+these:\s*", cond_text, re.I):
            return f"any one of these: {m_when.group(1).strip()}", ParsedOutcome(decision, reason, freeze, stop)
        if re.search(r"\b(?:approve|hold|decline)\s+it\b", prefix, re.I):
            return m_when.group(1).strip().rstrip("."), ParsedOutcome(decision, reason, freeze, stop)

    raise RuleParseError("Could not separate condition from outcome")


def _parse_value(raw: str, literals: list[str]) -> Any:
    s = raw.strip().rstrip(".,;")
    # Explicit type wrappers: "the number 1", "the string __STR_0__"
    m_num = re.fullmatch(r"the\s+number\s+(-?\d+)", s, re.I)
    if m_num:
        return int(m_num.group(1))
    m_str = re.fullmatch(r"the\s+string\s+(__STR_\d+__)", s, re.I)
    if m_str:
        lit = restore_string(m_str.group(1), literals)
        if lit is not None:
            return lit

    lit = restore_string(s, literals)
    if lit is not None:
        return lit

    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low == "null":
        return None

    # Integer with optional unit ("50000 Taka", "60 minutes")
    m_int = re.fullmatch(r"(-?\d+)(?:\s+(?:taka|minutes?|days?))?", s, re.I)
    if m_int:
        return int(m_int.group(1))

    # Published enum plain-word mappings
    enum_map = {
        "rtgs": "RTGS",
        "npsb": "NPSB",
        "beftn": "BEFTN",
        "internal": "INTERNAL",
        "online": "ONLINE",
        "pos": "POS",
        "point of sale": "POS",
        "fraud": "FRAUD",
        "legit": "LEGIT",
        "student": "STUDENT",
        "students": "STUDENT",
        "salaried": "SALARIED",
        "business": "BUSINESS",
        "elderly": "ELDERLY",
        "elderly customers": "ELDERLY",
        "expat_family": "EXPAT_FAMILY",
        "expat family": "EXPAT_FAMILY",
        "general": "GENERAL",
        "aged 60 or more": "60+",
        "60+": "60+",
        "18-25": "18-25",
        "26-35": "26-35",
        "36-45": "36-45",
        "46-59": "46-59",
    }
    if low in enum_map:
        return enum_map[low]

    return s


def _parse_list_values(raw: str, literals: list[str]) -> list[Any]:
    s = raw.strip().rstrip(".")
    if "empty list of values" in s.lower():
        return []
    parts = [p.strip() for p in re.split(r"\s*,\s*(?:or\s+|and\s+)?|\s+(?:or|and)\s+", s) if p.strip()]
    return [_parse_value(p, literals) for p in parts]


def _parse_leaf(clause: str, literals: list[str]) -> dict[str, Any]:
    c = clause.strip().rstrip(".")
    low = c.lower()

    # Special shorthand: "it's a transfer to a payee they/this customer have/has never paid before"
    if ("transfer" in low) and ("never paid before" in low or "payee is new" in low):
        return {"fact": "counterparty.is_new", "op": "eq", "value": True}

    # Special shorthand: "it's a <event_type>" / "this event is a <event_type>"
    m_ev = re.fullmatch(
        r"(?:it'?s|it\s+is|this\s+event\s+is)\s+(?:an?\s+)?(transfer|login|card\s+payment|mfs\s+cash-?out|bill\s+payment|sim\s+swap|device\s+change|password\s+reset|beneficiary\s+add)",
        low,
    )
    if m_ev:
        ev_map = {
            "transfer": "TRANSFER",
            "login": "LOGIN",
            "card payment": "CARD_TXN",
            "mfs cash-out": "MFS_CASHOUT",
            "mfs cashout": "MFS_CASHOUT",
            "bill payment": "BILL_PAY",
            "sim swap": "SIM_SWAP",
            "device change": "DEVICE_CHANGE",
            "password reset": "PASSWORD_RESET",
            "beneficiary add": "BENEFICIARY_ADD",
        }
        return {"fact": "event.type", "op": "eq", "value": ev_map[re.sub(r"\s+", " ", m_ev.group(1))]}

    # 1. is_missing: "<fact> is missing or null"
    m_miss = re.match(r"^(.+?)\s+is\s+missing\s+or\s+null$", c, re.I)
    if m_miss:
        fact = _resolve_fact_or_unknown(m_miss.group(1), literals)
        return {"fact": fact, "op": "is_missing", "value": None}

    # 2. contains_any: "<fact> contains any of these, ignoring case: <list>"
    m_ca = re.match(r"^(.+?)\s+contains\s+any\s+of\s+these,\s+ignoring\s+case:\s*(.+)$", c, re.I)
    if m_ca:
        fact = _resolve_fact_or_unknown(m_ca.group(1), literals)
        vals = _parse_list_values(m_ca.group(2), literals)
        return {"fact": fact, "op": "contains_any", "value": vals}

    # 3. not_in / in: "<fact> is none of (these:)? <list>" | "<fact> is one of (these:)? <list>"
    m_nin = re.match(r"^(.+?)\s+is\s+none\s+of(?:\s+these)?:\s*(.+)$", c, re.I) or re.match(
        r"^(.+?)\s+is\s+none\s+of\s+(.+)$", c, re.I
    )
    if m_nin:
        fact = _resolve_fact_or_unknown(m_nin.group(1), literals)
        vals = _parse_list_values(m_nin.group(2), literals)
        return {"fact": fact, "op": "not_in", "value": vals}

    m_in = re.match(r"^(.+?)\s+is\s+one\s+of(?:\s+these)?:\s*(.+)$", c, re.I) or re.match(
        r"^(.+?)\s+is\s+one\s+of\s+(.+)$", c, re.I
    )
    if m_in:
        fact = _resolve_fact_or_unknown(m_in.group(1), literals)
        vals = _parse_list_values(m_in.group(2), literals)
        return {"fact": fact, "op": "in", "value": vals}

    # 4. neq: "<fact> is not equal to <val>" / "<fact> is something other than <val>"
    m_neq = re.match(r"^(.+?)\s+(?:is\s+not\s+equal\s+to|is\s+something\s+other\s+than)\s+(.+)$", c, re.I)
    if m_neq:
        fact = _resolve_fact_or_unknown(m_neq.group(1), literals)
        val = _parse_value(m_neq.group(2), literals)
        return {"fact": fact, "op": "neq", "value": val}

    # 5. Numeric boundaries: gte, lte, gt, lt
    # Pattern C first: "<fact> <N> or more/less <rest>" or "<fact> at least/no more than/more than/less than <N> <rest>"
    m_inline_post = re.match(
        r"^(.+?)\s+(-?\d+)\s+(or\s+more|or\s+less)\s+(?!ago\b)(.+)$",
        c,
        re.I,
    )
    if m_inline_post:
        op = "gte" if "more" in m_inline_post.group(3).lower() else "lte"
        fact = _resolve_fact_or_unknown(f"{m_inline_post.group(1)} {m_inline_post.group(4)}", literals)
        return {"fact": fact, "op": op, "value": int(m_inline_post.group(2))}

    m_inline_pre = re.match(
        r"^(.+?)\s+(at\s+least|no\s+more\s+than|more\s+than|less\s+than)\s+(-?\d+)\s+(?!(?:taka|minutes?|days?)\b)(.+)$",
        c,
        re.I,
    )
    if m_inline_pre:
        op_phrase = re.sub(r"\s+", " ", m_inline_pre.group(2).lower())
        op_map = {
            "at least": "gte",
            "no more than": "lte",
            "more than": "gt",
            "less than": "lt",
        }
        fact = _resolve_fact_or_unknown(f"{m_inline_pre.group(1)} {m_inline_pre.group(4)}", literals)
        return {"fact": fact, "op": op_map[op_phrase], "value": int(m_inline_pre.group(3))}

    # Pattern A: "<fact> is/was/has ... <X> or more / at least <X>"
    m_gte_post = re.match(r"^(.+?)\s+(?:is|was)?\s*(-?\d+(?:\s+(?:taka|minutes?|days?))?)\s+or\s+more(?:\s+ago)?$", c, re.I)
    if m_gte_post:
        fact = _resolve_fact_or_unknown(m_gte_post.group(1), literals)
        val = _parse_value(m_gte_post.group(2), literals)
        return {"fact": fact, "op": "gte", "value": val}

    m_lte_post = re.match(
        r"^(.+?)\s+(?:is|was)?\s*(-?\d+(?:\s+(?:taka|minutes?|days?))?)\s+(?:minutes?\s+ago\s+)?or\s+less(?:\s+ago)?$",
        c,
        re.I,
    )
    if m_lte_post:
        fact = _resolve_fact_or_unknown(m_lte_post.group(1), literals)
        val = _parse_value(m_lte_post.group(2), literals)
        return {"fact": fact, "op": "lte", "value": val}

    # Special Desk phrasing: "SIM was swapped 60 minutes ago or less"
    m_sim_lte = re.match(r"^(.+?)\s+was\s+swapped\s+(-?\d+)\s+minutes?\s+ago\s+or\s+less$", c, re.I)
    if m_sim_lte:
        return {"fact": "f.mins_since_sim_swap", "op": "lte", "value": int(m_sim_lte.group(2))}

    # Pattern B: "<fact> is at least <X>" / "no more than <X>" / "more than <X>" / "less than <X>"
    m_cmp = re.match(
        r"^(.+?)\s+(?:is|was|are)?\s*(at\s+least|no\s+more\s+than|more\s+than|less\s+than)\s+(.+)$",
        c,
        re.I,
    )
    if m_cmp:
        op_phrase = re.sub(r"\s+", " ", m_cmp.group(2).lower())
        op_map = {
            "at least": "gte",
            "no more than": "lte",
            "more than": "gt",
            "less than": "lt",
        }
        fact = _resolve_fact_or_unknown(m_cmp.group(1), literals)
        val = _parse_value(m_cmp.group(3), literals)
        return {"fact": fact, "op": op_map[op_phrase], "value": val}

    # 6. eq: "<fact> equals <val>" / "<fact> is equal to <val>" / "<fact> is <val>"
    m_eq = (
        re.match(r"^(.+?)\s+(?:is\s+equal\s+to|equals)\s+(.+)$", c, re.I)
        or re.match(r"^(.+?)\s+(?:is|was)\s+(.+)$", c, re.I)
    )
    if m_eq:
        fact = _resolve_fact_or_unknown(m_eq.group(1), literals)
        val = _parse_value(m_eq.group(2), literals)
        return {"fact": fact, "op": "eq", "value": val}

    # Sent by rail shorthand: "sent by RTGS"
    m_rail = re.search(r"\bsent\s+by\s+(NPSB|BEFTN|RTGS|INTERNAL)\b", c, re.I)
    if m_rail:
        return {"fact": "event.rail", "op": "eq", "value": m_rail.group(1).upper()}

    raise RuleParseError(f"Cannot parse leaf condition: {clause!r}")


def _resolve_fact_or_unknown(phrase: str, literals: list[str]) -> str:
    clean = phrase
    for i, lit in enumerate(literals):
        clean = clean.replace(f"__STR_{i}__", lit)
    mapped = map_phrase_to_fact(clean)
    if mapped is not None:
        return mapped
    slug = re.sub(r"[^a-z0-9]+", "_", clean.lower()).strip("_")
    return f"__unknown__.{slug}"


def _split_outside_parens(text: str, pattern: str) -> list[str]:
    """Split text by regex pattern only when outside parentheses (...)."""
    # Temporarily mask (...) blocks
    parens: list[str] = []

    def _mask(m: re.Match[str]) -> str:
        idx = len(parens)
        parens.append(m.group(0))
        return f"__PAREN_{idx}__"

    masked = re.sub(r"\([^)]*\)", _mask, text)
    parts = re.split(pattern, masked, flags=re.I)
    restored: list[str] = []
    for p in parts:
        s = p
        for idx, val in enumerate(parens):
            s = s.replace(f"__PAREN_{idx}__", val)
        if s.strip():
            restored.append(s.strip())
    return restored


def _split_top_level_clauses(text: str, sep_word: str) -> list[str]:
    """Split clauses by ', <sep_word> ' or ', ' or ' <sep_word> ' outside parens & operator idioms."""
    s = text.strip()
    if sep_word == "and":
        return _split_outside_parens(
            s,
            r",\s*(?:and\s+on\s+top\s+of\s+both\s+of\s+those\s+|and\s+)?|\s+and\s+",
        )
    return _split_outside_parens(
        s,
        r",\s*(?:or\s+)?|\s+or\s+(?!more\b|less\b|null\b)",
    )


def parse_condition(cond_text: str, literals: list[str], depth: int = 0) -> dict[str, Any]:
    """Recursively parse a Desk English condition into an AST node."""
    if depth > 6:
        raise RuleParseError("Exceeded maximum condition nesting depth")

    s = cond_text.strip().rstrip(".")
    low = s.lower()

    if "all of an empty list of conditions are met" in low:
        return {"all": []}
    if "any one of an empty list of conditions is met" in low:
        return {"any": []}

    # Check "it is not the case that ..."
    m_not = re.match(r"^it\s+is\s+not\s+the\s+case\s+that\s+(.+)$", s, re.I)
    if m_not:
        return {"not": parse_condition(m_not.group(1), literals, depth + 1)}

    # Check explicit group prefixes: "all of these: ...", "any one of these: ..."
    m_all_these = re.match(r"^all\s+of\s+these:\s*(.+)$", s, re.I)
    if m_all_these:
        items = _split_top_level_clauses(m_all_these.group(1), "and")
        return {"all": [parse_condition(item, literals, depth + 1) for item in items]}

    m_any_these = re.match(r"^any\s+one\s+of\s+these:\s*(.+)$", s, re.I)
    if m_any_these:
        items = _split_top_level_clauses(m_any_these.group(1), "or")
        return {"any": [parse_condition(item, literals, depth + 1) for item in items]}

    # Handle "... and on top of both of those either X or Y" / "... and either X or Y"
    m_ontop = re.match(
        r"^(.+?),\s*and\s+(?:on\s+top\s+of\s+both\s+of\s+those\s+)?(either\s+.+)$",
        s,
        re.I,
    )
    if m_ontop:
        left = parse_condition(m_ontop.group(1), literals, depth + 1)
        right = parse_condition(m_ontop.group(2), literals, depth + 1)
        children = left["all"] if "all" in left else [left]
        return {"all": [*children, right]}

    # Handle "either A or B" at top level
    m_either = re.match(r"^either\s+(.+)$", s, re.I)
    if m_either:
        parts = _split_outside_parens(
            m_either.group(1),
            r"\s+or\s+(?!more\b|less\b|null\b)",
        )
        if len(parts) >= 2:
            return {"any": [parse_condition(p, literals, depth + 1) for p in parts]}

    # Handle "both A and B" at top level
    m_both = re.match(r"^both\s+(.+)$", s, re.I)
    if m_both:
        parts = _split_top_level_clauses(m_both.group(1), "and")
        if len(parts) >= 2:
            return {"all": [parse_condition(p, literals, depth + 1) for p in parts]}

    # Handle top-level "A, and B, and either C or D"
    if re.search(r",\s*and\s+|\s+and\s+", s, re.I):
        # Protect "X or more" / "X or less" / "missing or null" / "card payments or bill payments"
        # by splitting only when there are multiple clauses
        if ", and " in low or " and either " in low or re.search(r"\b(?:is|was|equals|has)\b.+\band\b.+\b(?:is|was|equals|has|swapped|failed)\b", low):
            parts = _split_top_level_clauses(s, "and")
            if len(parts) > 1:
                return {"all": [parse_condition(p, literals, depth + 1) for p in parts]}

    if re.search(r"\s+or\s+", s, re.I) and not re.search(r"\bor\s+(?:more|less|null)\b", low):
        if re.search(r"\b(?:is|was|equals|has)\b.+\bor\b.+\b(?:is|was|equals|has|swapped|failed)\b", low):
            parts = _split_top_level_clauses(s, "or")
            if len(parts) > 1:
                return {"any": [parse_condition(p, literals, depth + 1) for p in parts]}

    return _parse_leaf(s, literals)


def parse_rule_text(text: str) -> tuple[dict[str, Any], ParsedOutcome]:
    """Parse a full Desk English rule text into (when_ast, ParsedOutcome)."""
    extracted = extract_quoted_strings(text)
    cond_text, outcome = parse_outcome_and_split_condition(extracted.masked_text)
    when_ast = parse_condition(cond_text, extracted.literals)
    return when_ast, outcome
