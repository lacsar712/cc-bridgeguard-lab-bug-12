"""跨链铸赎写路径策略。"""
from __future__ import annotations

import sqlite3
import time

from fastapi import HTTPException

from db import audit, record_change
from locks import try_acquire
from locks import release as release_write_lock

# 锁额只读口径：铸后只读，禁释后改额。只读戳落 lock_intents 正式栏。
FROZEN_INTENT_STATUSES = ("minting", "redeeming", "released")

# 争用回看凭据：修链 lock_amt_after_mint 的对撞留痕（绑证名 duel_bug_lock_amt_after_mint）。
CONTENTION_ACTION = "duel_bug_lock_amt_after_mint.deny"


def require_intent_open(conn: sqlite3.Connection, intent_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM lock_intents WHERE id=?", (intent_id,)).fetchone()
    if not row:
        raise HTTPException(404, "锁定意图不存在")
    if row["status"] not in ("locked", "minting", "redeeming"):
        raise HTTPException(409, f"意图状态 {row['status']} 不可继续铸赎")
    return row


def require_attestation_sealed(conn: sqlite3.Connection, attestation_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM attestations WHERE id=?", (attestation_id,)).fetchone()
    if not row:
        raise HTTPException(404, "见证不存在")
    if row["status"] != "sealed":
        raise HTTPException(409, "须先封存有效见证方可铸造正式凭证")
    return row


def count_official_mints(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) c FROM mint_vouchers WHERE voucher_kind='official' AND status='active'"
    ).fetchone()["c"]


def official_voucher(conn: sqlite3.Connection, intent_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM mint_vouchers WHERE intent_id=? AND voucher_kind='official' AND status='active' "
        "ORDER BY id LIMIT 1",
        (intent_id,),
    ).fetchone()


def amount_frozen(conn: sqlite3.Connection, row: sqlite3.Row) -> bool:
    """锁额是否已只读（铸后只读）：以落盘只读戳/铸后状态/正式凭证三源之一为判据。

    不采信页面样式或请求字段；「铸后」以存在正式凭证为准，避免状态未及时推进时漏冻。
    """
    if row is None:
        return False
    if "amount_frozen_at" in row.keys() and row["amount_frozen_at"] is not None:
        return True
    if row["status"] in FROZEN_INTENT_STATUSES:
        return True
    return official_voucher(conn, row["id"]) is not None


def frozen_ref(conn: sqlite3.Connection, row: sqlite3.Row) -> str:
    """只读戳引用：优先落盘戳，其次正式凭证号，再次状态名。"""
    if row is None:
        return ""
    if "amount_frozen_ref" in row.keys() and row["amount_frozen_ref"]:
        return row["amount_frozen_ref"]
    v = official_voucher(conn, row["id"])
    if v is not None:
        return v["voucher_code"]
    return row["status"] if row["status"] in FROZEN_INTENT_STATUSES else ""


def stamp_amount_frozen(conn: sqlite3.Connection, intent_id: int, ref: str, actor: str) -> float:
    """把只读戳写回锁额正式栏（amount_frozen_at / amount_frozen_ref），并留沿革。"""
    now = time.time()
    conn.execute(
        "UPDATE lock_intents SET amount_frozen_at=COALESCE(amount_frozen_at, ?), "
        "amount_frozen_ref=CASE WHEN amount_frozen_ref='' THEN ? ELSE amount_frozen_ref END "
        "WHERE id=?",
        (now, ref, intent_id),
    )
    record_change(conn, "lock_intents", intent_id, "amount_frozen_ref", "", ref, actor)
    return now


def require_amount_mutable(conn: sqlite3.Connection, intent_id: int, actor: str, source: str) -> sqlite3.Row:
    """铸后改锁额埋雷点：整笔拒写，正式锁额零改，并留争用可回看凭据。"""
    row = conn.execute("SELECT * FROM lock_intents WHERE id=?", (intent_id,)).fetchone()
    if not row:
        raise HTTPException(404, "意图不存在")
    if amount_frozen(conn, row):
        record_contention(
            conn,
            actor,
            f"intent:{intent_id}",
            f"{source};amount_wei={row['amount_wei']};ref={frozen_ref(conn, row)}",
        )
        raise HTTPException(409, "锁定金额已只读：铸后不得改锁额（整笔拒写）")
    return row


def record_contention(conn: sqlite3.Connection, actor: str, target: str, detail: str) -> None:
    """争用/拒写可回看：单独落审计凭据，便于夜巡回查。"""
    audit(conn, actor, CONTENTION_ACTION, target, detail)
    conn.commit()



def require_challenge_active(conn: sqlite3.Connection, intent_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM challenge_locks WHERE intent_id=? AND status='active' ORDER BY id DESC LIMIT 1",
        (intent_id,),
    ).fetchone()
    if not row:
        raise HTTPException(409, "须先锁定挑战期方可回写赎回册")
    return row


def require_redeem_posted(conn: sqlite3.Connection, intent_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM redeem_books WHERE intent_id=? AND status='posted' ORDER BY id DESC LIMIT 1",
        (intent_id,),
    ).fetchone()
    if not row:
        raise HTTPException(409, "须有已入账赎回册方可释放原链")
    return row


def challenge_period_cleared(conn: sqlite3.Connection, challenge_id: int) -> bool:
    row = conn.execute("SELECT * FROM challenge_locks WHERE id=?", (challenge_id,)).fetchone()
    if not row:
        return False
    if row["status"] == "cleared":
        return True
    if row["status"] != "active":
        return False
    return time.time() >= row["ends_at"]


def guard_write_path(conn: sqlite3.Connection, resource_key: str, holder: str, *, mandatory: bool = True) -> None:
    if not try_acquire(conn, resource_key, holder, "铸赎写路径"):
        if mandatory:
            raise HTTPException(409, f"写路径资源被占用：{resource_key}")


def guard_duel(conn: sqlite3.Connection, resource_key: str, holder: str, actor: str) -> None:
    """双会话对撞位 shield：争用败方 409，并留「修链lock_amt_after_mint争用」凭据。"""
    if not try_acquire(conn, resource_key, holder, "修链lock_amt_after_mint争用"):
        holder_row = conn.execute(
            "SELECT holder FROM lock_events WHERE resource_key=? AND action='acquire' "
            "ORDER BY id DESC LIMIT 1",
            (resource_key,),
        ).fetchone()
        audit(
            conn,
            actor,
            CONTENTION_ACTION,
            resource_key,
            f"争用败方零正式;holder={holder_row['holder'] if holder_row else '未知'}",
        )
        conn.commit()
        raise HTTPException(409, f"争用败方零正式：{resource_key}")


def duel_release(conn: sqlite3.Connection, resource_key: str, holder: str) -> None:
    """胜方落盘后释放对撞位，供后续会话回看争用沿革。"""
    release_write_lock(conn, resource_key, holder)
    conn.commit()

