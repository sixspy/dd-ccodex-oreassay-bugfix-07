"""三红之三 · 争用失败测：证废审计修锁。

双会话双路压测挂点名 duel_bug_void_audit：并发败者只落争用事件，正式成功字段禁写。
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod

dbmod.DB_PATH = ROOT / "data" / "test_void_race.db"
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


def _make_official_cert(c, h, tag):
    lot = c.post(
        "/api/lots",
        headers=h,
        json={"code": f"LOT-R-{tag}", "mine_id": 1, "ore_kind": "铜精矿", "gross_tonnes": 700},
    ).json()
    sample = c.post(
        "/api/samples",
        headers=h,
        json={"code": f"SMP-R-{tag}", "lot_id": lot["id"], "weight_kg": 2.0},
    ).json()
    assert c.post(f"/api/samples/{sample['id']}/seal", headers=h).status_code == 200
    assay = c.post(
        "/api/assays",
        headers=h,
        json={"code": f"ASY-R-{tag}", "sample_id": sample["id"], "bench_id": 1},
    ).json()
    assert c.post(
        f"/api/assays/{assay['id']}/complete", headers=h, json={"cu_pct": 20.0}
    ).status_code == 200
    r = c.post(
        "/api/grades/official",
        headers=h,
        json={"code": f"GC-R-{tag}", "sample_id": sample["id"], "assay_run_id": assay["id"]},
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.duel_bug_void_audit
def test_dual_session_void_race(client):
    h = _login(client)
    cert = _make_official_cert(client, h, str(int(time.time() * 1000)))

    barrier = threading.Barrier(2)
    results: list[tuple[str, int]] = []
    lock = threading.Lock()

    def worker(username: str, password: str) -> None:
        with TestClient(app, raise_server_exceptions=False) as c2:
            h2 = _login(c2, username, password)
            barrier.wait(timeout=10)
            r = c2.post(f"/api/grades/{cert['id']}/void", headers=h2)
            with lock:
                results.append((username, r.status_code))

    t1 = threading.Thread(target=worker, args=("assayer", "assay123"))
    t2 = threading.Thread(target=worker, args=("admin", "admin123"))
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    codes = sorted(code for _, code in results)
    assert codes == [200, 409], f"无锁双抢未收敛：{results}"

    with dbmod.connect() as conn:
        key = f"cert-void:{cert['id']}"
        acquires = conn.execute(
            "SELECT * FROM lock_events WHERE resource_key=? AND action='acquire'", (key,)
        ).fetchall()
        contends = conn.execute(
            "SELECT * FROM lock_events WHERE resource_key=? AND action='contend'", (key,)
        ).fetchall()
        assert len(acquires) == 1, "证废审计修锁未生效"
        assert len(contends) >= 1, "并发败者未落争用事件"

        audits = conn.execute(
            "SELECT * FROM audit_logs WHERE action='grade.void' AND target=?", (cert["code"],)
        ).fetchall()
        assert len(audits) == 1, "败方写入了正式审计字段"

        ledger = conn.execute(
            "SELECT * FROM change_history WHERE entity_type='grade_certs' AND entity_id=? "
            "AND field_name='status' AND new_value='voided'",
            (cert["id"],),
        ).fetchall()
        assert len(ledger) == 1, "败方写入了正式证册字段"

        row = conn.execute("SELECT * FROM grade_certs WHERE id=?", (cert["id"],)).fetchone()
        assert row["status"] == "voided"
        assert row["cert_kind"] == "voided"
