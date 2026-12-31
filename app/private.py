"""One tenant per process and storage namespace. No legacy routes are mounted."""

import hashlib
import hmac
import json
import os
import threading
import time
from pathlib import Path
from typing import Literal

import decision_policy
import engine
import ingestion
import lifecycle
import memory
import review
import store
import sync_jobs
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    decision: Literal["accept", "reject", "escalate"]
    reason: str = Field(min_length=4, max_length=800)
    standing: bool = False
    policy: str | None = None


def create():
    tenant = os.environ["ACC_INSTITUTION"].strip()
    users = json.loads(os.environ["ACC_USERS"])
    if (
        not tenant
        or not users
        or len({v["digest"] for v in users.values()}) != len(users)
    ):
        raise RuntimeError("Require distinct accounts and an institution")
    namespace = hashlib.sha256(tenant.encode()).hexdigest()
    root = Path(os.environ["ACC_ROOT"]).resolve() / namespace
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix" and root.stat().st_mode & 0o077:
        raise RuntimeError("Private storage must have owner-only permissions")
    os.environ["ACC_LEDGER"] = str(root / "usage.db")
    store.DB_PATH = root / "desk.db"
    review.UPLOADS = root / "uploads"
    pack = engine.load_packs()[review.METRIC_KEY]
    policy_id = decision_policy.version(review.METRIC_KEY, pack)
    engine.CACHE_DIR = root / ("cache-" + policy_id)
    store.init()
    store.migrate_private()
    period = lifecycle.cycle()
    lifecycle.recover(tenant, policy_id, period)
    sync_jobs.drain()
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    slots = threading.BoundedSemaphore(2)
    stripes = [threading.Lock() for _ in range(64)]
    requests: dict[object, int] = {}
    window = 0

    @api.middleware("http")
    async def gate(request: Request, call_next):
        nonlocal window
        path = request.url.path
        if path in {"/", "/api/health"} and request.method == "GET":
            return await call_next(request)
        if request.method not in {"POST", "GET"}:
            return JSONResponse({}, 405)
        current = int(time.monotonic() // 60)
        if current != window:
            window = current
            requests.clear()
        key = request.client.host if request.client else "unknown"
        requests[key] = requests.get(key, 0) + 1
        if requests[key] > 90:
            return JSONResponse({}, 429)
        auth = request.headers.get("authorization", "")
        digest = hashlib.sha256(auth[7:].encode()).hexdigest()
        actor = next(
            (
                a
                for a, u in users.items()
                if u["institution"] == tenant
                and hmac.compare_digest(u["digest"], digest)
            ),
            None,
        )
        if not actor or not auth.startswith("Bearer ") or len(auth) < 39:
            return JSONResponse({}, 401)
        requests[("actor", actor)] = requests.get(("actor", actor), 0) + 1
        if requests[("actor", actor)] > 90:
            return JSONResponse({}, 429)
        if users[actor].get("revoked") or actor in os.getenv("ACC_REVOKED", "").split(
            ","
        ):
            return JSONResponse({}, 401)
        role = users[actor]["role"]
        if role not in {"admin", "reviewer", "user"} or (
            role == "user" and path not in {"/api/me", "/api/submit"}
        ):
            return JSONResponse({}, 403)
        if path.startswith("/api/withdraw/") and role != "admin":
            return JSONResponse({}, 403)
        if store.DB_PATH.parent != root or store.meta_get("policy") != policy_id:
            return JSONResponse({}, 409)
        request.state.actor = actor
        request.state.role = role
        if request.method == "POST":
            size = request.headers.get("content-length", "")
            cap = ingestion.LIMIT + 4096 if path == "/api/submit" else 8192
            if (
                not size.isdecimal()
                or len(size) > 9
                or int(size) > cap
                or "transfer-encoding" in request.headers
            ):
                return JSONResponse({}, 413)
        response = await call_next(request)
        response.headers.update(
            {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        )
        if request.method == "POST":
            store.audit(
                actor,
                "private_action",
                route=request.scope.get("route").path
                if request.scope.get("route")
                else "unknown",
                status=response.status_code,
            )
        return response

    @api.get("/")
    def home():
        return HTMLResponse(Path(__file__).with_name("desk.html").read_text())

    @api.get("/api/health")
    def health():
        return {
            "ok": bool(store.q("SELECT 1")),
            "sync_pending": bool(store.q("SELECT 1 FROM sync_jobs LIMIT 1")),
            "memory_configured": memory.configured(),
            "checker_configured": os.getenv("ACC_ALLOW_DOCUMENT_TRANSFER") == "1"
            and os.getenv("ACC_OFFLINE") != "1"
            and bool(os.getenv("GEMINI_API_KEY")),
        }

    @api.get("/api/me")
    def me(request: Request):
        return {
            "institution": tenant,
            "role": request.state.role,
            "metric": review.METRIC_KEY,
            "policy": policy_id[:12],
        }

    @api.get("/api/queue")
    def queue(before: int = 9223372036854775807):
        return store.q(
            "SELECT i.id,i.file,i.page,i.quote,i.reason,i.decision,i.decision_reason,i.recall_note,"
            "i.cited_ruling,i.recall_score,t.active FROM items i JOIN runs r ON r.id=i.run_id "
            "LEFT JOIN rulings t ON t.id=i.cited_ruling WHERE r.institution=? AND i.id<? ORDER BY i.id DESC LIMIT 100",
            (tenant, before),
        )

    def item(i):
        rows = store.q(
            "SELECT i.*,r.batch FROM items i JOIN runs r ON r.id=i.run_id "
            "WHERE r.institution=? AND i.id=?",
            (tenant, i),
        )
        if not rows:
            raise HTTPException(404)
        return rows[0]

    @api.get("/api/evidence/{i}")
    def evidence(i: int, request: Request):
        row = item(i)
        p = (review.batch_dir(row["batch"]) / row["file"]).resolve()
        if review.UPLOADS.resolve() not in p.parents or not p.is_file():
            raise HTTPException(404)
        if hashlib.sha256(p.read_bytes()).hexdigest() != row["sha"]:
            raise HTTPException(409, "Evidence changed")
        store.audit(request.state.actor, "download", item=i)
        return FileResponse(p, filename=p.name, media_type="application/octet-stream")

    @api.post("/api/submit")
    def submit(file: UploadFile):
        data = file.file.read(ingestion.LIMIT + 1)
        name = file.filename or ""
        try:
            ingestion.envelope(name, data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not slots.acquire(blocking=False):
            raise HTTPException(429)
        try:
            with stripes[hashlib.sha256(data).digest()[0] % len(stripes)]:
                lifecycle.submit(name, data, tenant, period, policy_id)
        except ValueError as exc:
            raise HTTPException(400, "Unreadable evidence") from exc
        except Exception as exc:
            raise HTTPException(
                503, "Processing interrupted. Retry the same file."
            ) from exc
        finally:
            slots.release()
        return {"status": "Submitted for human review"}

    @api.post("/api/rule/{i}")
    def rule(i: int, body: Decision, request: Request):
        with store.transaction():
            row = item(i)
            if (
                store.meta_get("policy") != policy_id
                or (body.policy is not None and body.policy != policy_id[:12])
                or (store.meta_get("require_policy") and not body.policy)
            ):
                raise HTTPException(409, "Policy changed. Reload before confirming.")
            if row["decision"] == "escalate" and body.decision != "escalate":
                store.x(
                    "UPDATE rulings SET active=0 WHERE id=?", (row["cited_ruling"],)
                )
                store.audit(
                    request.state.actor,
                    "escalation_resolved",
                    previous=row["cited_ruling"],
                    item=i,
                )
            elif row["decision"] is not None:
                raise HTTPException(409, "Already reviewed")
            if (
                decision_policy.COMMAND.search(body.reason)
                or len(body.reason.strip()) < 4
            ):
                raise HTTPException(400)
            result = review.rule_on(
                i,
                body.decision,
                body.reason,
                body.standing,
                judge_name=request.state.actor,
            )
            store.audit(
                request.state.actor, "confirmed", item=i, ruling=result["ruling"]
            )
        sync_jobs.drain()
        return {
            "ruling": result["ruling"],
            "sync_required": body.standing and body.decision != "escalate",
            "synced": bool(
                store.q(
                    "SELECT id FROM rulings WHERE id=? AND in_memory=1",
                    (result["ruling"],),
                )
            ),
        }

    @api.post("/api/withdraw/{rid}")
    def withdraw(rid: str, request: Request):
        with store.transaction():
            if not store.q(
                "SELECT id FROM rulings WHERE id=? AND institution=? AND active=1",
                (rid, tenant),
            ):
                raise HTTPException(404)
            review.ripple(rid, "Administrator withdrawal")
            store.audit(request.state.actor, "withdrawn", ruling=rid)
        sync_jobs.drain()
        return {
            "status": "Withdrawn locally",
            "synced": not store.q("SELECT 1 FROM sync_jobs WHERE rid=?", (rid,)),
        }

    return api
