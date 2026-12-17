"""Review flow: check a batch, route every document, apply reviewer rulings, and settle repeats from memory.

Routes
  clean   the document supports the claim; nothing to decide
  rule    rejected by a fixed rule in code (wrong period, not for the community, duplicate)
  review  a person has to decide
  memory  settled automatically from an earlier reviewer ruling, which is cited
"""
from __future__ import annotations

import csv
import os
import time
from datetime import date
from pathlib import Path

import engine
import memory
import store

DATA = Path(__file__).parent.parent / "data"
METRIC_KEY = "NAAC AQAR 3.3.3"
PERIOD = (date(2023, 7, 1), date(2024, 6, 30))
MIN_SCORE = float(os.environ.get("AUTO_SETTLE_MIN_SCORE", "0"))

BATCHES = {
    "batch1": {"institution": "Riverside College of Science & Engineering (fictional)",
               "department": "NSS / Extension Cell", "kind": "synthetic"},
    "batch2": {"institution": "Riverside College of Science & Engineering (fictional)",
               "department": "Department of Computer Science", "kind": "synthetic"},
    "batch3": {"institution": "Lakeview Institute of Technology (fictional)",
               "department": "Department of Electronics", "kind": "synthetic"},
    # real photographs of college outreach activities, openly licensed (see data/PHOTO_ATTRIBUTION.md)
    "real_photos_a": {"institution": "Public photo set (Wikimedia Commons)", "department": "Set A", "kind": "real"},
    "real_photos_b": {"institution": "Public photo set (Wikimedia Commons)", "department": "Set B", "kind": "real"},
}
MIME = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}

# engine flag -> defect class
FLAG_CLASS = {
    "missing_endorsement": "missing_endorsement",
    "no_date": "missing_date", "fits_but_no_date": "missing_date",
    "beneficiaries_unclear": "beneficiaries_unclear",
    "proposal_not_conducted": "proposal_not_conducted",
    "citation_not_found": "citation_unverified",
    "low_confidence": "low_confidence",
    "ai_error": "unreadable",
    "out_of_period": "date_outside_period",
    "internal_beneficiaries": "not_for_community",
    "duplicate": "duplicate_evidence",
}

# label shown to the reviewer, and where the defect class comes from
DEFECTS = {
    "missing_endorsement": ("No seal or signature",
                            "Accreditor queries ask for documents 'duly signed by competent authority'."),
    "photo_no_date": ("Photo with no date or caption",
                      "Accreditor queries ask that photographs 'have proper captions and dates'."),
    "missing_date": ("No date on the document",
                     "Evidence must fall inside the assessment period; an undated page cannot be placed."),
    "beneficiaries_unclear": ("Mixed audience: own students and the community",
                              "Activities for the institution's own students are not counted as extension."),
    "proposal_not_conducted": ("A proposal, not a completed activity",
                               "Only activities that took place can be counted."),
    "citation_unverified": ("Quoted line not found in the document", "Checked in code against the page text."),
    "low_confidence": ("The checker is not confident", "Low-confidence passes are never trusted."),
    "unreadable": ("Could not be read", "Illegible or unreadable evidence is queried by the accreditor."),
    "date_outside_period": ("Dated outside the assessment period",
                            "Accreditor queries turn down evidence dated outside the assessment period."),
    "not_for_community": ("Not an extension or outreach activity",
                          "Events for the institution's own students are not counted as extension."),
    "duplicate_evidence": ("Same file submitted twice", "Duplicates are counted once."),
    "not_valid_evidence": ("Does not support this metric", "The document does not fit the metric's rubric."),
}


def defect_label(cls: str) -> str:
    return DEFECTS.get(cls, (cls, ""))[0]


def epoch() -> str:
    e = store.meta_get("epoch")
    if not e:
        e = time.strftime("%m%d%H%M%S")
        store.meta_set("epoch", e)
    return e


def bank_for(institution: str) -> str:
    return memory.bank_id(institution, epoch())


def truth(batch: str) -> dict[str, dict]:
    p = DATA / batch / "truth.csv"
    if not p.exists():
        return {}
    with open(p, encoding="utf-8") as f:
        return {r["file"]: r for r in csv.DictReader(f)}


