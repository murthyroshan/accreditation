"""Tests for Feature 5 (Belief Panel), Feature 7 (Proof Chart), Memory Trace, and Readiness integration."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import beliefs  # noqa: E402
import main as desk  # noqa: E402
import memory  # noqa: E402
import store  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "belief_proof.db")
    store.init()
    store.meta_set("epoch", "bp1")
    monkeypatch.setattr(memory, "configured", lambda: False)
    return TestClient(desk.app)


def test_belief_lifecycle_evidence_and_contradiction(client):
    r0 = client.get("/api/beliefs")
    assert r0.status_code == 200
    data0 = r0.json()
    assert data0["mode"] == "local"
    assert len(data0["beliefs"]) >= 2
    b1 = next(b for b in data0["beliefs"] if b["id"] == "B-001")
    assert b1["status"] == "forming"
    assert b1["evidence_count"] == 1
    c0 = b1["confidence"]

    # Add supporting evidence twice -> confidence rises, status becomes strengthened
    r1 = client.post("/api/beliefs/B-001/evidence", json={})
    assert r1.status_code == 200
    b_after1 = r1.json()["belief"]
    assert b_after1["evidence_count"] == 2
    assert b_after1["confidence"] > c0
    assert b_after1["status"] == "strengthened"

    r2 = client.post("/api/beliefs/B-001/evidence", json={
        "doc_ref": "custom_eoffice_2024.pdf",
        "evidence_text": "Custom verified e-office report.",
    })
    assert r2.status_code == 200
    b_after2 = r2.json()["belief"]
    assert b_after2["evidence_count"] == 3
    assert "custom_eoffice_2024.pdf" in b_after2["supporting_ids"]
    assert b_after2["confidence"] >= b_after1["confidence"]

    # Contradicting ruling flips statement & records immutable before/after revision
    old_stmt = b_after2["statement"]
    rc = client.post("/api/beliefs/B-001/contradict", json={
        "reason": "New NAAC circular mandates wet-ink physical seal.",
        "judge_name": "Dr. Meera Rao",
    })
    assert rc.status_code == 200
    b_rev = rc.json()["belief"]
    assert b_rev["status"] == "revised"
    assert b_rev["statement"] != old_stmt
    rev = next(x for x in b_rev["revisions"] if x["kind"] == "revised")
    assert rev["old_statement"] == old_stmt
    assert rev["new_statement"] == b_rev["statement"]
    assert rev["ref_id"] == rc.json()["ruling_id"]

    # Reset restores clean starter belief state
    rr = client.post("/api/beliefs/reset", json={})
    assert rr.status_code == 200
    b_reset = next(b for b in rr.json()["beliefs"] if b["id"] == "B-001")
    assert b_reset["status"] == "forming"
    assert b_reset["evidence_count"] == 1


def test_proof_chart_shape_and_three_run_progression(client):
    r = client.get("/api/proof_chart")
    assert r.status_code == 200
    d = r.json()
    assert d["available"] is True
    assert d["source"] == "eval/replay_results.json"
    assert len(d["runs"]) == 3
    r1, r2, r3 = d["runs"]
    assert [r1["label"], r2["label"], r3["label"]] == ["Run 1", "Run 2", "Run 3"]
    for run in d["runs"]:
        for key in ("files_left", "wrong_decisions", "minutes_spent", "cost_usd"):
            assert key in run
    # Hindsight (Run 3) reduces files left & minutes vs baseline (Run 1), and wrong decisions vs naive (Run 2)
    assert r3["files_left"] < r1["files_left"]
    assert r3["minutes_spent"] < r1["minutes_spent"]
    assert r3["wrong_decisions"] < r2["wrong_decisions"]
    assert r3["cost_usd"] < r1["cost_usd"]
    assert d["reductions"]["files_left_vs_run1_pct"] > 0
    assert d["rehearsal"]["available"] is True


def test_memory_trace_and_demo_reset(client):
    client.post("/api/beliefs/B-001/evidence", json={})
    rt = client.get("/api/memory/trace?limit=20")
    assert rt.status_code == 200
    td = rt.json()
    assert td["configured"] is False
    assert td["mode"] == "local_fallback"
    assert len(td["calls"]) >= 1
    first = td["calls"][0]
    assert first["source"] == "local"
    assert "bank" in first and "op" in first and "ms" in first

    rd = client.post("/api/demo/reset", json={})
    assert rd.status_code == 200
    assert rd.json()["ok"] is True


def test_readiness_endpoint_and_pdf(client):
    import review
    inst = review.A
    run_id = store.x(
        "INSERT INTO runs(batch,institution,department,memory_on,created) VALUES(?,?,?,?,?)",
        ("batch1", inst, "Department of CSE", 1, 100.0),
    )
    store.x(
        "INSERT INTO items(run_id,file,sha,title,engine_verdict,defect_class,reason,quote,page,"
        "explanation,route,decision,decision_reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, "a.pdf", "s1", "Unsigned Report", "needs_review", "missing_endorsement",
         "No seal", "", 1, "", "review", "reject", "Needs wet-ink seal"),
    )
    r = client.get("/api/readiness", params={"institution": inst})
    assert r.status_code == 200
    d = r.json()
    assert d["total"]["files"] == 1
    assert d["total"]["returned"] == 1
    assert len(d["cells"][0]["fixes"]) == 1

    rp = client.get("/api/readiness.pdf", params={"institution": inst})
    assert rp.status_code == 200
    assert rp.content.startswith(b"%PDF")
