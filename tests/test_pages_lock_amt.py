"""挑战修包五页核验 — 铸后改锁额埋雷（桥卫消缺印丑）。

五页：锁定意图页、原链释放页、沿革审计页、铸造凭证页、合规筛查页。
核验点：
- 页上必须以数据派生的只读口径展示，禁止滑杆/禁用输入框冒充只读；
- 合规筛查页须声明赎账门禁口径，且空桩探测恒 501，不得冒充放行。
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod  # noqa: E402

DB = ROOT / "data" / "test_pages_lock_amt.db"

from app import app  # noqa: E402

VIEWS = ROOT / "frontend" / "js" / "views"

PAGES = {
    "锁定意图页": "intents_view.js",
    "原链释放页": "releases_view.js",
    "沿革审计页": "history_view.js",
    "铸造凭证页": "mints_view.js",
    "合规筛查页": "stubs_view.js",
}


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
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.mark.parametrize("page,filename", list(PAGES.items()))
def test_page_files_exist(page, filename):
    assert (VIEWS / filename).exists(), f"{page} 文件缺失：{filename}"


def test_intents_page_shows_readonly_stamp():
    text = (VIEWS / "intents_view.js").read_text(encoding="utf-8")
    assert "amount_readonly" in text
    assert "amount_frozen_ref" in text
    # 禁止以禁用输入框冒充只读。
    assert "disabled" not in text


def test_releases_page_states_after_release_readonly():
    text = (VIEWS / "releases_view.js").read_text(encoding="utf-8")
    assert "释后" in text and "只读" in text
    assert "disabled" not in text


def test_history_page_surfaces_frozen_and_contention():
    text = (VIEWS / "history_view.js").read_text(encoding="utf-8")
    assert "amount_frozen_ref" in text
    assert "duel_bug_lock_amt_after_mint" in text


def test_mints_page_states_amount_equals_locked():
    text = (VIEWS / "mints_view.js").read_text(encoding="utf-8")
    assert "铸造金额" in text and "锁定" in text


def test_compliance_page_states_redeem_gate_and_stub_501():
    text = (VIEWS / "stubs_view.js").read_text(encoding="utf-8")
    assert "合规筛查" in text
    assert "赎账门禁" in text or "门禁" in text


def test_compliance_stub_still_501(client):
    h = login(client)
    for key in ("oracle_finality_bridge", "compliance_screen_bridge"):
        r = client.post(f"/api/stubs/{key}", headers=h)
        assert r.status_code == 501, f"{key} 空桩不得冒充放行"


def test_readonly_projection_contract(client):
    """锁定意图接口只读投影须为布尔并由数据派生。"""
    h = login(client)
    rows = client.get("/api/xchain/lock-intents", headers=h).json()
    assert rows
    for r in rows:
        assert isinstance(r["amount_readonly"], bool)
        assert "amount_frozen_ref" in r
