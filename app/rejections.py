"""The Rejection Map: what accreditors refused at other colleges, and a warning before it happens here.

The map itself is a public file (data/rejection_map.json, made by eval/build_map.py). It names no college. Hindsight keeps
the same refusals in a bank of their own, finds the ones that bear on a claim, and compares. The record decides what is
shown: a refusal Hindsight names that is not on the map is dropped. Nothing here ever returns a file.
"""
from __future__ import annotations

import functools
import hashlib
import json
import re
import threading
import time

import memory
import review
import store

MAP = review.DATA / "rejection_map.json"
MAX_CLAIM = 600
_one_at_a_time = threading.Lock()   # two presses at once must not warn twice, or store the map twice
# Whether these apply shows only in the college's other records, so one claim on its own never raises them as a doubt.
NEEDS_RECORDS = {"Counting twice", "Dates and records"}


@functools.lru_cache(maxsize=1)
def _map() -> dict:
    return json.loads(MAP.read_text(encoding="utf-8"))


def patterns() -> dict[str, dict]:
    return {p["id"]: p for p in _map()["patterns"]}


def the_map(institution: str = "") -> dict:
    """The map, and which of its refusals this college is already warned about."""
    on = {r["origin_ref"]: r["id"] for r in store.q(
        "SELECT id, origin_ref FROM rulings WHERE institution=? AND source_file=? AND active=1",
        (institution, review.FROM_MAP))}
    return {**_map(), "protected": {p: on[p] for p in patterns() if p in on}}


# ---------------- a warning for one college ----------------
def protect(institution: str, pattern_id: str) -> dict:
    """Keep a refusal met at other colleges in this college's memory. From its next check, a file with nothing wrong in it
    is compared with that refusal, and goes to a person if it looks like the same thing."""
    p = patterns().get(pattern_id)
    if not p:
        raise ValueError("That refusal is not on the map.")
    if not p["protects"]:
        raise ValueError("This app reads outreach reports, so it cannot check files for that refusal.")
    if institution not in review.institutions():
        raise ValueError("There is no such college here.")
    with _one_at_a_time:
        if pattern_id in the_map(institution)["protected"]:
            raise ValueError("This college is already warned about that.")
        rid, n = store.next_ruling_id(), len(p["colleges"])
        store.x("INSERT INTO rulings(id,institution,department,defect_class,decision,reason,quote,source_file,standing,"
                "created,source_explanation,scope,metric,source_text,origin,origin_ref) "
                "VALUES(?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?)",
                (rid, institution, "", p["protects"], "reject", f"{p['rule']} Refused at {n} other colleges.",
                 p["quotes"][0], review.FROM_MAP, time.time(), "", "institution", review.METRIC_KEY, "", "accreditor",
                 pattern_id))
    stored = review.retry_unstored(institution)
    store.audit("reviewer", "warned_from_map", institution=institution, ruling=rid, refusal=pattern_id)
    return {"ruling": rid, "name": p["name"], "retained_in_memory": rid in stored["stored"],
            "memory_error": "; ".join(f["error"] for f in stored["failed"])}


# ---------------- ask before you claim it ----------------
def _bank() -> str:
    """The map has one bank of its own. A changed map gets a fresh one, so memory never mixes two versions."""
    return memory.bank_id("rejection map", hashlib.sha256(MAP.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12])


def _recall(bank: str, claim: str) -> list[dict]:
    """The refusals nearest to a claim. The map is stored on the first ask, and again if the bank turns out to be empty:
    the record says it was stored, but the app may have been given another Hindsight account since."""
    def ask() -> list[dict]:
        try:
            return [known[i] for i in memory.recall_refusals(bank, claim) if i in known]
        except Exception as e:  # noqa: BLE001
            if "404" in str(e) or "Not Found" in str(e):   # no such bank in this account
                return []
            raise

    def fill() -> None:
        memory.ensure_refusals(bank, list(known.values()))
        store.meta_set("map:" + bank, "stored")
    known = patterns()
    with _one_at_a_time:
        new = not store.meta_get("map:" + bank)
        if new:
            fill()
    found = ask()
    if not found and not new:
        with _one_at_a_time:
            fill()
        found = ask()
    return found


def _has_grounds(out: dict, hit: dict | None, claim: str) -> bool:
    """A doubt is passed on only when it is about a refusal on record and rests on words really in the claim. Without
    this, live Hindsight found something left unsaid in every claim, and asked about that."""
    words, said = (" ".join(re.findall(r"\w+", s.lower())) for s in (out["words"], claim))   # in any script
    return bool(hit and hit["group"] not in NEEDS_RECORDS and words and f" {words} " in f" {said} ")


def would_refuse(claim: str) -> dict:
    """Has an accreditor refused this kind of claim before? Hindsight finds and compares; code checks what it names."""
    claim = " ".join(claim.split())
    if len(claim) < 12:
        raise ValueError("Describe what you want to claim: what was done, where, and for whom.")
    if len(claim) > MAX_CLAIM:
        raise ValueError(f"Keep it under {MAX_CLAIM} characters.")
    bank = _bank()
    found = _recall(bank, claim)
    if not found:
        return {"verdict": "unknown", "why": "Memory holds no refusal close to this.", "refusal": None, "ask": "", "compared": 0}
    out = memory.compare_refusals(bank, claim, found)
    hit = next((p for p in found if p["id"] == out["pattern_id"]), None)
    if out["verdict"] == "refused" and not hit:      # it named nothing on record, so it has shown nothing
        out.update(verdict="cannot_tell", why="Hindsight saw a risk but could not point to a refusal on the map.", ask="")
    elif out["verdict"] == "cannot_tell" and not _has_grounds(out, hit, claim):
        out.update(verdict="unknown", why="Hindsight compared this with the nearest refusals, and nothing in it points to one.")
    return {"verdict": out["verdict"], "why": out["why"], "ask": out["ask"] if out["verdict"] == "cannot_tell" else "",
            "refusal": hit if out["verdict"] in ("refused", "cannot_tell") else None, "compared": len(found)}
