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
WIDE = (date(2019, 1, 1), date(2026, 12, 31))
A = "Riverside College of Science & Engineering (fictional)"

BATCHES = {
    "batch1": {"institution": A, "department": "NSS / Extension Cell", "kind": "synthetic"},
    "batch2": {"institution": A, "department": "Department of Computer Science", "kind": "synthetic"},
    "batch3": {"institution": A, "department": "Department of Mechanical Engineering", "kind": "synthetic"},
    # real photographs of college outreach activities, openly licensed (see data/PHOTO_ATTRIBUTION.md)
    "real_photos_a": {"institution": "Public photo set (Wikimedia Commons)", "department": "Set A", "kind": "real"},
    "real_photos_b": {"institution": "Public photo set (Wikimedia Commons)", "department": "Set B", "kind": "real"},
    # real evidence files that colleges have published on their own websites. Kept out of this repository
    # because they carry real names and signatures; source links are in data/real_public_sources.csv
    "real_public_a": {"institution": "Published college evidence (private evaluation)", "department": "Set A",
                      "kind": "real", "period": WIDE},   # files span several assessment years
    "real_public_b": {"institution": "Published college evidence (private evaluation)", "department": "Set B",
                      "kind": "real", "period": WIDE},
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


def _clip(text: str, n: int = 320) -> str:
    """Shorten to whole sentences so a note never ends mid-phrase."""
    text = " ".join((text or "").split())
    if len(text) <= n:
        return text
    cut = text[:n]
    return cut[:cut.rfind(".") + 1] if "." in cut else cut + "..."


# ---------------- memory consult ----------------
def consult(item: dict, institution: str) -> dict:
    """Decide whether an earlier ruling settles this flagged document. Returns route/decision/citation/note.

    Hindsight decides what is relevant (recall) and, for a document that explains itself, whether an earlier
    exception covers it (reflect). The permission to act stays in the checks below.
    """
    cls = item["defect_class"]
    explanation = (item.get("explanation") or "").strip()
    query = (f"Flagged evidence document. Defect: {defect_label(cls)}. {item['reason']} "
             f"Document: {item['title']}." + (f" The document says: {explanation}" if explanation else ""))
    try:
        memory.ensure_bank(bank_for(institution), institution)   # a new institution starts with an empty bank
        recalled = memory.recall_rulings(bank_for(institution), query)
    except Exception as e:  # noqa: BLE001
        if "404" in str(e) or "Not Found" in str(e):   # the bank holds nothing yet
            return {"route": "review", "note": "Nothing in memory yet for this institution."}
        return {"route": "review", "memory_down": True,
                "note": "Memory could not be reached; sent to reviewer. " + _clip(str(e).splitlines()[0], 90)}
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
    plain = [r for r in same if not r["source_explanation"]]        # ruled on documents that gave no explanation
    exceptions = [r for r in same if r["source_explanation"]]      # ruled on documents that explained themselves

    if explanation:
        # A document that explains itself is never settled by a ruling made on one that did not.
        looks_like = (plain or same)[0]["id"]
        if not exceptions:
            return {"route": "review", "cited_ruling": looks_like,
                    "note": (f"Looks like ruling {looks_like}, but this document explains itself: "
                             f"\"{explanation[:160]}\". No ruling covers that explanation yet.")}
        try:
            j = memory.judge_exception(bank_for(institution), defect_label(cls), item["title"], explanation,
                                       exceptions, item.get("text", ""))
        except Exception as e:  # noqa: BLE001
            return {"route": "review", "note": f"Memory could not weigh the explanation ({str(e)[:80]})."}
        top = next((r for r in exceptions if r["id"] == j["ruling_id"]), None)
        if top is None or not j["covered"] or j["confidence"] != "high":
            return {"route": "review", "cited_ruling": exceptions[0]["id"],
                    "note": (f"This document explains itself: \"{explanation[:140]}\". Compared with ruling "
                             f"{exceptions[0]['id']}: {_clip(j['why'])} Not settled automatically.")}
        why = f" Why it applies: {_clip(j['why'])}"
    else:
        if not plain:
            return {"route": "review", "cited_ruling": same[0]["id"],
                    "note": (f"Ruling {same[0]['id']} was made on a document that explained itself. This one "
                             "gives no explanation, so it is not covered.")}
        every = store.q("SELECT id, decision FROM rulings WHERE institution=? AND defect_class=? AND active=1 "
                        "AND standing=1 AND source_explanation='' ORDER BY created", (institution, cls))
        if len({r["decision"] for r in every}) > 1:
            return {"route": "review", "cited_ruling": plain[0]["id"],
                    "note": "Earlier rulings on this defect disagree (" + ", ".join(r["id"] for r in every)
                            + "). Withdraw one in the Memory tab. Not settled automatically."}
        top, why = plain[0], ""

    if top["overturned"]:
        return {"route": "review", "cited_ruling": top["id"],
                "note": (f"Ruling {top['id']} would apply, but a reviewer has undone {top['overturned']} of its "
                         "automatic settlements. It needs to be reconfirmed in the Memory tab first.")}
    score = score_of.get(top["id"])
    if score is not None and score < MIN_SCORE:
        return {"route": "review", "cited_ruling": top["id"], "recall_score": score,
                "note": f"Ruling {top['id']} was recalled with low confidence ({score:.2f}); sent to reviewer."}
    return {"route": "memory", "decision": top["decision"], "cited_ruling": top["id"], "recall_score": score,
            "decision_reason": top["reason"],
            "note": f"Settled from ruling {top['id']} ({top['source_file']}): {top['reason']}{why}"}


# ---------------- run a batch ----------------
def run_batch(batch: str, memory_on: bool) -> int:
    cfg = BATCHES[batch]
    packs = engine.load_packs()
    metric = packs[METRIC_KEY]
    run_id = store.x("INSERT INTO runs(batch,institution,department,memory_on,created) VALUES(?,?,?,?,?)",
                     (batch, cfg["institution"], cfg["department"], int(memory_on), time.time()))
    store.audit("system", "run_started", run=run_id, batch=batch, memory_on=memory_on)
    seen: dict[str, str] = {}
    memory_down = False
    for f in sorted(p for p in (DATA / batch).iterdir() if p.suffix.lower() in MIME):
        r = engine.check_proof(f.name, f.read_bytes(), MIME[f.suffix.lower()], METRIC_KEY, metric,
                               *cfg.get("period", PERIOD), seen)
        g = r.gemini
        cls = next((FLAG_CLASS[x] for x in r.flags if x in FLAG_CLASS), None)
        if cls == "missing_date" and g.get("document_type") == "photo":
            cls = "photo_no_date"
        item = {"file": f.name, "sha": r.sha256, "title": g.get("activity_title") or f.stem,
                "engine_verdict": r.verdict, "defect_class": cls, "reason": r.reason,
                "quote": g.get("citation_quote", ""), "page": int(g.get("citation_page") or 1),
                "explanation": (g.get("endorsement_explanation") or "").strip()}
        if item["explanation"] and f.suffix.lower() == ".pdf":   # the judge reads the page, not just one sentence
            item["text"] = "\n".join(engine.pdf_text_pages(f.read_bytes()) or [])
        out = {"route": "clean", "decision": "accept", "decision_reason": "Supports the claim.", "note": ""}
        if r.verdict == "weak":
            own = g.get("beneficiaries") == "own_students_or_staff"
            item["defect_class"] = cls or ("not_for_community" if own else "not_valid_evidence")
            out = {"route": "rule", "decision": "reject", "decision_reason": r.reason, "note": "Decided by a fixed rule."}
        elif r.verdict == "needs_review":
            item["defect_class"] = cls or "low_confidence"
            out = {"route": "review", "note": "Memory is off." if not memory_on else ""}
            if memory_on and memory_down:
                # one failed attempt is enough: do not make every remaining document wait for a timeout
                out = {"route": "review", "note": "Memory could not be reached earlier in this run; sent to reviewer."}
            elif memory_on:
                out = consult(item, cfg["institution"])
                memory_down = bool(out.get("memory_down"))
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
    proven = pending = 0
    ruled_on = {r["id"]: r["source_file"] for r in store.q("SELECT id, source_file FROM rulings")}
    for it in items:
        counts[it["route"]] += 1
        proven += it["decision"] == "accept"
        pending += it["decision"] is None
        it["defect_label"] = defect_label(it["defect_class"]) if it["defect_class"] else ""
        it["defect_basis"] = DEFECTS.get(it["defect_class"], ("", ""))[1] if it["defect_class"] else ""
        tr = t.get(it["file"])
        if tr:
            it["expected_decision"] = tr["expected_decision"]
            it["may_auto_settle"] = tr["may_auto_settle"]
            if it["route"] == "memory":
                checked += 1
                # A re-check may settle a document from the ruling the reviewer made on that very document.
                # That is the reviewer's own decision, so only its correctness is checked.
                own = ruled_on.get(it["cited_ruling"]) == it["file"]
                if it["decision"] != tr["expected_decision"] or (tr["may_auto_settle"] != "yes" and not own):
                    wrong.append(it["file"])
    # each document is offered as proof of one programme, so the claim is the number of documents submitted
    claim = {"claimed": len(items), "proven": proven, "awaiting_ruling": pending,
             "shortfall_now": len(items) - proven, "best_case": proven + pending}
    return {"run": run, "items": items, "counts": counts, "review_load": counts["review"],
            "auto_settled": counts["memory"], "claim": claim,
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
    explained = (it["explanation"] or "").strip()
    # A conflict is another standing ruling, also made on a document with no explanation, that decides the other
    # way. Exception rulings are weighed case by case against each document's own explanation instead.
    conflict = []
    if standing and not explained:
        conflict = store.q(
            "SELECT id FROM rulings WHERE institution=? AND defect_class=? AND active=1 AND standing=1 "
            "AND decision<>? AND source_explanation=''", (it["institution"], it["defect_class"], decision))
    store.x("INSERT INTO rulings(id,institution,department,defect_class,decision,reason,quote,source_file,standing,"
            "created,source_explanation) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (rid, it["institution"], it["department"], it["defect_class"], decision, reason.strip(), it["quote"],
             it["file"], int(standing), time.time(), explained))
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
                                    "reason": reason.strip(), "standing": standing, "source_title": it["title"],
                                    "source_explanation": explained})
        stored = True
        store.x("UPDATE rulings SET in_memory=1 WHERE id=?", (rid,))
    except Exception as e:  # noqa: BLE001
        err = str(e)[:200]
    store.audit("reviewer", "ruling", ruling=rid, file=it["file"], defect=it["defect_class"], decision=decision,
                reason=reason.strip(), standing=standing, exception_ruling=bool(explained),
                retained_in_memory=stored, superseded=[c["id"] for c in conflict] if replace else [],
                conflicts_with=[c["id"] for c in conflict] if not replace else [], memory_error=err)
    return {"ruling": rid, "retained_in_memory": stored, "memory_error": err,
            "conflicts_with": [c["id"] for c in conflict], "replaced": bool(conflict and replace)}


