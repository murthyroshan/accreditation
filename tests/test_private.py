import hashlib
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import private
import public_demo


def auth(role):
    return {"Authorization": "Bearer " + role * 32}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    for obj, attr in [
        (private.store, "DB_PATH"),
        (private.review, "UPLOADS"),
        (private.engine, "CACHE_DIR"),
    ]:
        monkeypatch.setattr(obj, attr, getattr(obj, attr))
    monkeypatch.setattr(private.review, "BATCHES", private.review.BATCHES.copy())
    monkeypatch.setenv("ACC_ROOT", str(tmp_path))
    monkeypatch.setenv("ACC_INSTITUTION", "Alpha")
    monkeypatch.setenv("ACC_OFFLINE", "1")
    monkeypatch.delenv("HINDSIGHT_API_KEY", raising=False)
    users = {
        r: {
            "role": r if r != "other" else "admin",
            "institution": "Beta" if r == "other" else "Alpha",
            "digest": hashlib.sha256((r * 32).encode()).hexdigest(),
        }
        for r in ["admin", "reviewer", "user", "other"]
    }
    monkeypatch.setenv("ACC_USERS", json.dumps(users))
    return TestClient(private.create())


def test_auth(desk):
    for route in [
        "/api/queue",
        "/api/evidence/1",
        "/upload/x",
        "/api/audit",
        "/file/batch1/x.pdf",
    ]:
        assert desk.get(route).status_code == 401
        assert desk.get(route, headers=auth("other")).status_code == 401
        assert desk.get(route, headers=auth("user")).status_code == 403
        assert TestClient(public_demo.app).get(route).status_code == 404
    assert desk.post("/api/withdraw/R-001", headers=auth("reviewer")).status_code == 403
    assert desk.get("/api/queue", headers=auth("admin")).json() == []


def test_bad_uploads_and_rate(desk):
    for name in ["../a.pdf", "fake.png", "test.pdf", "test.zip"]:
        assert (
            desk.post(
                "/api/submit", headers=auth("user"), files={"file": (name, b"bad")}
            ).status_code
            == 400
        )
    assert (
        desk.post(
            "/api/submit", headers=auth("user"), content=b"x" * 8500000
        ).status_code
        == 413
    )
    assert any(
        desk.get("/api/me", headers=auth("user")).status_code == 429 for _ in range(185)
    )


def test_confirm(desk):
    pdf = next(private.review.batch_dir("batch2").glob("*.pdf")).read_bytes()
    for _ in range(2):
        assert desk.post(
            "/api/submit", headers=auth("user"), files={"file": ("sample.pdf", pdf)}
        ).is_success
    rows = desk.get("/api/queue", headers=auth("reviewer")).json()
    assert len(rows) == 1 and rows[0]["decision"] is None
    assert desk.get("/api/evidence/1", headers=auth("reviewer")).content == pdf
    data = {"decision": "reject", "reason": "Missing stamp"}
    assert desk.post("/api/rule/1", headers=auth("user"), json=data).status_code == 403
    assert (
        desk.post("/api/rule/1", headers=auth("reviewer"), json=data).json()["ruling"]
        == "R-001"
    )
    assert (
        desk.post("/api/rule/1", headers=auth("reviewer"), json=data).status_code == 409
    )
    assert desk.post("/api/withdraw/R-001", headers=auth("admin")).is_success


def test_snapshot(desk, tmp_path):
    import sqlite3

    import snapshot

    root = private.store.DB_PATH.parent
    (root / "uploads").mkdir()
    (root / "uploads/report.pdf").write_bytes(b"fixture")
    private.store.meta_set("test", "known")
    dest = tmp_path / "snapshot"
    snapshot.backup(root, dest)
    with sqlite3.connect(dest / "desk.db") as db:
        assert db.execute("select v from meta where k='test'").fetchone() == ("known",)
    assert (dest / "uploads/report.pdf").read_bytes() == b"fixture"
