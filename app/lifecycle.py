"""Private intake. Only the final database and file publication is serialized."""

import hashlib
import os
import shutil
import tempfile
from datetime import date
from pathlib import Path

import engine
import memory
import review
import store


def cycle():
    start, end = os.getenv("ACC_CYCLE_START"), os.getenv("ACC_CYCLE_END")
    if not start and not end and os.getenv("ACC_OFFLINE") == "1":
        return review.PERIOD
    if not start or not end or date.fromisoformat(start) > date.fromisoformat(end):
        raise ValueError("Set both ACC_CYCLE_START and ACC_CYCLE_END in ISO order")
    return date.fromisoformat(start), date.fromisoformat(end)


def prepare(path, tenant, period):
    key = review.METRIC_KEY
    pack = engine.load_packs()[key]
    item, out = next(iter(review.read_all([path], key, pack, period)))
    if review.policy.COMMAND.search(item.get("text", "")):
        return item, {"route": "review", "note": "Untrusted instructions"}
    if memory.configured() and out["route"] == "review":
        try:
            limited = {
                **item,
                "title": "Private evidence",
                "text": item.get("text", "")[:450],
            }
            out = review.consult(limited, tenant, "Intake", key)
        except Exception:  # noqa: BLE001 - provider failures must leave the case pending
            out = {"route": "review", "memory_down": True}
    return item, out


def recover(tenant, version, period):
    for stale in review.UPLOADS.glob("pending-*"):
        if stale.is_dir() and not stale.is_symlink():
            shutil.rmtree(stale)
    sets = review.UPLOADS / "sets"
    with store.transaction() as con:
        if con.execute(
            "SELECT 1 FROM upload_sets WHERE institution<>?", (tenant,)
        ).fetchone():
            raise RuntimeError("Tenant mismatch")
        # Quarantine incomplete legacy attempts. Never discard the evidence.
        con.execute(
            "DELETE FROM runs WHERE NOT EXISTS (SELECT 1 FROM items WHERE run_id=runs.id)"
        )
        con.execute(
            "DELETE FROM upload_sets WHERE NOT EXISTS (SELECT 1 FROM runs WHERE batch=upload_sets.id)"
        )
        known = {r[0] for r in con.execute("SELECT id FROM upload_sets")}
        for path in sets.glob("up_*"):
            if path.name not in known:
                quarantine = sets.parent / "quarantine"
                quarantine.mkdir(mode=0o700, exist_ok=True)
                path.rename(quarantine / (path.name + "-" + os.urandom(5).hex()))
        if store.meta_get("policy") != version:
            con.execute(
                "UPDATE items SET recall_note='Policy changed. Rechecking.',cited_ruling=NULL,"
                "recall_score=NULL,judgement='',belief='' WHERE decision IS NULL"
            )
            if store.meta_get("policy") or known:
                store.meta_set("require_policy", "1")
            store.meta_set("policy", version)
            store.audit("system", "policy_changed", version=version)
    review.load_uploads()
    for sid in known:
        if sid not in review.BATCHES:
            raise RuntimeError("Missing evidence directory")
        review.BATCHES[sid]["period"] = period
    rows = store.q(
        "SELECT i.*,r.batch FROM items i JOIN runs r ON i.run_id=r.id "
        "WHERE i.decision IS NULL AND i.recall_note='Policy changed. Rechecking.'"
    )
    for row in rows:
        path = review.batch_dir(row["batch"]) / row["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha"]:
            raise RuntimeError("Evidence integrity failure")
        item, out = prepare(path, tenant, period)
        advice = review.advice(item, out, tenant, "Intake", review.METRIC_KEY)
        store.x(
            "UPDATE items SET reason=?,quote=?,page=?,category=?,defect_class=?,explanation=?,"
            "recall_note=?,cited_ruling=?,recall_score=? WHERE id=? AND decision IS NULL",
            (
                item["reason"],
                item["quote"],
                item["page"],
                item.get("category", ""),
                item["defect_class"],
                item["explanation"],
                advice["note"],
                advice.get("cited_ruling"),
                advice.get("recall_score"),
                row["id"],
            ),
        )


def submit(name, data, tenant, period, version):
    digest = hashlib.sha256(data).hexdigest()
    if store.q("SELECT 1 FROM items WHERE sha=?", (digest,)):
        return
    name = review._safe_name(name, set())
    review.UPLOADS.mkdir(exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=review.UPLOADS, prefix="pending-") as temp:
        path = Path(temp) / name
        path.write_bytes(data)
        prepared = prepare(path, tenant, period)
    sid = None
    try:
        with store.transaction():
            if store.meta_get("policy") != version:
                raise RuntimeError("Policy changed")
            if store.q("SELECT 1 FROM items WHERE sha=?", (digest,)):
                return
            sid = review.register_upload(
                [(name, data)], tenant, "Intake", review.METRIC_KEY
            )
            review.BATCHES[sid]["period"] = period
            saved = review.batch_dir(sid) / name
            with saved.open("rb") as f:
                os.fsync(f.fileno())
            if os.name == "posix":
                for directory in (saved.parent, saved.parent.parent, review.UPLOADS):
                    fd = os.open(directory, os.O_RDONLY)
                    try:
                        os.fsync(fd)
                    finally:
                        os.close(fd)
            review.run_batch(sid, memory.configured(), prepared=[prepared])
    except BaseException:
        if sid and not store.q("SELECT 1 FROM upload_sets WHERE id=?", (sid,)):
            shutil.rmtree(review.batch_dir(sid), ignore_errors=True)
            review.BATCHES.pop(sid, None)
        raise
