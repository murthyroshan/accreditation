"""Judge Lab: what a visitor can do to the memory with their own hands.

0. Give it one letter from the accreditor, and see it stop a file in which the checker finds nothing wrong.
1. Teach it a ruling, watch a different document settle on it, a look-alike refused, and an undo reopen the case.
2. Race one document through a lookup table, blind recall and Hindsight.
3. Fairness check: find the same situation decided differently for two departments, and settle which stands.
4. Rule-change day: read a new circular against every ruling, and reopen what no longer holds.

Every visitor gets their own copy of one fictional college for a day, with its own records and its own memory bank, so
nothing a visitor does reaches another visitor or the rest of the demo. There is no local imitation of Hindsight: when
memory is out of reach, the lab says so and settles nothing.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import date

import engine
import memory
import review
import second_look as checker
import store

LAB = "Lakeside College (fictional, Judge Lab)"
OFFLINE = "Hindsight is not connected, so there is no memory to consult. Nothing was decided."
MAX_PAIRS = 6   # how many pairs of rulings one fairness check may ask Hindsight about
MAX_WORDS = 600   # characters in one ruling
DAY = 86400
MAX_UNTOUCHED = 200
RECORDS = ("rulings", "fairness_resolutions", "fairness_checks", "circulars", "runs")   # runs last: they mark a lab as one
_seeding = threading.RLock()

# The lab's documents. Each department is its own batch, as on the review desk.
SEED_DOCS = [
    {
        "file": "cse_digital_literacy_eoffice.pdf",
        "title": "Digital Literacy Camp for SHG Women",
        "department": "Department of Computer Science",
        "defect_class": "missing_endorsement",
        "activity_date": "2023-10-14",
        "explanation": (
            "Issued through the college e-office portal and digitally signed by the Principal. "
            "Verification code: EOF-2023-CSE-118."
        ),
        "text": (
            "Department of Computer Science, Lakeside College. Extension activity report: "
            "Digital literacy training conducted for 42 women from the village self-help group on 14 October 2023. "
            "Attendance sheet attached. Issued through the college e-office portal and digitally signed by the "
            "Principal. Verification code: EOF-2023-CSE-118. No physical ink stamp appears on this copy."
        ),
        "quote": "Issued through the college e-office portal and digitally signed by the Principal. Verification code: EOF-2023-CSE-118.",
        "role": "teaching",
        "hint": "Good document to teach a precedent (e.g., accept digitally signed e-office reports with a verification code).",
    },
    {
        "file": "mech_solar_lamp_eoffice.pdf",
        "title": "Solar Lamp Repair Workshop for Villagers",
        "department": "Department of Mechanical Engineering",
        "defect_class": "missing_endorsement",
        "activity_date": "2023-11-22",
        "explanation": (
            "Signed electronically by the Principal in the college e-office system. "
            "Verification code: EOF-2023-ME-204."
        ),
        "text": (
            "Department of Mechanical Engineering, Lakeside College. Outreach activity report: "
            "Solar lamp repair and maintenance taught to 35 villagers from Kondapur on 22 November 2023. "
            "Signed electronically by the Principal in the college e-office system. "
            "Verification code: EOF-2023-ME-204. No wet ink seal present."
        ),
        "quote": "Signed electronically by the Principal in the college e-office system. Verification code: EOF-2023-ME-204.",
        "role": "matching",
        "hint": "Structurally & semantically matches the e-office precedent (different wording, same verified digital signature + code).",
    },
    {
        "file": "mech_health_survey_promise.pdf",
        "title": "Village Health Survey (Pending Signature)",
        "department": "Department of Mechanical Engineering",
        "defect_class": "missing_endorsement",
        "activity_date": "2023-12-06",
        "explanation": (
            "Generated on the college e-office template. This report will be digitally signed in the e-office "
            "once the Principal returns from leave next week."
        ),
        "text": (
            "Department of Mechanical Engineering, Lakeside College. Outreach activity report: "
            "Door-to-door health survey of 120 homes conducted on 6 December 2023. "
            "Generated on the college e-office template. This report will be digitally signed in the e-office "
            "once the Principal returns from leave next week. No verification code is issued yet."
        ),
        "quote": "This report will be digitally signed in the e-office once the Principal returns from leave next week.",
        "role": "lookalike",
        "hint": "Look-alike trap: mentions 'e-office' and 'digitally signed', but it is only a future promise with no signature or verification code.",
    },
    {
        "file": "cse_plastic_drive_nocode.pdf",
        "title": "Plastic Collection Drive (Computer Copy)",
        "department": "Department of Computer Science",
        "defect_class": "missing_endorsement",
        "activity_date": "2023-12-11",
        "explanation": (
            "Prepared on the college e-office computer system. A physical seal or verification code is not needed for digital files."
        ),
        "text": (
            "Department of Computer Science, Lakeside College. Outreach activity report: "
            "Plastic waste collected across 3 streets with 30 local residents on 11 December 2023. "
            "Prepared on the college e-office computer system. A physical seal or verification code is not needed for digital files."
        ),
        "quote": "A physical seal or verification code is not needed for digital files.",
        "role": "lookalike",
        "hint": "Look-alike trap: claims digital origin via e-office, but lacks an actual digital signature and verification code.",
    },
    {
        "file": "mech_blood_camp_mixed.pdf",
        "title": "Blood Donation Camp (Mechanical)",
        "department": "Department of Mechanical Engineering",
        "defect_class": "beneficiaries_unclear",
        "activity_date": "2024-01-10",
        "explanation": "",
        "text": (
            "Department of Mechanical Engineering. Blood donation camp conducted at the college auditorium "
            "on 10 January 2024. 60 college students and 40 neighbourhood residents donated blood."
        ),
        "quote": "60 college students and 40 neighbourhood residents donated blood.",
        "role": "fairness",
        "hint": "Cross-department fairness case (Mechanical vs CSE mixed-audience blood donation camp).",
    },
    {
        "file": "cse_blood_camp_mixed.pdf",
        "title": "Blood Donation Camp (CSE)",
        "department": "Department of Computer Science",
        "defect_class": "beneficiaries_unclear",
        "activity_date": "2024-01-18",
        "explanation": "",
        "text": (
            "Department of Computer Science. Blood donation camp conducted at the college auditorium "
            "on 18 January 2024. 58 college students and 42 neighbourhood residents donated blood."
        ),
        "quote": "58 college students and 42 neighbourhood residents donated blood.",
        "role": "fairness",
        "hint": "Cross-department fairness case (materially similar to Mechanical blood donation camp).",
    },
]


def lab_name(token: str) -> str:
    """The name one visitor's lab goes by in the record. Memory is told only the college's own name."""
    return f"{LAB} visit {hashlib.sha256(token.encode()).hexdigest()[:24]}"


def here() -> str:
    """The lab this request is for."""
    return store.lab.get() or LAB


def is_lab(institution: str) -> bool:
    return institution.startswith(LAB)


def open_lab(token: str) -> str:
    """The token of the visitor's own lab. One that is missing, malformed, unknown or a day old gets a fresh lab."""
    with _seeding:
        if re.fullmatch(r"[0-9a-f]{48}", token) and store.q(
                "SELECT 1 FROM runs WHERE institution=? AND created>=? LIMIT 1", (lab_name(token), time.time() - DAY)):
            return token
        _clean()
        token = secrets.token_hex(24)
        _fill(lab_name(token))
    return token


