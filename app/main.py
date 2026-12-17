"""Accreditation: evidence pre-audit with a reviewer memory.  Run:  python -m uvicorn main:app --port 8000"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse

import memory
import review
import store

HERE = Path(__file__).parent
app = FastAPI(title="Accreditation")
store.init()


@app.get("/", response_class=HTMLResponse)
def index():
    return (HERE / "index.html").read_text(encoding="utf-8")


@app.get("/api/state")
def state():
    runs = store.q("SELECT * FROM runs ORDER BY id DESC LIMIT 20")
    present = {k: {x: y for x, y in v.items() if x != "period"} for k, v in review.BATCHES.items()
               if (review.DATA / k).exists()}   # private batches appear only where their files are present
    return {"batches": present, "memory_configured": memory.configured(), "epoch": review.epoch(),
            "runs": runs, "defects": {k: {"label": v[0], "basis": v[1]} for k, v in review.DEFECTS.items()}}


@app.post("/api/run")
def run(payload: dict = Body(...)):
    batch = payload.get("batch")
    if batch not in review.BATCHES:
        raise HTTPException(400, "unknown batch")
    if not (review.DATA / batch).exists():
        raise HTTPException(400, "batch has no documents; run data/make_batches.py")
    run_id = review.run_batch(batch, bool(payload.get("memory_on")))
    return review.summary(run_id)


@app.get("/api/run/{run_id}")
def get_run(run_id: int):
    if not store.q("SELECT id FROM runs WHERE id=?", (run_id,)):
        raise HTTPException(404, "unknown run")
    return review.summary(run_id)


@app.post("/api/rule")
def rule(payload: dict = Body(...)):
    try:
        return review.rule_on(int(payload["item_id"]), payload.get("decision", ""), payload.get("reason", ""),
                              bool(payload.get("standing")), bool(payload.get("replace")))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/undo")
def undo(payload: dict = Body(...)):
    try:
        review.undo(int(payload["item_id"]))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.post("/api/withdraw")
def withdraw(payload: dict = Body(...)):
    try:
        review.withdraw(str(payload["ruling_id"]))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.post("/api/reconfirm")
def reconfirm(payload: dict = Body(...)):
    try:
        review.reconfirm(str(payload["ruling_id"]))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.get("/api/memory")
def memory_view(learned: int = 0):
    rulings = store.q("SELECT * FROM rulings ORDER BY created")
    used = {r["cited_ruling"]: r["n"] for r in store.q(
        "SELECT cited_ruling, COUNT(*) n FROM items WHERE route='memory' GROUP BY cited_ruling")}
    for r in rulings:
        r["defect_label"] = review.defect_label(r["defect_class"])
        r["settled_count"] = used.get(r["id"], 0)
    by_class: dict[str, list] = {}
    for r in rulings:
        if r["active"] and r["standing"]:
            by_class.setdefault(r["defect_class"], []).append(r)
    conflicts = [{"defect_class": c, "defect_label": review.defect_label(c), "rulings": [r["id"] for r in rs]}
                 for c, rs in ((c, [r for r in rs if not r["source_explanation"]]) for c, rs in by_class.items())
                 if len({r["decision"] for r in rs}) > 1]
    out = {"rulings": rulings, "conflicts": conflicts, "configured": memory.configured(), "banks": [],
           "learned": None, "observations": [], "error": ""}
    insts = sorted({r["institution"] for r in rulings})
    out["banks"] = [{"institution": i, "bank": review.bank_for(i)} for i in insts]
    if learned and memory.configured():
        try:
            out["learned"] = [{"institution": i, "text": memory.standing_rules(review.bank_for(i))} for i in insts]
            out["observations"] = [{"institution": i, "items": memory.observations(review.bank_for(i))} for i in insts]
        except Exception as e:  # noqa: BLE001
            out["error"] = str(e)[:300]
    return out


@app.get("/api/audit")
def audit():
    rows = store.q("SELECT * FROM audit ORDER BY id DESC LIMIT 300")
    for r in rows:
        r["detail"] = json.loads(r["detail"])
    return rows


@app.get("/api/report/{run_id}.csv", response_class=PlainTextResponse)
def report(run_id: int):
    s = review.summary(run_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["institution", s["run"]["institution"], "department", s["run"]["department"], "metric", s["metric"]])
    w.writerow(["file", "defect", "decision", "decided_by", "reason", "ruling_cited", "quoted_line"])
    for it in s["items"]:
        if it["decision"] == "reject" or it["route"] == "review":
            who = {"rule": "fixed rule", "memory": "memory (earlier ruling)", "review": "reviewer"}[it["route"]]
            w.writerow([it["file"], it["defect_label"], it["decision"] or "awaiting reviewer", who,
                        it["decision_reason"] or it["reason"], it["cited_ruling"] or "", it["quote"]])
    return PlainTextResponse(buf.getvalue(), headers={
        "Content-Disposition": f'attachment; filename="rejection_report_run{run_id}.csv"'})


@app.get("/file/{batch}/{name}")
def file(batch: str, name: str):
    p = (review.DATA / batch / name).resolve()
    if batch not in review.BATCHES or review.DATA.resolve() not in p.parents or not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, media_type=review.MIME.get(p.suffix.lower(), "application/octet-stream"),
                        headers={"Content-Disposition": "inline"})


@app.post("/api/reset")
def reset():
    return {"epoch": review.reset()}
