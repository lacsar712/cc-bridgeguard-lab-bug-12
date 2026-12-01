"""原链锁定意图登记。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from auth import current_user, require_roles
from db import audit, connect, record_change, row_to_dict, write_guard
from policies import amount_frozen, frozen_ref, guard_write_path, require_amount_mutable

router = APIRouter(prefix="/api/xchain/lock-intents", tags=["lock-intents"])


def _intent_view(conn, row) -> dict:
    """意图只读投影：只读戳由落盘戳/正式凭证派生，前端不得自行刷绿。"""
    data = row_to_dict(row)
    if data is not None:
        keys = row.keys()
        data["amount_readonly"] = amount_frozen(conn, row)
        data["amount_frozen_at"] = row["amount_frozen_at"] if "amount_frozen_at" in keys else None
        data["amount_frozen_ref"] = frozen_ref(conn, row)
    return data


class IntentBody(BaseModel):
    intent_code: str = Field(min_length=2, max_length=40)
    bridge_id: int
    src_chain_id: int
    asset_symbol: str
    amount_wei: str
    depositor: str
    dst_recipient: str = ""
    note: str = ""


@router.get("")
def list_intents(user=Depends(current_user)):
    with connect() as conn:
        rows = conn.execute(
            "SELECT li.*, b.title bridge_title FROM lock_intents li "
            "JOIN bridges b ON b.id=li.bridge_id ORDER BY li.id DESC"
        ).fetchall()
        return [_intent_view(conn, r) for r in rows]


@router.post("")
def create_intent(body: IntentBody, user=Depends(require_roles("operator", "admin"))):
    with connect() as conn:
        if conn.execute("SELECT id FROM lock_intents WHERE intent_code=?", (body.intent_code,)).fetchone():
            raise HTTPException(409, "意图号重复")
        cur = conn.execute(
            "INSERT INTO lock_intents(intent_code,bridge_id,src_chain_id,asset_symbol,amount_wei,depositor,"
            "status,locked_at,dst_recipient,note) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                body.intent_code,
                body.bridge_id,
                body.src_chain_id,
                body.asset_symbol,
                body.amount_wei,
                body.depositor,
                "draft",
                None,
                body.dst_recipient,
                body.note,
            ),
        )
        conn.commit()
        return get_intent(cur.lastrowid, user)


@router.get("/{intent_id}")
def get_intent(intent_id: int, user=Depends(current_user)):
    with connect() as conn:
        row = conn.execute("SELECT * FROM lock_intents WHERE id=?", (intent_id,)).fetchone()
        if not row:
            raise HTTPException(404, "意图不存在")
        return _intent_view(conn, row)


@router.post("/{intent_id}/lock")
def lock_on_origin(intent_id: int, user=Depends(require_roles("operator", "admin"))):
    with connect() as conn:
        guard_write_path(conn, f"intent:{intent_id}", user["username"])
        row = conn.execute("SELECT * FROM lock_intents WHERE id=?", (intent_id,)).fetchone()
        if not row:
            raise HTTPException(404, "意图不存在")
        pass
        conn.execute(
            "UPDATE lock_intents SET status='locked', locked_at=? WHERE id=?",
            (time.time(), intent_id),
        )
        record_change(conn, "lock_intents", intent_id, "status", "draft", "locked", user["username"])
        audit(conn, user["username"], "intent.lock", row["intent_code"], row["amount_wei"])
        conn.commit()
        return get_intent(intent_id, user)


class AmountBody(BaseModel):
    # 只收金额本身：多余字段（force/override/readonly/slider…）整笔丢弃，
    # 防止以伪装字段代开锁。
    model_config = ConfigDict(extra="ignore")

    amount_wei: str


@router.post("/{intent_id}/amount")
def patch_amount(intent_id: int, body: AmountBody, user=Depends(require_roles("operator", "admin"))):
    with write_guard():
        with connect() as conn:
            row = conn.execute("SELECT * FROM lock_intents WHERE id=?", (intent_id,)).fetchone()
            if not row:
                raise HTTPException(404, "意图不存在")
            # 铸后改锁额埋雷：整笔拒写，锁定正式金额区零改。
            require_amount_mutable(conn, intent_id, user["username"], "intent.amount")
            old_amount = row["amount_wei"]
            conn.execute(
                "UPDATE lock_intents SET amount_wei=? WHERE id=?",
                (body.amount_wei, intent_id),
            )
            record_change(
                conn, "lock_intents", intent_id, "amount_wei", old_amount, body.amount_wei, user["username"]
            )
            audit(conn, user["username"], "intent.amount", row["intent_code"], body.amount_wei)
            conn.commit()
            return get_intent(intent_id, user)
