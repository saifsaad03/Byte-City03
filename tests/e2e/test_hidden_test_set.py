from __future__ import annotations

import json
from pathlib import Path

import pytest


@pytest.mark.asyncio
async def test_synthetic_hidden_test_set(client):
    path = (
        Path(__file__).resolve().parent.parent.parent
        / "sample_data"
        / "Hidden_Test_Set.json"
    )
    data = json.loads(path.read_text(encoding="utf-8"))

    for night in data["nights"]:
        for delivery in night["deliveries"]:
            resp = await client.post("/decide", json=delivery["event"])
            assert resp.status_code == delivery["status"], (
                f"{night['night']} seq {delivery['event']['seq']} status mismatch: "
                f"{resp.status_code} != {delivery['status']} ({resp.text})"
            )
            actual = resp.json()
            expected = delivery["body"]
            for key in ["decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts"]:
                if key in expected:
                    assert actual.get(key) == expected[key], (
                        f"{night['night']} seq {delivery['event']['seq']} field {key} mismatch: "
                        f"{actual.get(key)} != {expected[key]}"
                    )
