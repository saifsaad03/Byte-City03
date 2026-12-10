from __future__ import annotations

import re

EVENT_TYPE_KEYWORDS: dict[str, str] = {
    "LOGIN": "LOGIN",
    "DEVICE_CHANGE": "DEVICE_CHANGE",
    "SIM_SWAP": "SIM_SWAP",
    "PASSWORD_RESET": "PASSWORD_RESET",
    "BENEFICIARY_ADD": "BENEFICIARY_ADD",
    "TRANSFER": "TRANSFER",
    "MFS_CASHOUT": "MFS_CASHOUT",
    "CARD_TXN": "CARD_TXN",
    "BILL_PAY": "BILL_PAY",
    "SALARY_CREDIT": "SALARY_CREDIT",
    "REMITTANCE_IN": "REMITTANCE_IN",
    "ANALYST_VERDICT": "ANALYST_VERDICT",
}

BUILTIN_FACTS: set[str] = {
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
}

FEATURE_KEYWORDS: set[str] = {
    "f.agents_90m",
    "f.bills_20m",
    "f.card_30m",
    "f.card_cnt_5m",
    "f.card_count_10m",
    "f.card_max_120m",
    "f.card_max_30m",
    "f.card_txn_15m",
    "f.cash_count_60m",
    "f.cash_max_45m",
    "f.cashouts_10m",
    "f.cp_senders_30m",
    "f.cust_amt_60m",
    "f.dev_big_60m",
    "f.dev_fail_30m",
    "f.dev_people_60m",
    "f.devices_60m",
    "f.failed_25m",
    "f.failed_logins_20m",
    "f.failed_logins_30m",
    "f.failed_logins_45m",
    "f.failed_logins_60m",
    "f.last_memo",
    "f.last_out_memo",
    "f.last_reset_method",
    "f.mins_since_device_change",
    "f.mins_since_fail",
    "f.mins_since_login",
    "f.mins_since_out",
    "f.mins_since_reset",
    "f.mins_since_sim_swap",
    "f.new_device",
    "f.out_cnt_60m",
    "f.out_count_10m",
    "f.out_count_15m",
    "f.out_count_20m",
    "f.out_count_25m",
    "f.out_count_30m",
    "f.out_new_sum_90m",
    "f.out_sum_30m_inc",
    "f.out_sum_15m",
    "f.out_sum_30m",
    "f.out_sum_60m",
    "f.out_sum_90m",
    "f.payers_60m",
    "f.senders_15m",
    "f.senders_to_cp_60m",
    "f.small_card_10m",
    "f.tr_max_60m",
}

EVENT_FIELDS: set[str] = {
    "event.type",
    "event.amount",
    "event.account_id",
    "event.customer.id",
    "event.customer.segment",
    "event.customer.age_band",
    "event.customer.account_age_days",
    "event.customer.last_active_days",
    "event.customer.avg_monthly_out",
    "event.customer.home_geo",
    "event.geo",
    "event.device_id",
    "event.rail",
    "event.memo",
    "event.counterparty.account_id",
    "event.counterparty.bank",
    "event.counterparty.name",
    "event.counterparty.first_seen",
    "event.agent_id",
    "event.card_id",
    "event.merchant.id",
    "event.merchant.category",
    "event.merchant.country",
    "event.entry_mode",
    "event.biller_category",
    "event.source",
    "event.source_country",
    "event.success",
    "event.old_device_id",
    "event.new_device_id",
    "event.method",
    "event.beneficiary.account_id",
    "event.beneficiary.bank",
    "event.beneficiary.name",
    "event.ref_seq",
    "event.verdict",
}

ALL_GRADED_FACTS: set[str] = BUILTIN_FACTS | FEATURE_KEYWORDS


def _has_num(text: str, n: int) -> bool:
    """Return True if integer n appears as a standalone token in text."""
    return bool(re.search(rf"\b{n}\b", text))


def _extract_window_minutes(text: str) -> int | None:
    m = re.search(r"\b(\d+)\s*minutes?\b", text)
    return int(m.group(1)) if m else None


