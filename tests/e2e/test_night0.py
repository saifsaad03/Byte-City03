from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest


@pytest.mark.asyncio
async def test_night0_full_replay_including_ooo(client):
    night0_path = (
        Path(__file__).resolve().parent.parent.parent
        / "sample_data"
        / "Night_Watch_Night_0.json"
    )
    data = json.loads(night0_path.read_text(encoding="utf-8"))
    deliveries = data["deliveries"]

    # seq 1: SESSION_START alone
    d0 = deliveries[0]
    r0 = await client.post("/decide", json=d0["event"])
    assert r0.status_code == d0["status"]
    assert r0.json() == d0["body"]

    # seq 2
    d1 = deliveries[1]
    r1 = await client.post("/decide", json=d1["event"])
    assert r1.status_code == d1["status"]
    assert r1.json() == d1["body"]

    # OOO wave: send seq 4 first, then seq 3 50ms later
    d_seq3 = deliveries[2]
    d_seq4 = deliveries[3]

    async def send_seq4():
        return await client.post("/decide", json=d_seq4["event"])

    async def send_seq3_delayed():
        await asyncio.sleep(0.05)
        return await client.post("/decide", json=d_seq3["event"])

    r4, r3 = await asyncio.gather(send_seq4(), send_seq3_delayed())
    assert r3.status_code == d_seq3["status"]
    assert r3.json() == d_seq3["body"]
    assert r4.status_code == d_seq4["status"]
    assert r4.json() == d_seq4["body"]

    # Remaining sequential deliveries (seq 5, 6, 7)
    for d in deliveries[4:]:
        resp = await client.post("/decide", json=d["event"])
        assert resp.status_code == d["status"]
        actual = resp.json()
        expected = d["body"]
        for key in ["decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts"]:
            if key in expected:
                assert actual.get(key) == expected[key], f"Mismatch on seq {d['event']['seq']} field {key}"
