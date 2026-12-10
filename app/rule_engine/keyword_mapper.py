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


def map_phrase_to_fact(phrase: str) -> str | None:
    """Map a normalized lowercase English phrase (without quotes) to an official fact keyword."""
    p = re.sub(r"\s+", " ", phrase.lower().strip())

    # --- Parameterized features ---
    m = re.search(
        r"failed (?:to log in|logins?).*?\b(\d+)\s*minutes?\b",
        p,
    )
    if m:
        w = int(m.group(1))
        if w == 25:
            return "f.failed_25m"
        if w in {20, 30, 45, 60}:
            return f"f.failed_logins_{w}m"
        return f"__unknown__.failed_logins_{w}m"

    if "failed" in p and "login" in p and "same device" in p and "30" in p:
        return "f.dev_fail_30m"

    # Outgoing payment counts / sums
    if (
        "outgoing payment" in p
        or "transfers, mfs cash-outs, card payments or bill payments" in p
        or "transfer, mfs cash-out, card payment or bill payment" in p
    ):
        m_min = re.search(r"\b(\d+)\s*minutes?\b", p)
        if "sum" in p or "total amount" in p or "total" in p:
            if m_min:
                w = int(m_min.group(1))
                if w == 30 and ("including this" in p or "this event also counts" in p or "current event" in p):
                    return "f.out_sum_30m_inc"
                if w in {15, 30, 60, 90}:
                    return f"f.out_sum_{w}m"
                return f"__unknown__.out_sum_{w}m"
        elif "minutes" in p and ("since" in p or "passed" in p or "latest" in p):
            return "f.mins_since_out"
        elif m_min:
            w = int(m_min.group(1))
            if w == 60:
                return "f.out_cnt_60m"
            if w in {10, 15, 20, 25, 30}:
                return f"f.out_count_{w}m"
            return f"__unknown__.out_count_{w}m"

    # Minutes since events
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
    if "minutes" in p and ("since" in p or "ago" in p or "passed" in p):
        if "failed" in p and "login" in p:
            return "f.mins_since_fail"
        if "login" in p or "logged in" in p:
            return "f.mins_since_login"
        if "beneficiary" in p or ("added" in p and "payee" in p):
            return "counterparty.mins_since_beneficiary_add"

    # Built-in facts
    if "confirmed" in p and ("fraud" in p or "fraudster" in p):
        return "counterparty.confirmed_fraud"
    if ("never paid" in p or "payee is new" in p or "new payee" in p) and "amount" not in p and "sum" not in p:
        return "counterparty.is_new"
    if "first paid" in p and "days" in p:
        return "counterparty.first_seen_days"
    if "available balance" in p or "could still spend" in p or ("account" in p and "balance" in p):
        return "account.balance"
    if "dhaka" in p and "hour" in p:
        return "txn.hour"
    if "home" in p and ("city" in p or "district" in p or "geo" in p or "location" in p):
        if "customer" in p and ("usual" in p or "home" in p) and "whether" not in p and "same as" not in p and "matches" not in p:
            return "event.customer.home_geo"
        return "txn.geo_is_home"
    if "percent" in p or "%" in p or "monthly outgoing" in p:
        if "average monthly outgoing" in p and "percent" not in p and "%" not in p:
            return "event.customer.avg_monthly_out"
        return "txn.amount_pct_of_monthly_avg"

    # Other features
    if "different" in p and "agent" in p and "90" in p:
        return "f.agents_90m"
    if "bill payment" in p and "20" in p:
        return "f.bills_20m"
    if "card payment" in p:
        if ("largest" in p or "max" in p) and "120" in p:
            return "f.card_max_120m"
        if ("largest" in p or "max" in p) and "30" in p:
            return "f.card_max_30m"
        if "100" in p and "10" in p:
            return "f.small_card_10m"
        if "5" in p:
            return "f.card_cnt_5m"
        if "10" in p:
            return "f.card_count_10m"
        if "15" in p:
            return "f.card_txn_15m"
        if "30" in p:
            return "f.card_30m"
    if "mfs cash-out" in p or "cash-out" in p:
        if ("largest" in p or "max" in p) and "45" in p:
            return "f.cash_max_45m"
        if "60" in p:
            return "f.cash_count_60m"
        if "10" in p:
            return "f.cashouts_10m"
    if ("different" in p or "distinct" in p) and ("sender" in p or "payer" in p or "account" in p) and "payee" in p:
        if "15" in p:
            return "f.senders_15m"
        if "30" in p:
            return "f.cp_senders_30m"
        if "60" in p:
            if "payer" in p:
                return "f.payers_60m"
            return "f.senders_to_cp_60m"
    if "different" in p and "customer" in p and "device" in p and "60" in p:
        return "f.dev_people_60m"
    if "different" in p and "device" in p and "60" in p:
        return "f.devices_60m"
    if "same device" in p and "10000" in p and "60" in p:
        return "f.dev_big_60m"
    if ("sum" in p or "total" in p) and "60" in p and "customer" in p:
        return "f.cust_amt_60m"
    if ("sum" in p or "total" in p) and "90" in p and ("new" in p or "never paid" in p):
        return "f.out_new_sum_90m"
    if ("largest" in p or "max" in p) and "transfer" in p and "60" in p:
        return "f.tr_max_60m"
    if "last" in p and "memo" in p:
        if "cash-out" in p or "outgoing" in p:
            return "f.last_out_memo"
        return "f.last_memo"

    # Event fields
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
    if "age" in p:
        return "event.customer.age_band"
    if "account age" in p or "days since the account was opened" in p:
        return "event.customer.account_age_days"
    if "last active" in p or "inactive" in p:
        return "event.customer.last_active_days"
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

    return None
