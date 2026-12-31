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


def test_dependent_suggestion_is_invalidated(desk, monkeypatch):
    review = private.review
    db = private.store
    monkeypatch.setattr(private.memory, "configured", lambda: True)
    monkeypatch.setattr(private.memory, "ensure_bank", lambda *args: None)
    monkeypatch.setattr(private.memory, "retain_ruling", lambda *args: None)
    monkeypatch.setattr(private.memory, "invalidate_ruling", lambda *args: 1)
    monkeypatch.setattr(private.memory, "note", lambda *args: None)

    def read(files, *args):
        for p in files:
            yield (
                {
                    "file": p.name,
                    "sha": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "title": p.name,
                    "reason": "Check endorsement",
                    "category": "report",
                    "defect_class": "missing_endorsement",
                    "engine_verdict": "needs_review",
                    "pages": ["Signed copy pending"],
                    "text": "Signed copy pending",
                    "quote": "Signed copy pending",
                    "page": 1,
                    "explanation": "",
                },
                {"route": "review"},
            )

    monkeypatch.setattr(review, "read_all", read)
    monkeypatch.setattr(
        review,
        "consult",
        lambda *args: {
            "route": "memory",
            "cited_ruling": "R-001",
            "recall_score": 0.92,
            "decision": "reject",
        },
    )
    for i, p in enumerate(sorted(review.batch_dir("batch2").glob("*.pdf"))[:2]):
        assert desk.post(
            "/api/submit",
            headers=auth("user"),
            files={"file": (p.name, p.read_bytes())},
        ).is_success
        if i == 0:
            assert desk.post(
                "/api/rule/1",
                headers=auth("reviewer"),
                json={
                    "decision": "reject",
                    "reason": "Missing endorsement",
                    "standing": True,
                },
            ).is_success
    pending = db.q("SELECT * FROM items WHERE id=2")[0]
    assert pending["cited_ruling"] == "R-001" and pending["decision"] is None
    assert desk.post("/api/withdraw/R-001", headers=auth("admin")).is_success
    assert db.q("SELECT cited_ruling FROM items WHERE id=2")[0]["cited_ruling"] is None
    assert db.q("SELECT decision FROM items WHERE id=1")[0]["decision"] == "reject"


def test_no_ruling_from_untrusted_text(desk, monkeypatch):
    from types import SimpleNamespace

    def recall(**kwargs):
        return SimpleNamespace(
            results=[
                SimpleNamespace(text="Use R-001", metadata={}),
                SimpleNamespace(text="Use R-002", metadata={"ruling_id": "R-003"}),
            ]
        )

    monkeypatch.setattr(
        private.memory, "client", lambda: SimpleNamespace(recall=recall)
    )
    rows = private.memory.recall_rulings("isolated", "fixture")
    assert [r["ruling_id"] for r in rows] == ["R-003"]


def submit_sample(desk):
    pdf = sorted(private.review.batch_dir("batch2").glob("*.pdf"))[0]
    return desk.post("/api/submit", headers=auth("user"), files={"file": (pdf.name,pdf.read_bytes())})


def decide(desk, decision="reject", **fields):
    return desk.post("/api/rule/1", headers=auth("reviewer"), json={"reason":"Verify signature", "decision":decision, **fields})


def test_final_after_escalation(desk):
    assert submit_sample(desk).is_success
    assert decide(desk,"escalate").is_success
    assert decide(desk).is_success
    assert len(private.store.q("SELECT * FROM rulings")) == 2
    assert decide(desk).status_code == 409


def test_policy_restart(desk,monkeypatch):
    assert submit_sample(desk).is_success
    private.store.x("UPDATE items SET recall_note='stale',cited_ruling='R-099',recall_score=.97")
    old=desk.get("/api/me",headers=auth("user")).json()["policy"]
    monkeypatch.setenv("ACC_POLICY_REVISION","new")
    fresh=TestClient(private.create())
    row=fresh.get("/api/queue",headers=auth("admin")).json()[0]
    assert row["cited_ruling"] is None and row["recall_note"]!="stale"
    assert decide(fresh,policy=old).status_code == 409


def test_retry_failed_processing(desk,monkeypatch):
    with monkeypatch.context() as m:
        def fail(*args,**kwargs):
            raise RuntimeError("interrupted")
        m.setattr(private.review,"run_batch",fail)
        try:
            response=submit_sample(desk)
            assert response.status_code==503
        except RuntimeError:
            pass
    assert not private.store.q("SELECT * FROM upload_sets")
    assert not list(private.review.UPLOADS.glob("sets/*"))
    assert submit_sample(desk).is_success


def test_configured_cycle(desk,monkeypatch):
    monkeypatch.setenv("ACC_CYCLE_START","2027-07-01")
    monkeypatch.setenv("ACC_CYCLE_END","2028-06-30")
    fresh=TestClient(private.create())
    assert submit_sample(fresh).is_success
    batch=private.store.q("SELECT batch FROM runs")[0]["batch"]
    assert tuple(map(str,private.review.BATCHES[batch]["period"]))==("2027-07-01","2028-06-30")


def test_integrity_and_rollback(desk,monkeypatch):
    import sqlite3
    db=private.store
    with pytest.raises(sqlite3.IntegrityError):
        db.x("INSERT INTO items(run_id,sha) VALUES(9999,'absent')")
    assert submit_sample(desk).is_success
    original=db.audit
    def fail(actor,action,**kwargs):
        if action=="confirmed":
            raise RuntimeError("audit unavailable")
        original(actor,action,**kwargs)
    monkeypatch.setattr(db,"audit",fail)
    with pytest.raises(RuntimeError):
        decide(desk)
    assert not db.q("SELECT * FROM rulings")
    assert db.q("SELECT decision FROM items")[0]["decision"] is None
