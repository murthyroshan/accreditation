"""Accreditation: evidence pre-audit with a reviewer memory.  Run:  python -m uvicorn main:app --port 8000"""
from __future__ import annotations

import csv
import hmac
import io
import ipaddress
import json
import logging
import os
import time
import traceback
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response

import colleges
import judge_lab
import memory
import phone
import readiness
import rejections
import review
import second_look
import store

HERE = Path(__file__).parent
app = FastAPI(title="Accreditation")
store.init()
if os.environ.get("DEMO_SEED") == "1":
    store.load_seed()
review.load_uploads()   # uploaded sets survive a restart

# When hosted, every action that changes anything or calls a paid service needs the demo key, and there is a
# daily cap on such actions. Reading is open. On a laptop with no APP_PASSWORD set, nothing is locked.
PASSWORD = os.environ.get("APP_PASSWORD", "")
DAILY_LIMIT = int(os.environ.get("DAILY_ACTION_LIMIT", "400"))


def _this_machine(request) -> bool:
    try:
        return ipaddress.ip_address(request.client.host).is_loopback
    except (AttributeError, ValueError):
        return True   # not a network client


@app.middleware("http")
async def gate(request, call_next):
    by_phone = request.url.path == "/m" or request.url.path.startswith("/api/phone/")
    if not PASSWORD and not by_phone and request.url.path != "/api/health" and not _this_machine(request):
        # started for the phone check with no demo key set: other devices on the Wi-Fi get the phone page only
        return JSONResponse({"detail": "Only the phone check is open to other devices. To host the whole app, set "
                                       "APP_PASSWORD."}, 403)
    if request.method == "POST" and PASSWORD:
        paired = request.url.path == "/api/phone/check" and phone.get(request.headers.get("x-phone-code", ""))
        if not paired and not hmac.compare_digest(request.headers.get("x-demo-key", ""), PASSWORD):
            return JSONResponse({"detail": "Enter the demo key to run or change anything. Reading is open."}, 401)
        day = time.strftime("%Y%m%d")
        used = int(store.meta_get(f"actions_{day}", "0"))
        if used >= DAILY_LIMIT:
            return JSONResponse({"detail": "Today's limit for this hosted demo has been reached."}, 429)
        store.meta_set(f"actions_{day}", str(used + 1))
    if not request.url.path.startswith("/api/lab/"):
        named = request.query_params.get("institution", "")
        if memory.college_name(named) != named:      # a visitor's lab is not one of the desk's colleges
            return JSONResponse({"detail": "There is no such college here."}, 404)
        return await call_next(request)
    # every visitor has their own lab; the answer carries its token, which is a new one if theirs was no good
    token = await run_in_threadpool(judge_lab.open_lab, request.headers.get("x-lab", ""))
    store.lab.set(judge_lab.lab_name(token))
    response = await call_next(request)
    response.headers["X-Lab"] = token
    return response


async def not_understood(request: Request, e: Exception):
    """A request with something missing or of the wrong kind is the sender's mistake; anything else is ours, and is logged."""
    where = Path(traceback.extract_tb(e.__traceback__)[-1].filename).name
    if isinstance(e, OverflowError) or where == "main.py":
        return JSONResponse({"detail": "Something in that request is missing or is not of the right kind."}, 400)
    logging.getLogger("uvicorn.error").error("%s %s", request.method, request.url.path, exc_info=e)
    return JSONResponse({"detail": "Something went wrong here. Please try again."}, 500)

for _kind in (KeyError, TypeError, OverflowError):
    app.add_exception_handler(_kind, not_understood)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def index():
    return (HERE / "index.html").read_text(encoding="utf-8")


@app.get("/api/state")
def state():
    runs = review.desk_runs()[:-21:-1]
    present = {k: {x: y for x, y in v.items() if x not in ("period", "dir")} for k, v in review.BATCHES.items()
               if review.batch_dir(k).exists()}   # private batches appear only where their files are present
    import engine
    return {"rehearsal": getattr(app.state, "rehearsal", ""), "batches": present, "memory_configured": memory.configured(), "epoch": review.epoch(),
            "institutions": [i for i in review.institutions() if not judge_lab.is_lab(i)], "metrics": sorted(engine.load_packs()), "locked": bool(PASSWORD),
            "runs": runs, "defects": {k: {"label": v[0], "basis": v[1]} for k, v in review.DEFECTS.items()}}


