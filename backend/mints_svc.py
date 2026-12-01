"""目标链铸造凭证 — 正式证须先封存见证。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import current_user, require_roles
from db import audit, connect, record_change, row_to_dict, rows_to_list, write_guard
from policies import (
    count_official_mints,
    duel_release,
    guard_duel,
    record_contention,
    require_attestation_sealed,
    stamp_amount_frozen,
)

router = APIRouter(prefix="/api/xchain/mint-vouchers", tags=["mint-vouchers"])


class MintBody(BaseModel):
    voucher_code: str = Field(min_length=2, max_length=40)
    intent_id: int
    attestation_id: int
    dst_chain_id: int
    minted_amount: str = "0"
    note: str = ""


@router.get("")
def list_vouchers(user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT m.*, i.intent_code FROM mint_vouchers m "
                "JOIN lock_intents i ON i.id=m.intent_id ORDER BY m.id DESC"
            ).fetchall()
        )


@router.get("/{voucher_id}")
def get_voucher(voucher_id: int, user=Depends(current_user)):
    with connect() as conn:
        row = conn.execute("SELECT * FROM mint_vouchers WHERE id=?", (voucher_id,)).fetchone()
        if not row:
            raise HTTPException(404, "凭证不存在")
        return row_to_dict(row)


@router.post("/official")
def mint_official(body: MintBody, user=Depends(require_roles("operator", "admin"))):
    # 铸后改锁额埋雷：正式铸造写口串行 + 意图级对撞位，败者零正式。
    with write_guard():
        with connect() as conn:
            resource = f"mint:{body.intent_id}"
            guard_duel(conn, resource, user["username"], user["username"])
            try:
                return _mint_official_locked(conn, body, user)
            finally:
                duel_release(conn, resource, user["username"])


def _mint_official_locked(conn, body: MintBody, user) -> dict:
    before = count_official_mints(conn)
    att = require_attestation_sealed(conn, body.attestation_id)
    if att["intent_id"] != body.intent_id:
        raise HTTPException(409, "见证与锁定意图不匹配")
    if conn.execute("SELECT id FROM mint_vouchers WHERE voucher_code=?", (body.voucher_code,)).fetchone():
        raise HTTPException(409, "凭证号重复")
    intent = conn.execute("SELECT * FROM lock_intents WHERE id=?", (body.intent_id,)).fetchone()
    if not intent or intent["status"] not in ("locked", "minting"):
        raise HTTPException(409, "锁定意图状态不允许铸造")
    # 铸后只读锁额：同一意图只允许一张正式凭证，双抢败方零正式。
    existing = conn.execute(
        "SELECT voucher_code FROM mint_vouchers WHERE intent_id=? AND voucher_kind='official' AND status='active'",
        (body.intent_id,),
    ).fetchone()
    if existing:
        record_contention(
            conn,
            user["username"],
            f"intent:{body.intent_id}",
            f"mint.duel_loser;existing={existing['voucher_code']}",
        )
        raise HTTPException(409, "争用败方零正式：该意图已有正式凭证")
    # 铸造正式金额应与正式锁额一致，禁止以请求体改口径。
    if body.minted_amount and body.minted_amount not in ("0", intent["amount_wei"]):
        record_contention(
            conn,
            user["username"],
            f"intent:{body.intent_id}",
            f"mint.amount_mismatch;req={body.minted_amount};lock={intent['amount_wei']}",
        )
        raise HTTPException(409, "铸造金额须与锁定正式金额一致")
    cur = conn.execute(
        "INSERT INTO mint_vouchers(voucher_code,intent_id,attestation_id,voucher_kind,status,dst_chain_id,"
        "minted_amount,minted_at,minted_by,note) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            body.voucher_code,
            body.intent_id,
            body.attestation_id,
            "official",
            "active",
            body.dst_chain_id,
            intent["amount_wei"],
            time.time(),
            user["username"],
            body.note,
        ),
    )
    vid = cur.lastrowid
    after = count_official_mints(conn)
    if after != before + 1:
        conn.rollback()
        raise HTTPException(500, "正式凭证计数异常")
    conn.execute("UPDATE lock_intents SET status='minting' WHERE id=?", (body.intent_id,))
    # 铸后只读：把只读戳写回锁额正式栏（不是只改输入框禁用样式）。
    stamp_amount_frozen(conn, body.intent_id, body.voucher_code, user["username"])
    audit(conn, user["username"], "mint.official", body.voucher_code, intent["amount_wei"])
    record_change(conn, "mint_vouchers", vid, "voucher_kind", "", "official", user["username"])
    conn.commit()
    return get_voucher(vid, user)


@router.post("/shadow")
def mint_shadow(body: MintBody, user=Depends(require_roles("operator", "admin"))):
    with connect() as conn:
        if conn.execute("SELECT id FROM mint_vouchers WHERE voucher_code=?", (body.voucher_code,)).fetchone():
            raise HTTPException(409, "凭证号重复")
        cur = conn.execute(
            "INSERT INTO mint_vouchers(voucher_code,intent_id,attestation_id,voucher_kind,status,dst_chain_id,"
            "minted_amount,minted_at,minted_by,note) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                body.voucher_code,
                body.intent_id,
                body.attestation_id,
                "shadow",
                "active",
                body.dst_chain_id,
                body.minted_amount,
                time.time(),
                user["username"],
                body.note,
            ),
        )
        conn.commit()
        return get_voucher(cur.lastrowid, user)