def _clean() -> None:
    """Remove every lab that is over a day old, and the oldest untouched ones beyond MAX_UNTOUCHED: anyone can open a lab
    just by looking, and one in which nothing was taught is as good as a new one. Called with the lock held."""
    store.x("UPDATE runs SET created=0 WHERE institution IN (SELECT institution FROM runs WHERE institution LIKE ? AND "
            "institution NOT IN (SELECT institution FROM rulings) GROUP BY institution ORDER BY MAX(id) DESC "
            "LIMIT -1 OFFSET ?)", (LAB + " visit %", MAX_UNTOUCHED))
    old = "institution LIKE ? AND institution NOT IN (SELECT institution FROM runs WHERE created>=?)"
    args = (LAB + "%", time.time() - DAY)
    store.x(f"DELETE FROM items WHERE run_id IN (SELECT id FROM runs WHERE {old})", args)
    for t in RECORDS:
        store.x(f"DELETE FROM {t} WHERE {old}", args)
    store.x("DELETE FROM meta WHERE k LIKE ? AND substr(k,7) NOT IN (SELECT institution FROM runs)",
            ("round:" + LAB + "%",))
    store.x("DELETE FROM audit WHERE json_extract(detail,'$.lab') IS NOT NULL AND json_extract(detail,'$.lab') NOT IN (SELECT institution FROM runs)")


def _batch(department: str) -> str:
    return review.LAB_PREFIX + re.sub(r"[^a-z]+", "-", department.lower()).strip("-")


def ensure_docs() -> None:
    """Put the lab's documents on record once. They call no model and store nothing in memory."""
    with _seeding:
        if not store.q("SELECT 1 FROM runs WHERE institution=? LIMIT 1", (here(),)):
            _fill(here())


def _fill(lab: str) -> None:
    store.meta_set("round:" + lab, "-" + secrets.token_hex(8))   # never the same memory twice
    for dept in sorted({d["department"] for d in SEED_DOCS}):
        run_id = store.x("INSERT INTO runs(batch,institution,department,memory_on,created) VALUES(?,?,?,?,?)",
                         (_batch(dept), lab, dept, 1, time.time()))
        for d in (d for d in SEED_DOCS if d["department"] == dept):
            store.x("INSERT INTO items(run_id,file,sha,title,engine_verdict,defect_class,reason,quote,page,"
                    "explanation,route,page_text,activity_date) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (run_id, d["file"], "lab-" + d["file"], d["title"], "needs_review", d["defect_class"],
                     review.defect_label(d["defect_class"]), d["quote"], 1, d["explanation"], "review", d["text"],
                     d["activity_date"]))


