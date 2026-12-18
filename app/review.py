"""Review flow: check a batch, route every document, apply reviewer rulings, and settle repeats from memory.

Routes
  clean   the document supports the claim; nothing to decide
  rule    rejected by a fixed rule in code (wrong period, not for the community, duplicate)
  review  a person has to decide
  memory  settled automatically from an earlier reviewer ruling, which is cited
"""
from __future__ import annotations

import csv
import json
import os
import re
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
# Where earlier rulings come from when a flagged document is consulted. Only "hindsight" is the product; the
# other two exist so the replay (eval/replay.py) can measure what Hindsight adds over a plain lookup table.
#   hindsight  recall by meaning from Hindsight, then the checks in consult()
#   table      every stored ruling for the same defect class, then the same checks; an explanation cannot be weighed
#   naive      the latest standing ruling for the same defect class, applied with no checks at all
BACKEND = "hindsight"
A = "Riverside College of Science & Engineering (fictional)"

BATCHES = {
    "batch1": {"institution": A, "department": "NSS / Extension Cell", "kind": "synthetic"},
    "batch2": {"institution": A, "department": "Department of Computer Science", "kind": "synthetic"},
    "batch3": {"institution": A, "department": "Department of Mechanical Engineering", "kind": "synthetic"},
    # a different metric (skills programmes for students), to see which rulings carry over
    "batch4": {"institution": A, "department": "Training & Placement Cell", "kind": "synthetic",
               "metric": "NAAC AQAR 5.1.3"},
    # a harder set: same defect, different circumstances; rulings that disagree; repeats in other words
    "hard_a": {"institution": A, "department": "Department of Civil Engineering", "kind": "synthetic"},
    "hard_b": {"institution": A, "department": "Department of Electronics and Communication", "kind": "synthetic"},
    # the same pages as batch 3, as degraded scans (tilted, blurred, speckled, low-quality greyscale)
    "scanned_batch3": {"institution": A, "department": "Mechanical Engineering (scanned copies)",
                       "kind": "synthetic"},
    # documents written in Hindi and Telugu
    "regional_a": {"institution": A, "department": "Language departments, set A", "kind": "synthetic"},
    "regional_b": {"institution": A, "department": "Language departments, set B", "kind": "synthetic"},
    # a different field altogether: a company's supplier onboarding file (see metric_packs/vendor_onboarding.yaml)
    "vendor_a": {"institution": "Deccan Components Pvt Ltd (fictional)", "department": "Procurement, set A",
                 "kind": "synthetic", "metric": "Vendor onboarding V1",
                 "period": (date(2026, 1, 1), date(2026, 12, 31))},
    "vendor_b": {"institution": "Deccan Components Pvt Ltd (fictional)", "department": "Procurement, set B",
                 "kind": "synthetic", "metric": "Vendor onboarding V1",
                 "period": (date(2026, 1, 1), date(2026, 12, 31))},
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
# Defects in a document's form. A ruling on one of these holds whatever metric the document is filed under.
# A ruling on what an activity was, or who it was for, holds only within the metric it was made under.
# Defects that say something is ABSENT from the page. On a scanned page with no text layer the checker can
# miss a faint stamp or date, so a ruling on one of these is never applied to a scan automatically.
ABSENCE_DEFECTS = {"missing_endorsement", "missing_date"}
FORM_DEFECTS = {"missing_endorsement", "missing_date", "photo_no_date", "regional_language"}
SCOPES = ("institution", "department", "document")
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
    "does_not_match_metric": "not_valid_evidence",
    "internal_beneficiaries": "not_for_community",
    "duplicate": "duplicate_evidence",
}