@app.post("/api/run")
def run(payload: dict = Body(...)):
    batch = payload.get("batch")
    if batch not in review.BATCHES:
        raise HTTPException(400, "unknown batch")
    if not review.batch_dir(batch).exists():
        raise HTTPException(400, "batch has no documents; run data/make_batches.py")
    run_id = review.run_batch(batch, bool(payload.get("memory_on")))
    return review.summary(run_id)


def _not_a_lab(run_id: int) -> None:
    try:
        review._desk_only(run_id=run_id)
    except ValueError as e:
        raise HTTPException(404, "unknown run") from e


@app.get("/api/run/{run_id}")
def get_run(run_id: int):
    _not_a_lab(run_id)
    if not store.q("SELECT id FROM runs WHERE id=?", (run_id,)):
        raise HTTPException(404, "unknown run")
    return review.summary(run_id)


@app.post("/api/rule")
def rule(payload: dict = Body(...)):
    try:
        return review.rule_on(int(payload["item_id"]), payload.get("decision", ""), payload.get("reason", ""),
                              bool(payload.get("standing")), bool(payload.get("replace")),
                              payload.get("scope") or None,
                              str(payload.get("judge_name") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/undo")
def undo(payload: dict = Body(...)):
    try:
        review.undo(int(payload["item_id"]), str(payload.get("reason") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.post("/api/upload_set")
def upload_set(files: list[UploadFile] = File(...), institution: str = Form(...), department: str = Form(""),
               metric: str = Form(review.METRIC_KEY), memory_on: str = Form("1")):
    """A college's own documents, in bulk (files or ZIP archives), checked as one batch. A plain function on
    purpose: the memory client runs its own event loop."""
    got = []
    for f in files[:200]:
        got.append((f.filename or "document", f.file.read(review.UPLOAD_LIMITS["total_bytes"] + 1)))
    try:
        sid = review.register_upload(got, institution, department, metric)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return review.summary(review.run_batch(sid, memory_on not in ("0", "false", "")))


@app.post("/api/precheck")
def precheck(file: UploadFile = File(...), institution: str = Form(...), department: str = Form(""),
             metric: str = Form(review.METRIC_KEY)):
    # a plain function on purpose: the memory client runs its own event loop and cannot be called from one
    data = file.file.read(review.MAX_UPLOAD + 1)
    try:
        return review.precheck(file.filename or "document.pdf", data, institution, department.strip(), metric)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


# ---------------- the phone check: scan, photograph, know ----------------
@app.get("/m", response_class=HTMLResponse)
def phone_page():
    return (HERE / "phone.html").read_text(encoding="utf-8")


def _phone_base(request: Request) -> tuple[str, bool]:
    """The address a phone can open, and whether a phone can really reach it."""
    if os.environ.get("PHONE_URL"):                       # set by run.py --phone, or when hosted behind a domain
        return os.environ["PHONE_URL"].rstrip("/"), True
    host = request.headers.get("host", "localhost:8000")
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    return f"{scheme}://{host}", host.split(":")[0] not in ("localhost", "127.0.0.1", "testserver")


@app.post("/api/phone/pair")
def phone_pair(request: Request, payload: dict = Body(...)):
    if not PASSWORD and not _this_machine(request):
        raise HTTPException(403, "Codes are made at the desk.")
    import engine
    inst, metric = str(payload.get("institution") or ""), str(payload.get("metric") or review.METRIC_KEY)
    if inst not in review.institutions():
        raise HTTPException(400, "unknown institution")
    if metric not in engine.load_packs():
        raise HTTPException(400, "unknown metric")
    code = phone.pair(inst, str(payload.get("department") or "").strip()[:120], metric)
    base, reachable = _phone_base(request)
    url = f"{base}/m#{code}"                              # after the #, so the code never reaches a server log
    return {"code": code, "url": url, "qr": phone.qr_svg(url), "reachable": reachable, "minutes": phone.TTL // 60}


@app.get("/api/phone/session")
def phone_session(request: Request):
    p = phone.get(request.headers.get("x-phone-code", ""))
    if not p:
        raise HTTPException(404, "This link has expired. Scan the code on the desk again.")
    return {k: p[k] for k in ("institution", "department", "metric", "left")}


@app.post("/api/phone/check")
def phone_check(request: Request, file: UploadFile = File(...)):
    code = request.headers.get("x-phone-code", "")
    try:
        p = phone.take(code)
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    data = file.file.read(review.MAX_UPLOAD + 1)
    try:
        out = review.precheck(file.filename or "photo.jpg", data, p["institution"], p["department"], p["metric"])
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    phone.push(code, out)
    # the phone gets the answer only: no stored file name, and no other department's document
    return {k: out[k] for k in ("outcome", "headline", "title", "defect_class", "defect_label", "checker_reason",
                                "quote", "note", "metric", "other_defects", "fix", "look_again")} | {
        "already_claimed": bool(out["double_claim"]),
        "resubmission": {"fixed": out["resubmission"]["fixed"]} if out["resubmission"] else None,
        "ruling": {k: out["ruling"][k] for k in ("id", "decision", "reason", "date")} if out["ruling"] else None}


@app.get("/api/phone/feed")
def phone_feed(request: Request):
    p = phone.get(request.headers.get("x-phone-code", ""))
    if not p or (not PASSWORD and not _this_machine(request)):
        raise HTTPException(404, "This code has expired.")
    return {"checks": p["feed"][-12:]}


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


@app.get("/api/trace")
def trace(item_id: int | None = None, ruling_id: str = ""):
    try:
        return review.trace(ruling_id, item_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/api/ripple")
def ripple(payload: dict = Body(...)):
    try:
        return review.ripple(str(payload["ruling_id"]), str(payload.get("reason") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/history")
def history(institution: str):
    return review.history(institution)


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
    rulings = [r for r in store.q("SELECT * FROM rulings ORDER BY created") if not judge_lab.is_lab(r["institution"])]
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


@app.get("/api/shared_rulebook")
def shared(institution: str = ""):
    return {"bank": review.commons_bank(), "rulings": review.shared_rulebook(exclude=institution)}


@app.post("/api/shared_rulebook/borrow")
def shared_borrow(payload: dict = Body(...)):
    return review.borrow_shared(str(payload["institution"]))


@app.get("/api/rejections")
def rejection_map(institution: str = ""):
    return rejections.the_map(institution)


@app.post("/api/rejections/protect")
def rejection_protect(payload: dict = Body(...)):
    if not memory.configured():
        raise HTTPException(400, "Hindsight is not configured.")
    return _lab(rejections.protect, _text(payload, "institution"), _text(payload, "refusal"))


@app.post("/api/rejections/ask")
def rejection_ask(payload: dict = Body(...)):
    if not memory.configured():
        raise HTTPException(400, "Hindsight is not configured.")
    try:
        return _lab(rejections.would_refuse, _text(payload, "claim"))
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        said = memory.first_line(e)
        if "Cannot connect" in said or isinstance(e, TimeoutError):
            said = "Hindsight could not be reached. Check the internet connection and try again."
        raise HTTPException(502, said) from e


@app.post("/api/ask")
def ask(payload: dict = Body(...)):
    if not memory.configured():
        raise HTTPException(400, "Hindsight is not configured.")
    try:
        return review.ask(str(payload["institution"]), str(payload.get("question") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/notice")
def notice(payload: dict = Body(...)):
    """Asked for by the page after each ruling and check. No pattern in the record, no call to Hindsight."""
    if not memory.configured():
        return {}
    try:
        return review.notice(str(payload["institution"]))
    except Exception:  # noqa: BLE001  an unasked-for remark never gets in the way of the work
        return {}


@app.post("/api/notice/answer")
def notice_answer(payload: dict = Body(...)):
    try:
        return review.answer_notice(str(payload["institution"]), str(payload["key"]), bool(payload.get("yes")),
                                    str(payload.get("wording") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/fool/presets")
def fool_presets():
    return review.FOOL_PRESETS


@app.post("/api/fool")
def fool(payload: dict = Body(...)):
    if not memory.configured():
        raise HTTPException(400, "Hindsight is not configured.")
    try:
        return review.fool(str(payload["institution"]), str(payload.get("text") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/memory_map")
def memory_map(institution: str, beliefs: bool = True):
    return review.memory_map(institution, beliefs)


@app.get("/api/hindsight/live")
def hindsight_live(request: Request):
    if request.headers.get("x-lab"):     # a visitor also sees what their own lab is asking; this opens no lab
        store.lab.set(judge_lab.lab_name(request.headers["x-lab"]))
    return {"calls": memory.live()}


@app.get("/api/evidence")
def evidence():
    """What real published files get wrong, in totals, with the accreditor's own words for each defect."""
    p = review.DATA / "real_public_summary.json"
    if not p.exists():
        return {"files": 0}
    d = json.loads(p.read_text(encoding="utf-8"))
    said = {}
    for f in review.findings():
        said.setdefault(f["defect_class"], []).append({k: f[k] for k in ("phrase", "metric", "source")})
    return {"files": d["files"], "colleges": d["colleges"],
            "defects": [{"key": k, "n": n, "label": "No problem found" if k == "none" else review.defect_label(k),
                         "said": sorted(said.get(k, []), key=lambda f: "signed by the concerned" not in f["phrase"])[:1]} for k, n in d["defects"].items()]}


@app.get("/api/photo_credits")
def photo_credits():
    """Author and licence of each openly licensed photograph, as the licences ask."""
    out = {}
    for line in (review.DATA / "PHOTO_ATTRIBUTION.md").read_text(encoding="utf-8").splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) >= 5 and c[0].startswith("real_photos"):
            out[c[0]] = {"author": c[2], "licence": c[3], "source": c[4]}
    return out


@app.get("/api/findings")
def accreditor_findings():
    return review.findings()


def _q(payload: dict, *keys):
    try:
        return [payload[k] for k in keys]
    except KeyError as e:
        raise HTTPException(400, f"missing {e.args[0]}") from e


@app.post("/api/query/read")
def query_read(payload: dict = Body(...)):
    inst, text = _q(payload, "institution", "text")
    if not memory.configured():
        raise HTTPException(400, "Hindsight is not configured.")
    try:
        return review.read_query(str(inst), str(text))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, memory.first_line(e)) from e


@app.post("/api/query/impact")
def query_impact(payload: dict = Body(...)):
    inst, text, cls, dec, metric = _q(payload, "institution", "text", "defect_class", "decision", "metric")
    try:
        return review.query_impact(str(inst), str(text), str(cls), str(dec), str(metric), bool(payload.get("reread")),
                                   str(payload.get("summary") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/query/apply")
def query_apply(payload: dict = Body(...)):
    inst, text, cls, dec, metric = _q(payload, "institution", "text", "defect_class", "decision", "metric")
    try:
        return review.apply_query(str(inst), str(text), str(cls), str(dec), str(metric), str(payload.get("summary") or ""),
                                  [int(i) for i in payload.get("item_ids") or []], str(payload.get("source") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/metric_sheet.csv")
def metric_sheet_csv(institution: str):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["metric", "department", "documents submitted", "supported by evidence", "returned", "waiting"])
    for r in review.metric_sheet(institution):
        w.writerow([r["metric"], r["department"], r["submitted"], r["supported"], r["returned"], r["waiting"]])
    return PlainTextResponse(buf.getvalue(), headers={"Content-Disposition": 'attachment; filename="metric_sheet.csv"'})


@app.get("/api/readiness")
def readiness_report(institution: str):
    try:
        return readiness.report(institution)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/api/readiness.pdf")
def readiness_pdf(institution: str):
    return Response(readiness.pdf(readiness_report(institution)), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="files_to_fix.pdf"'})


@app.get("/api/crosschecks")
def crosschecks():
    return review.cross_checks()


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
        return {"institution": institution, "error": memory.first_line(e), "page": None,
                "patterns": review.department_patterns(institution)}


@app.post("/api/rulebook/refresh")
def rulebook_refresh(payload: dict = Body(...)):
    if payload.get("institution") not in review.institutions():
        raise HTTPException(400, "There is no such college here.")
    try:
        memory.refresh_mental_model(review.bank_for(payload["institution"]))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, memory.first_line(e)) from e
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
        raise HTTPException(502, memory.first_line(e)) from e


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
    again = REPLAY / "recount.json"   # two rules came after the measured run; see eval/recount.py
    return {"available": True, "finished": d["meta"]["finished"],
            "recount": json.loads(again.read_text("utf-8"))["all"]["after"] if again.exists() else None,
            "modes": {m: {**d[m]["totals"], "repeat_defects": d[m]["repeat_defects"],
                          "repeat_settled": d[m]["repeat_settled"],
                          "steps": [{"batch": x["batch"], "stream": x["stream"], "documents": x["documents"],
                                     "reviewer": x["reviewer"], "settled": x["settled_from_memory"], "wrong": x["wrong"]}
                                    for x in d[m]["steps"]]} for m in d["meta"]["modes"]}}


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
        raise HTTPException(502, memory.first_line(e)) from e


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
    for r in review.desk_runs():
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
    rows = store.q("SELECT * FROM audit WHERE json_extract(detail,'$.lab') IS NULL ORDER BY id DESC LIMIT 300")
    for r in rows:
        r["detail"] = json.loads(r["detail"])
    return rows


@app.get("/api/report/{run_id}.csv", response_class=PlainTextResponse)
def report(run_id: int):
    _not_a_lab(run_id)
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
    root = review.batch_dir(batch).resolve()
    p = (root / name).resolve()
    if batch not in review.BATCHES or root not in p.parents or not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, media_type=review.MIME.get(p.suffix.lower(), "application/octet-stream"),
                        headers={"Content-Disposition": "inline"})


@app.post("/api/reset")
def reset():
    return {"epoch": review.reset()}


# ---------------- Judge Lab: teach, race, fairness, rule-change day ----------------
def _lab(fn, *args):
    try:
        return fn(*args)
    except (KeyError, TypeError) as e:
        raise HTTPException(400, "Something is missing from the request.") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


def _text(payload: dict, key: str) -> str:
    return str(payload.get(key) or "")


def _id(payload: dict, key: str) -> int:
    if not str(payload[key]).isdigit():
        raise TypeError(key)
    return int(payload[key])


@app.get("/api/lab/state")
def lab_state():
    return judge_lab.lab_state()


@app.get("/api/lab/examples")
def lab_examples():
    return {"race": judge_lab.RACE_PRESETS, "circulars": judge_lab.SAMPLE_CIRCULARS,
            "rulings": judge_lab.LOOK_EXAMPLES,
            "past": {k: second_look.past(k) for k in second_look.PAST},
            "colleges": {"question": colleges.QUESTION, "policy": colleges.POLICY}}


@app.get("/api/lab/letter")
def lab_letter():
    return judge_lab.letter_state()


@app.post("/api/lab/letter/check")
def lab_letter_check(payload: dict = Body(...)):
    return _lab(judge_lab.letter_check, _text(payload, "file"))


@app.post("/api/lab/letter/teach")
def lab_letter_teach(payload: dict = Body(...)):
    return _lab(judge_lab.letter_teach, _text(payload, "text"))


@app.get("/api/lab/fairness")
def lab_fairness():
    return judge_lab.fairness()


@app.post("/api/lab/reset")
def lab_reset():
    return judge_lab.reset()


@app.post("/api/lab/samples")
def lab_samples(payload: dict = Body(...)):
    return _lab(lambda: judge_lab.load_samples([str(f) for f in payload["files"]]))


@app.post("/api/lab/teach")
def lab_teach(payload: dict = Body(...)):
    return _lab(lambda: judge_lab.teach(_id(payload, "item_id"), _text(payload, "decision"), _text(payload, "reason"),
                                        _text(payload, "scope") or "institution", _text(payload, "judge_name")))


@app.post("/api/lab/second_look")
def lab_second_look(payload: dict = Body(...)):
    return _lab(lambda: judge_lab.second_look(_id(payload, "item_id"), _text(payload, "decision"), _text(payload, "reason")))


@app.post("/api/lab/second_look/fix")
def lab_second_look_fix(payload: dict = Body(...)):
    return _lab(lambda: judge_lab.second_look_fix(_id(payload, "item_id"), _text(payload, "decision"), _text(payload, "reason"),
                                                  _text(payload, "file")))


@app.post("/api/lab/evaluate")
def lab_evaluate(payload: dict = Body(...)):
    return _lab(lambda: judge_lab.evaluate(_id(payload, "item_id")))


@app.post("/api/lab/undo_ruling")
def lab_undo_ruling(payload: dict = Body(...)):
    return _lab(judge_lab.undo_ruling, _text(payload, "ruling_id"), _text(payload, "reason"))


@app.post("/api/lab/race")
def lab_race(payload: dict = Body(...)):
    return _lab(judge_lab.race, payload)


@app.post("/api/lab/fairness/check")
def lab_fairness_check():
    return _lab(judge_lab.check_fairness)


@app.post("/api/lab/fairness/resolve")
def lab_fairness_resolve(payload: dict = Body(...)):
    return _lab(judge_lab.resolve_fairness, _text(payload, "ruling_a"), _text(payload, "ruling_b"),
                _text(payload, "action"), _text(payload, "reason"), _text(payload, "judge_name"))


@app.post("/api/lab/circular/analyze")
def lab_circular_analyze(payload: dict = Body(...)):
    return _lab(judge_lab.analyze_circular, _text(payload, "text"))


@app.post("/api/lab/circular/apply")
def lab_circular_apply(payload: dict = Body(...)):
    return _lab(lambda: judge_lab.apply_circular(_id(payload, "circular_id"), _text(payload, "judge_name")))


@app.post("/api/colleges/start")
def colleges_start():
    return colleges.start()


@app.post("/api/colleges/teach")
def colleges_teach(payload: dict = Body(...)):
    return _lab(colleges.teach, *(_text(payload, k) for k in ("token", "college", "decision", "reason")))


@app.post("/api/colleges/ask")
def colleges_ask(payload: dict = Body(...)):
    return _lab(colleges.ask, _text(payload, "token"), _text(payload, "question"))
