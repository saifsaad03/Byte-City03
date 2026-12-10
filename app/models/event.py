from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.helpers import parse_dhaka_date, parse_dhaka_timestamp


class EventValidationError(Exception):
    """Raised when an incoming event fails official schema validation."""

    def __init__(self, status_code: int, error_code: str, detail: str = "") -> None:
        super().__init__(detail or error_code)
        self.status_code = status_code
        self.error_code = error_code


class EventType(str, Enum):
    ANALYST_VERDICT = "ANALYST_VERDICT"
    BENEFICIARY_ADD = "BENEFICIARY_ADD"
    BILL_PAY = "BILL_PAY"
    CARD_TXN = "CARD_TXN"
    DEVICE_CHANGE = "DEVICE_CHANGE"
    LOGIN = "LOGIN"
    MFS_CASHOUT = "MFS_CASHOUT"
    PASSWORD_RESET = "PASSWORD_RESET"
    REMITTANCE_IN = "REMITTANCE_IN"
    RULES_UPDATE = "RULES_UPDATE"
    SALARY_CREDIT = "SALARY_CREDIT"
    SESSION_END = "SESSION_END"
    SESSION_START = "SESSION_START"
    SIM_SWAP = "SIM_SWAP"
    TRANSFER = "TRANSFER"


MONEY_IN_TYPES = {EventType.SALARY_CREDIT, EventType.REMITTANCE_IN}
MONEY_OUT_TYPES = {
    EventType.TRANSFER,
    EventType.CARD_TXN,
    EventType.BILL_PAY,
    EventType.MFS_CASHOUT,
}
MONEY_TYPES = MONEY_IN_TYPES | MONEY_OUT_TYPES

VALID_RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}
VALID_ENTRY_MODES = {"ONLINE", "POS"}
VALID_VERDICTS = {"FRAUD", "LEGIT"}
VALID_SEGMENTS = {
    "STUDENT",
    "SALARIED",
    "BUSINESS",
    "ELDERLY",
    "EXPAT_FAMILY",
    "GENERAL",
}
VALID_AGE_BANDS = {"18-25", "26-35", "36-45", "46-59", "60+"}


def _require_keys(obj: dict[str, Any], keys: list[str], allow_null: set[str] | None = None) -> None:
    allow_null = allow_null or set()
    for key in keys:
        if key not in obj:
            raise EventValidationError(400, "MISSING_FIELD", f"Missing required field: {key}")
        if key not in allow_null and obj[key] is None:
            raise EventValidationError(400, "MISSING_FIELD", f"Field cannot be null: {key}")


def _require_str(val: Any, name: str) -> str:
    if not isinstance(val, str):
        raise EventValidationError(400, "INVALID_FIELD", f"Field {name} must be a string")
    return val


def _require_int(val: Any, name: str, min_val: int | None = None) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise EventValidationError(400, "INVALID_FIELD", f"Field {name} must be an integer")
    if min_val is not None and val < min_val:
        raise EventValidationError(400, "INVALID_FIELD", f"Field {name} must be >= {min_val}")
    return val


def _require_bool(val: Any, name: str) -> bool:
    if not isinstance(val, bool):
        raise EventValidationError(400, "INVALID_FIELD", f"Field {name} must be a boolean")
    return val


def _require_dict(val: Any, name: str) -> dict[str, Any]:
    if not isinstance(val, dict):
        raise EventValidationError(400, "INVALID_FIELD", f"Field {name} must be an object")
    return val


def _require_ts(val: Any, name: str) -> datetime:
    if not isinstance(val, str):
        raise EventValidationError(400, "INVALID_FIELD", f"Field {name} must be a timestamp string")
    try:
        return parse_dhaka_timestamp(val)
    except ValueError as exc:
        raise EventValidationError(400, "INVALID_FIELD", str(exc)) from exc