# label shown to the reviewer, and where the defect class comes from
DEFECTS = {
    "missing_endorsement": ("No seal or signature",
                            "Accreditor queries ask for documents 'duly signed by competent authority'."),
    "regional_language": ("Not in English",
                          "Accreditor queries note that documents in a regional language may not be considered."),
    "photo_no_date": ("Photo with no date or caption",
                      "Accreditor queries ask that photographs 'have proper captions and dates'."),
    "missing_date": ("No date on the document",
                     "Evidence must fall inside the assessment period; an undated page cannot be placed."),
    "beneficiaries_unclear": ("Mixed audience: own students and the community",
                              "A published accreditor finding (metric 3.4.3): 'Only extension activities for the "
                              "benefit of community will be considered.' See data/accreditor_findings.csv."),
    "proposal_not_conducted": ("A proposal, not a completed activity",
                               "Only activities that took place can be counted."),
    "citation_unverified": ("Quoted line not found in the document", "Checked in code against the page text."),
    "low_confidence": ("The checker is not confident", "Low-confidence passes are never trusted."),
    "unreadable": ("Could not be read", "Illegible or unreadable evidence is queried by the accreditor."),
    "date_outside_period": ("Dated outside the assessment period",
                            "Accreditor queries turn down evidence dated outside the assessment period."),
    "not_for_community": ("Not an extension or outreach activity",
                          "A published accreditor finding (metric 3.4.3): 'Kindly do no consider events conducted "
                          "for the benefit of own students'. See data/accreditor_findings.csv."),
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


TRANSLATION = re.compile(r"[^.\n]*\bEnglish translation\b[^.\n]*[.:]", re.I)


def language_check(text: str) -> tuple[bool, str]:
    """(written mainly in an Indian script?, the sentence announcing an English translation, if any).
    Decided from the page text in code, by Unicode block, so it does not depend on a model."""
    indic = sum(1 for c in text if "\u0900" <= c <= "\u0d7f")       # Devanagari through Malayalam, with marks
    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    if not indic or indic / (indic + latin) < 0.2:
        return False, ""
    m = TRANSLATION.search(text)
    return True, " ".join(m.group(0).split()) if m else ""


def _clip(text: str, n: int = 320) -> str:
    """Shorten to whole sentences so a note never ends mid-phrase."""
    text = " ".join((text or "").split())
    if len(text) <= n:
        return text
    cut = text[:n]
    return cut[:cut.rfind(".") + 1] if "." in cut else cut + "..."


# ---------------- memory consult ----------------
def consult(item: dict, institution: str, department: str = "", metric: str = METRIC_KEY) -> dict:
    """Decide whether an earlier ruling settles this flagged document. Returns route/decision/citation/note.

    Hindsight decides what is relevant (recall) and, for a document that explains itself, whether an earlier
    exception covers it (reflect). The permission to act stays in the checks below.
    """
    cls = item["defect_class"]
    explanation = (item.get("explanation") or "").strip()
    if BACKEND == "naive":
        return _naive_lookup(cls, institution)
    query = (f"Flagged evidence document. Defect: {defect_label(cls)}. {item['reason']} "
             f"Document: {item['title']}." + (f" The document says: {explanation}" if explanation else ""))
    try:
        if BACKEND == "table":   # no recall: every ruling on this defect class, newest first
            recalled = [{"ruling_id": r["id"], "score": None} for r in store.q(
                "SELECT id FROM rulings WHERE institution=? AND defect_class=? AND active=1 ORDER BY created DESC",
                (institution, cls))]
        else:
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
    same = [r for r in rulings if r["defect_class"] == cls and r["standing"]
            and (r["scope"] != "department" or r["department"] == department)
            and (cls in FORM_DEFECTS or not r["metric"] or r["metric"] == metric)]
    if not same:
        return {"route": "review",
                "note": f"Recalled {len(ids)} earlier ruling(s), none is a standing rule for this defect."}
    same.sort(key=lambda r: ids.index(r["id"]))
    if item.get("scanned") and cls in ABSENCE_DEFECTS:
        return {"route": "review", "cited_ruling": same[0]["id"],
                "note": (f"Ruling {same[0]['id']} would apply, but this is a scanned page with no readable text "
                         f"layer, so the checker may simply have missed it ({defect_label(cls).lower()}). "
                         "A person should look.")}
    plain = [r for r in same if not r["source_explanation"]]        # ruled on documents that gave no explanation
    exceptions = [r for r in same if r["source_explanation"]]      # ruled on documents that explained themselves

    if explanation:
        # A document that explains itself is never settled by a ruling made on one that did not.
        looks_like = (plain or same)[0]["id"]
        if not exceptions:
            return {"route": "review", "cited_ruling": looks_like,
                    "note": (f"Looks like ruling {looks_like}, but this document explains itself: "
                             f"\"{explanation[:160]}\". No ruling covers that explanation yet.")}
        if BACKEND == "table":
            return {"route": "review", "cited_ruling": exceptions[0]["id"],
                    "note": "A lookup table cannot weigh what this document says about its own defect."}
        try:
            j = memory.judge_exception(bank_for(institution), defect_label(cls), item["title"], explanation,
                                       exceptions, item.get("text", ""))
        except Exception as e:  # noqa: BLE001
            return {"route": "review", "note": f"Memory could not weigh the explanation ({str(e)[:80]})."}
        j = {"applies": j["covered"], "ruling_id": j["ruling_id"], "confidence": j["confidence"],
             "why": j["why"], "differences": ""}
        top = next((r for r in exceptions if r["id"] == j["ruling_id"]), None)
        if top is None or not j["applies"] or j["confidence"] != "high":
            return {"route": "review", "cited_ruling": exceptions[0]["id"], "judgement": j,
                    "note": (f"This document explains itself: \"{explanation[:140]}\". Compared with ruling "
                             f"{exceptions[0]['id']}: {_clip(j['why'])} Not settled automatically.")}
        return _settle(top, score_of, institution, department, cls, query, f" Why it applies: {_clip(j['why'])}", j)
    else:
        if not plain:
            return {"route": "review", "cited_ruling": same[0]["id"],
                    "note": (f"Ruling {same[0]['id']} was made on a document that explained itself. This one "
                             "gives no explanation, so it is not covered.")}
        if BACKEND == "hindsight":
            # Hindsight weighs whether the reviewer's reason fits this document, and picks between rulings that
            # disagree because their circumstances differed. Only a confident fit is settled.
            try:
                j = memory.judge_applicability(bank_for(institution), defect_label(cls), item["title"],
                                               item.get("text") or f"{item['title']}. {item['reason']}", plain)
            except Exception as e:  # noqa: BLE001
                return {"route": "review", "note": f"Memory could not weigh this document ({str(e)[:80]})."}
            top = next((r for r in plain if r["id"] == j["ruling_id"]), None)
            if top is None or not j["applies"] or j["confidence"] != "high":
                return {"route": "review", "cited_ruling": plain[0]["id"], "judgement": j,
                        "note": (f"Compared with {len(plain)} earlier ruling(s) on this defect, none clearly fits "
                                 f"this document: {_clip(j['why'])}"
                                 + (f" What is different: {_clip(j['differences'], 200)}" if j["differences"] else ""))}
            return _settle(top, score_of, institution, department, cls, query,
                           f" Why it applies: {_clip(j['why'])}", j)
        every = [r for r in store.q(
            "SELECT id, decision, scope, department, metric FROM rulings WHERE institution=? AND defect_class=? "
            "AND active=1 AND standing=1 AND source_explanation='' ORDER BY created", (institution, cls))
            if (r["scope"] != "department" or r["department"] == department)
            and (cls in FORM_DEFECTS or not r["metric"] or r["metric"] == metric)]
        if len({r["decision"] for r in every}) > 1:
            return {"route": "review", "cited_ruling": plain[0]["id"],
                    "note": "Earlier rulings on this defect disagree (" + ", ".join(r["id"] for r in every)
                            + "). Withdraw one in the Memory tab. Not settled automatically."}
        return _settle(plain[0], score_of, institution, department, cls, query, "", None)


def _settle(top: dict, score_of: dict, institution: str, department: str, cls: str, query: str, why: str,
            judgement: dict | None) -> dict:
    """The last checks before a ruling settles a document, then the settlement itself."""
    if top["overturned"]:
        return {"route": "review", "cited_ruling": top["id"],
                "note": (f"Ruling {top['id']} would apply, but a reviewer has undone {top['overturned']} of its "
                         "automatic settlements. It needs to be reconfirmed in the Memory tab first.")}
    score = score_of.get(top["id"])
    if score is not None and score < MIN_SCORE:
        return {"route": "review", "cited_ruling": top["id"], "recall_score": score,
                "note": f"Ruling {top['id']} was recalled with low confidence ({score:.2f}); sent to reviewer."}
    bank = bank_for(institution)
    # Standing instructions are matched here, on the department and the defect, not by asking a model: when a
    # model was asked, an instruction about one department also blocked a different department.
    for d in store.q("SELECT * FROM directives WHERE institution=? AND active=1 ORDER BY id", (institution,)):
        if ((not d["department"] or d["department"].lower() in department.lower())
                and (not d["defect_class"] or d["defect_class"] == cls)):
            return {"route": "review", "cited_ruling": top["id"],
                    "note": (f"Ruling {top['id']} would apply, but the standing instruction \"{d['name']}\" says "
                             f"this must go to a person: {_clip(d['content'], 200)}")}
    belief = None
    try:
        if BACKEND == "hindsight":
            belief = memory.belief_behind(bank, query, top["id"])
    except Exception:  # noqa: BLE001  the evidence trail is extra; the settlement does not depend on it
        belief = None
    return {"route": "memory", "decision": top["decision"], "cited_ruling": top["id"], "recall_score": score,
            "decision_reason": top["reason"], "belief": belief, "judgement": judgement,
            "note": f"Settled from ruling {top['id']} ({top['source_file']}): {top['reason']}{why}"}


def _naive_lookup(cls: str, institution: str) -> dict:
    """Baseline only: reuse the latest standing ruling on the same defect class, whatever the document says."""
    rows = store.q("SELECT * FROM rulings WHERE institution=? AND defect_class=? AND standing=1 AND active=1 "
                   "ORDER BY created DESC LIMIT 1", (institution, cls))
    if not rows:
        return {"route": "review", "note": "No earlier ruling on this defect."}
    r = rows[0]
    return {"route": "memory", "decision": r["decision"], "cited_ruling": r["id"], "recall_score": None,
            "decision_reason": r["reason"], "note": f"Lookup: latest ruling on this defect is {r['id']}."}


def read_document(name: str, data: bytes, suffix: str, metric_key: str, metric: dict, period: tuple,
                  seen: dict[str, str]) -> tuple[dict, dict]:
    """Check one document. Returns (item, out) where out['route'] is clean, rule, or review. Memory is not
    consulted here; a 'review' result is what a person would see with memory off."""
    r = engine.check_proof(name, data, MIME[suffix], metric_key, metric, *period, seen)
    g = r.gemini
    cls = next((FLAG_CLASS[x] for x in r.flags if x in FLAG_CLASS), None)
    if cls == "missing_date" and g.get("document_type") == "photo":
        cls = "photo_no_date"
    item = {"file": name, "sha": r.sha256, "title": g.get("activity_title") or Path(name).stem,
            "engine_verdict": r.verdict, "defect_class": cls, "reason": r.reason,
            "quote": g.get("citation_quote", ""), "page": int(g.get("citation_page") or 1),
            "explanation": (g.get("endorsement_explanation") or "").strip()}
    page_text = "\n".join(engine.pdf_text_pages(data) or []) if suffix == ".pdf" else ""
    regional, translation = language_check(page_text)
    if regional and r.verdict != "weak":
        # otherwise acceptable evidence, but not in English: a person decides, and the ruling is remembered
        r.verdict, cls = "needs_review", "regional_language"
        item.update(defect_class=cls, explanation=translation,
                    reason="This document is not in English. Regional-language documents may not be considered.")
    item["text"] = page_text   # the judge reads the page, not just one sentence
    # a text document that arrived as an image or an image-only PDF; photographs are a different case
    item["scanned"] = len(page_text.strip()) < 40 and g.get("document_type") != "photo"
    # A photograph the checker cannot place is not rejected on the model's say-so. Unless a fixed rule decided it
    # (own students, outside the period, a duplicate), it goes to a person as a photo with no date or caption,
    # which is what accreditor queries ask about. Before this, six real outreach photos were rejected outright.
    decided_by_rule = (any(x in r.flags for x in ("internal_beneficiaries", "out_of_period", "duplicate"))
                       or (bool(metric.get("beneficiary_rule")) and g.get("beneficiaries") == "own_students_or_staff"))
    # A picture that shows no activity at all (a logo, a poster, a signboard) is not an undated photo: the photo
    # ruling must not settle it. The checker says so itself, with high confidence, when it does not match the metric.
    not_evidence = g.get("matches_metric") is False and g.get("confidence") == "high"
    if g.get("document_type") == "photo" and not decided_by_rule and not regional and not_evidence:
        if r.verdict == "needs_review" and cls in (None, "low_confidence"):
            cls = "not_valid_evidence"
            item.update(defect_class=cls, reason="This picture shows no activity that supports the metric. "
                                                 + (r.reason or ""))
    elif g.get("document_type") == "photo" and not decided_by_rule and not regional:
        if r.verdict == "weak" or (r.verdict == "needs_review" and cls in (None, "low_confidence")):
            r.verdict, cls = "needs_review", "photo_no_date"
            item.update(defect_class=cls, reason="A photograph with no date, caption or context that places it. "
                                                 + (r.reason or ""))
    out = {"route": "clean", "decision": "accept", "decision_reason": "Supports the claim.", "note": ""}
    if r.verdict == "weak":
        own = bool(metric.get("beneficiary_rule")) and g.get("beneficiaries") == "own_students_or_staff"
        item["defect_class"] = cls or ("not_for_community" if own else "not_valid_evidence")
        out = {"route": "rule", "decision": "reject", "decision_reason": r.reason, "note": "Decided by a fixed rule."}
    elif r.verdict == "needs_review":
        item["defect_class"] = cls or "low_confidence"
        out = {"route": "review", "note": ""}
    return item, out


# ---------------- run a batch ----------------
def run_batch(batch: str, memory_on: bool) -> int:
    cfg = BATCHES[batch]
    packs = engine.load_packs()
    metric_key = cfg.get("metric", METRIC_KEY)
    metric = packs[metric_key]
    run_id = store.x("INSERT INTO runs(batch,institution,department,memory_on,created) VALUES(?,?,?,?,?)",
                     (batch, cfg["institution"], cfg["department"], int(memory_on), time.time()))
    store.audit("system", "run_started", run=run_id, batch=batch, memory_on=memory_on)
    seen: dict[str, str] = {}
    memory_down = False
    if memory_on and BACKEND == "hindsight" and memory.configured() and unstored(cfg["institution"]):
        retry_unstored(cfg["institution"])   # rulings that missed Hindsight earlier get another chance first
    for f in sorted(p for p in (DATA / batch).iterdir() if p.suffix.lower() in MIME):
        item, out = read_document(f.name, f.read_bytes(), f.suffix.lower(), metric_key, metric,
                                  cfg.get("period", PERIOD), seen)
        if out["route"] == "review":
            out["note"] = "Memory is off." if not memory_on else ""
            if memory_on and memory_down:
                # one failed attempt is enough: do not make every remaining document wait for a timeout
                out = {"route": "review", "note": "Memory could not be reached earlier in this run; sent to reviewer."}
            elif memory_on:
                out = consult(item, cfg["institution"], cfg["department"], metric_key)
                memory_down = bool(out.get("memory_down"))
        store.x("INSERT INTO items(run_id,file,sha,title,engine_verdict,defect_class,reason,quote,page,explanation,"
                "route,decision,decision_reason,cited_ruling,recall_score,recall_note,belief,judgement,page_text) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, item["file"], item["sha"], item["title"], item["engine_verdict"], item["defect_class"],
                 item["reason"], item["quote"], item["page"], item["explanation"], out["route"],
                 out.get("decision"), out.get("decision_reason"), out.get("cited_ruling"),
                 out.get("recall_score"), out.get("note", ""),
                 json.dumps(out["belief"]) if out.get("belief") else "",
                 json.dumps(out["judgement"]) if out.get("judgement") else "",
                 " ".join((item.get("text") or "").split())[:1500]))
        if out["route"] == "memory":
            store.audit("agent", "auto_settled", run=run_id, file=item["file"], decision=out["decision"],
                        ruling=out["cited_ruling"], score=out.get("recall_score"))
            if BACKEND != "hindsight":
                continue
            try:   # memory also learns that the ruling was used, and on whose document
                memory.retain_application(bank_for(cfg["institution"]), out["cited_ruling"], item["title"],
                                          cfg["department"], out["decision"], defect_label(item["defect_class"]),
                                          f"{run_id}-{item['sha'][:8]}")
            except Exception:  # noqa: BLE001
                pass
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
        it["belief"] = json.loads(it["belief"]) if it.get("belief") else None
        it["judgement"] = json.loads(it["judgement"]) if it.get("judgement") else None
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
            "has_answer_sheet": bool(t), "metric": BATCHES[run["batch"]].get("metric", METRIC_KEY),
            "kind": BATCHES[run["batch"]]["kind"]}


