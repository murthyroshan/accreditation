"""Accreditation: evidence pre-audit with a reviewer memory.  Run:  python -m uvicorn main:app --port 8000"""
from __future__ import annotations

import csv
import hmac
import io
import json
import os
import time
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse

import memory
import review
import store

HERE = Path(__file__).parent
app = FastAPI(title="Accreditation")
store.init()

# When hosted, every action that changes anything or calls a paid service needs the demo key, and there is a
# daily cap on such actions. Reading is open. On a laptop with no APP_PASSWORD set, nothing is locked.
PASSWORD = os.environ.get("APP_PASSWORD", "")
DAILY_LIMIT = int(os.environ.get("DAILY_ACTION_LIMIT", "400"))


@app.middleware("http")
async def gate(request, call_next):
    if request.method == "POST" and PASSWORD:
        if not hmac.compare_digest(request.headers.get("x-demo-key", ""), PASSWORD):
            return JSONResponse({"detail": "Enter the demo key to run or change anything. Reading is open."}, 401)
        day = time.strftime("%Y%m%d")
        used = int(store.meta_get(f"actions_{day}", "0"))
        if used >= DAILY_LIMIT:
            return JSONResponse({"detail": "Today's limit for this hosted demo has been reached."}, 429)
        store.meta_set(f"actions_{day}", str(used + 1))
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def index():
    return (HERE / "index.html").read_text(encoding="utf-8")


@app.get("/api/state")
def state():
    runs = store.q("SELECT * FROM runs ORDER BY id DESC LIMIT 20")
    present = {k: {x: y for x, y in v.items() if x != "period"} for k, v in review.BATCHES.items()
               if (review.DATA / k).exists()}   # private batches appear only where their files are present
    import engine
    return {"batches": present, "memory_configured": memory.configured(), "epoch": review.epoch(),
            "institutions": review.institutions(), "metrics": sorted(engine.load_packs()), "locked": bool(PASSWORD),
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
                              bool(payload.get("standing")), bool(payload.get("replace")),
                              payload.get("scope") or None)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/undo")
def undo(payload: dict = Body(...)):
    try:
        review.undo(int(payload["item_id"]), str(payload.get("reason") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.post("/api/precheck")
def precheck(file: UploadFile = File(...), institution: str = Form(...), department: str = Form(""),
             metric: str = Form(review.METRIC_KEY)):
    # a plain function on purpose: the memory client runs its own event loop and cannot be called from one
    data = file.file.read(review.MAX_UPLOAD + 1)
    try:
        return review.precheck(file.filename or "document.pdf", data, institution, department.strip(), metric)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/upload/{name}")
def upload(name: str):
    p = (review.UPLOADS / name).resolve()
    if review.UPLOADS.resolve() not in p.parents or not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, media_type=review.MIME.get(p.suffix.lower(), "application/octet-stream"),
                        headers={"Content-Disposition": "inline"})


@app.post("/api/preview")
def preview(payload: dict = Body(...)):
    try:
        return review.preview_ruling(int(payload["item_id"]), payload.get("decision", ""), payload.get("scope", ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/handbook.md", response_class=PlainTextResponse)
def handbook(institution: str, learned: int = 0):
    text = ""
    if learned and memory.configured():
        try:   # the page Hindsight maintains; fall back to asking it directly if the page is still empty
            bank = review.bank_for(institution)
            text = memory.mental_model(bank)["content"] or memory.standing_rules(bank)
        except Exception:  # noqa: BLE001  the handbook is still complete without Hindsight's restatement
            text = ""
    slug = "".join(c if c.isalnum() else "_" for c in institution)[:40]
    return PlainTextResponse(review.handbook(institution, text), media_type="text/markdown; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="reviewers_handbook_{slug}.md"'})


@app.post("/api/withdraw")
def withdraw(payload: dict = Body(...)):
    try:
        return {"ok": True, **review.withdraw(str(payload["ruling_id"]), str(payload.get("reason") or ""))}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/memory/retry")
def memory_retry(payload: dict = Body(default={})):
    return review.retry_unstored(payload.get("institution") or None)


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


@app.get("/api/overview")
def overview():
    return review.overview()


@app.post("/api/story/rulings")
def story_rulings(payload: dict = Body(...)):
    try:
        return review.apply_recorded_rulings(int(payload["run_id"]))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/rulebook")
def rulebook(institution: str):
    """The pages Hindsight keeps rewriting for this institution, with their earlier versions."""
    if not memory.configured():
        raise HTTPException(400, "Hindsight is not configured.")
    try:
        return {"institution": institution, "error": "", "page": review.rulebook_page(institution),
                "patterns": review.department_patterns(institution)}
    except Exception as e:  # noqa: BLE001
        return {"institution": institution, "error": str(e).splitlines()[0][:200], "page": None,
                "patterns": review.department_patterns(institution)}


@app.post("/api/rulebook/refresh")
def rulebook_refresh(payload: dict = Body(...)):
    try:
        memory.refresh_mental_model(review.bank_for(str(payload["institution"])))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e).splitlines()[0][:200]) from e
    return {"ok": True}


@app.get("/api/rulebook/topic")
def rulebook_topic(institution: str, id: str):
    """One of the pages by topic (seals and signatures, dates, audience, other)."""
    return _topic(institution, id, False)


@app.post("/api/rulebook/topic/refresh")
def rulebook_topic_refresh(payload: dict = Body(...)):   # a POST, so a locked copy asks for the demo key
    return _topic(str(payload["institution"]), str(payload["id"]), True)


def _topic(institution: str, id: str, refresh: bool):
    if not memory.configured():
        raise HTTPException(400, "Hindsight is not configured.")
    try:
        return review.topic_page(institution, id, refresh)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e).splitlines()[0][:200]) from e