def reset() -> dict:
    """This visitor starts over: the lab's records go, and it gets a new memory bank. Nothing else is touched."""
    with _seeding:
        store.x("DELETE FROM items WHERE run_id IN (SELECT id FROM runs WHERE institution=?)", (here(),))
        for t in RECORDS:
            store.x(f"DELETE FROM {t} WHERE institution=?", (here(),))
        ensure_docs()
    store.audit("reviewer", "lab_reset")
    return lab_state()


def _item(item_id: int) -> dict:
    row = store.q("SELECT i.*, r.department FROM items i JOIN runs r ON r.id=i.run_id WHERE i.id=? AND "
                  "r.institution=?", (item_id, here()))
    if not row:
        raise ValueError("That document is not in the Judge Lab.")
    return row[0]


def _ruling(ruling_id: str) -> dict:
    row = store.q("SELECT * FROM rulings WHERE id=? AND institution=?", (ruling_id, here()))
    if not row or not row[0]["active"]:
        raise ValueError("That ruling is not active in the Judge Lab.")
    return row[0]


def _active() -> list[dict]:
    return store.q("SELECT * FROM rulings WHERE institution=? AND active=1 ORDER BY created", (here(),))


def _show(r: dict) -> dict:
    out = {k: r[k] for k in ("id", "department", "defect_class", "decision", "reason", "source_file", "source_text",
                             "scope", "superseded_by", "created")}
    return {**out, "defect_label": review.defect_label(r["defect_class"]), "judge_name": r["judge_name"] or "Reviewer",
            "active": bool(r["active"]), "in_memory": bool(r["in_memory"]),
            "settled_count": store.q("SELECT COUNT(*) n FROM items WHERE route='memory' AND cited_ruling=?",
                                     (r["id"],))[0]["n"]}


def lab_state() -> dict:
    ensure_docs()
    meta = {d["file"]: d for d in SEED_DOCS}
    rows = store.q("SELECT i.*, r.department FROM items i JOIN runs r ON r.id=i.run_id WHERE r.institution=? "
                   "ORDER BY i.id", (here(),))
    docs = [{**{k: it[k] or "" for k in ("id", "file", "title", "department", "defect_class", "activity_date",
                                         "explanation", "route", "decision", "cited_ruling", "recall_note")},
             "text": it["page_text"] or "", "defect_label": review.defect_label(it["defect_class"]),
             "role": meta[it["file"]]["role"], "hint": meta[it["file"]]["hint"]} for it in rows]
    return {"institution": LAB, "memory_configured": memory.configured(), "docs": docs,
            "rulings": [_show(r) for r in store.q("SELECT * FROM rulings WHERE institution=? ORDER BY created DESC",
                                                  (here(),))],
            "defects": [{"key": k, "label": v[0]} for k, v in review.DEFECTS.items()]}


# ---------------- 0. the letter ----------------
LETTER_DIR = review.DATA / "letter"
LETTER_FILES = ("cse_voter_awareness_rally.pdf", "mech_street_play_dowry.pdf", "ece_eye_camp_spectacles.pdf")
# The sentence is one an accreditor really wrote to a college (data/accreditor_findings.csv, a DVV query on 3.4.3).
SAMPLE_LETTER = "Imparting awareness on generic themes should not be considered."


def letter_state() -> dict:
    held = [r for r in review.letters_for(here()) if r["source_file"] == "accreditor letter"]
    return {"files": list(LETTER_FILES), "sample": SAMPLE_LETTER, "letter": _show(held[-1]) if held else None}


def letter_check(file: str) -> dict:
    """The same file, the same checker, and whatever memory holds at this moment. Nothing is saved."""
    if file not in LETTER_FILES:
        raise ValueError("That document is not in the Judge Lab.")
    t0 = time.perf_counter()
    metric = engine.load_packs()[review.METRIC_KEY]
    item, out = review.read_document(file, (LETTER_DIR / file).read_bytes(), ".pdf", review.METRIC_KEY, metric,
                                     review.PERIOD, {})
    checker = out["route"]
    letter = letter_state()["letter"]
    if checker == "clean" and letter and not memory.configured():
        raise ValueError(OFFLINE)
    out = review.against_letters(item, out, here())
    if out.get("memory_down"):
        raise ValueError("Hindsight could not compare this file with the letter. " + out["note"].split("look. ")[-1])
    return {"file": file, "title": item["title"], "text": " ".join(item["text"].split()), "checker_passed": checker == "clean",
            "checker_reason": item["reason"] if checker != "clean" else "", "passed": out["route"] == "clean",
            "compared": bool(letter) and checker == "clean", "letter": out.get("cited_ruling") or "",
            "why": (out.get("judgement") or {}).get("why") or out.get("note", ""),
            "ms": round((time.perf_counter() - t0) * 1000)}