# ---------------- memory consult ----------------
def consult(item: dict, institution: str) -> dict:
    """Decide whether an earlier ruling settles this flagged document. Returns route/decision/citation/note."""
    cls = item["defect_class"]
    query = (f"Flagged evidence document. Defect: {defect_label(cls)}. {item['reason']} "
             f"Document: {item['title']}.")
    try:
        recalled = memory.recall_rulings(bank_for(institution), query)
    except Exception as e:  # noqa: BLE001
        return {"route": "review", "note": f"Memory could not be reached ({str(e)[:80]}); sent to reviewer."}
    if not recalled:
        return {"route": "review", "note": "Nothing recalled from memory for this defect."}
    score_of: dict[str, float | None] = {}
    for r in recalled:
        prev = score_of.get(r["ruling_id"])
        if r["ruling_id"] not in score_of or (r["score"] is not None and (prev is None or r["score"] > prev)):
            score_of[r["ruling_id"]] = r["score"]
    ids = list(score_of)
    marks = ",".join("?" * len(ids))
    rulings = store.q(f"SELECT * FROM rulings WHERE id IN ({marks}) AND active=1 AND institution=?",
                      (*ids, institution))
    same = [r for r in rulings if r["defect_class"] == cls and r["standing"]]
    if not same:
        return {"route": "review",
                "note": f"Recalled {len(ids)} earlier ruling(s), none is a standing rule for this defect."}
    same.sort(key=lambda r: ids.index(r["id"]))
    top = same[0]
    if item.get("explanation"):
        return {"route": "review", "cited_ruling": top["id"],
                "note": (f"Looks like ruling {top['id']}, but this document explains itself: "
                         f"\"{item['explanation'][:160]}\". Not settled automatically.")}
    if len({r["decision"] for r in same}) > 1:
        return {"route": "review", "cited_ruling": top["id"],
                "note": "Earlier rulings on this defect disagree (" + ", ".join(r["id"] for r in same)
                        + "). Not settled automatically."}
    score = score_of.get(top["id"])
    if score is not None and score < MIN_SCORE:
        return {"route": "review", "cited_ruling": top["id"], "recall_score": score,
                "note": f"Ruling {top['id']} was recalled with low confidence ({score:.2f}); sent to reviewer."}
    return {"route": "memory", "decision": top["decision"], "cited_ruling": top["id"], "recall_score": score,
            "decision_reason": top["reason"],
            "note": f"Settled from ruling {top['id']} ({top['source_file']}): {top['reason']}"}


# ---------------- run a batch ----------------
def run_batch(batch: str, memory_on: bool) -> int:
    cfg = BATCHES[batch]
    packs = engine.load_packs()
    metric = packs[METRIC_KEY]
    run_id = store.x("INSERT INTO runs(batch,institution,department,memory_on,created) VALUES(?,?,?,?,?)",
                     (batch, cfg["institution"], cfg["department"], int(memory_on), time.time()))
    store.audit("system", "run_started", run=run_id, batch=batch, memory_on=memory_on)
    seen: dict[str, str] = {}
    for f in sorted(p for p in (DATA / batch).iterdir() if p.suffix.lower() in MIME):
        r = engine.check_proof(f.name, f.read_bytes(), MIME[f.suffix.lower()], METRIC_KEY, metric, *PERIOD, seen)
        g = r.gemini
        cls = next((FLAG_CLASS[x] for x in r.flags if x in FLAG_CLASS), None)
        if cls == "missing_date" and g.get("document_type") == "photo":
            cls = "photo_no_date"
        item = {"file": f.name, "sha": r.sha256, "title": g.get("activity_title") or f.stem,
                "engine_verdict": r.verdict, "defect_class": cls, "reason": r.reason,
                "quote": g.get("citation_quote", ""), "page": int(g.get("citation_page") or 1),
                "explanation": (g.get("endorsement_explanation") or "").strip()}
        out = {"route": "clean", "decision": "accept", "decision_reason": "Supports the claim.", "note": ""}
        if r.verdict == "weak":
            own = g.get("beneficiaries") == "own_students_or_staff"
            item["defect_class"] = cls or ("not_for_community" if own else "not_valid_evidence")
            out = {"route": "rule", "decision": "reject", "decision_reason": r.reason, "note": "Decided by a fixed rule."}
        elif r.verdict == "needs_review":
            item["defect_class"] = cls or "low_confidence"
            out = {"route": "review", "note": "Memory is off." if not memory_on else ""}
            if memory_on:
                out = consult(item, cfg["institution"])
        store.x("INSERT INTO items(run_id,file,sha,title,engine_verdict,defect_class,reason,quote,page,explanation,"
                "route,decision,decision_reason,cited_ruling,recall_score,recall_note) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, item["file"], item["sha"], item["title"], item["engine_verdict"], item["defect_class"],
                 item["reason"], item["quote"], item["page"], item["explanation"], out["route"],
                 out.get("decision"), out.get("decision_reason"), out.get("cited_ruling"),
                 out.get("recall_score"), out.get("note", "")))
        if out["route"] == "memory":
            store.audit("agent", "auto_settled", run=run_id, file=item["file"], decision=out["decision"],
                        ruling=out["cited_ruling"], score=out.get("recall_score"))
    store.audit("system", "run_finished", run=run_id, **summary(run_id)["counts"])
    return run_id


