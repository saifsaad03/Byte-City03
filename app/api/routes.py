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
