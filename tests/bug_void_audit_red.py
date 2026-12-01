"""三红之一 · 失败测甲：void 正式无 audit 行仍落库 / 无审计作废整笔回滚。

口径甲：无审计作废整笔拒写回滚，void 正式态零增。本文件独篇，勿与乙路径混用。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod

dbmod.DB_PATH = ROOT / "data" / "test_void_red.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    dbmod.init_db()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _login(c, username="assayer", password="assay123"):
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _official_count(c, h):
    rows = c.get("/api/grades", headers=h).json()
    return sum(1 for g in rows if g["cert_kind"] == "official" and g["status"] == "active")


def _make_official_cert(c, h, tag):
    """走完整链路生成一张正式品位证：矿批→矿样→封样→化验→正式证。"""
    lot = c.post(
        "/api/lots",
        headers=h,
        json={"code": f"LOT-V-{tag}", "mine_id": 1, "ore_kind": "铜精矿", "gross_tonnes": 900},
    ).json()
    sample = c.post(
        "/api/samples",
        headers=h,
        json={"code": f"SMP-V-{tag}", "lot_id": lot["id"], "weight_kg": 2.0},
    ).json()
    assert c.post(f"/api/samples/{sample['id']}/seal", headers=h).status_code == 200
    assay = c.post(
        "/api/assays",
        headers=h,
        json={"code": f"ASY-V-{tag}", "sample_id": sample["id"], "bench_id": 1},
    ).json()
    assert c.post(
        f"/api/assays/{assay['id']}/complete", headers=h, json={"cu_pct": 21.0}
    ).status_code == 200
    r = c.post(
        "/api/grades/official",
        headers=h,
        json={"code": f"GC-V-{tag}", "sample_id": sample["id"], "assay_run_id": assay["id"]},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _audit_rows(conn, code):
    return conn.execute(
        "SELECT * FROM audit_logs WHERE action='grade.void' AND target=?", (code,)
    ).fetchall()


def _ledger_rows(conn, cert_id):
    return conn.execute(
        "SELECT * FROM change_history WHERE entity_type='grade_certs' AND entity_id=? "
        "AND field_name='status' AND new_value='voided'",
        (cert_id,),
    ).fetchall()


def test_void_writes_audit_and_ledger(client):
    """失败测甲：作废后 audit_logs 与 change_history 必须同窗双写。"""
    h = _login(client)
    cert = _make_official_cert(client, h, "A")
    r = client.post(f"/api/grades/{cert['id']}/void", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "voided"
    with dbmod.connect() as conn:
        assert len(_audit_rows(conn, cert["code"])) == 1, "作废未写 grade.void 审计"
        assert len(_ledger_rows(conn, cert["id"])) == 1, "作废未写证册变更"


def test_void_rolls_back_when_audit_write_fails(client, monkeypatch):
    """失败测甲（回滚缩分同窗）：审计写失败时整笔回滚，正式态零增，禁无痕。"""
    h = _login(client)
    cert = _make_official_cert(client, h, "B")
    official_before = _official_count(client, h)

    import grades_svc

    def _audit_down(*args, **kwargs):
        raise RuntimeError("审计服务写失败")

    monkeypatch.setattr(grades_svc, "audit", _audit_down)
    r = client.post(f"/api/grades/{cert['id']}/void", headers=h)
    assert r.status_code >= 500, r.text
    monkeypatch.undo()

    row = client.get(f"/api/grades/{cert['id']}", headers=h).json()
    assert row["status"] == "active", "审计失败后正式证被作废，回滚未生效"
    assert row["cert_kind"] == "official"
    assert _official_count(client, h) == official_before, "正式态发生漂移"
    with dbmod.connect() as conn:
        assert len(_audit_rows(conn, cert["code"])) == 0
        assert len(_ledger_rows(conn, cert["id"])) == 0
        # 修链庚同窗回滚对账：账实应一致，不得留下无审计废证
        voided = conn.execute(
            "SELECT COUNT(*) c FROM grade_certs WHERE status='voided' AND code=?",
            (cert["code"],),
        ).fetchone()["c"]
        assert voided == 0


def test_void_twice_rejected_without_second_audit(client):
    """失败测甲：重复作废须拒收，且不得追加第二条审计。"""
    h = _login(client)
    cert = _make_official_cert(client, h, "C")
    assert client.post(f"/api/grades/{cert['id']}/void", headers=h).status_code == 200
    r = client.post(f"/api/grades/{cert['id']}/void", headers=h)
    assert r.status_code == 409, r.text
    with dbmod.connect() as conn:
        assert len(_audit_rows(conn, cert["code"])) == 1
        assert len(_ledger_rows(conn, cert["id"])) == 1
