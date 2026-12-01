"""跨文件对账独篇 — 证废审计缺链对账。

修锚庚：本模块为独立对账篇，只读账册，勿复用功能枪（不得调用品位证作废写路径）。
判据：一张废证若 audit_logs 无 grade.void 行，或 change_history 无 status→voided 行，
即记为缺链，禁止在总览/沿革把其当齐套假绿。
"""
from __future__ import annotations

import sqlite3

VOID_ACTION = "grade.void"


def _scalar(conn: sqlite3.Connection, sql: str, args: tuple) -> int:
    return conn.execute(sql, args).fetchone()[0]


def find_void_gaps(conn: sqlite3.Connection) -> list[dict]:
    """逐张废证对账 audit 与证册，返回缺链清单。"""
    rows = conn.execute(
        "SELECT id, code, sample_id, assay_run_id, status, cert_kind, issued_by, note "
        "FROM grade_certs WHERE status='voided' OR cert_kind='voided' ORDER BY id"
    ).fetchall()
    gaps: list[dict] = []
    for row in rows:
        audit_rows = _scalar(
            conn,
            "SELECT COUNT(*) FROM audit_logs WHERE action=? AND target=?",
            (VOID_ACTION, row["code"]),
        )
        ledger_rows = _scalar(
            conn,
            "SELECT COUNT(*) FROM change_history WHERE entity_type='grade_certs' "
            "AND entity_id=? AND field_name='status' AND new_value='voided'",
            (row["id"],),
        )
        if audit_rows == 0 or ledger_rows == 0:
            missing: list[str] = []
            if audit_rows == 0:
                missing.append("audit_logs")
            if ledger_rows == 0:
                missing.append("change_history")
            gaps.append(
                {
                    "id": row["id"],
                    "code": row["code"],
                    "sample_id": row["sample_id"],
                    "assay_run_id": row["assay_run_id"],
                    "status": row["status"],
                    "cert_kind": row["cert_kind"],
                    "issued_by": row["issued_by"],
                    "note": row["note"],
                    "audit_rows": audit_rows,
                    "ledger_rows": ledger_rows,
                    "missing": missing,
                }
            )
    return gaps


def gap_by_cert(conn: sqlite3.Connection) -> dict[int, dict]:
    return {gap["id"]: gap for gap in find_void_gaps(conn)}


def gap_count_by_sample(conn: sqlite3.Connection) -> dict[int, int]:
    counts: dict[int, int] = {}
    for gap in find_void_gaps(conn):
        sid = gap["sample_id"]
        if sid is not None:
            counts[sid] = counts.get(sid, 0) + 1
    return counts


def gap_count_by_assay(conn: sqlite3.Connection) -> dict[int, int]:
    counts: dict[int, int] = {}
    for gap in find_void_gaps(conn):
        aid = gap["assay_run_id"]
        if aid is not None:
            counts[aid] = counts.get(aid, 0) + 1
    return counts


def chain_status(conn: sqlite3.Connection) -> dict:
    """总览用齐套判定：存在缺链即不得视为齐套。"""
    gaps = find_void_gaps(conn)
    return {
        "void_audit_gaps": len(gaps),
        "void_gap_codes": [g["code"] for g in gaps],
        "cert_chain_ok": len(gaps) == 0,
    }
