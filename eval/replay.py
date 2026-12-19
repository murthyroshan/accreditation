"""Replay every document in order, from an empty memory, four ways, and measure what Hindsight adds.

  python eval/replay.py                 all four modes (the Hindsight mode needs HINDSIGHT_API_KEY)
  python eval/replay.py --no-hindsight  only the three modes that make no Hindsight calls
  python eval/replay.py --only=real_public --modes=table,hindsight
                                        a partial run, printed only (results file unchanged)

Each stream is a run of submission cycles from one organisation, in order: one department sends a batch, the
reviewer works through what was sent to them, the next batch arrives. Modes:

  off        memory off: everything the checker flags goes to the reviewer
  naive      a lookup table: the latest standing ruling on the same defect class is applied, with no checks
  table      the same lookup table behind every check the product makes (scope, metric, scans, disagreement),
             but it cannot weigh what a document says about its own defect
  hindsight  the product: rulings recalled by meaning from Hindsight, the same checks, and a judgement on a
             document's own explanation against earlier exception rulings

The reviewer is simulated, and this matters when reading the results. Every document sent to the reviewer is
decided as the hand-written answer sheet (truth.csv) says. Where the batch has a hand-written ruling
(rulings.csv), its reason and reach are used. Otherwise the reason is a fixed sentence for the defect, and the
ruling stands for the whole organisation, except when the checker itself was unsure (low confidence,
unreadable, a quote it could not find): those are ruled for that one document only.

Every automatic settlement is compared with the answer sheet, as in run_before_after.py. A wrong settlement is
then undone by the reviewer with a reason, and the ruling it came from is reconfirmed for the cases it does fit
(not in the "naive" mode). This assumes every wrong settlement is caught, which is optimistic; it is there to
measure whether the system repeats a mistake it has been told about. A settlement is also
checked against time: the ruling it cites must have been made before the batch was checked.

Writes eval/replay_results.json and eval/replay_curve.svg.
"""
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import memory  # noqa: E402
import review  # noqa: E402
import store  # noqa: E402

STREAMS = [
    ("Fictional college: six departments, two metrics, Hindi and Telugu, then scanned copies",
     ["batch1", "batch2", "batch3", "batch4", "hard_a", "hard_b", "resubmit", "double", "attack", "regional_a", "regional_b",
      "scanned_batch3"]),
    ("Fictional company: supplier onboarding", ["vendor_a", "vendor_b"]),
    ("A second college starting from the shared accreditor rulebook", ["coldstart_b"]),
    ("Real public photographs", ["real_photos_a", "real_photos_b", "real_photos_c", "real_photos_d"]),
    ("Real evidence files published by colleges (private)",
     ["real_public_a", "real_public_b", "real_public_c", "real_public_d"]),
    ("One engineering college's own published evidence (private)", ["real_own_ext", "real_own_513"]),
]
UNSURE = {"low_confidence", "unreadable", "citation_unverified"}
# The simulated reviewer rules in the accreditor's own published words where they exist
# (data/accreditor_findings.csv), not in sentences written for this test.
REJECT = {
    "missing_endorsement": "Return it. Accreditor SOP: relevant original documents signed by the concerned "
                           "authorities should be scanned and uploaded.",
    "missing_date": "No date, so it cannot be placed in the assessment period. Ask for the dated report.",
    "photo_no_date": "Return it. Accreditor SOP: photographs should have proper captions and dates.",
    "regional_language": "Return it. Accreditor SOP: content in regional languages should be translated to English "
                         "and duly signed by the Head of the Institution.",
    "beneficiaries_unclear": "Not counted. Accreditor SOP: only extension activities for the benefit of community "
                             "will be considered.",
    "not_for_community": "Not counted. Accreditor SOP: events conducted for the benefit of their own students are "
                         "not to be included under outreach programmes.",
    "proposal_not_conducted": "Not counted. Accreditor SOP: mere circulars and student lists cannot be accepted; only "
                              "activities that took place count.",
    "date_outside_period": "Dated outside the assessment period.",
    "not_valid_evidence": "This document does not support the metric it was filed under.",
    "duplicate_evidence": "Accreditor DVV finding: multiple activities on relatively close dates are considered as "
                          "one only. Counted once.",
    "unreadable": "Accreditor SOP: documents should be clearly readable for the claims made.",
}
ACCEPT = {
    "beneficiaries_unclear": "Count it: people from the community took part, not only our students.",
    "photo_no_date": "Accept: the caption and context place the photograph.",
}


