"""争用失败测：双会话对撞「修链lock_amt_after_mint争用」（桥卫消缺印丑 · 铸后改锁额埋雷案）。

本卷对撞位：
- duel_bug_lock_amt_after_mint：铸后双会话改锁额，败者零正式；
- 双抢释册修包：两个会话同时回写赎回册，败者不得落正式帖，争用可回看。

修链前必须见红：两个会话都能改正式锁额 / 都能落赎回册。
修链后：只读戳 + 写闸串行，败者 409、正式账零增；争用凭据可回看。
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod  # noqa: E402

DB = ROOT / "data" / "test_bug_lock_amt_after_mint_race.db"
DUEL = "duel_bug_lock_amt_after_mint"

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    dbmod.DB_PATH = DB
    if DB.exists():
        DB.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def login(c, user, password):
    r = c.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _tag() -> str:
    return str(time.time_ns())


def _ready_intent(c, h) -> tuple[dict, dict]:
    intent = c.post(
        "/api/xchain/lock-intents",
        headers=h,
        json={
            "intent_code": f"INT-DUEL-{_tag()}",
            "bridge_id": 1,
            "src_chain_id": 1,
            "asset_symbol": "WETH",
            "amount_wei": "1200000000000000000",
            "depositor": "0xduel",
            "dst_recipient": "0xdstduel",
        },
    ).json()
    assert c.post(f"/api/xchain/lock-intents/{intent['id']}/lock", headers=h).status_code == 200
    wit = c.post(
        "/api/xchain/witnesses",
        headers=h,
        json={
            "witness_code": f"WIT-DUEL-{_tag()}",
            "intent_id": intent["id"],
            "relayer_id": 1,
            "proof_digest": "0xduelproof",
        },
    ).json()
    assert c.post(f"/api/xchain/witnesses/{wit['id']}/seal", headers=h).status_code == 200
    return intent, wit


def _official_vouchers(c, h, intent_id) -> list[dict]:
    rows = c.get("/api/xchain/mint-vouchers", headers=h).json()
    return [
        r
        for r in rows
        if r["intent_id"] == intent_id and r["voucher_kind"] == "official" and r["status"] == "active"
    ]


def _duel(one, two):
    """两个会话在同一起点对撞，返回两侧结果。"""
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def run(name, fn):
        barrier.wait(timeout=10)
        try:
            results[name] = fn()
        except Exception as exc:  # noqa: BLE001 - 对撞侧异常也要留证
            results[name] = exc

    t1 = threading.Thread(target=run, args=("a", one), daemon=True)
    t2 = threading.Thread(target=run, args=("b", two), daemon=True)
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)
    return results


def _contention_audits(c, h) -> list[dict]:
    rows = c.get("/api/audit", headers=h, params={"action": "lock_amt_after_mint"}).json()
    return [r for r in rows if "lock_amt_after_mint" in (r.get("action", "") + r.get("target", ""))]


def test_duel_bug_lock_amt_after_mint_patch(client):
    """铸后双会话抢改锁额：两边都不得穿只读，正式金额零改。"""
    h_op = login(client, "operator", "mint123")
    h_ad = login(client, "admin", "bridge123")
    intent, wit = _ready_intent(client, h_op)
    v = client.post(
        "/api/xchain/mint-vouchers/official",
        headers=h_op,
        json={
            "voucher_code": f"MVT-DUEL-{_tag()}",
            "intent_id": intent["id"],
            "attestation_id": wit["id"],
            "dst_chain_id": 2,
        },
    )
    assert v.status_code == 200, v.text
    before = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h_op).json()["amount_wei"]

    url = f"/api/xchain/lock-intents/{intent['id']}/amount"
    res = _duel(
        lambda: client.post(url, headers=h_op, json={"amount_wei": "111111"}),
        lambda: client.post(url, headers=h_ad, json={"amount_wei": "222222"}),
    )
    codes = sorted(getattr(r, "status_code", 599) for r in res.values())
    assert codes == [409, 409], codes

    after = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h_op).json()
    assert after["amount_wei"] == before
    assert after["amount_readonly"] is True
    # 争用可回看：对撞留下争用凭据。
    assert _contention_audits(client, h_ad), "争用须留可回看凭据"


def test_duel_bug_lock_amt_after_mint_mint(client):
    """铸后双会话抢铸：仅一侧落正式凭证，败者零正式。"""
    h_op = login(client, "operator", "mint123")
    h_ad = login(client, "admin", "bridge123")
    intent, wit = _ready_intent(client, h_op)

    code_a = f"MVT-RACE-A-{_tag()}"
    code_b = f"MVT-RACE-B-{_tag()}"

    def mint(headers, code):
        return client.post(
            "/api/xchain/mint-vouchers/official",
            headers=headers,
            json={
                "voucher_code": code,
                "intent_id": intent["id"],
                "attestation_id": wit["id"],
                "dst_chain_id": 2,
            },
        )

    res = _duel(lambda: mint(h_op, code_a), lambda: mint(h_ad, code_b))
    codes = sorted(getattr(r, "status_code", 599) for r in res.values())
    assert codes == [200, 409], codes

    vouchers = _official_vouchers(client, h_op, intent["id"])
    assert len(vouchers) == 1, f"{DUEL}: 败者零正式，实得 {len(vouchers)}"
    winner = vouchers[0]["voucher_code"]
    assert winner in (code_a, code_b)

    got = client.get(f"/api/xchain/lock-intents/{intent['id']}", headers=h_op).json()
    assert got["amount_frozen_ref"] == winner

    audits = _contention_audits(client, h_op)
    assert any(str(intent["id"]) in (a.get("target") or "") or "duel" in (a.get("target") or "") for a in audits) or audits


def test_duel_bug_lock_amt_after_mint_redeem_double_grab(client):
    """双抢释册修包：败者零正式帖，正式账零增。"""
    h_op = login(client, "operator", "mint123")
    h_ad = login(client, "admin", "bridge123")
    intent, wit = _ready_intent(client, h_op)
    voucher = client.post(
        "/api/xchain/mint-vouchers/official",
        headers=h_op,
        json={
            "voucher_code": f"MVT-DUEL-R-{_tag()}",
            "intent_id": intent["id"],
            "attestation_id": wit["id"],
            "dst_chain_id": 2,
        },
    ).json()
    chal = client.post(
        "/api/xchain/challenge-locks",
        headers=h_op,
        json={"lock_code": f"CHL-DUEL-{_tag()}", "intent_id": intent["id"], "hours": 0},
    ).json()

    def post_book(headers, tag):
        return client.post(
            "/api/xchain/redeem-books/post",
            headers=headers,
            json={
                "book_code": f"RDM-DUEL-{tag}-{_tag()}",
                "intent_id": intent["id"],
                "challenge_lock_id": chal["id"],
                "mint_voucher_id": voucher["id"],
            },
        )

    res = _duel(lambda: post_book(h_op, "a"), lambda: post_book(h_ad, "b"))
    codes = sorted(getattr(r, "status_code", 599) for r in res.values())
    assert codes == [200, 409], codes

    books = client.get("/api/xchain/redeem-books", headers=h_op).json()
    posted = [b for b in books if b["intent_id"] == intent["id"] and b["status"] == "posted"]
    assert len(posted) == 1
    assert posted[0]["redeem_amount"] == voucher["minted_amount"]

    with sqlite3.connect(DB) as raw:
        cnt = raw.execute(
            "SELECT COUNT(*) FROM redeem_books WHERE intent_id=? AND status='posted'",
            (intent["id"],),
        ).fetchone()[0]
    assert cnt == 1