# ---------------- reviewer actions ----------------
def rule_on(item_id: int, decision: str, reason: str, standing: bool, replace: bool = False,
            scope: str | None = None) -> dict:
    """`scope` says how far the ruling reaches: the whole institution, this department, or this document only.
    `standing` is kept for callers that only say yes or no."""
    if decision not in ("accept", "reject", "escalate"):
        raise ValueError("decision must be accept, reject or escalate")
    if not reason.strip():
        raise ValueError("A reason is required before a ruling is saved.")
    it = store.q("SELECT i.*, r.institution, r.department, r.batch FROM items i JOIN runs r ON r.id=i.run_id "
                 "WHERE i.id=?", (item_id,))
    if not it:
        raise ValueError("unknown item")
    it = it[0]
    scope = scope or ("institution" if standing else "document")
    if scope not in SCOPES:
        raise ValueError("scope must be institution, department or document")
    if decision == "escalate":
        scope = "document"
    standing = scope != "document"
    metric_key = BATCHES.get(it["batch"], {}).get("metric", METRIC_KEY)
    rid = store.next_ruling_id()
    explained = (it["explanation"] or "").strip()
    # A conflict is another standing ruling, also made on a document with no explanation, that decides the other
    # way. Exception rulings are weighed case by case against each document's own explanation instead.
    conflict = []
    if standing and not explained:
        conflict = store.q(
            "SELECT id, scope, department, metric FROM rulings WHERE institution=? AND defect_class=? AND active=1 "
            "AND standing=1 AND decision<>? AND source_explanation=''",
            (it["institution"], it["defect_class"], decision))
        # two department rulings for different departments, or content rulings under different metrics, can differ
        conflict = [c for c in conflict
                    if not (scope == "department" and c["scope"] == "department"
                            and c["department"] != it["department"])
                    and (it["defect_class"] in FORM_DEFECTS or not c["metric"] or c["metric"] == metric_key)]
    # A ruling keeps the facts of the document it was made on, not only the reason: whether a later document is
    # "the same situation" can turn on those facts (110 residents took part then; 4 walked in now).
    facts = (it.get("page_text") or "")[:900]
    store.x("INSERT INTO rulings(id,institution,department,defect_class,decision,reason,quote,source_file,standing,"
            "created,source_explanation,scope,metric,source_text) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, it["institution"], it["department"], it["defect_class"], decision, reason.strip(), it["quote"],
             it["file"], int(standing), time.time(), explained, scope, metric_key, facts))
    if conflict and replace:
        for c in conflict:
            store.x("UPDATE rulings SET active=0, superseded_by=? WHERE id=?", (rid, c["id"]))
    store.x("UPDATE items SET route='review', decision=?, decision_reason=?, cited_ruling=? WHERE id=?",
            (decision, reason.strip(), rid, item_id))
    stored, err = False, ""
    try:
        if BACKEND != "hindsight":
            raise RuntimeError("baseline run: rulings are kept locally only")
        bank = bank_for(it["institution"])
        memory.ensure_bank(bank, it["institution"])
        memory.retain_ruling(bank, {"id": rid, "institution": it["institution"], "department": it["department"],
                                    "defect_class": it["defect_class"],
                                    "defect_label": defect_label(it["defect_class"]), "decision": decision,
                                    "reason": reason.strip(), "standing": standing, "source_title": it["title"],
                                    "source_explanation": explained, "scope": scope, "metric": metric_key,
                                    "source_text": facts})
        stored = True
        store.x("UPDATE rulings SET in_memory=1 WHERE id=?", (rid,))
    except Exception as e:  # noqa: BLE001
        err = str(e)[:200]
    store.audit("reviewer", "ruling", ruling=rid, file=it["file"], defect=it["defect_class"], decision=decision,
                reason=reason.strip(), scope=scope, metric=metric_key, exception_ruling=bool(explained),
                retained_in_memory=stored, superseded=[c["id"] for c in conflict] if replace else [],
                conflicts_with=[c["id"] for c in conflict] if not replace else [], memory_error=err)
    return {"ruling": rid, "retained_in_memory": stored, "memory_error": err,
            "conflicts_with": [c["id"] for c in conflict], "replaced": bool(conflict and replace)}


