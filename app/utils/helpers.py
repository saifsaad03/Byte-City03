from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

DHAKA_TZ = timezone(timedelta(hours=6))
_TS_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")
_DATE_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def canonical_json(data: Any) -> str:
    """Return deterministic canonical JSON string for payload comparison."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def payload_hash(data: Any) -> str:
    """Return SHA-256 hex digest of canonical JSON."""
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


def parse_dhaka_timestamp(value: str) -> datetime:
    """Parse strict YYYY-MM-DDTHH:MM:SS+06:00 timestamp."""
    if not isinstance(value, str) or not _TS_REGEX.match(value):
        raise ValueError("Timestamp must match YYYY-MM-DDTHH:MM:SS+06:00")
    dt = datetime.fromisoformat(value)
    return dt.astimezone(DHAKA_TZ)


def parse_dhaka_date(value: str) -> date:
    """Parse strict YYYY-MM-DD date string."""
    if not isinstance(value, str) or not _DATE_REGEX.match(value):
        raise ValueError("Date must match YYYY-MM-DD")
    return date.fromisoformat(value)


def dhaka_hour_key(dt: datetime) -> str:
    """Return YYYY-MM-DDTHH in Dhaka time for hourly hold capacity bucketing."""
    return dt.astimezone(DHAKA_TZ).strftime("%Y-%m-%dT%H")
