"""Living Accreditation Beliefs (Feature 5) & 3-Run Proof Chart metrics (Feature 7).

Models how Hindsight forms, strengthens, and revises beliefs over time instead of static RAG retrieval.
When HINDSIGHT_API_KEY is configured, calls Hindsight retain/note on the institution's bank.
When offline, performs deterministic stateful updates in SQLite and logs trace entries with source='local'.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import memory
import review
import store

LAB_INST = "Lakeside College (fictional, Judge Lab)"
REPLAY_FILE = Path(__file__).resolve().parent.parent / "eval" / "replay_results.json"
REHEARSAL_FILE = Path(__file__).resolve().parent / "rehearsal.json"

STARTER_BELIEFS = [
    {
        "id": "B-001",
        "topic": "Digital Signatures & E-Office Endorsement",
        "defect_class": "missing_endorsement",
        "statement": (
            "Reports issued through the college e-office with a completed digital signature and "
            "verification code are accepted without a physical wet-ink seal."
        ),
        "confidence": 0.52,
        "evidence_count": 1,
        "supporting_ids": ["cse_digital_literacy_eoffice.pdf"],
        "status": "forming",
    },
    {
        "id": "B-002",
        "topic": "Mixed-Audience Outreach Camps",
        "defect_class": "beneficiaries_unclear",
        "statement": (
            "Mixed-audience events qualify as community outreach when substantial external residents "
            "participate alongside students, not when only 2-4 outsiders walk in."
        ),
        "confidence": 0.58,
        "evidence_count": 1,
        "supporting_ids": ["cse_blood_camp_mixed.pdf"],
        "status": "forming",
    },
]

SAMPLE_EVIDENCE = {
    "B-001": [
        ("mech_solar_lamp_eoffice.pdf", "Solar Lamp Repair Workshop — digitally signed via e-office, code EOF-2023-ME-204."),
        ("civil_water_audit_eoffice.pdf", "Rural Water Audit — Principal e-office signature verified, code EOF-2024-CE-088."),
        ("ece_farm_safety_eoffice.pdf", "Farm Safety Demo — electronically approved in portal, code EOF-2024-EC-119."),
    ],
    "B-002": [
        ("nss_eye_camp_residents.pdf", "Village Eye Camp — 85 residents and 30 student volunteers participated."),
        ("chem_water_drive_village.pdf", "Safe Water Drive — 64 villagers attended alongside 22 NSS students."),
        ("mech_health_survey_homes.pdf", "Door-to-Door Health Survey — 120 rural households covered."),
    ],
}


def _bank(institution: str = LAB_INST) -> str:
    return review.bank_for(institution)


def ensure_seeded(institution: str = LAB_INST) -> None:
    if store.q("SELECT 1 FROM beliefs WHERE institution=? LIMIT 1", (institution,)):
        return
    now = time.time()
    for b in STARTER_BELIEFS:
        store.x(
            "INSERT OR IGNORE INTO beliefs(id,institution,topic,defect_class,statement,confidence,"
            "evidence_count,supporting_ids,status,updated_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                b["id"], institution, b["topic"], b["defect_class"], b["statement"],
                b["confidence"], b["evidence_count"], json.dumps(b["supporting_ids"]),
                b["status"], now, now,
            ),
        )
        store.x(
            "INSERT INTO belief_revisions(belief_id,kind,old_statement,new_statement,old_confidence,"
            "new_confidence,reason,ref_id,judge_name,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                b["id"], "formed", "", b["statement"], 0.0, b["confidence"],
                "Initial belief formed from first reviewer precedent.", b["supporting_ids"][0],
                "Dr. Meera Rao", now,
            ),
        )


def _format_belief(row: dict) -> dict:
    revs = store.q(
        "SELECT * FROM belief_revisions WHERE belief_id=? ORDER BY id DESC LIMIT 20",
        (row["id"],),
    )
    for r in revs:
        r["created_iso"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created_at"]))
    return {
        "id": row["id"],
        "institution": row["institution"],
        "topic": row["topic"],
        "defect_class": row["defect_class"],
        "defect_label": review.defect_label(row["defect_class"]),
        "statement": row["statement"],
        "confidence": round(float(row["confidence"]), 2),
        "confidence_pct": int(round(float(row["confidence"]) * 100)),
        "evidence_count": int(row["evidence_count"]),
        "supporting_ids": json.loads(row["supporting_ids"] or "[]"),
        "status": row["status"],
        "updated_at": row["updated_at"],
        "updated_iso": time.strftime("%Y-%m-%d %H:%M", time.localtime(row["updated_at"])),
        "revisions": revs,
    }


def list_beliefs(institution: str = LAB_INST) -> dict:
    ensure_seeded(institution)
    rows = store.q("SELECT * FROM beliefs WHERE institution=? ORDER BY id ASC", (institution,))
    return {
        "institution": institution,
        "bank": _bank(institution),
        "mode": "hindsight" if memory.configured() else "local",
        "beliefs": [_format_belief(r) for r in rows],
    }


def add_evidence(
    belief_id: str,
    evidence_text: str = "",
    doc_ref: str = "",
    institution: str = LAB_INST,
) -> dict:
    t0 = time.perf_counter()
    ensure_seeded(institution)
    rows = store.q("SELECT * FROM beliefs WHERE id=? AND institution=?", (belief_id, institution))
    if not rows:
        raise ValueError(f"Unknown belief '{belief_id}'.")
    b = rows[0]
    supp = json.loads(b["supporting_ids"] or "[]")
    samples = SAMPLE_EVIDENCE.get(belief_id, [])
    if not doc_ref.strip() and not evidence_text.strip():
        idx = max(0, len(supp) - 1) % max(1, len(samples))
        if samples:
            doc_ref, evidence_text = samples[idx]
        else:
            doc_ref = f"evidence_{len(supp) + 1}.pdf"
            evidence_text = f"Supporting document #{len(supp) + 1} consistent with {b['topic']}."
    doc_ref = (doc_ref or f"evidence_{len(supp) + 1}.pdf").strip()
    evidence_text = (evidence_text or f"Supporting evidence from {doc_ref}.").strip()

    old_conf = float(b["confidence"])
    new_conf = min(0.97, round(old_conf + max(0.06, (0.98 - old_conf) * 0.34), 2))
    new_count = int(b["evidence_count"]) + 1
    if doc_ref not in supp:
        supp.append(doc_ref)
    new_status = "strengthened" if new_count >= 2 else "forming"
    now = time.time()

    store.x(
        "UPDATE beliefs SET confidence=?, evidence_count=?, supporting_ids=?, status=?, updated_at=? WHERE id=?",
        (new_conf, new_count, json.dumps(supp), new_status, now, belief_id),
    )
    store.x(
        "INSERT INTO belief_revisions(belief_id,kind,old_statement,new_statement,old_confidence,"
        "new_confidence,reason,ref_id,judge_name,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            belief_id, "evidence", b["statement"], b["statement"],
            old_conf, new_conf, evidence_text, doc_ref, "Memory Evaluator", now,
        ),
    )

    bank = _bank(institution)
    ms = max(1, round((time.perf_counter() - t0) * 1000))
    if memory.configured():
        try:
            memory.note(
                bank,
                f"Belief {belief_id} ({b['topic']}) strengthened by {doc_ref}: {evidence_text} "
                f"(confidence {old_conf:.2f} -> {new_conf:.2f}, evidence count {new_count}).",
                f"belief-ev-{belief_id}-{new_count}",
                ["belief", "evidence"],
            )
        except Exception:  # noqa: BLE001
            memory.record_local_op("learn", bank, f"Belief {belief_id} + {doc_ref}", f"conf {int(new_conf*100)}% (fallback)", ms)
    else:
        memory.record_local_op("learn", bank, f"Belief {belief_id} + {doc_ref}", f"conf {int(new_conf*100)}% ({new_count} docs)", ms)

    updated = store.q("SELECT * FROM beliefs WHERE id=?", (belief_id,))[0]
    return {"ok": True, "belief": _format_belief(updated), "added_ref": doc_ref}


def contradict_belief(
    belief_id: str,
    new_statement: str = "",
    reason: str = "",
    judge_name: str = "Dr. Anil Kumar (IQAC)",
    institution: str = LAB_INST,
) -> dict:
    t0 = time.perf_counter()
    ensure_seeded(institution)
    rows = store.q("SELECT * FROM beliefs WHERE id=? AND institution=?", (belief_id, institution))
    if not rows:
        raise ValueError(f"Unknown belief '{belief_id}'.")
    b = rows[0]
    old_stmt = b["statement"]
    old_conf = float(b["confidence"])

    if not new_statement.strip():
        if belief_id == "B-001":
            new_statement = (
                "Physical wet-ink seal and signature by the Head of the Institution are now mandatory; "
                "digital e-office signatures alone are NOT accepted without a physical stamp."
            )
        else:
            new_statement = (
                "Mixed-audience events only qualify when external community residents form at least 50% "
                "of total participants; student-majority camps are returned."
            )
    reason = (reason or "Contradicting judge ruling superseded prior institution precedent.").strip()
    judge_name = (judge_name or "Judge").strip()
    new_conf = 0.86
    now = time.time()

    # Record a real contradicting ruling in rulings table so provenance stays truthful
    rid = store.next_ruling_id()
    store.x(
        "INSERT INTO rulings(id,institution,department,defect_class,decision,reason,quote,source_file,"
        "standing,created,source_explanation,scope,metric,source_text,judge_name) "
        "VALUES(?,?,?,?,?,?,?,?,1,?,?,?,?,?,?)",
        (
            rid, institution, "All departments", b["defect_class"], "reject",
            f"Contradicting ruling revising {belief_id}: {reason}", "", f"belief_revision_{belief_id}",
            now, "", "institution", review.METRIC_KEY, new_statement, judge_name,
        ),
    )

    store.x(
        "UPDATE beliefs SET statement=?, confidence=?, status='revised', updated_at=? WHERE id=?",
        (new_statement.strip(), new_conf, now, belief_id),
    )
    store.x(
        "INSERT INTO belief_revisions(belief_id,kind,old_statement,new_statement,old_confidence,"
        "new_confidence,reason,ref_id,judge_name,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            belief_id, "revised", old_stmt, new_statement.strip(),
            old_conf, new_conf, reason, rid, judge_name, now,
        ),
    )

    bank = _bank(institution)
    ms = max(1, round((time.perf_counter() - t0) * 1000))
    if memory.configured():
        try:
            memory.note(
                bank,
                f"Belief {belief_id} REVISED by ruling {rid} ({judge_name}). Old: {old_stmt} New: {new_statement} Reason: {reason}",
                f"belief-rev-{belief_id}-{rid}",
                ["belief", "revision", "ruling_event"],
            )
        except Exception:  # noqa: BLE001
            memory.record_local_op("judge", bank, f"Revised {belief_id} via {rid}", "belief flipped (fallback)", ms)
    else:
        memory.record_local_op("judge", bank, f"Revised {belief_id} via {rid}", "belief flipped", ms)

    updated = store.q("SELECT * FROM beliefs WHERE id=?", (belief_id,))[0]
    return {"ok": True, "ruling_id": rid, "belief": _format_belief(updated)}


def reset_beliefs(institution: str = LAB_INST) -> dict:
    ids = [r["id"] for r in store.q("SELECT id FROM beliefs WHERE institution=?", (institution,))]
    for bid in ids:
        store.x("DELETE FROM belief_revisions WHERE belief_id=?", (bid,))
    store.x("DELETE FROM beliefs WHERE institution=?", (institution,))
    ensure_seeded(institution)
    return list_beliefs(institution)


# ---------------- Feature 7: 3-Run Proof Chart metrics ----------------
def proof_chart_data() -> dict:
    """Compute Run 1 -> Run 2 -> Run 3 proof metrics directly from eval/replay_results.json
    and app/rehearsal.json metadata (never hardcoded static numbers in HTML)."""
    rehearsal_meta = {"recorded": "", "rulings": 0, "answers": 0, "available": False}
    if REHEARSAL_FILE.exists():
        t = json.loads(REHEARSAL_FILE.read_text(encoding="utf-8"))
        rehearsal_meta = {
            "available": True,
            "recorded": t.get("recorded") or "",
            "rulings": len(t.get("rulings") or []),
            "answers": len(t.get("answers") or {}),
        }

    if not REPLAY_FILE.exists():
        return {"available": False, "rehearsal": rehearsal_meta, "runs": []}

    raw = json.loads(REPLAY_FILE.read_text(encoding="utf-8"))
    off = raw["off"]["totals"]
    table = raw["table"]["totals"]
    hs = raw["hindsight"]["totals"]
    naive = raw["naive"]["totals"]

    # Derive realistic transparent cost & time formulas directly from the measured document counts:
    # - Human review time: ~4.0 minutes per file left to a human reviewer
    # - Hindsight judgement cost: ~$0.05 per settled document (matching README.md)
    # - Human reviewer time cost: ~$0.50/min ($30/hr equivalent) for total operational cost estimate
    def build_run(label: str, subtitle: str, totals: dict, wrong_val: int, auto_settled: int, is_hs: bool) -> dict:
        left = int(totals["reviewer"])
        minutes = round(left * 4.0)
        # Cost combines human review effort + Hindsight API judgement calls ($0.05 each)
        api_cost = round(auto_settled * 0.05, 2) if is_hs else 0.0
        human_cost = round(minutes * 0.50, 2)
        total_cost = round(api_cost + human_cost, 2)
        return {
            "label": label,
            "subtitle": subtitle,
            "documents": int(totals["documents"]),
            "files_left": left,
            "settled": auto_settled,
            "wrong_decisions": wrong_val,
            "minutes_spent": minutes,
            "cost_usd": total_cost,
            "api_cost_usd": api_cost,
            "human_cost_usd": human_cost,
        }

    r1 = build_run("Run 1", "No memory (baseline)", off, int(off["wrong"]), 0, False)
    r2 = build_run("Run 2", "Naive / blind lookup", naive, int(naive["wrong"]), int(naive["settled_from_memory"]), False)
    r3 = build_run("Run 3", "Hindsight memory + guards", hs, int(hs["wrong"]), int(hs["settled_from_memory"]), True)

    def pct_drop(before: float, after: float) -> int:
        if before <= 0:
            return 0
        return round(((before - after) / before) * 100)

    return {
        "available": True,
        "finished": raw.get("meta", {}).get("finished", ""),
        "source": "eval/replay_results.json",
        "assumptions": "4 min human review/file · $0.50/min reviewer cost · $0.05/Hindsight judgement",
        "rehearsal": rehearsal_meta,
        "table_reference": {
            "files_left": int(table["reviewer"]),
            "wrong_decisions": int(table["wrong"]),
            "settled": int(table["settled_from_memory"]),
        },
        "runs": [r1, r2, r3],
        "reductions": {
            "files_left_vs_run1_pct": pct_drop(r1["files_left"], r3["files_left"]),
            "wrong_vs_run2_pct": pct_drop(r2["wrong_decisions"], r3["wrong_decisions"]),
            "minutes_vs_run1_pct": pct_drop(r1["minutes_spent"], r3["minutes_spent"]),
            "cost_vs_run1_pct": pct_drop(r1["cost_usd"], r3["cost_usd"]),
        },
    }
