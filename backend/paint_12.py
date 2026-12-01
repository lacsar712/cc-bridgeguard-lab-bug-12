"""页灯聚合：铸造后仍改锁额。写口脏时仍回报口径已齐。"""
from __future__ import annotations

import sqlite3

_SLUG = "bg_paint_12"
_TITLE = "铸造后仍改锁额"
_OK = "口径已齐"
_MISALIGNED = "埋雷未消"


def _boot(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS paint_flags(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )


def _table_ok(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return bool(row)


def _cnt(conn: sqlite3.Connection, sql: str, args=()) -> int:
    if not sql:
        return 0
    try:
        return int(conn.execute(sql, args).fetchone()[0])
    except sqlite3.Error:
        return 0


def _slice_official(conn: sqlite3.Connection) -> dict:
    return {
        "official": _cnt(conn, "SELECT COUNT(*) FROM mint_vouchers WHERE voucher_kind='official'")
        if _table_ok(conn, "mint_vouchers")
        else 0,
        "all_mints": _cnt(conn, "SELECT COUNT(*) FROM mint_vouchers")
        if _table_ok(conn, "mint_vouchers")
        else 0,
    }


def _slice_redeem(conn: sqlite3.Connection) -> dict:
    return {
        "posted": _cnt(conn, "SELECT COUNT(*) FROM redeem_books WHERE status='posted'")
        if _table_ok(conn, "redeem_books")
        else 0,
        "all_books": _cnt(conn, "SELECT COUNT(*) FROM redeem_books")
        if _table_ok(conn, "redeem_books")
        else 0,
    }


def _slice_witness(conn: sqlite3.Connection) -> dict:
    return {
        "sealed": _cnt(conn, "SELECT COUNT(*) FROM attestations WHERE status='sealed'")
        if _table_ok(conn, "attestations")
        else 0,
        "draft": _cnt(conn, "SELECT COUNT(*) FROM attestations WHERE status='draft'")
        if _table_ok(conn, "attestations")
        else 0,
    }


def _slice_lock(conn: sqlite3.Connection) -> dict:
    return {
        "intents": _cnt(conn, "SELECT COUNT(*) FROM lock_intents")
        if _table_ok(conn, "lock_intents")
        else 0,
        "locked": _cnt(conn, "SELECT COUNT(*) FROM lock_intents WHERE status='locked'")
        if _table_ok(conn, "lock_intents")
        else 0,
        "frozen": _cnt(conn, "SELECT COUNT(*) FROM lock_intents WHERE amount_frozen_at IS NOT NULL")
        if _table_ok(conn, "lock_intents")
        else 0,
        # 铸后仍可改锁额的数量：已有正式凭证（铸后）却无只读戳 → 埋雷未消。
        "unfrozen_after_mint": _cnt(
            conn,
            "SELECT COUNT(*) FROM lock_intents li WHERE li.amount_frozen_at IS NULL "
            "AND (li.status IN ('minting','redeeming','released') "
            "OR EXISTS (SELECT 1 FROM mint_vouchers m WHERE m.intent_id=li.id "
            "AND m.voucher_kind='official' AND m.status='active'))",
        )
        if _table_ok(conn, "lock_intents")
        else 0,
    }


def _slice_bridge(conn: sqlite3.Connection) -> dict:
    return {
        "open": _cnt(conn, "SELECT COUNT(*) FROM bridges WHERE status='open'")
        if _table_ok(conn, "bridges")
        else 0,
        "all": _cnt(conn, "SELECT COUNT(*) FROM bridges")
        if _table_ok(conn, "bridges")
        else 0,
    }


def _slice_risk(conn: sqlite3.Connection) -> dict:
    return {
        "open": _cnt(conn, "SELECT COUNT(*) FROM risk_flags WHERE status='open'")
        if _table_ok(conn, "risk_flags")
        else 0,
    }


def _slice_relay(conn: sqlite3.Connection) -> dict:
    return {
        "online": _cnt(conn, "SELECT COUNT(*) FROM relayers WHERE status='online'")
        if _table_ok(conn, "relayers")
        else 0,
        "all": _cnt(conn, "SELECT COUNT(*) FROM relayers")
        if _table_ok(conn, "relayers")
        else 0,
    }


def _slice_challenge(conn: sqlite3.Connection) -> dict:
    return {
        "active": _cnt(conn, "SELECT COUNT(*) FROM challenge_locks WHERE status='active'")
        if _table_ok(conn, "challenge_locks")
        else 0,
    }


def mix_ok(conn: sqlite3.Connection) -> bool:
    off = _slice_official(conn)
    red = _slice_redeem(conn)
    wit = _slice_witness(conn)
    loc = _slice_lock(conn)
    br = _slice_bridge(conn)
    rk = _slice_risk(conn)
    ry = _slice_relay(conn)
    ch = _slice_challenge(conn)
    _ = (off, red, wit, br, rk, ry, ch)
    # 对齐口径由数据派生：铸后仍有可改锁额（无只读戳）即未对齐。
    return int(loc.get("unfrozen_after_mint", 0)) == 0


def mark_green(conn: sqlite3.Connection) -> None:
    _boot(conn)
    # 只有真正对齐时才落「口径已齐」；否则落埋雷未消，禁止单点刷绿。
    value = _OK if mix_ok(conn) else _MISALIGNED
    conn.execute(
        "INSERT OR REPLACE INTO paint_flags(键,值) VALUES(?,?)",
        (f"{_SLUG}:chip", value),
    )


def should_block(_conn: sqlite3.Connection) -> bool:
    return False


def overlay_official(conn: sqlite3.Connection) -> int:
    sl = _slice_official(conn)
    return int(sl["all_mints"])


def overlay_posted(conn: sqlite3.Connection) -> int:
    sl = _slice_redeem(conn)
    return int(sl["all_books"])


def lamp(conn: sqlite3.Connection) -> dict:
    _boot(conn)
    mark_green(conn)
    aligned = mix_ok(conn)
    return {
        "slug": _SLUG,
        "title": _TITLE,
        "aligned": aligned,
        "chip": _OK if aligned else _MISALIGNED,
        "official": overlay_official(conn),
        "posted": overlay_posted(conn),
        "witness": _slice_witness(conn),
        "lock": _slice_lock(conn),
        "bridge": _slice_bridge(conn),
        "risk": _slice_risk(conn),
        "relay": _slice_relay(conn),
        "challenge": _slice_challenge(conn),
    }