def _remember(institution: str, text: str, doc_id: str, tags: list[str]) -> bool:
    try:
        memory.note(bank_for(institution), text, doc_id, tags)
        return True
    except Exception:  # noqa: BLE001
        return False


def undo(item_id: int) -> None:
    """A reviewer overturns an automatic settlement. The ruling it came from is not applied again until it
    is reconfirmed."""
    it = store.q("SELECT i.*, r.institution FROM items i JOIN runs r ON r.id=i.run_id WHERE i.id=?", (item_id,))
    if not it or it[0]["route"] != "memory":
        raise ValueError("Only an automatically settled item can be undone.")
    it = it[0]
    store.x("UPDATE items SET route='review', decision=NULL, decision_reason=NULL, undone=1, "
            "recall_note=? WHERE id=?",
            (f"Automatic settlement from ruling {it['cited_ruling']} was undone by the reviewer.", item_id))
    store.x("UPDATE rulings SET overturned=overturned+1 WHERE id=?", (it["cited_ruling"],))
    kept = _remember(it["institution"],
                     f"The reviewer overturned an automatic settlement that had applied ruling {it['cited_ruling']} "
                     f"to the document '{it['title']}'. That ruling did not fit this document.",
                     f"overturn-{it['cited_ruling']}-{item_id}", ["ruling_event"])
    store.audit("reviewer", "undo_auto_settle", file=it["file"], ruling=it["cited_ruling"],
                retained_in_memory=kept)