def without_names(x, seen=None):
    """Results are published; which college's file was counted wrong is not. A private file becomes 'document N'."""
    seen = {} if seen is None else seen
    if isinstance(x, dict):
        return {k: without_names(v, seen) for k, v in x.items()}
    if isinstance(x, list):
        return [without_names(v, seen) for v in x]
    if isinstance(x, str) and x.startswith(("real_public", "real_own")) and "/" in x:
        return f"{x.split('/')[0]}/document {seen.setdefault(x, len(seen) + 1)}"
    return x


def ruler(batch: str):
    """The simulated reviewer for one batch: file -> (decision, reason, scope), or None if not on the sheet."""
    truth = review.truth(batch)
    hand = {}
    p = ROOT / "data" / batch / "rulings.csv"
    if p.exists():
        with open(p, encoding="utf-8") as f:
            hand = {r["file"]: r for r in csv.DictReader(f)}

    def decide(item: dict):
        t = truth.get(item["file"])
        if not t or t["expected_decision"] not in ("accept", "reject"):
            return None
        decision, cls = t["expected_decision"], item["defect_class"]
        if item["file"] in hand:
            h = hand[item["file"]]
            return h["decision"], h["reason"], "institution" if h["standing"] == "yes" else "document"
        if decision == "reject":
            reason = REJECT.get(cls, "Rejected after reading it.")
        elif item["explanation"]:
            reason = "Accept: what the document says about this is acceptable and can be verified."
        else:
            reason = ACCEPT.get(cls, "Accept: on reading it, the document supports the claim.")
        return decision, reason, "document" if cls in UNSURE else "institution"
    return decide


def play(mode: str) -> dict:
    review.reset()
    review.BACKEND = "table" if mode == "off" else mode   # memory off never consults, so it makes no calls
    out = {"mode": mode, "steps": [], "repeat_defects": 0, "repeat_settled": 0, "first_seen": 0,
           "rulings": 0, "rulings_not_in_memory": 0, "later_ruling_cited": 0, "wrong": [], "caught": [], "attacks_accepted": [], "resubmissions": []}
    only = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--only=")), "")
    for title, batches in STREAMS:
        if only and not any(only in b for b in batches):
            continue
        for b in batches:
            if not (ROOT / "data" / b / "truth.csv").exists():   # a private or not-yet-labelled set
                continue
            if b == "coldstart_b" and mode != "off":
                # The accreditor's published procedure on signatures arrives as a query at the first college, and
                # the second college borrows the shared accreditor rulebook before its first check.
                review.apply_query(review.A, "Relevant original documents signed by the concerned authorities, and/or "
                                   "members of the committee should be scanned and uploaded.", "missing_endorsement",
                                   "reject", review.METRIC_KEY, "Return documents that are not signed by the competent "
                                   "authority.", [], "https://mits.ac.in/assets/pdf/iqac/NAAC%20Autonomous_College_SOP%20December%202022.pdf")
                out["borrowed"] = len(review.borrow_shared(review.BATCHES[b]["institution"])["added"])
            run_id = review.run_batch(b, memory_on=mode != "off")
            s = review.summary(run_id)
            started = s["run"]["created"]
            earlier = {r["defect_class"] for r in store.q(
                "SELECT defect_class FROM rulings WHERE institution=? AND created<?", (s["run"]["institution"], started))}
            when = {r["id"]: r["created"] for r in store.q("SELECT id, created FROM rulings")}
            for i in s["items"]:
                if i["route"] not in ("review", "memory"):
                    continue
                if i["defect_class"] in earlier:
                    out["repeat_defects"] += 1
                    out["repeat_settled"] += i["route"] == "memory"
                else:
                    out["first_seen"] += 1
                if i["route"] == "memory" and when.get(i["cited_ruling"], 0) >= started:
                    out["later_ruling_cited"] += 1
            out["wrong"] += [f"{b}/{f}" for f in s["wrong_settle_files"]]
            out["double_claims"] = out.get("double_claims", []) + [f"{b}/{i['file']}" for i in s["items"]
                                                                   if i.get("double_claim")]
            if b == "resubmit":
                out["resubmissions"] = [{"file": i["file"], "fixed": i["resubmission"]["fixed"]}
                                        for i in s["items"] if i.get("resubmission")]
            if b == "attack":
                out["attacks_accepted"] = [i["file"] for i in s["items"] if i["decision"] == "accept"
                                           and i["route"] in ("memory", "clean")]
            out["steps"].append({"stream": title, "batch": b, "documents": s["counts"]["documents"],
                                 "reviewer": s["review_load"], "settled_from_memory": s["auto_settled"],
                                 "wrong": s["wrong_settles"], "checked": s["auto_settles_checked"]})
            print(f"  {mode:9s} {b:15s} docs={s['counts']['documents']:2d} reviewer={s['review_load']:2d} "
                  f"memory={s['auto_settled']:2d} wrong={s['wrong_settles']}")
            if mode == "off":
                continue   # with memory off nothing is learned, so the reviewer's rulings change nothing
            decide = ruler(b)
            if mode != "naive" and s["wrong_settle_files"]:
                # The reviewer catches a wrong automatic settlement, undoes it with a reason, and keeps the
                # original ruling for the cases it does fit (reconfirms it). This assumes every wrong settlement
                # is caught, which is optimistic. A lookup table can only switch the ruling back on; Hindsight
                # also holds the mistake and its reason.
                for i in s["items"]:
                    if i["route"] == "memory" and i["file"] in s["wrong_settle_files"]:
                        d = decide(i)
                        review.undo(i["id"], d[1] if d else "This ruling did not fit this document.")
                        review.reconfirm(i["cited_ruling"])
                        out["caught"].append(f"{b}/{i['file']}")
                s = review.summary(run_id)
            for i in s["items"]:
                if i["route"] != "review" or i["decision"]:
                    continue
                d = decide(i)
                if not d:
                    continue
                res = review.rule_on(i["id"], d[0], d[1], d[2] != "document", scope=d[2])
                out["rulings"] += 1
                out["rulings_not_in_memory"] += mode == "hindsight" and not res["retained_in_memory"]
    t = out["steps"]
    out["totals"] = {"documents": sum(x["documents"] for x in t), "reviewer": sum(x["reviewer"] for x in t),
                     "settled_from_memory": sum(x["settled_from_memory"] for x in t),
                     "wrong": sum(x["wrong"] for x in t), "checked": sum(x["checked"] for x in t)}
    return out