def map_phrase_to_fact(phrase: str) -> str | None:
    """Map a normalized lowercase English phrase (without quotes) to an official fact keyword."""
    p = re.sub(r"\s+", " ", phrase.lower().strip())
    win = _extract_window_minutes(p)

    # --- Failed logins ---
    if "failed" in p and ("login" in p or "log in" in p):
        if "same device" in p and win == 30:
            return "f.dev_fail_30m"
        if win is not None:
            if win == 25:
                return "f.failed_25m"
            if win in {20, 30, 45, 60}:
                return f"f.failed_logins_{win}m"
            return f"__unknown__.failed_logins_{win}m"

    # --- Outgoing payment counts / sums / mins_since_out ---
    if (
        "outgoing payment" in p
        or "transfers, mfs cash-outs, card payments or bill payments" in p
        or "transfer, mfs cash-out, card payment or bill payment" in p
    ):
        if "sum" in p or "total amount" in p or "total" in p:
            if win is not None:
                if win == 30 and (
                    "including this" in p
                    or "this event also counts" in p
                    or "current event" in p
                ):
                    return "f.out_sum_30m_inc"
                if win in {15, 30, 60, 90}:
                    return f"f.out_sum_{win}m"
                return f"__unknown__.out_sum_{win}m"
        elif any(k in p for k in ("since", "passed", "elapsed", "ago", "latest")) and win is None:
            return "f.mins_since_out"
        elif win is not None:
            if win == 60:
                return "f.out_cnt_60m"
            if win in {10, 15, 20, 25, 30}:
                return f"f.out_count_{win}m"
            return f"__unknown__.out_count_{win}m"

    # --- "Minutes since" features (do NOT require literal word "minutes", as value parser may strip "30 minutes") ---
    if "sim" in p and ("swap" in p or "swapped" in p):
        return "f.mins_since_sim_swap"
    if "device" in p and ("change" in p or "changed" in p or "moved" in p):
        if "new device" in p or "new_device_id" in p:
            return "f.new_device"
        return "f.mins_since_device_change"
    if "password" in p and "reset" in p:
        if "method" in p or "how" in p:
            return "f.last_reset_method"
        return "f.mins_since_reset"

    has_time_ref = any(
        k in p for k in ("minutes", "since", "ago", "passed", "elapsed")
    )
    if has_time_ref:
        if "beneficiary" in p or ("added" in p and "payee" in p):
            return "counterparty.mins_since_beneficiary_add"
        if "failed" in p and ("login" in p or "log in" in p):
            return "f.mins_since_fail"
        if "login" in p or "logged in" in p or "log in" in p:
            return "f.mins_since_login"
        if "outgoing" in p:
            return "f.mins_since_out"

    # --- Built-in facts ---
    if "confirmed" in p and ("fraud" in p or "fraudster" in p):
        return "counterparty.confirmed_fraud"
    if (
        ("never paid" in p or "payee is new" in p or "new payee" in p)
        and "amount" not in p
        and "sum" not in p
    ):
        return "counterparty.is_new"
    if "first paid" in p and ("days" in p or "ago" in p):
        return "counterparty.first_seen_days"
    if (
        "available balance" in p
        or "could still spend" in p
        or ("account" in p and "balance" in p)
    ):
        return "account.balance"
    if "dhaka" in p and "hour" in p:
        return "txn.hour"
    if "home" in p and (
        "city" in p or "district" in p or "geo" in p or "location" in p
    ):
        if (
            "customer" in p
            and ("usual" in p or "home" in p)
            and "whether" not in p
            and "same as" not in p
            and "matches" not in p
        ):
            return "event.customer.home_geo"
        return "txn.geo_is_home"
    if "percent" in p or "%" in p or "monthly outgoing" in p:
        if (
            "average monthly outgoing" in p
            and "percent" not in p
            and "%" not in p
        ):
            return "event.customer.avg_monthly_out"
        return "txn.amount_pct_of_monthly_avg"

    # --- Other features (exact numeric boundary matching via _has_num / win) ---
    if "different" in p and "agent" in p and _has_num(p, 90):
        return "f.agents_90m"
    if "bill payment" in p and _has_num(p, 20):
        return "f.bills_20m"
    if "card payment" in p:
        if ("largest" in p or "max" in p) and _has_num(p, 120):
            return "f.card_max_120m"
        if ("largest" in p or "max" in p) and _has_num(p, 30):
            return "f.card_max_30m"
        if _has_num(p, 100) and _has_num(p, 10):
            return "f.small_card_10m"
        if win == 5 or _has_num(p, 5):
            return "f.card_cnt_5m"
        if win == 10 or _has_num(p, 10):
            return "f.card_count_10m"
        if win == 15 or _has_num(p, 15):
            return "f.card_txn_15m"
        if win == 30 or _has_num(p, 30):
            return "f.card_30m"
    if "mfs cash-out" in p or "cash-out" in p:
        if ("largest" in p or "max" in p) and _has_num(p, 45):
            return "f.cash_max_45m"
        if _has_num(p, 60):
            return "f.cash_count_60m"
        if _has_num(p, 10):
            return "f.cashouts_10m"
    if (
        ("different" in p or "distinct" in p)
        and ("sender" in p or "payer" in p or "account" in p)
        and "payee" in p
    ):
        if _has_num(p, 15):
            return "f.senders_15m"
        if _has_num(p, 30):
            return "f.cp_senders_30m"
        if _has_num(p, 60):
            if "payer" in p:
                return "f.payers_60m"
            return "f.senders_to_cp_60m"
    if "different" in p and "customer" in p and "device" in p and _has_num(p, 60):
        return "f.dev_people_60m"
    if "different" in p and "device" in p and _has_num(p, 60):
        return "f.devices_60m"
    if "same device" in p and _has_num(p, 10000) and _has_num(p, 60):
        return "f.dev_big_60m"
    if ("sum" in p or "total" in p) and _has_num(p, 60) and "customer" in p:
        return "f.cust_amt_60m"
    if ("sum" in p or "total" in p) and _has_num(p, 90) and ("new" in p or "never paid" in p):
        return "f.out_new_sum_90m"
    if ("largest" in p or "max" in p) and "transfer" in p and _has_num(p, 60):
        return "f.tr_max_60m"
    if "last" in p and "memo" in p:
        if "cash-out" in p or "outgoing" in p:
            return "f.last_out_memo"
        return "f.last_memo"

    # --- Event fields (check account_age_days BEFORE age_band!) ---
    if "account age" in p or "days since the account was opened" in p:
        return "event.customer.account_age_days"
    if "last active" in p or "inactive" in p:
        return "event.customer.last_active_days"
    if re.search(r"\bage\s*band\b|\bcustomer'?s?\s+age\b|\baged\b", p):
        return "event.customer.age_band"
    if "memo" in p:
        return "event.memo"
    if "amount" in p:
        return "event.amount"
    if "rail" in p:
        return "event.rail"
    if "entry mode" in p:
        return "event.entry_mode"
    if "merchant" in p and "category" in p:
        return "event.merchant.category"
    if "merchant" in p and "country" in p:
        return "event.merchant.country"
    if "merchant" in p and "id" in p:
        return "event.merchant.id"
    if "biller" in p or "bill category" in p or "kind of bill" in p:
        return "event.biller_category"
    if "source country" in p or "remittance came from" in p:
        return "event.source_country"
    if "salary" in p and "source" in p:
        return "event.source"
    if "segment" in p:
        return "event.customer.segment"
    if "beneficiary" in p and "bank" in p:
        return "event.beneficiary.bank"
    if "beneficiary" in p and "name" in p:
        return "event.beneficiary.name"
    if "beneficiary" in p and "account" in p:
        return "event.beneficiary.account_id"
    if "device before" in p or "old device" in p:
        return "event.old_device_id"
    if "device after" in p:
        return "event.new_device_id"
    if "payee" in p and "bank" in p:
        return "event.counterparty.bank"
    if "payee" in p and "name" in p:
        return "event.counterparty.name"
    if "payee" in p and "account" in p:
        return "event.counterparty.account_id"
    if "agent" in p:
        return "event.agent_id"
    if "card" in p:
        return "event.card_id"
    if "device" in p:
        return "event.device_id"
    if "city" in p or "district" in p or "geo" in p or "place" in p:
        return "event.geo"
    if "event type" in p:
        return "event.type"
    if "login" in p and ("succeeded" in p or "worked" in p or "success" in p):
        return "event.success"

    return None