def unstored(institution: str | None = None) -> list[dict]:
    """Rulings saved locally that never reached Hindsight (network error, credits, a bad key)."""
    sql = "SELECT * FROM rulings WHERE active=1 AND in_memory=0"
    return store.q(sql + (" AND institution=?" if institution else "") + " ORDER BY created",
                   (institution,) if institution else ())


def retry_unstored(institution: str | None = None) -> dict:
    """Try again to store every ruling that is not in Hindsight. Returns what was stored and what still failed."""
    done, failed = [], []
    for r in unstored(institution):
        it = store.q("SELECT title FROM items WHERE cited_ruling=? ORDER BY id LIMIT 1", (r["id"],))
        try:
            bank = bank_for(r["institution"])
            memory.ensure_bank(bank, r["institution"])
            memory.retain_ruling(bank, {**r, "defect_label": defect_label(r["defect_class"]),
                                        "standing": bool(r["standing"]),
                                        "source_title": it[0]["title"] if it else r["source_file"]})
            store.x("UPDATE rulings SET in_memory=1 WHERE id=?", (r["id"],))
            done.append(r["id"])
        except Exception as e:  # noqa: BLE001
            failed.append({"ruling": r["id"], "error": str(e)[:160]})
            break   # one failure is enough to know memory is still out of reach
    store.audit("system", "retry_unstored", stored=done, failed=[f["ruling"] for f in failed])
    return {"stored": done, "failed": failed, "remaining": len(unstored(institution))}