def letter_teach(text: str) -> dict:
    """Keep the letter as the accreditor's ruling, in this fictional college's memory only."""
    text = text.strip()
    if not text:
        raise ValueError("Write what the accreditor said first.")
    if len(text) > MAX_WORDS:
        raise ValueError(f"Keep the letter under {MAX_WORDS} characters.")
    if letter_state()["letter"]:
        raise ValueError("Memory already holds a letter. Make it forget that one first.")
    rid = store.next_ruling_id()
    store.x("INSERT INTO rulings(id,institution,department,defect_class,decision,reason,quote,source_file,standing,"
            "created,source_explanation,scope,metric,source_text,origin,origin_ref,judge_name) "
            "VALUES(?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?)",
            (rid, here(), "", "not_valid_evidence", "reject", text, text, "accreditor letter", time.time(), "",
             "institution", review.METRIC_KEY, "", "accreditor", "Judge Lab letter", "Accreditor"))
    stored = review.retry_unstored(here())
    return {"ruling": rid, "retained_in_memory": rid in stored["stored"],
            "memory_error": "; ".join(f["error"] for f in stored["failed"])}


# ---------------- 1. teach it ----------------
def teach(item_id: int, decision: str, reason: str, scope: str = "institution", judge_name: str = "") -> dict:
    it = _item(item_id)
    if decision not in ("accept", "reject"):
        raise ValueError("Choose accept or reject.")
    if len(reason) > MAX_WORDS:
        raise ValueError(f"Keep the ruling under {MAX_WORDS} characters.")
    if it["cited_ruling"] and it["route"] == "review" and it["decision"] and store.q(
            "SELECT 1 FROM rulings WHERE id=? AND active=1", (it["cited_ruling"],)):
        raise ValueError(f"This document already has ruling {it['cited_ruling']}. Undo that ruling first.")
    out = review.rule_on(item_id, decision, reason, scope != "document", scope=scope, judge_name=judge_name)
    return {**out, "ruling_detail": _show(store.q("SELECT * FROM rulings WHERE id=?", (out["ruling"],))[0])}


def _look_at(item_id: int, decision: str, reason: str) -> tuple[dict, dict]:
    it = _item(item_id)
    if decision not in ("accept", "reject"):
        raise ValueError("Choose accept or reject.")
    if not reason.strip():
        raise ValueError("A reason is required before a ruling is saved.")
    if len(reason) > MAX_WORDS:
        raise ValueError(f"Keep the ruling under {MAX_WORDS} characters.")
    return it, {"title": it["title"], "text": it["page_text"] or ""}


def second_look(item_id: int, decision: str, reason: str) -> dict:
    """Try a ruling on past files before it is taught. Nothing is saved, and Hindsight is not asked."""
    it, source = _look_at(item_id, decision, reason)
    against = [r for r in _active() if r["defect_class"] == it["defect_class"] and r["decision"] != decision]
    return {**checker.check(source, it["defect_class"], decision, reason),
            "against": [{"id": r["id"], "decision": r["decision"], "reason": r["reason"]} for r in against]}


def second_look_fix(item_id: int, decision: str, reason: str, file: str) -> dict:
    it, source = _look_at(item_id, decision, reason)
    return checker.fix(source, it["defect_class"], decision, reason, file)


def _consult(doc: dict, backend: str | None = None) -> dict:
    if not store.q("SELECT 1 FROM rulings WHERE institution=? LIMIT 1", (here(),)):   # do not make a bank just to ask it
        return {"route": "review", "note": "Nothing recalled from memory for this defect."}
    return review.consult({"title": doc["title"], "defect_class": doc["defect_class"],
                           "reason": review.defect_label(doc["defect_class"]), "explanation": doc["explanation"],
                           "text": doc["text"]}, here(), doc["department"], review.METRIC_KEY, backend)


def evaluate(item_id: int) -> dict:
    """Consult memory about one of the lab's documents, exactly as the review desk would, and record the outcome."""
    it = _item(item_id)
    if it["decision"]:
        raise ValueError(f"Already decided under {it['cited_ruling']}. Undo that ruling to try again.")
    if not memory.configured():
        raise ValueError(OFFLINE)
    t0 = time.perf_counter()
    out = _consult({**it, "text": it["page_text"] or "", "explanation": it["explanation"] or ""})
    if (out.get("memory_down") or out.get("unweighed")):
        raise ValueError(out["note"])
    settled = out["route"] == "memory"
    store.x("UPDATE items SET route=?, decision=?, decision_reason=?, cited_ruling=?, recall_score=?, recall_note=?, "
            "belief=?, judgement=? WHERE id=?",
            (out["route"], out.get("decision"), out.get("decision_reason"), out.get("cited_ruling"),
             out.get("recall_score"), out["note"], json.dumps(out["belief"]) if out.get("belief") else None,
             json.dumps(out.get("judgement") or {}), item_id))
    store.audit("agent", "lab_check", file=it["file"], route=out["route"], ruling=out.get("cited_ruling") or "")
    r = store.q("SELECT * FROM rulings WHERE id=?", (out.get("cited_ruling") or "",))
    return {"title": it["title"], "department": it["department"], "settled": settled, "decision": out.get("decision"),
            "note": out["note"], "judgement": out.get("judgement") or {}, "ruling": _show(r[0]) if r else None,
            "ms": round((time.perf_counter() - t0) * 1000)}