class CustomerBlock(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    segment: str
    age_band: str
    account_age_days: int
    last_active_days: int
    avg_monthly_out: int
    home_geo: str


class CounterpartyBlock(BaseModel):
    model_config = ConfigDict(extra="ignore")
    account_id: str
    bank: str
    name: str
    first_seen: date | None


class BeneficiaryBlock(BaseModel):
    model_config = ConfigDict(extra="ignore")
    account_id: str
    bank: str
    name: str


class MerchantBlock(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    category: str
    country: str


class AccountConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    account_id: str
    customer_id: str
    balance: int

    @field_validator("balance")
    @classmethod
    def check_balance(cls, v: int) -> int:
        if v < 0:
            raise ValueError("balance must be >= 0")
        return v


class ParsedEvent(BaseModel):
    """Validated event wrapper with parsed envelope and raw payload."""

    model_config = ConfigDict(extra="ignore")
    session_id: str
    seq: int
    type: EventType
    ts: datetime
    received_at: datetime
    raw: dict[str, Any] = Field(default_factory=dict)


def _validate_customer(raw_customer: Any) -> None:
    c = _require_dict(raw_customer, "customer")
    _require_keys(
        c,
        [
            "id",
            "segment",
            "age_band",
            "account_age_days",
            "last_active_days",
            "avg_monthly_out",
            "home_geo",
        ],
    )
    _require_str(c["id"], "customer.id")
    seg = _require_str(c["segment"], "customer.segment")
    if seg not in VALID_SEGMENTS:
        raise EventValidationError(400, "INVALID_FIELD", f"Invalid customer.segment: {seg}")
    age = _require_str(c["age_band"], "customer.age_band")
    if age not in VALID_AGE_BANDS:
        raise EventValidationError(400, "INVALID_FIELD", f"Invalid customer.age_band: {age}")
    _require_int(c["account_age_days"], "customer.account_age_days", min_val=0)
    _require_int(c["last_active_days"], "customer.last_active_days", min_val=0)
    _require_int(c["avg_monthly_out"], "customer.avg_monthly_out", min_val=0)
    _require_str(c["home_geo"], "customer.home_geo")


def _validate_counterparty(raw_cp: Any) -> None:
    cp = _require_dict(raw_cp, "counterparty")
    _require_keys(cp, ["account_id", "bank", "name", "first_seen"], allow_null={"first_seen"})
    _require_str(cp["account_id"], "counterparty.account_id")
    _require_str(cp["bank"], "counterparty.bank")
    _require_str(cp["name"], "counterparty.name")
    if cp["first_seen"] is not None:
        fs = _require_str(cp["first_seen"], "counterparty.first_seen")
        try:
            parse_dhaka_date(fs)
        except ValueError as exc:
            raise EventValidationError(400, "INVALID_FIELD", str(exc)) from exc


def _validate_beneficiary(raw_b: Any) -> None:
    b = _require_dict(raw_b, "beneficiary")
    _require_keys(b, ["account_id", "bank", "name"])
    _require_str(b["account_id"], "beneficiary.account_id")
    _require_str(b["bank"], "beneficiary.bank")
    _require_str(b["name"], "beneficiary.name")


def _validate_merchant(raw_m: Any) -> None:
    m = _require_dict(raw_m, "merchant")
    _require_keys(m, ["id", "category", "country"])
    _require_str(m["id"], "merchant.id")
    _require_str(m["category"], "merchant.category")
    _require_str(m["country"], "merchant.country")


def _validate_ruleset_structure(raw_rules: Any) -> None:
    rs = _require_dict(raw_rules, "rules")
    _require_keys(rs, ["version", "default", "rules"])
    _require_str(rs["version"], "rules.version")
    default_obj = _require_dict(rs["default"], "rules.default")
    _require_keys(default_obj, ["decision", "reason"])
    _require_str(default_obj["decision"], "rules.default.decision")
    _require_str(default_obj["reason"], "rules.default.reason")
    if not isinstance(rs["rules"], list):
        raise EventValidationError(400, "INVALID_FIELD", "rules.rules must be an array")
    for idx, rule in enumerate(rs["rules"]):
        r = _require_dict(rule, f"rules.rules[{idx}]")
        _require_keys(r, ["id", "priority", "enabled", "text"])
        _require_str(r["id"], f"rules.rules[{idx}].id")
        _require_int(r["priority"], f"rules.rules[{idx}].priority")
        _require_bool(r["enabled"], f"rules.rules[{idx}].enabled")
        _require_str(r["text"], f"rules.rules[{idx}].text")


def validate_event_payload(raw: Any) -> ParsedEvent:
    """Validate raw JSON dict against the official Night Watch event schema."""
    if not isinstance(raw, dict):
        raise EventValidationError(400, "MALFORMED_JSON", "Request body must be a JSON object")

    _require_keys(raw, ["session_id", "seq", "type", "ts", "received_at"])
    session_id = _require_str(raw["session_id"], "session_id")
    if not session_id:
        raise EventValidationError(400, "INVALID_FIELD", "session_id cannot be empty")

    seq = _require_int(raw["seq"], "seq", min_val=1)
    raw_type = _require_str(raw["type"], "type")
    try:
        ev_type = EventType(raw_type)
    except ValueError as exc:
        raise EventValidationError(400, "UNKNOWN_TYPE", f"Unknown event type: {raw_type}") from exc

    ts = _require_ts(raw["ts"], "ts")
    received_at = _require_ts(raw["received_at"], "received_at")

    if ev_type == EventType.SESSION_START:
        if seq != 1:
            raise EventValidationError(400, "INVALID_FIELD", "SESSION_START must have seq=1")
        _require_keys(raw, ["config"])
        cfg = _require_dict(raw["config"], "config")
        _require_keys(
            cfg,
            ["night_start", "night_end", "hold_capacity_per_hour", "gap_timeout_ms", "accounts", "rules"],
        )
        _require_ts(cfg["night_start"], "config.night_start")
        _require_ts(cfg["night_end"], "config.night_end")
        _require_int(cfg["hold_capacity_per_hour"], "config.hold_capacity_per_hour", min_val=0)
        _require_int(cfg["gap_timeout_ms"], "config.gap_timeout_ms", min_val=0)
        if not isinstance(cfg["accounts"], list):
            raise EventValidationError(400, "INVALID_FIELD", "config.accounts must be an array")
        for idx, acc in enumerate(cfg["accounts"]):
            acc_dict = _require_dict(acc, f"config.accounts[{idx}]")
            _require_keys(acc_dict, ["account_id", "customer_id", "balance"])
            _require_str(acc_dict["account_id"], f"config.accounts[{idx}].account_id")
            _require_str(acc_dict["customer_id"], f"config.accounts[{idx}].customer_id")
            _require_int(acc_dict["balance"], f"config.accounts[{idx}].balance", min_val=0)
        _validate_ruleset_structure(cfg["rules"])

    elif ev_type == EventType.SESSION_END:
        pass

    elif ev_type == EventType.RULES_UPDATE:
        _require_keys(raw, ["rules"])
        _validate_ruleset_structure(raw["rules"])

    elif ev_type == EventType.ANALYST_VERDICT:
        _require_keys(raw, ["ref_seq", "verdict"])
        _require_int(raw["ref_seq"], "ref_seq", min_val=1)
        verdict = _require_str(raw["verdict"], "verdict")
        if verdict not in VALID_VERDICTS:
            raise EventValidationError(400, "INVALID_FIELD", f"Invalid verdict: {verdict}")

    elif ev_type == EventType.SIM_SWAP:
        _require_keys(raw, ["customer"])
        _validate_customer(raw["customer"])

    elif ev_type == EventType.LOGIN:
        _require_keys(raw, ["customer", "device_id", "geo", "success"])
        _validate_customer(raw["customer"])
        _require_str(raw["device_id"], "device_id")
        _require_str(raw["geo"], "geo")
        _require_bool(raw["success"], "success")

    elif ev_type == EventType.DEVICE_CHANGE:
        _require_keys(raw, ["customer", "old_device_id", "new_device_id"])
        _validate_customer(raw["customer"])
        _require_str(raw["old_device_id"], "old_device_id")
        _require_str(raw["new_device_id"], "new_device_id")

    elif ev_type == EventType.PASSWORD_RESET:
        _require_keys(raw, ["customer", "device_id", "method"])
        _validate_customer(raw["customer"])
        _require_str(raw["device_id"], "device_id")
        _require_str(raw["method"], "method")

    elif ev_type == EventType.BENEFICIARY_ADD:
        _require_keys(raw, ["customer", "beneficiary"])
        _validate_customer(raw["customer"])
        _validate_beneficiary(raw["beneficiary"])

    elif ev_type == EventType.SALARY_CREDIT:
        _require_keys(raw, ["customer", "account_id", "amount", "source"])
        _validate_customer(raw["customer"])
        _require_str(raw["account_id"], "account_id")
        _require_int(raw["amount"], "amount", min_val=1)
        _require_str(raw["source"], "source")

    elif ev_type == EventType.REMITTANCE_IN:
        _require_keys(raw, ["customer", "account_id", "amount", "source_country"])
        _validate_customer(raw["customer"])
        _require_str(raw["account_id"], "account_id")
        _require_int(raw["amount"], "amount", min_val=1)
        _require_str(raw["source_country"], "source_country")

    elif ev_type == EventType.BILL_PAY:
        _require_keys(raw, ["customer", "account_id", "amount", "biller_category"])
        _validate_customer(raw["customer"])
        _require_str(raw["account_id"], "account_id")
        _require_int(raw["amount"], "amount", min_val=1)
        _require_str(raw["biller_category"], "biller_category")

    elif ev_type == EventType.CARD_TXN:
        _require_keys(raw, ["customer", "account_id", "amount", "card_id", "merchant", "entry_mode"])
        _validate_customer(raw["customer"])
        _require_str(raw["account_id"], "account_id")
        _require_int(raw["amount"], "amount", min_val=1)
        _require_str(raw["card_id"], "card_id")
        _validate_merchant(raw["merchant"])
        em = _require_str(raw["entry_mode"], "entry_mode")
        if em not in VALID_ENTRY_MODES:
            raise EventValidationError(400, "INVALID_FIELD", f"Invalid entry_mode: {em}")

    elif ev_type == EventType.MFS_CASHOUT:
        _require_keys(raw, ["customer", "account_id", "amount", "agent_id", "geo"])
        _validate_customer(raw["customer"])
        _require_str(raw["account_id"], "account_id")
        _require_int(raw["amount"], "amount", min_val=1)
        _require_str(raw["agent_id"], "agent_id")
        _require_str(raw["geo"], "geo")
        if "memo" in raw and raw["memo"] is not None:
            _require_str(raw["memo"], "memo")

    elif ev_type == EventType.TRANSFER:
        _require_keys(raw, ["customer", "account_id", "amount", "rail", "device_id", "geo", "counterparty"])
        _validate_customer(raw["customer"])
        _require_str(raw["account_id"], "account_id")
        _require_int(raw["amount"], "amount", min_val=1)
        rail = _require_str(raw["rail"], "rail")
        if rail not in VALID_RAILS:
            raise EventValidationError(400, "INVALID_FIELD", f"Invalid rail: {rail}")
        _require_str(raw["device_id"], "device_id")
        _require_str(raw["geo"], "geo")
        _validate_counterparty(raw["counterparty"])
        if "memo" in raw and raw["memo"] is not None:
            _require_str(raw["memo"], "memo")

    return ParsedEvent(
        session_id=session_id,
        seq=seq,
        type=ev_type,
        ts=ts,
        received_at=received_at,
        raw=raw,
    )
