from __future__ import annotations

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import CompiledRuleModel, RulesetModel, SessionModel
from app.rule_engine.compiler import CompiledRule, CompiledRuleset, compile_ruleset


_RULESET_CACHE: dict[tuple[str, str], CompiledRuleset] = {}


async def save_compiled_ruleset(
    db: AsyncSession,
    session_id: str,
    seq: int,
    raw_ruleset: dict[str, Any],
) -> CompiledRuleset:
    """Compile and persist a ruleset, deactivating any previous active ruleset."""
    compiled = compile_ruleset(raw_ruleset)
    _RULESET_CACHE[(session_id, compiled.version)] = compiled

    await db.execute(
        update(RulesetModel)
        .where(RulesetModel.session_id == session_id, RulesetModel.is_active.is_(True))
        .values(is_active=False)
    )

    rs_model = RulesetModel(
        session_id=session_id,
        seq=seq,
        version=compiled.version,
        default_decision=compiled.default_decision,
        default_reason=compiled.default_reason,
        raw_ruleset=raw_ruleset,
        is_active=True,
    )
    db.add(rs_model)
    await db.flush()

    for rule in compiled.rules:
        db.add(
            CompiledRuleModel(
                ruleset_id=rs_model.id,
                rule_id=rule.id,
                priority=rule.priority,
                enabled=rule.enabled,
                stop=rule.stop,
                then_decision=rule.decision,
                then_reason=rule.reason,
                then_freeze=rule.freeze,
                when_ast=rule.when,
                referenced_facts=rule.referenced_facts,
            )
        )

    await db.execute(
        update(SessionModel)
        .where(SessionModel.session_id == session_id)
        .values(
            active_ruleset_version=compiled.version,
            active_default_decision=compiled.default_decision,
            active_default_reason=compiled.default_reason,
        )
    )
    return compiled


async def load_active_ruleset(
    db: AsyncSession, session_id: str, version: str | None = None
) -> CompiledRuleset | None:
    """Load the currently active CompiledRuleset for a session (using read-through cache)."""
    if version is not None and (session_id, version) in _RULESET_CACHE:
        return _RULESET_CACHE[(session_id, version)]

    res = await db.execute(
        select(RulesetModel).where(
            RulesetModel.session_id == session_id, RulesetModel.is_active.is_(True)
        )
    )
    rs = res.scalar_one_or_none()
    if rs is None:
        return None

    rules_res = await db.execute(
        select(CompiledRuleModel)
        .where(CompiledRuleModel.ruleset_id == rs.id)
        .order_by(CompiledRuleModel.priority.asc(), CompiledRuleModel.rule_id.asc())
    )
    rules = [
        CompiledRule(
            id=r.rule_id,
            priority=r.priority,
            enabled=r.enabled,
            when=r.when_ast,
            decision=r.then_decision,
            reason=r.then_reason,
            freeze=r.then_freeze,
            stop=r.stop,
            referenced_facts=list(r.referenced_facts),
        )
        for r in rules_res.scalars().all()
    ]
    return CompiledRuleset(
        version=rs.version,
        default_decision=rs.default_decision,
        default_reason=rs.default_reason,
        rules=rules,
    )