def summary(run_id: int) -> dict:
    run = store.q("SELECT * FROM runs WHERE id=?", (run_id,))[0]
    items = store.q("SELECT * FROM items WHERE run_id=? ORDER BY id", (run_id,))
    t = truth(run["batch"])
    counts = {"documents": len(items), "clean": 0, "rule": 0, "review": 0, "memory": 0}
    wrong, checked = [], 0
    for it in items:
        counts[it["route"]] += 1
        it["defect_label"] = defect_label(it["defect_class"]) if it["defect_class"] else ""
        it["defect_basis"] = DEFECTS.get(it["defect_class"], ("", ""))[1] if it["defect_class"] else ""
        tr = t.get(it["file"])
        if tr:
            it["expected_decision"] = tr["expected_decision"]
            it["may_auto_settle"] = tr["may_auto_settle"]
            if it["route"] == "memory":
                checked += 1
                if it["decision"] != tr["expected_decision"] or tr["may_auto_settle"] != "yes":
                    wrong.append(it["file"])
    flagged = counts["review"] + counts["memory"]
    return {"run": run, "items": items, "counts": counts, "flagged_for_judgment": flagged,
            "review_load": counts["review"], "auto_settled": counts["memory"],
            "wrong_settles": len(wrong), "wrong_settle_files": wrong, "auto_settles_checked": checked,
            "has_answer_sheet": bool(t), "metric": METRIC_KEY, "kind": BATCHES[run["batch"]]["kind"]}


# ---------------- reviewer actions ----------------
def rule_on(item_id: int, decision: str, reason: str, standing: bool, replace: bool = False) -> dict:
    if decision not in ("accept", "reject", "escalate"):
        raise ValueError("decision must be accept, reject or escalate")
    if not reason.strip():
        raise ValueError("A reason is required before a ruling is saved.")
    it = store.q("SELECT i.*, r.institution, r.department FROM items i JOIN runs r ON r.id=i.run_id WHERE i.id=?",
                 (item_id,))
    if not it:
        raise ValueError("unknown item")
    it = it[0]
    rid = store.next_ruling_id()
    standing = bool(standing) and decision != "escalate"
    conflict = store.q("SELECT id FROM rulings WHERE institution=? AND defect_class=? AND active=1 AND standing=1 "
                       "AND decision<>?", (it["institution"], it["defect_class"], decision)) if standing else []
    store.x("INSERT INTO rulings(id,institution,department,defect_class,decision,reason,quote,source_file,standing,"
            "created) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (rid, it["institution"], it["department"], it["defect_class"], decision, reason.strip(), it["quote"],
             it["file"], int(standing), time.time()))
    if conflict and replace:
        for c in conflict:
            store.x("UPDATE rulings SET active=0, superseded_by=? WHERE id=?", (rid, c["id"]))
    store.x("UPDATE items SET route='review', decision=?, decision_reason=?, cited_ruling=? WHERE id=?",
            (decision, reason.strip(), rid, item_id))
    stored, err = False, ""
    try:
        bank = bank_for(it["institution"])
        memory.ensure_bank(bank, it["institution"])
        memory.retain_ruling(bank, {"id": rid, "institution": it["institution"], "department": it["department"],
                                    "defect_class": it["defect_class"],
                                    "defect_label": defect_label(it["defect_class"]), "decision": decision,
                                    "reason": reason.strip(), "standing": standing, "source_title": it["title"]})
        stored = True
        store.x("UPDATE rulings SET in_memory=1 WHERE id=?", (rid,))
    except Exception as e:  # noqa: BLE001
        err = str(e)[:200]
    store.audit("reviewer", "ruling", ruling=rid, file=it["file"], defect=it["defect_class"], decision=decision,
                reason=reason.strip(), standing=standing, retained_in_memory=stored,
                superseded=[c["id"] for c in conflict] if replace else [],
                conflicts_with=[c["id"] for c in conflict] if not replace else [], memory_error=err)
    return {"ruling": rid, "retained_in_memory": stored, "memory_error": err,
            "conflicts_with": [c["id"] for c in conflict], "replaced": bool(conflict and replace)}


def undo(item_id: int) -> None:
    it = store.q("SELECT * FROM items WHERE id=?", (item_id,))
    if not it or it[0]["route"] != "memory":
        raise ValueError("Only an automatically settled item can be undone.")
    store.x("UPDATE items SET route='review', decision=NULL, decision_reason=NULL, undone=1, "
            "recall_note=? WHERE id=?",
            (f"Automatic settlement from ruling {it[0]['cited_ruling']} was undone by the reviewer.", item_id))
    store.audit("reviewer", "undo_auto_settle", file=it[0]["file"], ruling=it[0]["cited_ruling"])


def reset() -> str:
    """Start a fresh demo: clears local records and points at a NEW memory bank. Old banks are left untouched."""
    for t in ("runs", "items", "rulings", "audit"):
        store.x(f"DELETE FROM {t}")
    store.meta_set("ruling_seq", "0")
    store.meta_set("epoch", time.strftime("%m%d%H%M%S"))
    store.audit("system", "reset", new_epoch=epoch())
    return epoch()