def _remember(institution: str, text: str, doc_id: str, tags: list[str]) -> bool:
    try:
        memory.note(bank_for(institution), text, doc_id, tags)
        return True
    except Exception:  # noqa: BLE001
        return False


def undo(item_id: int, reason: str = "") -> None:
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
    why = reason.strip() or "That ruling did not fit this document."
    kept = _remember(it["institution"],
                     f"Mistake: the system applied ruling {it['cited_ruling']} automatically to the document "
                     f"'{it['title']}' (defect: {defect_label(it['defect_class'])}) and the reviewer overturned it. "
                     f"Reviewer's reason: {why} Do not apply ruling {it['cited_ruling']} to documents like this one.",
                     f"overturn-{it['cited_ruling']}-{item_id}", ["ruling_event", "mistake"])
    store.audit("reviewer", "undo_auto_settle", file=it["file"], ruling=it["cited_ruling"], reason=why,
                retained_in_memory=kept)


def withdraw(ruling_id: str, reason: str = "") -> dict:
    """Withdraw a ruling. Locally it stops being applied at once. In memory, every fact Hindsight extracted from
    it is invalidated with the reason, so it drops out of recall and the beliefs built on it are recomputed."""
    r = store.q("SELECT * FROM rulings WHERE id=?", (ruling_id,))
    if not r or not r[0]["active"]:
        raise ValueError("unknown or already withdrawn ruling")
    why = reason.strip() or "Withdrawn by the reviewer."
    store.x("UPDATE rulings SET active=0 WHERE id=?", (ruling_id,))
    forgotten, err = 0, ""
    try:
        forgotten = memory.invalidate_ruling(bank_for(r[0]["institution"]), ruling_id, why)
    except Exception as e:  # noqa: BLE001
        err = str(e)[:160]
    kept = _remember(r[0]["institution"],
                     f"Reviewer ruling {ruling_id} has been withdrawn by the reviewer and must no longer be applied. "
                     f"Reason: {why}", f"withdraw-{ruling_id}", ["ruling_event"])
    store.audit("reviewer", "ruling_withdrawn", ruling=ruling_id, reason=why, facts_invalidated_in_memory=forgotten,
                retained_in_memory=kept, memory_error=err)
    return {"facts_invalidated": forgotten, "memory_error": err}


# ---------------- the front page ----------------
def overview() -> dict:
    """One view of what has been learned: totals, the load with and without memory, and recent settlements."""
    latest: dict[tuple, dict] = {}
    for r in store.q("SELECT * FROM runs ORDER BY id"):
        latest[(r["batch"], r["memory_on"])] = r
    settled = wrong = checked = 0
    pairs = []
    for (batch, on), r in latest.items():
        if not on:
            continue
        s = summary(r["id"])
        settled += s["auto_settled"]
        wrong += s["wrong_settles"]
        checked += s["auto_settles_checked"]
        off = latest.get((batch, 0))
        if off:
            pairs.append({"batch": batch, "department": r["department"],
                          "without_memory": summary(off["id"])["review_load"], "with_memory": s["review_load"]})
    recent = store.q(
        "SELECT i.title, i.file, i.decision, i.cited_ruling, i.belief, r.department, g.reason, g.source_file "
        "FROM items i JOIN runs r ON r.id=i.run_id JOIN rulings g ON g.id=i.cited_ruling "
        "WHERE i.route='memory' ORDER BY i.id DESC LIMIT 5")
    for x in recent:
        x["belief"] = json.loads(x["belief"]) if x["belief"] else None
    return {"standing_rulings": store.q("SELECT COUNT(*) n FROM rulings WHERE active=1 AND standing=1")[0]["n"],
            "settled_from_memory": settled, "wrong_settlements": wrong, "settlements_checked": checked,
            "pairs": pairs, "recent": recent, "runs": len(latest)}


