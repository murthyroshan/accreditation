"""Reproduce the before/after numbers.

  python eval/run_before_after.py

Runs two sequences, each on its own empty memory bank:
  synthetic reports   batch1 -> batch2
  real public photos  real_photos_a -> real_photos_b

For each: check the first batch, apply the reviewer's rulings (rulings.csv) and retain them in Hindsight, then
check the second batch with memory OFF and with memory ON. Every automatic settlement is compared with the
hand-written answer sheet (truth.csv).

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


def sequence(out: dict, first: str, second: str, title: str) -> None:
    """Check `first`, apply its reviewer rulings, then check `second` with memory off and on."""
    print(f"\n== {title} ==")
    s1 = review.summary(review.run_batch(first, True))
    out["runs"].append(line(s1, f"{first}, memory on (empty)"))
    by_file = {i["file"]: i for i in s1["items"]}
    with open(ROOT / "data" / first / "rulings.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            res = review.rule_on(by_file[r["file"]]["id"], r["decision"], r["reason"], r["standing"] == "yes")
            out["rulings"].append({"ruling": res["ruling"], "file": r["file"], "decision": r["decision"],
                                   "retained_in_memory": res["retained_in_memory"], "error": res["memory_error"]})
            print(f"  ruling {res['ruling']} on {r['file']}: {r['decision']} (in Hindsight: {res['retained_in_memory']})"
                  + (f"  ERROR {res['memory_error']}" if res["memory_error"] else ""))
    s_off = review.summary(review.run_batch(second, False))
    out["runs"].append(line(s_off, f"{second}, memory OFF"))
    s_on = review.summary(review.run_batch(second, True))
    out["runs"].append(line(s_on, f"{second}, memory ON"))
    for i in s_on["items"]:
        if i["route"] in ("memory", "review"):
            sc = f"{i['recall_score']:.2f}" if i["recall_score"] is not None else "  - "
            print(f"  {i['file'][:40]:40s} {i['route']:7s} {str(i['decision'] or ''):7s} cite={str(i['cited_ruling'] or '-'):6s} "
                  f"score={sc} expected={i.get('expected_decision')} auto_ok={i.get('may_auto_settle')}")
            print(f"      {i['recall_note']}")
    # how often the checker's defect class agrees with the hand label, across both batches
    agree = total = 0
    for s in (s1, s_off):
        t = review.truth(s["run"]["batch"])
        for i in s["items"]:
            total += 1
            agree += (i["defect_class"] or "none") == t[i["file"]]["defect_class"]
    res = {"first": first, "second": second, "review_load_memory_off": s_off["review_load"],
           "review_load_memory_on": s_on["review_load"], "settled_from_memory": s_on["auto_settled"],
           "wrong_settlements": s_on["wrong_settles"], "wrong_files": s_on["wrong_settle_files"],
           "auto_settlements_checked": s_on["auto_settles_checked"],
           "checker_class_matches_hand_label": agree, "documents": total}
    out["sequences"].append({"title": title, **res})
    print(f"  Review load on {second}: {s_off['review_load']} with memory off, {s_on['review_load']} with memory on. "
          f"Wrong settlements: {s_on['wrong_settles']} of {s_on['auto_settles_checked']} checked. "
          f"Checker's defect class matched the hand label on {agree} of {total} documents.")


def main() -> None:
    if not memory.configured():
        sys.exit("HINDSIGHT_API_KEY is not set in app/.env")
    store.init()
    review.reset()
    out = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "bank_epoch": review.epoch(), "runs": [], "rulings": [],
           "sequences": []}
    sequence(out, "batch1", "batch2", "Synthetic reports (fictional institution A)")
    sequence(out, "real_photos_a", "real_photos_b", "Real public photographs (Wikimedia Commons)")
    (ROOT / "eval" / "results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