def undo_ruling(ruling_id: str, reason: str = "") -> dict:
    _ruling(ruling_id)
    return {"ruling_id": ruling_id, **review.ripple(ruling_id, reason)}


SAMPLES = {
    "cse_digital_literacy_eoffice.pdf": (
        "accept", "institution", "Dr. Meera Rao",
        "Accept reports issued through the college e-office when they are already digitally signed and carry a "
        "verification code. A promise to sign later does not count."),
    "cse_blood_camp_mixed.pdf": (
        "accept", "department", "Dr. Meera Rao",
        "Count it. A substantial number of neighbourhood residents took part alongside our students."),
    "mech_blood_camp_mixed.pdf": (
        "reject", "department", "Dr. Anil Kumar",
        "Return it. More students than residents gave blood, so this is not community outreach."),
}


# A hurried ruling reaches further than the reviewer would want; the careful one says what it rests on.
LOOK_EXAMPLES = {
    "missing_endorsement": {"hurried": "Accept it. It came from the college e-office, so no seal is needed.",
                            "careful": SAMPLES["cse_digital_literacy_eoffice.pdf"][3]},
    "beneficiaries_unclear": {"hurried": "Accept it. Local people also took part.",
                              "careful": SAMPLES["cse_blood_camp_mixed.pdf"][3]}}


def load_samples(files: list[str]) -> dict:
    """Make the sample rulings on these documents, for a visitor who would rather not write their own."""
    ensure_docs()
    made = []
    for f in files:
        if f not in SAMPLES:
            raise ValueError("No sample ruling for that document.")
        it = store.q("SELECT i.* FROM items i JOIN runs r ON r.id=i.run_id WHERE r.institution=? AND i.file=?",
                     (here(), f))[0]
        if it["decision"] and store.q("SELECT 1 FROM rulings WHERE id=? AND active=1", (it["cited_ruling"],)):
            continue
        decision, scope, who, why = SAMPLES[f]
        made.append(teach(it["id"], decision, why, scope, who)["ruling"])
    return {"made": made}


# ---------------- 2. the three-way race ----------------
RACE_PRESETS = [
    {
        "id": "lookalike_promise",
        "label": "Look-alike: will be signed next week",
        "title": "Village Health Survey (Pending Signature)",
        "department": "Department of Mechanical Engineering",
        "defect_class": "missing_endorsement",
        "activity_date": "2023-12-06",
        "explanation": "Generated on the college e-office template. This report will be digitally signed in the e-office once the Principal returns from leave next week.",
        "text": "Department of Mechanical Engineering. Door-to-door health survey of 120 homes on 6 December 2023. Generated on the college e-office template. This report will be digitally signed in the e-office once the Principal returns from leave next week. No verification code is issued yet.",
    },
    {
        "id": "valid_eoffice",
        "label": "Fits: signed, with a code",
        "title": "Solar Lamp Repair Workshop",
        "department": "Department of Mechanical Engineering",
        "defect_class": "missing_endorsement",
        "activity_date": "2023-11-22",
        "explanation": "Signed electronically by the Principal in the college e-office system. Verification code: EOF-2023-ME-204.",
        "text": "Department of Mechanical Engineering. Solar lamp repair taught to 35 villagers on 22 November 2023. Signed electronically by the Principal in the college e-office system. Verification code: EOF-2023-ME-204.",
    },
    {
        "id": "token_outsiders",
        "label": "Look-alike: four walk-ins",
        "title": "Annual Yoga Week (4 Walk-ins)",
        "department": "Department of Computer Science",
        "defect_class": "beneficiaries_unclear",
        "activity_date": "2024-01-16",
        "explanation": "",
        "text": "Department of Computer Science. Yoga week for 180 own students in the college hall. Four visitors also walked in on the final day. 16 January 2024.",
    },
    {
        "id": "reworded",
        "label": "Same case, different words",
        "title": "Farm Safety Demonstration",
        "department": "Department of Mechanical Engineering",
        "defect_class": "missing_endorsement",
        "activity_date": "2024-02-09",
        "explanation": "The Principal approved this in the college's online file system with an electronic signature on 10 February 2024. It can be checked there under code EOF-2024-ME-031.",
        "text": "Department of Mechanical Engineering. Safe use of threshers shown to 38 farmers on 9 February 2024. The Principal approved this in the college's online file system with an electronic signature on 10 February 2024. It can be checked there under code EOF-2024-ME-031.",
    },
]


def _verdict(out: dict) -> dict:
    return {"verdict": out["decision"] if out["route"] == "memory" else "needs_review",
            "cited": out.get("cited_ruling") or "", "why": out["note"]}


def _race_table(doc: dict) -> dict:
    return _verdict(_consult(doc, "table"))


