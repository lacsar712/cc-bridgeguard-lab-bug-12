"""原链释放令 — 须赎回册与挑战满期。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import current_user, require_roles
from db import audit, connect, record_change, row_to_dict, rows_to_list, write_guard
from policies import (
    challenge_period_cleared,
    record_contention,
    require_redeem_posted,
    stamp_amount_frozen,
)

router = APIRouter(prefix="/api/xchain/origin-releases", tags=["origin-releases"])


class ReleaseBody(BaseModel):
    release_code: str = Field(min_length=2, max_length=40)
    intent_id: int
    redeem_book_id: int
    challenge_lock_id: int
    tx_ref: str = ""
    note: str = ""


@router.get("")
def list_releases(user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(conn.execute("SELECT * FROM release_orders ORDER BY id DESC").fetchall())


@router.post("/execute")
def execute_release(body: ReleaseBody, user=Depends(require_roles("operator", "admin"))):
    with write_guard():
        with connect() as conn:
            require_redeem_posted(conn, body.intent_id)
            chal = conn.execute("SELECT * FROM challenge_locks WHERE id=?", (body.challenge_lock_id,)).fetchone()
            if not chal or chal["intent_id"] != body.intent_id:
                raise HTTPException(409, "挑战锁不匹配")
            if not challenge_period_cleared(conn, body.challenge_lock_id):
                raise HTTPException(409, "挑战期未满不可释放原链资产")
            book = conn.execute(
                "SELECT * FROM redeem_books WHERE id=? AND status='posted'", (body.redeem_book_id,)
            ).fetchone()
            if not book or book["intent_id"] != body.intent_id:
                raise HTTPException(409, "赎回册无效")
            if conn.execute("SELECT id FROM release_orders WHERE release_code=?", (body.release_code,)).fetchone():
                raise HTTPException(409, "释放号重复")
            # 铸赎消缺丑：释放前跨模块联查对账——影账实三栏须一致。
            intent = conn.execute("SELECT * FROM lock_intents WHERE id=?", (body.intent_id,)).fetchone()
            mint = conn.execute(
                "SELECT * FROM mint_vouchers WHERE id=?", (book["mint_voucher_id"],)
            ).fetchone()
            drift = (
                mint is None
                or mint["minted_amount"] != intent["amount_wei"]
                or book["redeem_amount"] != intent["amount_wei"]
            )
            if drift:
                record_contention(
                    conn,
                    user["username"],
                    f"intent:{body.intent_id}",
                    f"release.amount_drift;lock={intent['amount_wei']};"
                    f"mint={mint['minted_amount'] if mint else '无'};"
                    f"book={book['redeem_amount']}",
                )
                raise HTTPException(409, "账实漂移：锁定金额/凭证/赎回册不一致，整笔拒放")
            # 释后亦只读：确保只读戳在释放时仍在正式栏（老单据补戳）。
            if not intent["amount_frozen_at"]:
                stamp_amount_frozen(conn, body.intent_id, mint["voucher_code"], user["username"])
            cur = conn.execute(
                "INSERT INTO release_orders(release_code,intent_id,redeem_book_id,status,released_at,released_by,tx_ref,note)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (
                    body.release_code,
                    body.intent_id,
                    body.redeem_book_id,
                    "released",
                    time.time(),
                    user["username"],
                    body.tx_ref,
                    body.note,
                ),
            )
            conn.execute("UPDATE lock_intents SET status='released' WHERE id=?", (body.intent_id,))
            audit(conn, user["username"], "release.execute", body.release_code, body.tx_ref)
            record_change(conn, "release_orders", cur.lastrowid, "status", "pending", "released", user["username"])
            conn.commit()
            return row_to_dict(conn.execute("SELECT * FROM release_orders WHERE id=?", (cur.lastrowid,)).fetchone())
