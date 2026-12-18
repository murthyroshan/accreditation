"""Reproduce the before/after numbers.

  python eval/run_before_after.py

Runs each sequence on its own empty memory bank:
  synthetic reports   batch1 -> batch2 -> batch3 -> batch4 (a different metric) -> scanned copies of batch3
  Hindi and Telugu    regional_a -> regional_b (same institution, so the same memory bank)
  real public photos  real_photos_a -> real_photos_b
  (and, if the private files are present, real published college evidence)

For each sequence: check the first batch and apply the reviewer's rulings (rulings.csv), which are retained in
Hindsight. Every later batch is checked with memory OFF and with memory ON, and any rulings for that batch
are then applied before the next one. Every automatic settlement is compared with the hand-written answer
sheet (truth.csv).

Prints the numbers exactly as measured and writes eval/results.json.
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


def line(s: dict, label: str) -> dict:
    c = s["counts"]
    row = {"run": label, "documents": c["documents"], "passed": c["clean"], "rejected_by_rule": c["rule"],
           "sent_to_reviewer": c["review"], "settled_from_memory": c["memory"],
           "wrong_settlements": s["wrong_settles"], "wrong_files": s["wrong_settle_files"]}
    print(f"{label:34s} docs={row['documents']:2d} passed={row['passed']} rule={row['rejected_by_rule']} "
          f"reviewer={row['sent_to_reviewer']} memory={row['settled_from_memory']} wrong={row['wrong_settlements']}")
    return row


def apply_rulings(out: dict, batch: str, s: dict) -> None:
    p = ROOT / "data" / batch / "rulings.csv"
    if not p.exists():
        return
    by_file = {i["file"]: i for i in s["items"]}
    with open(p, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            it = by_file[r["file"]]
            if it["route"] != "review" or it["decision"]:
                print(f"  (no ruling needed on {r['file']}: it was {it['route']})")
                continue
            res = review.rule_on(it["id"], r["decision"], r["reason"], r["standing"] == "yes")
            out["rulings"].append({"ruling": res["ruling"], "file": r["file"], "decision": r["decision"],
                                   "retained_in_memory": res["retained_in_memory"], "error": res["memory_error"]})
            print(f"  ruling {res['ruling']} on {r['file']}: {r['decision']} (in Hindsight: {res['retained_in_memory']})"
                  + (f"  ERROR {res['memory_error']}" if res["memory_error"] else ""))


def sequence(out: dict, batches: list[str], title: str) -> None:
    print(f"\n== {title} ==")
    first = review.summary(review.run_batch(batches[0], True))
    out["runs"].append(line(first, f"{batches[0]}, memory on (empty)"))
    apply_rulings(out, batches[0], first)
    agree = total = 0
    counted = [first]
    steps = []
    for b in batches[1:]:
        s_off = review.summary(review.run_batch(b, False))
        out["runs"].append(line(s_off, f"{b}, memory OFF"))
        s_on = review.summary(review.run_batch(b, True))
        out["runs"].append(line(s_on, f"{b}, memory ON"))
        for i in s_on["items"]:
            if i["route"] in ("memory", "review"):
                sc = f"{i['recall_score']:.2f}" if i["recall_score"] is not None else "  - "
                print(f"  {i['file'][:40]:40s} {i['route']:7s} {str(i['decision'] or ''):7s} "
                      f"cite={str(i['cited_ruling'] or '-'):6s} score={sc} expected={i.get('expected_decision')} "
                      f"auto_ok={i.get('may_auto_settle')}")
                print(f"      {i['recall_note']}")
        steps.append({"batch": b, "review_load_memory_off": s_off["review_load"],
                      "review_load_memory_on": s_on["review_load"], "settled_from_memory": s_on["auto_settled"],
                      "wrong_settlements": s_on["wrong_settles"], "wrong_files": s_on["wrong_settle_files"],
                      "auto_settlements_checked": s_on["auto_settles_checked"]})
        print(f"  Review load on {b}: {s_off['review_load']} with memory off, {s_on['review_load']} with memory on. "
              f"Wrong settlements: {s_on['wrong_settles']} of {s_on['auto_settles_checked']} checked.")
        counted.append(s_off)
        apply_rulings(out, b, s_on)
    # how often the checker's defect class agrees with the hand label
    for s in counted:
        t = review.truth(s["run"]["batch"])
        for i in s["items"]:
            if t[i["file"]]["defect_class"] == "unverified":   # pages not hand-checked: left out of the count
                continue
            total += 1
            agree += (i["defect_class"] or "none") == t[i["file"]]["defect_class"]
    out["sequences"].append({"title": title, "batches": batches, "steps": steps,
                             "checker_class_matches_hand_label": agree, "documents_hand_labelled": total})
    print(f"  Checker's defect class matched the hand label on {agree} of {total} documents.")


def main() -> None:
    if not memory.configured():
        sys.exit("HINDSIGHT_API_KEY is not set in app/.env")
    store.DB_PATH = ROOT / "eval" / "evaluation.db"   # its own database, never the app's
    store.init()
    review.reset()
    out = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "bank_epoch": review.epoch(), "runs": [], "rulings": [],
           "sequences": []}
    sequence(out, ["batch1", "batch2", "batch3", "batch4", "scanned_batch3"],
             "Synthetic reports (one fictional institution, four departments, two metrics, then scanned copies)")
    if (ROOT / "data" / "regional_a").exists():     # same institution and memory bank as the sequence above
        sequence(out, ["regional_a", "regional_b"], "Hindi and Telugu documents (same institution)")
    if (ROOT / "data" / "vendor_a").exists():
        sequence(out, ["vendor_a", "vendor_b"], "A different field: supplier onboarding documents (fictional company)")
    sequence(out, ["real_photos_a", "real_photos_b"], "Real public photographs (Wikimedia Commons)")
    if (ROOT / "data" / "real_public_a").exists():   # private files, not in the repository
        sequence(out, ["real_public_a", "real_public_b"],
                 "Real evidence files published by colleges (private; sources in data/real_public_sources.csv)")
    (ROOT / "eval" / "results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
