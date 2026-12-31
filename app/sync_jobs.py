"""Bounded retry outbox. Local decisions commit before any provider operation."""

import threading
import time

import memory
import review
import store

_worker = threading.Lock()


def drain():
    if not memory.configured() or not _worker.acquire(blocking=False):
        return
    try:
        rows = store.q(
            "SELECT j.*,r.* FROM sync_jobs j JOIN rulings r ON r.id=j.rid "
            "WHERE j.retry_at<=? AND attempts<5 ORDER BY operation DESC,created LIMIT 3",
            (time.time(),),
        )
        for r in rows:
            rid, op = r["rid"], r["operation"]
            try:
                bank = review.bank_for(r["institution"])
                if op == "withdraw":
                    memory.invalidate_ruling(bank, rid, "Withdrawn locally")
                elif r["active"]:
                    memory.ensure_bank(bank, "Private review", False)
                    memory.retain_ruling(
                        bank,
                        {
                            **r,
                            "institution": "Private review",
                            "source_title": "private report",
                            "source_text": "",
                            "source_explanation": "",
                            "defect_label": review.defect_label(r["defect_class"]),
                        },
                    )
            except Exception:  # noqa: BLE001 - provider failures must leave the case pending
                store.x(
                    "UPDATE sync_jobs SET attempts=attempts+1,retry_at=? WHERE rid=? AND operation=?",
                    (time.time() + 60 * 2 ** r["attempts"], rid, op),
                )
                store.audit("system", "sync_deferred", ruling=rid, operation=op)
                break
            with store.transaction():
                store.x("DELETE FROM sync_jobs WHERE rid=? AND operation=?", (rid, op))
                store.x(
                    "UPDATE rulings SET in_memory=? WHERE id=? AND active=?",
                    (int(op == "retain"), rid, int(op == "retain")),
                )
                store.audit("system", "sync_complete", ruling=rid, operation=op)
    finally:
        _worker.release()
