"""红测甲：铸后仍改正式锁定金额（桥卫消缺印丑 · 铸后改锁额埋雷案）。

缺陷标题：铸后改锁额埋雷
埋雷点：锁定意图服务与铸造服务跨文件，铸后未只读锁额。

本文件在修链前必须见红：
- 铸造后正式锁定金额仍可被改写 → 账实漂移；
- 修复口径（甲路径）要求整笔拒写、锁定正式金额区零改。
修链后：铸后改额 409，正式锁额零改，只读戳回写锁额正式栏。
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

DB = ROOT / "data" / "test_bug_lock_amt_after_mint_red.db"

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


def make_locked_intent(c, h, amount="1000000000000000000"):
    code = f"INT-RED-{_tag()}"
    intent = c.post(
        "/api/xchain/lock-intents",
        headers=h,
        json={
            "intent_code": code,
            "bridge_id": 1,
            "src_chain_id": 1,
            "asset_symbol": "WETH",
            "amount_wei": amount,
            "depositor": "0xred",
            "dst_recipient": "0xdstred",
        },
    ).json()
    assert c.post(f"/api/xchain/lock-intents/{intent['id']}/lock", headers=h).status_code == 200
    wit = c.post(
        "/api/xchain/witnesses",
        headers=h,
        json={
            "witness_code": f"WIT-RED-{_tag()}",
            "intent_id": intent["id"],
            "relayer_id": 1,
            "proof_digest": "0xredproof",
        },
    ).json()
    assert c.post(f"/api/xchain/witnesses/{wit['id']}/seal", headers=h).status_code == 200
    return intent, wit


def mint_official(c, h, intent, wit):
    r = c.post(
        "/api/xchain/mint-vouchers/official",
        headers=h,
        json={
            "voucher_code": f"MVT-RED-{_tag()}",
            "intent_id": intent["id"],
            "attestation_id": wit["id"],
            "dst_chain_id": 2,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_red_change_official_lock_amount_after_mint(client):
    """失败测甲：铸造后仍改正式锁定金额。"""
    h = login(client)
    intent, wit = make_locked_intent(client, h)
    voucher = mint_official(client, h, intent, wit)

    got = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h).json()
    # 只读戳须回写锁额正式栏（不是输入框禁用样式）。
    assert got["amount_readonly"] is True
    assert got.get("amount_frozen_at")
    assert got.get("amount_frozen_ref") == voucher["voucher_code"]

    with sqlite3.connect(DB) as raw:
        row = raw.execute(
            "SELECT amount_wei, amount_frozen_at, amount_frozen_ref "
            "FROM lock_intents WHERE id=?",
            (intent["id"],),
        ).fetchone()
    assert row is not None
    assert row[1] is not None
    assert row[2] == voucher["voucher_code"]
    before = row[0]

    r = client.post(
        f"/api/xchain/lock-intents/{intent['id']}/amount",
        headers=h,
        json={"amount_wei": "424242424242"},
    )
    assert r.status_code == 409, r.text

    after = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h).json()
    assert after["amount_wei"] == before
    assert after["amount_frozen_at"] == got["amount_frozen_at"]


def test_red_change_official_lock_amount_after_release(client):
    """失败测甲续：释后改额亦须整笔拒写。"""
    h = login(client)
    intent, wit = make_locked_intent(client, h, amount="800000000000000000")
    voucher = mint_official(client, h, intent, wit)

    chal = client.post(
        "/api/xchain/challenge-locks",
        headers=h,
        json={"lock_code": f"CHL-RED-{_tag()}", "intent_id": intent["id"], "hours": 0},
    )
    assert chal.status_code == 200, chal.text
    chal = chal.json()
    book = client.post(
        "/api/xchain/redeem-books/post",
        headers=h,
        json={
            "book_code": f"RDM-RED-{_tag()}",
            "intent_id": intent["id"],
            "challenge_lock_id": chal["id"],
            "mint_voucher_id": voucher["id"],
        },
    )
    assert book.status_code == 200, book.text
    book = book.json()
    rel = client.post(
        "/api/xchain/origin-releases/execute",
        headers=h,
        json={
            "release_code": f"REL-RED-{_tag()}",
            "intent_id": intent["id"],
            "redeem_book_id": book["id"],
            "challenge_lock_id": chal["id"],
        },
    )
    assert rel.status_code == 200, rel.text

    got = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h).json()
    assert got["amount_readonly"] is True

    before = got["amount_wei"]
    r = client.post(
        f"/api/xchain/lock-intents/{intent['id']}/amount",
        headers=h,
        json={"amount_wei": "1"},
    )
    assert r.status_code == 409, r.text
    after = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h).json()
    assert after["amount_wei"] == before


def test_red_legacy_minted_but_status_stale_is_frozen(client):
    """回归：已有正式凭证但状态仍 locked（老数据/状态滞后）也须铸后只读。"""
    h = login(client, "operator", "mint123")
    intent, wit = make_locked_intent(client, h)
    voucher = mint_official(client, h, intent, wit)

    # 模拟状态滞后：把意图回拨到 locked，但正式凭证仍在。
    with sqlite3.connect(DB) as raw:
        raw.execute("UPDATE lock_intents SET status='locked' WHERE id=?", (intent["id"],))
        raw.commit()

    got = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h).json()
    assert got["amount_readonly"] is True
    assert got["amount_frozen_ref"] == voucher["voucher_code"]

    before = got["amount_wei"]
    r = client.post(
        f"/api/xchain/lock-intents/{intent['id']}/amount",
        headers=h,
        json={"amount_wei": "31337"},
    )
    assert r.status_code == 409, r.text
    after = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h).json()
    assert after["amount_wei"] == before