def apply_recorded_rulings(run_id: int) -> list[dict]:
    """For the guided run: apply the reviewer rulings recorded for this batch (rulings.csv), as a person would."""
    run = store.q("SELECT * FROM runs WHERE id=?", (run_id,))
    if not run:
        raise ValueError("unknown run")
    p = DATA / run[0]["batch"] / "rulings.csv"
    if not p.exists():
        return []
    by_file = {i["file"]: i for i in store.q("SELECT * FROM items WHERE run_id=?", (run_id,))}
    out = []
    with open(p, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            it = by_file.get(r["file"])
            if not it or it["route"] != "review" or it["decision"]:
                continue
            res = rule_on(it["id"], r["decision"], r["reason"], r["standing"] == "yes")
            out.append({"ruling": res["ruling"], "file": r["file"], "decision": r["decision"], "reason": r["reason"],
                        "retained_in_memory": res["retained_in_memory"], "memory_error": res["memory_error"]})
    return out


# ---------------- the rulebook Hindsight writes, checked against the record ----------------
def rulebook_page(institution: str) -> dict:
    """Hindsight's own page of the rules, with the versions seen so far and a check against the record: which
    standing rulings the page fails to mention. The page is memory's account; the record is the authority."""
    bank = bank_for(institution)
    memory.ensure_bank(bank, institution)
    page = memory.mental_model(bank)
    last = store.q("SELECT content FROM rulebook_versions WHERE institution=? ORDER BY id DESC LIMIT 1", (institution,))
    if page["content"] and (not last or last[0]["content"] != page["content"]):
        store.x("INSERT INTO rulebook_versions(institution,content,seen_at) VALUES(?,?,?)",
                (institution, page["content"], time.time()))
    versions = store.q("SELECT content, seen_at FROM rulebook_versions WHERE institution=? ORDER BY id DESC",
                       (institution,))
    standing = store.q("SELECT id FROM rulings WHERE institution=? AND active=1 AND standing=1 ORDER BY created",
                       (institution,))
    withdrawn = store.q("SELECT id FROM rulings WHERE institution=? AND active=0 ORDER BY created", (institution,))
    text = page["content"]
    return {**page, "bank": bank, "versions": versions,
            "missing": [r["id"] for r in standing if text and r["id"] not in text],
            "stale": [r["id"] for r in withdrawn if r["id"] in text], "standing_count": len(standing)}


def topic_page(institution: str, model_id: str, refresh: bool = False) -> dict:
    if model_id not in memory.TOPICS:
        raise ValueError("unknown page")
    bank = bank_for(institution)
    memory.ensure_bank(bank, institution)
    page = memory.topic_page(bank, model_id, refresh)
    ids = set(memory.RULING_ID.findall(page["content"]))
    known = {r["id"] for r in store.q("SELECT id FROM rulings WHERE institution=?", (institution,))}
    return {**page, "unknown_ids": sorted(ids - known)}   # ruling ids the page cites that the record does not have


# ---------------- look back: what a new ruling would have changed ----------------
def _latest_items(institution: str) -> list[dict]:
    """Every document in the latest check of each batch for this institution, oldest first."""
    return store.q(
        "SELECT i.*, r.department, r.batch, r.created AS run_created FROM items i JOIN runs r ON r.id=i.run_id "
        "WHERE r.institution=? AND r.id IN (SELECT MAX(id) FROM runs WHERE institution=? GROUP BY batch) "
        "ORDER BY r.created, i.id", (institution, institution))


def lookback(ruling_id: str) -> dict:
    """Earlier documents with the same defect that this ruling bears on: ones still waiting for a person, and ones
    already decided the other way. Nothing is changed here; the reviewer decides what to reopen."""
    r = store.q("SELECT * FROM rulings WHERE id=?", (ruling_id,))
    if not r:
        raise ValueError("unknown ruling")
    r = r[0]
    waiting, other_way = [], []
    for it in _latest_items(r["institution"]):
        if it["defect_class"] != r["defect_class"] or it["file"] == r["source_file"] or it["undone"]:
            continue
        if it["run_created"] >= r["created"]:   # only documents checked before the ruling was made
            continue
        # a ruling made on a document that gave no explanation does not bear on one that explains itself, and
        # an exception ruling bears only on documents that explain themselves
        if bool((it["explanation"] or "").strip()) != bool((r["source_explanation"] or "").strip()):
            continue
        if r["scope"] == "department" and it["department"] != r["department"]:
            continue
        if r["defect_class"] not in FORM_DEFECTS and r["metric"] and \
                BATCHES.get(it["batch"], {}).get("metric", METRIC_KEY) != r["metric"]:
            continue
        row = {"item_id": it["id"], "file": it["file"], "title": it["title"], "department": it["department"],
               "route": it["route"], "decision": it["decision"], "cited_ruling": it["cited_ruling"],
               "explanation": it["explanation"]}
        if it["route"] == "review" and not it["decision"]:
            waiting.append(row)
        elif it["decision"] and it["decision"] != r["decision"] and it["cited_ruling"] != ruling_id:
            other_way.append(row)
    return {"ruling": {k: r[k] for k in ("id", "decision", "reason", "defect_class", "scope", "department")},
            "defect_label": defect_label(r["defect_class"]), "waiting": waiting, "decided_other_way": other_way}


def reopen(item_id: int, ruling_id: str) -> None:
    """Send an earlier decision back to the reviewer because a later ruling bears on it."""
    it = store.q("SELECT * FROM items WHERE id=?", (item_id,))
    if not it or not it[0]["decision"]:
        raise ValueError("Only a decided document can be reopened.")
    store.x("UPDATE items SET route='review', decision=NULL, decision_reason=NULL, recall_note=? WHERE id=?",
            (f"Reopened after ruling {ruling_id}, which decides this defect the other way. It was "
             f"{it[0]['decision']}ed{' under ' + it[0]['cited_ruling'] if it[0]['cited_ruling'] else ''}.", item_id))
    store.audit("reviewer", "reopened", file=it[0]["file"], because_of=ruling_id, was=it[0]["decision"],
                was_under=it[0]["cited_ruling"])


def department_patterns(institution: str) -> list[dict]:
    """Which departments keep submitting which defects, counted from the record (latest check of each batch)."""
    latest = {}
    for r in store.q("SELECT id, batch, department FROM runs WHERE institution=? ORDER BY id", (institution,)):
        latest[r["batch"]] = r
    rows: dict[tuple, dict] = {}
    for r in latest.values():
        for x in store.q("SELECT defect_class, route FROM items WHERE run_id=? AND defect_class IS NOT NULL "
                         "AND route IN ('review','memory')", (r["id"],)):
            k = (r["department"], x["defect_class"])
            row = rows.setdefault(k, {"department": r["department"], "defect": defect_label(x["defect_class"]),
                                      "documents": 0, "settled_from_memory": 0})
            row["documents"] += 1
            row["settled_from_memory"] += x["route"] == "memory"
    return sorted(rows.values(), key=lambda r: (-r["documents"], r["department"]))


# ---------------- standing instructions (directives) ----------------
def directives(institution: str | None = None) -> list[dict]:
    if institution:
        return store.q("SELECT * FROM directives WHERE institution=? AND active=1 ORDER BY id", (institution,))
    return store.q("SELECT * FROM directives WHERE active=1 ORDER BY id")


def add_directive(institution: str, name: str, content: str, department: str = "", defect_class: str = "") -> dict:
    """An instruction that documents from a department, or with a defect, always go to a person. It is matched in
    code, and also stored in Hindsight as a directive so memory's own account of the rules includes it."""
    if not name.strip() or not content.strip():
        raise ValueError("A standing instruction needs a short name and the instruction itself.")
    if not department.strip() and not defect_class.strip():
        raise ValueError("Say which department or which defect the instruction covers.")
    if defect_class and defect_class not in DEFECTS:
        raise ValueError("unknown defect")
    bank = bank_for(institution)
    memory.ensure_bank(bank, institution)
    try:
        hid = memory.add_directive(bank, name.strip(), content.strip())
    except Exception:  # noqa: BLE001  it is enforced locally either way
        hid = ""
    did = store.x("INSERT INTO directives(institution,name,content,hindsight_id,created,department,defect_class) "
                  "VALUES(?,?,?,?,?,?,?)", (institution, name.strip(), content.strip(), hid, time.time(),
                                           department.strip(), defect_class.strip()))
    store.audit("reviewer", "instruction_added", name=name.strip(), instruction=content.strip(), in_memory=bool(hid))
    return {"id": did, "hindsight_id": hid}


def remove_directive(directive_id: int) -> None:
    d = store.q("SELECT * FROM directives WHERE id=? AND active=1", (directive_id,))
    if not d:
        raise ValueError("unknown instruction")
    try:
        if d[0]["hindsight_id"]:
            memory.remove_directive(bank_for(d[0]["institution"]), d[0]["hindsight_id"])
    except Exception:  # noqa: BLE001  it is switched off locally either way, which is what stops it being used
        pass
    store.x("UPDATE directives SET active=0 WHERE id=?", (directive_id,))
    store.audit("reviewer", "instruction_removed", name=d[0]["name"])


def reconfirm(ruling_id: str) -> None:
    r = store.q("SELECT * FROM rulings WHERE id=?", (ruling_id,))
    if not r or not r[0]["active"]:
        raise ValueError("unknown or withdrawn ruling")
    store.x("UPDATE rulings SET overturned=0 WHERE id=?", (ruling_id,))
    store.audit("reviewer", "ruling_reconfirmed", ruling=ruling_id, overturned_before=r[0]["overturned"])


def reset() -> str:
    """Start a fresh demo: clears local records and points at a NEW memory bank. Old banks are left untouched."""
    for t in ("runs", "items", "rulings", "audit", "directives", "rulebook_versions"):
        store.x(f"DELETE FROM {t}")
    store.meta_set("ruling_seq", "0")
    store.meta_set("epoch", time.strftime("%m%d%H%M%S"))
    store.audit("system", "reset", new_epoch=epoch())
    return epoch()


# ---------------- department pre-check ----------------
UPLOADS = Path(__file__).parent / "uploads"
MAX_UPLOAD = 8 * 1024 * 1024


def institutions() -> list[str]:
    known = [r["institution"] for r in store.q("SELECT DISTINCT institution FROM rulings WHERE active=1")]
    return sorted(set(known) | {A})


def precheck(name: str, data: bytes, institution: str, department: str, metric_key: str) -> dict:
    """A department checks its own document before submitting it. Nothing is decided and nothing is added to
    memory: the answer says what the reviewer has already ruled for documents like this one."""
    suffix = Path(name).suffix.lower()
    if suffix not in MIME:
        raise ValueError("Upload a PDF, JPG or PNG.")
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > MAX_UPLOAD:
        raise ValueError("The file is larger than 8 MB.")
    packs = engine.load_packs()
    if metric_key not in packs:
        raise ValueError("unknown metric")
    item, out = read_document(Path(name).name, data, suffix, metric_key, packs[metric_key], WIDE, {})
    if out["route"] == "review":
        out = consult(item, institution, department, metric_key)
    ruling = None
    if out.get("cited_ruling"):
        r = store.q("SELECT * FROM rulings WHERE id=?", (out["cited_ruling"],))
        ruling = r[0] if r else None
    label = defect_label(item["defect_class"]) if item["defect_class"] else ""
    if out["route"] == "clean":
        outcome, headline = "ready", "Ready to submit. No defect found."
    elif out["route"] == "rule":
        outcome, headline = "will_be_rejected", f"This will be rejected: {label.lower()}."
    elif out["route"] == "memory" and out["decision"] == "reject":
        outcome, headline = "will_be_returned", f"This will be returned: {label.lower()}."
    elif out["route"] == "memory":
        outcome, headline = "will_be_accepted", f"This will be accepted. The reviewer has already ruled on: {label.lower()}."
    else:
        outcome, headline = "reviewer_will_look", f"A reviewer will need to look at this: {label.lower()}."
    UPLOADS.mkdir(exist_ok=True)
    stored = f"{item['sha'][:16]}{suffix}"
    (UPLOADS / stored).write_bytes(data)
    store.audit("department", "precheck", file=item["file"], department=department, outcome=outcome,
                defect=item["defect_class"] or "", ruling=out.get("cited_ruling") or "")
    return {"outcome": outcome, "headline": headline, "file": item["file"], "title": item["title"],
            "defect_class": item["defect_class"], "defect_label": label, "checker_reason": item["reason"],
            "quote": item["quote"], "note": out.get("note", ""), "metric": metric_key, "stored": stored,
            "ruling": ({"id": ruling["id"], "decision": ruling["decision"], "reason": ruling["reason"],
                        "ruled_on": ruling["source_file"], "department": ruling["department"],
                        "date": time.strftime("%d %B %Y", time.localtime(ruling["created"]))} if ruling else None)}


# ---------------- what a ruling would change, before it is saved ----------------
def preview_ruling(item_id: int, decision: str, scope: str) -> dict:
    """Show the reviewer what making this a standing rule would touch: documents still waiting that it would
    settle, decisions already made the other way, and standing rulings it would contradict."""
    it = store.q("SELECT i.*, r.institution, r.department, r.batch FROM items i JOIN runs r ON r.id=i.run_id "
                 "WHERE i.id=?", (item_id,))
    if not it:
        raise ValueError("unknown item")
    it = it[0]
    if decision not in ("accept", "reject") or scope not in ("institution", "department"):
        return {"applies": False, "would_settle": [], "already_decided_otherwise": [], "conflicting_rulings": []}
    cls, explained = it["defect_class"], bool((it["explanation"] or "").strip())
    metric_key = BATCHES.get(it["batch"], {}).get("metric", METRIC_KEY)
    latest = {}   # the most recent check of each batch at this institution
    for r in store.q("SELECT id, batch, department FROM runs WHERE institution=? ORDER BY id", (it["institution"],)):
        latest[r["batch"]] = r
    settle, otherwise = [], []
    for r in latest.values():
        if scope == "department" and r["department"] != it["department"]:
            continue
        other_metric = BATCHES.get(r["batch"], {}).get("metric", METRIC_KEY)
        if cls not in FORM_DEFECTS and other_metric != metric_key:
            continue
        for x in store.q("SELECT * FROM items WHERE run_id=? AND defect_class=? AND id<>?", (r["id"], cls, item_id)):
            if bool((x["explanation"] or "").strip()) != explained:
                continue     # a plain ruling never covers a document that explains itself, and the reverse
            row = {"file": x["file"], "department": r["department"], "title": x["title"]}
            if x["route"] == "review" and x["decision"] is None:
                settle.append(row)
            elif x["route"] == "review" and x["decision"] in ("accept", "reject") and x["decision"] != decision:
                otherwise.append({**row, "decision": x["decision"], "ruling": x["cited_ruling"]})
    conflicts = []
    if not explained:
        for c in store.q("SELECT id, decision, reason, scope, department, metric FROM rulings WHERE institution=? "
                         "AND defect_class=? AND active=1 AND standing=1 AND decision<>? AND source_explanation=''",
                         (it["institution"], cls, decision)):
            if scope == "department" and c["scope"] == "department" and c["department"] != it["department"]:
                continue
            if cls not in FORM_DEFECTS and c["metric"] and c["metric"] != metric_key:
                continue
            conflicts.append({"id": c["id"], "decision": c["decision"], "reason": c["reason"]})
    return {"applies": True, "explained": explained, "would_settle": settle,
            "already_decided_otherwise": otherwise, "conflicting_rulings": conflicts}


# ---------------- the reviewer's handbook ----------------
def handbook(institution: str, learned: str = "") -> str:
    """Everything the reviewer has ruled for one institution, written out as a policy document."""
    rulings = store.q("SELECT * FROM rulings WHERE institution=? AND active=1 AND standing=1 ORDER BY defect_class, "
                      "created", (institution,))
    used = {r["cited_ruling"]: r["n"] for r in store.q(
        "SELECT cited_ruling, COUNT(*) n FROM items WHERE route='memory' GROUP BY cited_ruling")}
    out = [f"# Reviewer's handbook: {institution}", "",
           f"Written from {len(rulings)} standing ruling(s) on {time.strftime('%d %B %Y')}. Every rule below was "
           "made by a reviewer on a document in front of them and is applied to later documents of the same kind.", ""]
    if not rulings:
        out.append("No standing rulings have been made yet.")
    by_class: dict[str, list] = {}
    for r in rulings:
        by_class.setdefault(r["defect_class"], []).append(r)
    for cls, rs in by_class.items():
        out += [f"## {defect_label(cls)}", ""]
        basis = DEFECTS.get(cls, ("", ""))[1]
        if basis:
            out += [f"*Why this matters:* {basis}", ""]
        for r in rs:
            verb = "Accept" if r["decision"] == "accept" else "Reject and return"
            reach = "this department only" if r["scope"] == "department" else "the whole institution"
            out.append(f"- **{verb}.** {r['reason']}")
            if r["source_explanation"]:
                out.append(f"  - Exception. Applies only when the document itself says something like: "
                           f"\"{r['source_explanation']}\"")
            out.append(f"  - Ruling {r['id']}, made on `{r['source_file']}` ({r['department']}), "
                       f"{time.strftime('%d %B %Y', time.localtime(r['created']))}. Reach: {reach}"
                       + (f", filed under {r['metric']}" if r["metric"] else "") + ".")
            out.append(f"  - Applied automatically {used.get(r['id'], 0)} time(s)"
                       + (f"; {r['overturned']} of those were undone and the rule awaits reconfirmation."
                          if r["overturned"] else "."))
        out.append("")
    ds = directives(institution)
    if ds:
        out += ["## Standing instructions", "",
                "Set by the reviewer. They are enforced by the memory system before anything is settled.", ""]
        out += [f"- **{d['name']}.** {d['content']} (applies to: {d['department'] or 'any department'}; "
                f"{defect_label(d['defect_class']) if d['defect_class'] else 'any defect'})" for d in ds] + [""]
    out += ["## What is never decided automatically", "",
            "- A document with a defect no ruling covers.",
            "- A document that explains its own defect, unless a ruling was made on the same kind of explanation.",
            "- A scanned page with no readable text, when the defect is that something is missing.",
            "- A defect on which two standing rulings disagree.",
            "- Anything a standing instruction says must go to a person.", ""]
    if learned:
        out += ["## The rulebook as the memory system has written it", "",
                "Hindsight rewrites this page by itself as rulings arrive. Compare it with the list above.",
                "", learned.strip(), ""]
    return "\n".join(out)
