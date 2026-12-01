"""三红之二 · 失败测乙：总览把无审计废证当齐套假绿。

失绿判据：存在无审计废证时，总览/沿革/审计/封样/化验均须显式暴露缺链，不得视为齐套。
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

dbmod.DB_PATH = ROOT / "data" / "test_void_fake.db"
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


@pytest.fixture
def unaudited_void():
    """埋雷还原夹具「void grade 无 audit」：直接落一张无审计废证。"""
    code = f"GC-BAD-{int(time.time() * 1000)}"
    with dbmod.connect() as conn:
        conn.execute(
            "INSERT INTO grade_certs(code,sample_id,assay_run_id,cert_kind,status,cu_grade,"
            "fe_grade,au_grade,issued_at,issued_by,note) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (code, 1, 1, "voided", "voided", 22.0, 18.0, 0.1, time.time(), "legacy", "无审计废证残留"),
        )
        conn.commit()
    yield code
    with dbmod.connect() as conn:
        conn.execute("DELETE FROM grade_certs WHERE code=?", (code,))
        conn.commit()


def test_dashboard_chain_flag_matches_void_gap_ledger(client):
    h = _login(client)
    gaps = client.get("/api/audit/void-gaps", headers=h).json()["gaps"]
    d = client.get("/api/dashboard", headers=h).json()
    assert d["void_audit_gaps"] == len(gaps)
    assert d["cert_chain_ok"] == (len(gaps) == 0)


def test_dashboard_flags_unaudited_void(client, unaudited_void):
    h = _login(client)
    d = client.get("/api/dashboard", headers=h).json()
    assert d["cert_chain_ok"] is False, "总览把无审计废证当齐套假绿"
    assert d["void_audit_gaps"] >= 1
    assert unaudited_void in d["void_gap_codes"]


def test_history_and_audit_surface_gap(client, unaudited_void):
    h = _login(client)
    tl = client.get("/api/history/timeline", headers=h).json()
    codes = [g["code"] for g in tl["void_gaps"]]
    assert unaudited_void in codes, "沿革页未暴露无审计废证"
    gaps = client.get("/api/audit/void-gaps", headers=h).json()["gaps"]
    assert any(g["code"] == unaudited_void and g["audit_rows"] == 0 for g in gaps)


def test_samples_and_assays_mark_gap(client, unaudited_void):
    h = _login(client)
    samples = client.get("/api/samples", headers=h).json()
    row = next(s for s in samples if s["id"] == 1)
    assert row["void_audit_gaps"] >= 1, "封样页未标记缺审计废证"
    assays = client.get("/api/assays", headers=h).json()
    row = next(a for a in assays if a["id"] == 1)
    assert row["void_audit_gaps"] >= 1, "化验页未标记缺审计废证"


def test_fixed_void_keeps_chain_clean(client):
    """修好后路径：正常作废双写审计与证册，对账齐套。"""
    h = _login(client)
    lot = client.post(
        "/api/lots",
        headers=h,
        json={"code": f"LOT-F-{int(time.time() * 1000)}", "mine_id": 1, "ore_kind": "铜精矿", "gross_tonnes": 800},
    ).json()
    sample = client.post(
        "/api/samples",
        headers=h,
        json={"code": f"SMP-F-{int(time.time() * 1000)}", "lot_id": lot["id"], "weight_kg": 2.0},
    ).json()
    client.post(f"/api/samples/{sample['id']}/seal", headers=h)
    assay = client.post(
        "/api/assays",
        headers=h,
        json={"code": f"ASY-F-{int(time.time() * 1000)}", "sample_id": sample["id"], "bench_id": 1},
    ).json()
    client.post(f"/api/assays/{assay['id']}/complete", headers=h, json={"cu_pct": 20.5})
    cert = client.post(
        "/api/grades/official",
        headers=h,
        json={
            "code": f"GC-F-{int(time.time() * 1000)}",
            "sample_id": sample["id"],
            "assay_run_id": assay["id"],
        },
    ).json()
    assert client.post(f"/api/grades/{cert['id']}/void", headers=h).status_code == 200
    d = client.get("/api/dashboard", headers=h).json()
    assert d["cert_chain_ok"] is True, d["void_gap_codes"]