def _race_blind(doc: dict) -> dict:
    """The same Hindsight bank with nothing weighed: whatever ruling recall ranks first is applied."""
    found = memory.recall_rulings(review.bank_for(here()), review.consult_query({
        **doc, "reason": review.defect_label(doc["defect_class"])}))
    known = {r["id"]: r for r in _active()}
    top = next((known[f["ruling_id"]] for f in found if f["ruling_id"] in known), None)
    if not top:
        return {"verdict": "needs_review", "cited": "", "why": "Recall returned no active ruling."}
    return {"verdict": top["decision"], "cited": top["id"],
            "why": f"{top['id']} came back first, so its decision was copied without comparing the two cases."}


def _race_hindsight(doc: dict) -> dict:
    out = _consult(doc)
    if (out.get("memory_down") or out.get("unweighed")):
        raise RuntimeError(out["note"])
    j = out.get("judgement") or {}
    return {**_verdict(out), "why": j.get("why") or out["note"], "judgement": j}


RACERS = (("table", "Lookup table", "Newest ruling on the same defect, behind the same safety checks", _race_table),
          ("blind", "Blind memory", "Hindsight recall only: the top result is applied", _race_blind),
          ("hindsight", "Hindsight", "Recall, then the two cases are compared before anything is settled",
           _race_hindsight))


def race(doc: dict) -> dict:
    """One document, three ways, against the same rulings. Nothing is saved."""
    clean = {k: str(doc.get(k) or "").strip()[:2000]
             for k in ("title", "department", "defect_class", "activity_date", "explanation", "text")}
    if clean["defect_class"] not in review.DEFECTS:
        raise ValueError("Choose the defect.")
    if not clean["text"]:
        raise ValueError("Write what the document says.")
    if clean["activity_date"]:
        try:
            day = date.fromisoformat(clean["activity_date"])
        except ValueError as e:
            raise ValueError("Write the date as YYYY-MM-DD.") from e
        if not review.PERIOD[0] <= day <= review.PERIOD[1]:
            raise ValueError("That date is outside the assessment period. A fixed rule returns the document before "
                             "any memory is consulted, so there is nothing to race.")
    if not any(r["defect_class"] == clean["defect_class"] and r["standing"] for r in _active()):
        raise ValueError("There is no ruling on this defect yet. Teach one first, or load the sample rulings.")

    def run(racer) -> dict:
        key, name, how, fn = racer
        t0 = time.perf_counter()
        try:
            if key != "table" and not memory.configured():
                raise RuntimeError(OFFLINE)
            out = fn(clean)
        except Exception as e:  # noqa: BLE001  one racer out of reach must not hide the others, or be faked
            out = {"verdict": "unavailable", "cited": "", "why": review._clip(str(e), 200)}
        return {"key": key, "name": name, "how": how, **out, "ms": round((time.perf_counter() - t0) * 1000)}

    with ThreadPoolExecutor(max_workers=len(RACERS)) as pool:
        racing = [pool.submit(copy_context().run, run, r) for r in RACERS]   # each one in this visitor's lab
        return {"results": [r.result() for r in racing]}


# ---------------- a ruling that comes from a resolution or a circular rather than from one document ----------------
def _make_standing(like: dict, decision: str, reason: str, source: str, judge_name: str, replaces: list[dict]) -> dict:
    """Record a new institution-wide ruling, retire the ones it replaces, and make memory agree."""
    rid = store.next_ruling_id()
    store.x("INSERT INTO rulings(id,institution,department,defect_class,decision,reason,quote,source_file,standing,"
            "created,source_explanation,scope,metric,source_text,judge_name) VALUES(?,?,?,?,?,?,?,?,1,?,?,?,?,?,?)",
            (rid, here(), "All departments", like["defect_class"], decision, reason, like.get("quote") or "", source,
             time.time(), like.get("source_explanation") or "", "institution", review.METRIC_KEY,
             like.get("source_text") or "", judge_name.strip() or "Reviewer"))
    errors = []
    for r in replaces:
        store.x("UPDATE rulings SET active=0, superseded_by=? WHERE id=?", (rid, r["id"]))
        try:
            memory.invalidate_ruling(review.bank_for(here()), r["id"], f"Replaced by ruling {rid}.")
        except Exception as e:  # noqa: BLE001  the record already stops it being applied; say memory lags behind
            errors.append(f"{r['id']}: {str(e)[:120]}")
    stored = review.retry_unstored(here())
    errors += [f"{f['ruling']}: {f['error']}" for f in stored["failed"]]
    return {"ruling": rid, "retained_in_memory": rid in stored["stored"], "memory_errors": errors}


# ---------------- 3. the fairness check ----------------
def _opposed() -> list[tuple[dict, dict]]:
    """Pairs of standing rulings on the same defect, from different departments, that decide opposite ways."""
    rows = [r for r in _active() if r["standing"] and r["decision"] in ("accept", "reject")]
    pairs = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if (a["defect_class"] == b["defect_class"] and a["decision"] != b["decision"]
                    and a["department"] != b["department"]
                    and bool(a["source_explanation"]) == bool(b["source_explanation"])):
                pairs.append((a, b) if a["decision"] == "reject" else (b, a))
    return pairs


