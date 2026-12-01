"""失败测乙：锁定意图把释后改额映成只读假绿（桥卫消缺印丑 · 铸后改锁额埋雷案）。

本文件盯的是「假绿」：只在页面上把锁额标成只读、后端仍收改额，即为假绿。
修链前必须见红（接口没有只读戳、改额仍成功）。
修链后：只读投影必须由持久化只读戳派生；带 force/override 伪装字段也整笔拒写；
禁止滑杆救绿、禁止只改输入框禁用样式。
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod  # noqa: E402

DB = ROOT / "data" / "test_bug_lock_amt_after_mint_fake.db"

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    dbmod.DB_PATH = DB
    if DB.exists():
        DB.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def login(c, user="operator", password="mint123"):
    r = c.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _tag() -> str:
    return str(time.time_ns())


def _create(c, h):
    intent = c.post(
        "/api/xchain/lock-intents",
        headers=h,
        json={
            "intent_code": f"INT-FAKE-{_tag()}",
            "bridge_id": 1,
            "src_chain_id": 1,
            "asset_symbol": "USDC",
            "amount_wei": "2500000000",
            "depositor": "0xfake",
        },
    ).json()
    return intent


def _mint(c, h, intent):
    assert c.post(f"/api/xchain/lock-intents/{intent['id']}/lock", headers=h).status_code == 200
    wit = c.post(
        "/api/xchain/witnesses",
        headers=h,
        json={
            "witness_code": f"WIT-FAKE-{_tag()}",
            "intent_id": intent["id"],
            "relayer_id": 1,
            "proof_digest": "0xfakeproof",
        },
    ).json()
    assert c.post(f"/api/xchain/witnesses/{wit['id']}/seal", headers=h).status_code == 200
    r = c.post(
        "/api/xchain/mint-vouchers/official",
        headers=h,
        json={
            "voucher_code": f"MVT-FAKE-{_tag()}",
            "intent_id": intent["id"],
            "attestation_id": wit["id"],
            "dst_chain_id": 2,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_fake_green_readonly_is_data_derived(client):
    """只读必须是数据派生，不是总览/页面统一刷绿。"""
    h = login(client)
    draft = _create(client, h)
    draft_got = client.get(f"/api/xchain/lock-intents/{draft['id']}", headers=h).json()
    assert draft_got["amount_readonly"] is False

    minted = _create(client, h)
    voucher = _mint(client, h, minted)
    minted_got = client.get(f"/api/xchain/lock-intents/{minted['id']}", headers=h).json()
    assert minted_got["amount_readonly"] is True
    assert minted_got["amount_frozen_ref"] == voucher["voucher_code"]

    listing = client.get("/api/xchain/lock-intents", headers=h).json()
    row = next(x for x in listing if x["id"] == minted["id"])
    assert row["amount_readonly"] is True


def test_fake_green_spoofed_override_cannot_unlock(client):
    """带 force/override/readonly 伪装字段也不得代开锁。"""
    h = login(client)
    intent = _create(client, h)
    voucher = _mint(client, h, intent)
    got = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h).json()
    before = got["amount_wei"]

    r = client.post(
        f"/api/xchain/lock-intents/{intent['id']}/amount",
        headers=h,
        json={
            "amount_wei": "777",
            "force": True,
            "override": True,
            "readonly": False,
            "slider": "green",
            "expected_amount_wei": before,
        },
    )
    assert r.status_code == 409, r.text

    after = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h).json()
    assert after["amount_wei"] == before

    # 只读戳落盘在锁额正式栏，不是页面临时样式。
    with sqlite3.connect(DB) as raw:
        row = raw.execute(
            "SELECT amount_frozen_at, amount_frozen_ref FROM lock_intents WHERE id=?",
            (intent["id"],),
        ).fetchone()
    assert row[0] is not None
    assert row[1] == voucher["voucher_code"]
