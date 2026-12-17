"""Hindsight memory layer.

One memory bank per institution. Every reviewer ruling is retained as an experience, with the defect class,
the decision and the reviewer's own reason. Before the agent decides anything about a flagged document it
recalls from the bank; with nothing recalled, nothing is settled automatically.

Memory "off" is a flag checked by the caller. Nothing in a bank is ever deleted by this module.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone

from engine import load_env

load_env()
DEFAULT_BASE_URL = "https://api.hindsight.ai"
_client = None
_ready_banks: set[str] = set()


class MemoryUnavailable(RuntimeError):
    pass


def configured() -> bool:
    return bool(os.environ.get("HINDSIGHT_API_KEY"))


def client():
    global _client
    if _client is None:
        if not configured():
            raise MemoryUnavailable("Set HINDSIGHT_API_KEY in app/.env")
        from hindsight_client import Hindsight
        _client = Hindsight(base_url=(os.environ.get("HINDSIGHT_BASE_URL") or DEFAULT_BASE_URL).rstrip("/"),
                            api_key=os.environ["HINDSIGHT_API_KEY"], timeout=120.0)
    return _client


def bank_id(institution: str, epoch: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", institution.lower()).strip("-")[:40]
    return f"accreditation-{slug}-{epoch}"


MISSION = ("You are the memory of an evidence reviewer for accreditation submissions. Remember each ruling the "
           "reviewer makes on a flagged document: the kind of defect, whether the document was accepted or "
           "rejected, and the reviewer's stated reason, including any exception the reviewer mentions.")


def ensure_bank(bank: str, name: str) -> None:
    if bank in _ready_banks:
        return
    try:
        client().create_bank(bank_id=bank, name=name, mission=MISSION, retain_mission=MISSION)
    except Exception:  # noqa: BLE001  bank already exists, or the server creates it on first write
        pass
    _ready_banks.add(bank)


def ruling_text(r: dict) -> str:
    verb = {"accept": "ACCEPTED", "reject": "REJECTED", "escalate": "ESCALATED"}[r["decision"]]
    scope = ("The reviewer marked this as a standing rule for similar documents."
             if r.get("standing") else "The reviewer ruled on this one document only.")
    return (f"Reviewer ruling {r['id']} at {r['institution']} ({r['department']}). "
            f"Defect: {r['defect_label']}. The document '{r['source_title']}' was {verb}. "
            f"Reviewer's reason: {r['reason']} {scope}")


def retain_ruling(bank: str, r: dict) -> None:
    client().retain(
        bank_id=bank, content=ruling_text(r), context="reviewer ruling on a flagged evidence document",
        timestamp=datetime.now(timezone.utc), document_id=f"ruling-{r['id']}",
        metadata={"kind": "ruling", "ruling_id": r["id"], "defect_class": r["defect_class"],
                  "decision": r["decision"], "standing": "yes" if r.get("standing") else "no"},
        tags=["ruling", f"defect:{r['defect_class']}"])


RULING_ID = re.compile(r"\bR-\d{3}\b")


def recall_rulings(bank: str, query: str) -> list[dict]:
    """Returns [{ruling_id, text, score, type}] for memories that point back to a reviewer ruling."""
    resp = client().recall(bank_id=bank, query=query, budget="low", max_tokens=2048)
    out = []
    for res in getattr(resp, "results", None) or []:
        md = getattr(res, "metadata", None) or {}
        text = getattr(res, "text", "") or ""
        rid = md.get("ruling_id") or (RULING_ID.search(text).group(0) if RULING_ID.search(text) else None)
        if not rid:
            doc = getattr(res, "document_id", "") or ""
            rid = doc.removeprefix("ruling-") if doc.startswith("ruling-") else None
        if not rid:
            continue
        scores = getattr(res, "scores", None)
        score = None
        if scores is not None:  # 'final' is a rank within this result list; 'semantic' is comparable across queries
            score = getattr(scores, "semantic", None)
            if score is None and isinstance(scores, dict):
                score = scores.get("semantic")
        out.append({"ruling_id": rid, "text": text, "score": score, "type": getattr(res, "type", None)})
    return out


def standing_rules(bank: str) -> str:
    """Hindsight's own statement of what it has learned, for the memory inspector."""
    resp = client().reflect(
        bank_id=bank, budget="low",
        query=("List the standing rules this reviewer has established for flagged evidence documents. One line per "
               "rule: the defect, what to do, the reviewer's reason, any exception, and the ruling id it comes from. "
               "Do not invent rules that no ruling supports."))
    return getattr(resp, "text", "") or ""


def observations(bank: str) -> list[str]:
    try:
        resp = client().list_memories(bank_id=bank, type="observation", limit=50)
        items = getattr(resp, "items", None) or getattr(resp, "results", None) or []
        return [getattr(i, "text", None) or (i.get("text") if isinstance(i, dict) else str(i)) for i in items]
    except Exception:  # noqa: BLE001
        return []