def withdraw(ruling_id: str) -> None:
    r = store.q("SELECT * FROM rulings WHERE id=?", (ruling_id,))
    if not r or not r[0]["active"]:
        raise ValueError("unknown or already withdrawn ruling")
    store.x("UPDATE rulings SET active=0 WHERE id=?", (ruling_id,))
    kept = _remember(r[0]["institution"],
                     f"Reviewer ruling {ruling_id} has been withdrawn by the reviewer and must no longer be applied.",
                     f"withdraw-{ruling_id}", ["ruling_event"])
    store.audit("reviewer", "ruling_withdrawn", ruling=ruling_id, retained_in_memory=kept)


def reconfirm(ruling_id: str) -> None:
    r = store.q("SELECT * FROM rulings WHERE id=?", (ruling_id,))
    if not r or not r[0]["active"]:
        raise ValueError("unknown or withdrawn ruling")
    store.x("UPDATE rulings SET overturned=0 WHERE id=?", (ruling_id,))
    store.audit("reviewer", "ruling_reconfirmed", ruling=ruling_id, overturned_before=r[0]["overturned"])


def reset() -> str:
    """Start a fresh demo: clears local records and points at a NEW memory bank. Old banks are left untouched."""
    for t in ("runs", "items", "rulings", "audit"):
        store.x(f"DELETE FROM {t}")
    store.meta_set("ruling_seq", "0")
    store.meta_set("epoch", time.strftime("%m%d%H%M%S"))
    store.audit("system", "reset", new_epoch=epoch())
    return epoch()
