from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse

from app.db.session import get_session_factory
from app.models.event import EventValidationError, validate_event_payload
from app.services.event_service import handle_decide

logger = logging.getLogger("night_watch")

router = APIRouter()

_UI_DIR = Path(__file__).resolve().parent.parent / "ui"
_NIGHT0_PATH = Path(__file__).resolve().parent.parent.parent / "sample_data" / "Night_Watch_Night_0.json"


@router.get("/health")
async def health() -> JSONResponse:
    """Official graded health check endpoint."""
    return JSONResponse(status_code=200, content={"status": "ok"})


@router.post("/decide")
async def decide(request: Request) -> JSONResponse:
    """Official graded event decision endpoint."""
    try:
        raw_bytes = await request.body()
        raw_data: Any = json.loads(raw_bytes)
    except Exception:
        return JSONResponse(status_code=400, content={"error": "MALFORMED_JSON"})

    try:
        parsed = validate_event_payload(raw_data)
        session_factory = getattr(request.app.state, "session_factory", None) or get_session_factory()
        status_code, body = await handle_decide(session_factory, parsed)
        return JSONResponse(status_code=status_code, content=body)
    except EventValidationError as exc:
        return JSONResponse(status_code=exc.status_code, content={"error": exc.error_code})
    except Exception:
        logger.exception("Unhandled internal error in POST /decide")
        return JSONResponse(status_code=500, content={"error": "INTERNAL_ERROR"})


# --- Non-graded Organizer Testing UI routes ---


@router.get("/tester", include_in_schema=False)
async def tester_index() -> FileResponse:
    return FileResponse(_UI_DIR / "index.html", media_type="text/html")


@router.get("/tester/style.css", include_in_schema=False)
async def tester_css() -> FileResponse:
    return FileResponse(_UI_DIR / "style.css", media_type="text/css")


@router.get("/tester/app.js", include_in_schema=False)
async def tester_js() -> FileResponse:
    return FileResponse(_UI_DIR / "app.js", media_type="application/javascript")


@router.get("/tester/night0", include_in_schema=False)
async def tester_night0() -> JSONResponse:
    data = json.loads(_NIGHT0_PATH.read_text(encoding="utf-8"))
    return JSONResponse(status_code=200, content=data)


@router.get("/tester/session/{session_id}/inspect", include_in_schema=False)
async def tester_inspect_session(session_id: str, request: Request) -> JSONResponse:
    """Non-graded inspection endpoint for the Organizer UI (reads session state & compiled rules)."""
    from sqlalchemy import select
    from app.models.database import (
        AccountModel,
        CompiledRuleModel,
        EventResponseModel,
        RulesetModel,
        SessionModel,
    )

    session_factory = getattr(request.app.state, "session_factory", None) or get_session_factory()
    async with session_factory() as db:
        sess = (
            await db.execute(select(SessionModel).where(SessionModel.session_id == session_id))
        ).scalar_one_or_none()
        if sess is None:
            return JSONResponse(status_code=404, content={"error": "UNKNOWN_SESSION"})

        accounts = (
            await db.execute(
                select(AccountModel)
                .where(AccountModel.session_id == session_id)
                .order_by(AccountModel.account_id.asc())
            )
        ).scalars().all()

        rs = (
            await db.execute(
                select(RulesetModel).where(
                    RulesetModel.session_id == session_id, RulesetModel.is_active.is_(True)
                )
            )
        ).scalar_one_or_none()

        compiled_rules = []
        raw_rules_by_id = {}
        if rs is not None:
            for rr in rs.raw_ruleset.get("rules", []):
                raw_rules_by_id[rr.get("id")] = rr.get("text", "")
            cr_rows = (
                await db.execute(
                    select(CompiledRuleModel)
                    .where(CompiledRuleModel.ruleset_id == rs.id)
                    .order_by(CompiledRuleModel.priority.asc(), CompiledRuleModel.rule_id.asc())
                )
            ).scalars().all()
            for r in cr_rows:
                compiled_rules.append(
                    {
                        "id": r.rule_id,
                        "priority": r.priority,
                        "enabled": r.enabled,
                        "text": raw_rules_by_id.get(r.rule_id, ""),
                        "when": r.when_ast,
                        "then": {
                            "decision": r.then_decision,
                            "reason": r.then_reason,
                            "freeze": r.then_freeze,
                        },
                        "stop": r.stop,
                    }
                )

        responses = (
            await db.execute(
                select(EventResponseModel)
                .where(EventResponseModel.session_id == session_id)
                .order_by(EventResponseModel.seq.asc())
            )
        ).scalars().all()

        return JSONResponse(
            status_code=200,
            content={
                "session_id": sess.session_id,
                "next_expected_seq": sess.next_expected_seq,
                "ended": sess.ended,
                "active_ruleset_version": sess.active_ruleset_version,
                "default": {
                    "decision": sess.active_default_decision,
                    "reason": sess.active_default_reason,
                },
                "accounts": [
                    {
                        "account_id": a.account_id,
                        "customer_id": a.customer_id,
                        "balance": int(a.balance),
                        "reserved_balance": int(a.reserved_balance),
                        "available_balance": int(a.balance) - int(a.reserved_balance),
                        "is_frozen": a.is_frozen,
                    }
                    for a in accounts
                ],
                "compiled_rules": compiled_rules,
                "processed_events": [
                    {
                        "seq": er.seq,
                        "http_status": er.http_status,
                        "response": er.response_body,
                    }
                    for er in responses
                ],
            },
        )