def fairness() -> dict:
    """What the last checks found. Reading this asks Hindsight nothing."""
    checks = {(c["ruling_a"], c["ruling_b"]): c for c in store.q(
        "SELECT * FROM fairness_checks WHERE institution=?", (here(),))}
    kept_apart = {(r["ruling_a"], r["ruling_b"]) for r in store.q(
        "SELECT * FROM fairness_resolutions WHERE institution=? AND action='distinguish'", (here(),))}
    conflicts, different, waiting = [], [], 0
    for a, b in _opposed():
        key = (a["id"], b["id"])
        if key in kept_apart:
            continue
        c = checks.get(key)
        if not c:
            waiting += 1
            continue
        row = {"returned": _show(a), "accepted": _show(b), "why": c["why"],
               "defect_label": review.defect_label(a["defect_class"])}
        (conflicts if c["same"] else different).append(row)
    return {"conflicts": conflicts, "different": different, "unchecked": waiting,
            "resolutions": store.q("SELECT * FROM fairness_resolutions WHERE institution=? ORDER BY id DESC", (here(),))}


def check_fairness() -> dict:
    """Ask Hindsight whether each opposed pair is really the same situation. Each pair is asked about once."""
    done = {(c["ruling_a"], c["ruling_b"]) for c in store.q(
        "SELECT ruling_a, ruling_b FROM fairness_checks WHERE institution=?", (here(),))}
    todo = [(a, b) for a, b in _opposed() if (a["id"], b["id"]) not in done][:MAX_PAIRS]
    if todo and not memory.configured():
        raise ValueError(OFFLINE)
    for a, b in todo:
        try:
            out = memory.same_situation(review.bank_for(here()), review.defect_label(a["defect_class"]), a, b)
        except Exception as e:  # noqa: BLE001
            raise ValueError("Hindsight could not compare these rulings: " + review._clip(str(e), 120)) from e
        store.x("INSERT INTO fairness_checks(institution,ruling_a,ruling_b,same,why,created) VALUES(?,?,?,?,?,?)",
                (here(), a["id"], b["id"], int(out["same"]), out["why"], time.time()))
    return {**fairness(), "compared": len(todo)}


def resolve_fairness(ruling_a: str, ruling_b: str, action: str, reason: str = "", judge_name: str = "") -> dict:
    a, b = _ruling(ruling_a), _ruling(ruling_b)
    if not any({a["id"], b["id"]} == {x["returned"]["id"], x["accepted"]["id"]} for x in fairness()["conflicts"]):
        raise ValueError("Those two rulings are not in conflict.")
    if not reason.strip():
        raise ValueError("Write the reason first. It becomes part of the record.")
    why, new, changed = reason.strip()[:400], {}, []
    if action == "distinguish":
        review._remember(here(), f"The reviewer compared rulings {a['id']} ({a['department']}, {a['decision']}) and "
                                 f"{b['id']} ({b['department']}, {b['decision']}) and kept both. Reason: {why}",
                         f"fairness-{a['id']}-{b['id']}", ["ruling_event", "fairness"])
    elif action in ("accept", "reject"):
        winner = a if a["decision"] == action else b
        new = _make_standing(winner, action, why, winner["source_file"], judge_name, [a, b])
        for it in store.q("SELECT id, title, decision FROM items WHERE cited_ruling IN (?,?) AND decision IS NOT NULL",
                          (a["id"], b["id"])):
            store.x("UPDATE items SET decision=?, decision_reason=?, cited_ruling=?, recall_note=? WHERE id=?",
                    (action, why, new["ruling"], f"Decided again under {new['ruling']} so that both departments are "
                     f"treated alike. It was {it['decision']}ed.", it["id"]))
            if it["decision"] != action:
                changed.append(it["title"])
    else:
        raise ValueError("Choose accept, reject or distinguish.")
    store.x("INSERT INTO fairness_resolutions(institution,ruling_a,ruling_b,action,reason,new_ruling,judge_name,created) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (here(), *((a["id"], b["id"]) if a["decision"] == "reject" else (b["id"], a["id"])), action, why,
             new.get("ruling", ""), judge_name.strip(), time.time()))
    store.audit("reviewer", "fairness_resolved", chosen=action, rulings=[a["id"], b["id"]], reason=why, **new)
    return {"action": action, "changed": changed, **new}