@app.get("/api/lookback/{ruling_id}")
def lookback(ruling_id: str):
    try:
        return review.lookback(ruling_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/api/reopen")
def reopen(payload: dict = Body(...)):
    try:
        review.reopen(int(payload["item_id"]), str(payload["ruling_id"]))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


REPLAY = Path(__file__).resolve().parent.parent / "eval"


@app.get("/api/replay")
def replay_summary():
    """The measured replay (eval/replay.py): totals per mode, for the front page."""
    p = REPLAY / "replay_results.json"
    if not p.exists():
        return {"available": False}
    d = json.loads(p.read_text("utf-8"))
    return {"available": True, "finished": d["meta"]["finished"],
            "modes": {m: {**d[m]["totals"], "repeat_defects": d[m]["repeat_defects"],
                          "repeat_settled": d[m]["repeat_settled"]} for m in d["meta"]["modes"]}}


@app.get("/api/replay.svg")
def replay_chart():
    p = REPLAY / "replay_curve.svg"
    if not p.exists():
        raise HTTPException(404, "No replay has been run.")
    return FileResponse(p, media_type="image/svg+xml")


@app.get("/api/directives")
def directives():
    return review.directives()


@app.post("/api/directives")
def add_directive(payload: dict = Body(...)):
    try:
        return review.add_directive(str(payload.get("institution") or ""), str(payload.get("name") or ""),
                                    str(payload.get("content") or ""), str(payload.get("department") or ""),
                                    str(payload.get("defect_class") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e).splitlines()[0][:200]) from e


@app.post("/api/directives/remove")
def remove_directive(payload: dict = Body(...)):
    try:
        review.remove_directive(int(payload["id"]))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.get("/api/curve")
def curve():
    """Review load run by run, so the effect of each ruling on later batches can be seen."""
    out = []
    for r in store.q("SELECT * FROM runs ORDER BY id"):
        c = {k: 0 for k in ("clean", "rule", "review", "memory")}
        for row in store.q("SELECT route, COUNT(*) n FROM items WHERE run_id=? GROUP BY route", (r["id"],)):
            c[row["route"]] = row["n"]
        known = store.q("SELECT COUNT(*) n FROM rulings WHERE institution=? AND created<? AND standing=1",
                        (r["institution"], r["created"]))[0]["n"]
        out.append({"run": r["id"], "batch": r["batch"], "department": r["department"],
                    "institution": r["institution"], "memory_on": bool(r["memory_on"]),
                    "to_reviewer": c["review"], "from_memory": c["memory"], "flagged": c["review"] + c["memory"],
                    "standing_rulings_before": known})
    return out


@app.get("/api/audit")
def audit():
    rows = store.q("SELECT * FROM audit ORDER BY id DESC LIMIT 300")
    for r in rows:
        r["detail"] = json.loads(r["detail"])
    return rows


@app.get("/api/report/{run_id}.csv", response_class=PlainTextResponse)
def report(run_id: int):
    if not store.q("SELECT id FROM runs WHERE id=?", (run_id,)):
        raise HTTPException(404, "This check no longer exists (a new demo was started). Check the batch again, "
                                 "then export.")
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