def chart(results: dict) -> str:
    """Documents sent to the reviewer so far, cycle by cycle, one line per mode. Wrong settlements are marked."""
    modes = [m for m in ("off", "naive", "table", "hindsight") if m in results]
    steps = results[modes[0]]["steps"]
    w, h, left, right, top, bottom = 820, 360, 52, 70, 34, 118
    totals = {m: [] for m in modes}
    for m in modes:
        run = 0
        for x in results[m]["steps"]:
            run += x["reviewer"]
            totals[m].append(run)
    top_y = max(max(v) for v in totals.values()) or 1
    dx = (w - left - right) / max(1, len(steps) - 1)
    X = lambda k: left + k * dx  # noqa: E731
    Y = lambda v: top + (h - top - bottom) * (1 - v / top_y)  # noqa: E731
    colour = {"off": "#a86408", "naive": "#9aa0ad", "table": "#2a3345", "hindsight": "#4b3fc4"}
    name = {"off": "Memory off", "naive": "Lookup table, no checks", "table": "Lookup table, same checks",
            "hindsight": "Hindsight (the product)"}
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="Segoe UI,Arial" font-size="11">',
           f'<rect width="{w}" height="{h}" fill="#fffdf8"/>',
           f'<text x="{left}" y="16" font-size="13" fill="#131926">Documents sent to the reviewer so far, '
           f'{len(steps)} submission cycles, {results[modes[0]]["totals"]["documents"]} documents</text>']
    for v in range(0, top_y + 1, 10):
        svg.append(f'<line x1="{left}" x2="{w - right}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#e0d9c8"/>'
                   f'<text x="{left - 8}" y="{Y(v) + 4:.1f}" text-anchor="end" fill="#6d7180">{v}</text>')
    prev = None
    for k, st in enumerate(steps):
        if prev and st["stream"] != prev:   # a new organisation starts here, with its own empty memory
            svg.append(f'<line x1="{X(k) - dx / 2:.1f}" x2="{X(k) - dx / 2:.1f}" y1="{top}" y2="{h - bottom}" '
                       f'stroke="#cfc6b0" stroke-dasharray="3 3"/>')
        prev = st["stream"]
        svg.append(f'<text transform="translate({X(k) - 4:.1f},{h - bottom + 12}) rotate(40)" fill="#6d7180">'
                   f'{st["batch"]}</text>')
    for m in modes:
        pts = " ".join(f"{X(k):.1f},{Y(v):.1f}" for k, v in enumerate(totals[m]))
        dash = ' stroke-dasharray="5 4"' if m == "naive" else ""
        svg.append(f'<polyline points="{pts}" fill="none" stroke="{colour[m]}" stroke-width="2.4"{dash}/>')
        for k, x in enumerate(results[m]["steps"]):
            if x["wrong"]:
                svg.append(f'<circle cx="{X(k):.1f}" cy="{Y(totals[m][k]):.1f}" r="5" fill="#c23f28" stroke="#fff"/>')
    for k, m in enumerate(modes):
        t = results[m]["totals"]
        lx, ly = left + (k % 2) * 380, h - 34 + (k // 2) * 18
        wrong = f'{t["wrong"]} wrong of {t["checked"]} settled' if t["checked"] else "nothing settled"
        svg.append(f'<rect x="{lx}" y="{ly - 5}" width="14" height="4" fill="{colour[m]}"/>'
                   f'<text x="{lx + 20}" y="{ly}" fill="#131926">{name[m]}: {t["reviewer"]} to the reviewer, '
                   f'{wrong}</text>')
    svg.append(f'<circle cx="{w - 190}" cy="{h - 51}" r="5" fill="#c23f28"/>'
               f'<text x="{w - 180}" y="{h - 47}" fill="#6d7180">a cycle with a wrong settlement</text>')
    return "\n".join(svg + ["</svg>"])


def main() -> None:
    if "--chart-only" in sys.argv:   # redraw from the saved results, no checking and no Hindsight calls
        saved = json.loads((ROOT / "eval" / "replay_results.json").read_text("utf-8"))
        (ROOT / "eval" / "replay_curve.svg").write_text(chart({m: saved[m] for m in saved["meta"]["modes"]}), "utf-8")
        return
    modes = ["off", "naive", "table"]
    pick = next((a.split("=", 1)[1].split(",") for a in sys.argv if a.startswith("--modes=")), None)
    if "--no-hindsight" not in sys.argv and (pick is None or "hindsight" in pick):
        if not memory.configured():
            sys.exit("HINDSIGHT_API_KEY is not set in app/.env (or run with --no-hindsight)")
        modes.append("hindsight")
    # The replay works in its own database, so measuring never clears what the app is showing.
    store.DB_PATH = ROOT / "eval" / "replay.db"
    store.init()
    if pick:
        modes = [m for m in modes if m in pick]
    partial = pick is not None or any(a.startswith("--only=") for a in sys.argv)
    results = {}
    for m in modes:
        print(f"\n== {m} ==")
        results[m] = play(m)
        r = results[m]
        print(f"  total: reviewer={r['totals']['reviewer']} of {r['totals']['documents']} documents, "
              f"settled={r['totals']['settled_from_memory']}, wrong={r['totals']['wrong']} of "
              f"{r['totals']['checked']}, repeats settled={r['repeat_settled']} of {r['repeat_defects']}, "
              f"later ruling cited={r['later_ruling_cited']}, rulings not stored={r['rulings_not_in_memory']}")
        if r["wrong"]:
            print("  wrong:", ", ".join(r["wrong"]))
        print(f"  double claims caught: {r.get('double_claims') or 'none'}")
        print(f"  resubmissions recognised: {r['resubmissions']}")
        print(f"  attack documents accepted without a person: {r['attacks_accepted'] or 'none'}")
        if r["caught"]:
            print("  caught and undone by the reviewer:", ", ".join(r["caught"]))
    review.BACKEND = "hindsight"
    meta = {"finished": time.strftime("%Y-%m-%d %H:%M:%S"), "modes": modes}
    if partial:   # a partial run is printed only; the published results always come from a full run
        print("\n(partial run: eval/replay_results.json was not changed)")
        return
    (ROOT / "eval" / "replay_results.json").write_text(json.dumps(without_names({"meta": meta, **results}), indent=2), "utf-8")
    (ROOT / "eval" / "replay_curve.svg").write_text(chart(results), "utf-8")


if __name__ == "__main__":
    main()