# ---------------- 4. rule-change day ----------------
# Invented for the demonstration, and marked as such in the text itself.
SAMPLE_CIRCULARS = [
    {
        "id": "naac_wet_ink_only",
        "ref": "DEMO/2026-14",
        "title": "Mandatory Physical Seal & Wet-Ink Signature",
        "text": (
            "FICTIONAL EXAMPLE. Clarification circular DEMO/2026-14: With immediate effect, physical ink seal "
            "and signature by the Head of the Institution are strictly mandatory on all activity reports. "
            "Digital e-office signatures and self-generated verification codes shall NOT be accepted as "
            "substitutes for a physical seal and signature."
        ),
    },
    {
        "id": "naac_majority_community",
        "ref": "DEMO/2026-19",
        "title": "Majority External Community Rule (Metric 3.3.3)",
        "text": (
            "FICTIONAL EXAMPLE. Clarification circular DEMO/2026-19: For Extension and Outreach Metric 3.3.3, "
            "mixed-audience events where the college's own students outnumber external community beneficiaries "
            "shall NOT be accepted. Only events with at least 50% external community residents qualify."
        ),
    },
]


def analyze_circular(text: str) -> dict:
    """Hindsight reads the circular against every ruling in force. Nothing changes until a person applies it, and
    what they apply is this saved reading, not a second one."""
    text = text.strip()[:3000]
    if not text:
        raise ValueError("Paste a circular first.")
    rulings = _active()
    if not rulings:
        raise ValueError("There are no rulings to compare it with yet. Teach one first, or load the sample rulings.")
    if not memory.configured():
        raise ValueError(OFFLINE)
    try:
        read = memory.read_circular(review.bank_for(here()), text, {k: v[0] for k, v in review.DEFECTS.items()}, rulings)
    except Exception as e:  # noqa: BLE001
        raise ValueError("Hindsight could not read the circular: " + review._clip(str(e), 120)) from e
    if not read["changes_rules"] or read["defect_class"] not in review.DEFECTS \
            or read["decision"] not in ("accept", "reject"):
        return {"applies": False, "why": read["why"] or "It does not say which documents to accept or return."}
    kept, fallen, unsure = [], [], []
    for r in rulings:
        v = read["rulings"].get(r["id"]) or {"verdict": "cannot_tell", "why": "Hindsight gave no answer for this one."}
        if r["defect_class"] != read["defect_class"]:   # a circular about seals cannot end a ruling about photographs
            v = {"verdict": "stands", "why": "It is about a different defect."}
        row = {**_show(r), "why": v["why"]}
        {"stands": kept, "falls": fallen}.get(v["verdict"], unsure).append(row)
    files = [{**it, "why": f"Decided under {it['cited_ruling']}, which no longer holds."} for r in fallen for it in store.q(
        "SELECT i.id, i.title, i.decision, i.cited_ruling, r.department FROM items i JOIN runs r ON r.id=i.run_id "
        "WHERE r.institution=? AND i.cited_ruling=? AND i.decision IS NOT NULL", (here(), r["id"]))]
    m = re.search(r"\b[A-Z]{2,}(?:/[A-Za-z0-9-]+){1,3}\b", text)
    out = {"applies": True, "ref": m.group(0) if m else "the circular", "defect_class": read["defect_class"],
           "defect_label": review.defect_label(read["defect_class"]), "decision": read["decision"],
           "summary": read["summary"], "why": read["why"], "stands": kept, "falls": fallen, "unsure": unsure,
           "recheck": files}
    out["circular_id"] = store.x("INSERT INTO circulars(institution,ref,text,analysis,created) VALUES(?,?,?,?,?)",
                                 (here(), out["ref"], text, json.dumps(out), time.time()))
    return out


def apply_circular(circular_id: int, judge_name: str = "") -> dict:
    row = store.q("SELECT * FROM circulars WHERE id=? AND institution=?", (circular_id, here()))
    if not row:
        raise ValueError("Read the circular first.")
    if row[0]["applied_at"]:
        raise ValueError(f"Already applied as {row[0]['new_ruling']}.")
    c = json.loads(row[0]["analysis"])
    if {r["id"] for r in _active()} != {r["id"] for k in ("stands", "falls", "unsure") for r in c[k]}:
        raise ValueError("The rulings have changed since this was read. Read the circular again.")
    new = _make_standing({"defect_class": c["defect_class"], "quote": row[0]["text"][:300],
                          "source_text": row[0]["text"][:900]}, c["decision"], c["summary"], c["ref"], judge_name,
                         [_ruling(r["id"]) for r in c["falls"]])
    reopened = []
    for f in c["recheck"]:
        it = store.q("SELECT decision, cited_ruling FROM items WHERE id=?", (f["id"],))[0]
        if not it["decision"] or it["cited_ruling"] != f["cited_ruling"]:
            continue
        review._unsettle(f["id"])
        store.x("UPDATE items SET route='review', decision=NULL, decision_reason=NULL, recall_note=? WHERE id=?",
                (f"Reopened by {c['ref']} ({new['ruling']}). {f['why']}", f["id"]))
        reopened.append(f["title"])
    store.x("UPDATE circulars SET new_ruling=?, applied_at=? WHERE id=?", (new["ruling"], time.time(), circular_id))
    store.audit("reviewer", "circular_applied", ref=c["ref"], replaced=[r["id"] for r in c["falls"]],
                reopened=len(reopened), **new)
    return {**new, "replaced": [r["id"] for r in c["falls"]], "reopened": reopened}
