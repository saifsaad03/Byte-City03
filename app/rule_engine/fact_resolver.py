from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.utils.helpers import DHAKA_TZ, parse_dhaka_date, parse_dhaka_timestamp


_OUTGOING_TYPES = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}
_MONEY_OUT_TYPES = _OUTGOING_TYPES


def _get_nested(obj: dict[str, Any], path: str) -> Any:
    cur: Any = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def resolve_event_field(event: dict[str, Any], keyword: str) -> Any:
    """Resolve event.<path> from the current event dict."""
    if not keyword.startswith("event."):
        return None
    return _get_nested(event, keyword[len("event.") :])


def _in_window(past_ts: datetime, cur_ts: datetime, minutes: int) -> bool:
    delta = cur_ts - past_ts
    return timedelta(0) <= delta <= timedelta(minutes=minutes)


def _whole_mins_since(past_ts: datetime, cur_ts: datetime) -> int:
    return int((cur_ts - past_ts).total_seconds() // 60)


def _event_ts(ev: dict[str, Any]) -> datetime:
    ts_val = ev.get("_ts_dt")
    if isinstance(ts_val, datetime):
        return ts_val
    return parse_dhaka_timestamp(ev["ts"])


def resolve_builtin_fact(
    keyword: str,
    event: dict[str, Any],
    available_balance: int,
    history: list[dict[str, Any]],
    confirmed_fraud_payees: set[str],
) -> Any:
    """Compute one of the 8 official built-in facts."""
    ev_type = event.get("type")
    cur_ts = _event_ts(event)

    if keyword == "account.balance":
        return available_balance if ev_type in _MONEY_OUT_TYPES else None

    if keyword == "txn.hour":
        return cur_ts.astimezone(DHAKA_TZ).hour if ev_type in _MONEY_OUT_TYPES else None

    if keyword == "txn.geo_is_home":
        if ev_type not in _MONEY_OUT_TYPES or "geo" not in event or event["geo"] is None:
            return None
        home_geo = _get_nested(event, "customer.home_geo")
        if home_geo is None:
            return None
        return event["geo"] == home_geo

    if keyword == "txn.amount_pct_of_monthly_avg":
        if ev_type not in _MONEY_OUT_TYPES:
            return None
        amount = event.get("amount")
        avg_out = _get_nested(event, "customer.avg_monthly_out")
        if amount is None or avg_out is None:
            return None
        return (int(amount) * 100) // max(1, int(avg_out))

    if keyword == "counterparty.is_new":
        if ev_type != "TRANSFER":
            return None
        return _get_nested(event, "counterparty.first_seen") is None

    if keyword == "counterparty.first_seen_days":
        if ev_type != "TRANSFER":
            return None
        fs = _get_nested(event, "counterparty.first_seen")
        if fs is None:
            return None
        fs_date = parse_dhaka_date(fs)
        return (cur_ts.astimezone(DHAKA_TZ).date() - fs_date).days

    if keyword == "counterparty.confirmed_fraud":
        if ev_type != "TRANSFER":
            return None
        cp_acc = _get_nested(event, "counterparty.account_id")
        if cp_acc is None:
            return False
        return cp_acc in confirmed_fraud_payees

    if keyword == "counterparty.mins_since_beneficiary_add":
        if ev_type != "TRANSFER":
            return None
        cust_id = _get_nested(event, "customer.id")
        cp_acc = _get_nested(event, "counterparty.account_id")
        if cust_id is None or cp_acc is None:
            return None
        for past in reversed(history):
            if (
                past.get("type") == "BENEFICIARY_ADD"
                and _get_nested(past, "customer.id") == cust_id
                and _get_nested(past, "beneficiary.account_id") == cp_acc
            ):
                return _whole_mins_since(_event_ts(past), cur_ts)
        return None

    return None


def resolve_feature(
    keyword: str,
    event: dict[str, Any],
    history: list[dict[str, Any]],
) -> Any:
    """Compute any of the 34 official historical features f.<name>."""
    cur_ts = _event_ts(event)
    cur_acc = event.get("account_id")
    cur_cust = _get_nested(event, "customer.id")
    cur_card = event.get("card_id")
    cur_dev = event.get("device_id")
    cur_cp = _get_nested(event, "counterparty.account_id")

    # Helper to iterate history + optionally current event
    def _all_events(include_current: bool) -> list[dict[str, Any]]:
        return [*history, event] if include_current else history

    if keyword == "f.agents_90m":
        if cur_acc is None:
            return None
        vals = {
            (type(ev["agent_id"]), ev["agent_id"])
            for ev in _all_events(True)
            if ev.get("type") == "MFS_CASHOUT"
            and ev.get("account_id") == cur_acc
            and ev.get("agent_id") is not None
            and _in_window(_event_ts(ev), cur_ts, 90)
        }
        return len(vals)

    if keyword == "f.bills_20m":
        if cur_acc is None:
            return None
        return sum(
            1
            for ev in history
            if ev.get("type") == "BILL_PAY"
            and ev.get("account_id") == cur_acc
            and _in_window(_event_ts(ev), cur_ts, 20)
        )

    if keyword in {"f.card_cnt_5m", "f.card_count_10m", "f.card_txn_15m", "f.card_30m"}:
        if cur_card is None:
            return None
        w = {"f.card_cnt_5m": 5, "f.card_count_10m": 10, "f.card_txn_15m": 15, "f.card_30m": 30}[keyword]
        return sum(
            1
            for ev in history
            if ev.get("type") == "CARD_TXN"
            and ev.get("card_id") == cur_card
            and _in_window(_event_ts(ev), cur_ts, w)
        )

    if keyword == "f.card_max_120m":
        if cur_card is None:
            return None
        amts = [
            ev["amount"]
            for ev in _all_events(True)
            if ev.get("type") == "CARD_TXN"
            and ev.get("card_id") == cur_card
            and ev.get("amount") is not None
            and _in_window(_event_ts(ev), cur_ts, 120)
        ]
        return max(amts) if amts else None

    if keyword == "f.card_max_30m":
        if cur_card is None:
            return None
        amts = [
            ev["amount"]
            for ev in history
            if ev.get("type") == "CARD_TXN"
            and ev.get("card_id") == cur_card
            and ev.get("amount") is not None
            and _in_window(_event_ts(ev), cur_ts, 30)
        ]
        return max(amts) if amts else None

    if keyword == "f.small_card_10m":
        if cur_card is None:
            return None
        return sum(
            1
            for ev in history
            if ev.get("type") == "CARD_TXN"
            and ev.get("card_id") == cur_card
            and ev.get("amount") is not None
            and ev["amount"] <= 100
            and _in_window(_event_ts(ev), cur_ts, 10)
        )

    if keyword == "f.cash_count_60m":
        if cur_cust is None:
            return None
        return sum(
            1
            for ev in history
            if ev.get("type") == "MFS_CASHOUT"
            and _get_nested(ev, "customer.id") == cur_cust
            and _in_window(_event_ts(ev), cur_ts, 60)
        )

    if keyword == "f.cash_max_45m":
        if cur_acc is None:
            return None
        amts = [
            ev["amount"]
            for ev in history
            if ev.get("type") == "MFS_CASHOUT"
            and ev.get("account_id") == cur_acc
            and ev.get("amount") is not None
            and _in_window(_event_ts(ev), cur_ts, 45)
        ]
        return max(amts) if amts else None

    if keyword == "f.cashouts_10m":
        if cur_acc is None:
            return None
        return sum(
            1
            for ev in history
            if ev.get("type") == "MFS_CASHOUT"
            and ev.get("account_id") == cur_acc
            and _in_window(_event_ts(ev), cur_ts, 10)
        )

    if keyword in {"f.senders_15m", "f.cp_senders_30m", "f.senders_to_cp_60m", "f.payers_60m"}:
        if cur_cp is None:
            return None
        cfg = {
            "f.senders_15m": (15, True),
            "f.cp_senders_30m": (30, True),
            "f.senders_to_cp_60m": (60, True),
            "f.payers_60m": (60, False),
        }[keyword]
        w, inc = cfg
        vals = {
            (type(ev["account_id"]), ev["account_id"])
            for ev in _all_events(inc)
            if ev.get("type") == "TRANSFER"
            and _get_nested(ev, "counterparty.account_id") == cur_cp
            and ev.get("account_id") is not None
            and _in_window(_event_ts(ev), cur_ts, w)
        }
        return len(vals)

    if keyword == "f.cust_amt_60m":
        if cur_cust is None:
            return None
        return sum(
            int(ev["amount"])
            for ev in history
            if ev.get("type") in {"TRANSFER", "LOGIN"}
            and _get_nested(ev, "customer.id") == cur_cust
            and ev.get("amount") is not None
            and _in_window(_event_ts(ev), cur_ts, 60)
        )

    if keyword == "f.dev_big_60m":
        if cur_dev is None:
            return None
        return sum(
            1
            for ev in history
            if ev.get("type") in {"TRANSFER", "MFS_CASHOUT"}
            and ev.get("device_id") == cur_dev
            and ev.get("amount") is not None
            and ev["amount"] >= 10000
            and _in_window(_event_ts(ev), cur_ts, 60)
        )

    if keyword == "f.dev_fail_30m":
        if cur_dev is None:
            return None
        return sum(
            1
            for ev in history
            if ev.get("type") == "LOGIN"
            and ev.get("device_id") == cur_dev
            and ev.get("success") is False
            and _in_window(_event_ts(ev), cur_ts, 30)
        )

    if keyword == "f.dev_people_60m":
        if cur_dev is None:
            return None
        vals = {
            (type(_get_nested(ev, "customer.id")), _get_nested(ev, "customer.id"))
            for ev in history
            if ev.get("type") in {"LOGIN", "TRANSFER"}
            and ev.get("device_id") == cur_dev
            and _get_nested(ev, "customer.id") is not None
            and _in_window(_event_ts(ev), cur_ts, 60)
        }
        return len(vals)

    if keyword == "f.devices_60m":
        if cur_cust is None:
            return None
        vals = {
            (type(ev["device_id"]), ev["device_id"])
            for ev in history
            if ev.get("type") == "LOGIN"
            and _get_nested(ev, "customer.id") == cur_cust
            and ev.get("device_id") is not None
            and _in_window(_event_ts(ev), cur_ts, 60)
        }
        return len(vals)

    if keyword in {
        "f.failed_25m",
        "f.failed_logins_20m",
        "f.failed_logins_30m",
        "f.failed_logins_45m",
        "f.failed_logins_60m",
    }:
        if cur_cust is None:
            return None
        w = {
            "f.failed_25m": 25,
            "f.failed_logins_20m": 20,
            "f.failed_logins_30m": 30,
            "f.failed_logins_45m": 45,
            "f.failed_logins_60m": 60,
        }[keyword]
        return sum(
            1
            for ev in history
            if ev.get("type") == "LOGIN"
            and _get_nested(ev, "customer.id") == cur_cust
            and ev.get("success") is False
            and _in_window(_event_ts(ev), cur_ts, w)
        )

    if keyword == "f.last_memo":
        if cur_acc is None:
            return None
        for ev in reversed(history):
            if ev.get("type") == "TRANSFER" and ev.get("account_id") == cur_acc:
                return ev.get("memo")
        return None

    if keyword == "f.last_out_memo":
        if cur_acc is None:
            return None
        for ev in reversed(history):
            if ev.get("type") in {"TRANSFER", "MFS_CASHOUT"} and ev.get("account_id") == cur_acc:
                return ev.get("memo")
        return None

    if keyword == "f.last_reset_method":
        if cur_cust is None:
            return None
        for ev in reversed(history):
            if ev.get("type") == "PASSWORD_RESET" and _get_nested(ev, "customer.id") == cur_cust:
                return ev.get("method")
        return None

    if keyword == "f.new_device":
        if cur_cust is None:
            return None
        for ev in reversed(history):
            if ev.get("type") == "DEVICE_CHANGE" and _get_nested(ev, "customer.id") == cur_cust:
                return ev.get("new_device_id")
        return None

    if keyword == "f.mins_since_device_change":
        if cur_cust is None:
            return None
        for ev in reversed(history):
            if ev.get("type") == "DEVICE_CHANGE" and _get_nested(ev, "customer.id") == cur_cust:
                return _whole_mins_since(_event_ts(ev), cur_ts)
        return None

    if keyword == "f.mins_since_fail":
        if cur_cust is None:
            return None
        for ev in reversed(history):
            if (
                ev.get("type") == "LOGIN"
                and _get_nested(ev, "customer.id") == cur_cust
                and ev.get("success") is False
            ):
                return _whole_mins_since(_event_ts(ev), cur_ts)
        return None

    if keyword == "f.mins_since_login":
        if cur_cust is None:
            return None
        for ev in reversed(history):
            if (
                ev.get("type") == "LOGIN"
                and _get_nested(ev, "customer.id") == cur_cust
                and ev.get("success") is True
            ):
                return _whole_mins_since(_event_ts(ev), cur_ts)
        return None

    if keyword == "f.mins_since_out":
        if cur_acc is None:
            return None
        for ev in reversed(history):
            if ev.get("type") in _OUTGOING_TYPES and ev.get("account_id") == cur_acc:
                return _whole_mins_since(_event_ts(ev), cur_ts)
        return None

    if keyword == "f.mins_since_reset":
        if cur_cust is None:
            return None
        for ev in reversed(history):
            if ev.get("type") == "PASSWORD_RESET" and _get_nested(ev, "customer.id") == cur_cust:
                return _whole_mins_since(_event_ts(ev), cur_ts)
        return None

    if keyword == "f.mins_since_sim_swap":
        if cur_cust is None:
            return None
        for ev in reversed(history):
            if ev.get("type") == "SIM_SWAP" and _get_nested(ev, "customer.id") == cur_cust:
                return _whole_mins_since(_event_ts(ev), cur_ts)
        return None

    if keyword in {
        "f.out_count_10m",
        "f.out_count_15m",
        "f.out_count_20m",
        "f.out_count_25m",
        "f.out_count_30m",
        "f.out_cnt_60m",
    }:
        if cur_acc is None:
            return None
        w = {
            "f.out_count_10m": 10,
            "f.out_count_15m": 15,
            "f.out_count_20m": 20,
            "f.out_count_25m": 25,
            "f.out_count_30m": 30,
            "f.out_cnt_60m": 60,
        }[keyword]
        return sum(
            1
            for ev in history
            if ev.get("type") in _OUTGOING_TYPES
            and ev.get("account_id") == cur_acc
            and _in_window(_event_ts(ev), cur_ts, w)
        )

    if keyword == "f.out_new_sum_90m":
        if cur_acc is None:
            return None
        return sum(
            int(ev["amount"])
            for ev in history
            if ev.get("type") == "TRANSFER"
            and ev.get("account_id") == cur_acc
            and _get_nested(ev, "counterparty.first_seen") is None
            and ev.get("amount") is not None
            and _in_window(_event_ts(ev), cur_ts, 90)
        )

    if keyword in {
        "f.out_sum_15m",
        "f.out_sum_30m",
        "f.out_sum_30m_inc",
        "f.out_sum_60m",
        "f.out_sum_90m",
    }:
        if cur_acc is None:
            return None
        w, inc = {
            "f.out_sum_15m": (15, False),
            "f.out_sum_30m": (30, False),
            "f.out_sum_30m_inc": (30, True),
            "f.out_sum_60m": (60, False),
            "f.out_sum_90m": (90, False),
        }[keyword]
        return sum(
            int(ev["amount"])
            for ev in _all_events(inc)
            if ev.get("type") in _OUTGOING_TYPES
            and ev.get("account_id") == cur_acc
            and ev.get("amount") is not None
            and _in_window(_event_ts(ev), cur_ts, w)
        )

    if keyword == "f.tr_max_60m":
        if cur_acc is None:
            return None
        amts = [
            ev["amount"]
            for ev in history
            if ev.get("type") == "TRANSFER"
            and ev.get("account_id") == cur_acc
            and ev.get("amount") is not None
            and _in_window(_event_ts(ev), cur_ts, 60)
        ]
        return max(amts) if amts else None

    return None


def compute_fact(
    keyword: str,
    event: dict[str, Any],
    available_balance: int,
    history: list[dict[str, Any]],
    confirmed_fraud_payees: set[str],
) -> Any:
    """Compute any official fact (event.*, built-in, or f.*) or None if unknown."""
    if keyword.startswith("event."):
        return resolve_event_field(event, keyword)
    if keyword.startswith("f."):
        return resolve_feature(keyword, event, history)
    return resolve_builtin_fact(
        keyword, event, available_balance, history, confirmed_fraud_payees
    )
