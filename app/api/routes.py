from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse

from app.models.event import EventValidationError, validate_event_payload
from app.services.event_service import handle_decide_memory
from app.services.session_store import session_store
from app.utils.money import to_int_taka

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
        status_code, body = await handle_decide_memory(parsed)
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
async def tester_inspect_session(session_id: str) -> JSONResponse:
    """Non-graded inspection endpoint for the Organizer UI."""
    sess = await session_store.get(session_id)
    if sess is None:
        return JSONResponse(status_code=404, content={"error": "UNKNOWN_SESSION"})

    raw_texts = {}
    if sess.active_raw_ruleset:
        for rr in sess.active_raw_ruleset.get("rules", []):
            raw_texts[rr.get("id")] = rr.get("text", "")

    compiled_rules = []
    if sess.active_ruleset is not None:
        for r in sess.active_ruleset.rules:
            compiled_rules.append(
                {
                    "id": r.id,
                    "priority": r.priority,
                    "enabled": r.enabled,
                    "text": raw_texts.get(r.id, ""),
                    "when": r.when,
                    "then": {
                        "decision": r.decision,
                        "reason": r.reason,
                        "freeze": r.freeze,
                    },
                    "stop": r.stop,
                }
            )

    return JSONResponse(
        status_code=200,
        content={
            "session_id": sess.session_id,
            "next_expected_seq": sess.next_expected_seq,
            "ended": sess.ended,
            "active_ruleset_version": sess.active_ruleset.version if sess.active_ruleset else None,
            "default": {
                "decision": sess.active_default_decision,
                "reason": sess.active_default_reason,
            },
            "accounts": [
                {
                    "account_id": a.account_id,
                    "customer_id": a.customer_id,
                    "balance": to_int_taka(a.balance),
                    "reserved_balance": to_int_taka(a.reserved_balance),
                    "available_balance": to_int_taka(a.available_balance),
                    "is_frozen": a.is_frozen,
                }
                for a in sorted(sess.accounts.values(), key=lambda x: x.account_id)
            ],
            "compiled_rules": compiled_rules,
            "processed_events": [
                {
                    "seq": seq,
                    "http_status": st,
                    "response": body,
                }
                for seq, (_, _, st, body) in sorted(sess.responses.items())
            ],
        },
    )
