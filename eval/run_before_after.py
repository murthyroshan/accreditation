"""Reproduce the before/after numbers.

  python eval/run_before_after.py

1. Starts an empty memory bank.
2. Checks batch 1. The reviewer's rulings (data/batch1/rulings.csv) are applied and retained in Hindsight.
3. Checks batch 2 with memory OFF, then with memory ON.
4. Compares every automatic settlement with the hand-written answer sheet (data/batch2/truth.csv).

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


def main() -> None:
    if not memory.configured():
        sys.exit("HINDSIGHT_API_KEY is not set in app/.env")
    store.init()
    review.reset()
    out = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "bank_epoch": review.epoch(), "runs": [], "rulings": []}

    s1 = review.summary(review.run_batch("batch1", True))
    out["runs"].append(line(s1, "batch 1, memory on (empty)"))
    by_file = {i["file"]: i for i in s1["items"]}
    with open(ROOT / "data" / "batch1" / "rulings.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            res = review.rule_on(by_file[r["file"]]["id"], r["decision"], r["reason"], r["standing"] == "yes")
            out["rulings"].append({"ruling": res["ruling"], "file": r["file"], "decision": r["decision"],
                                   "retained_in_memory": res["retained_in_memory"], "error": res["memory_error"]})
            print(f"  ruling {res['ruling']} on {r['file']}: {r['decision']} (in Hindsight: {res['retained_in_memory']})"
                  + (f"  ERROR {res['memory_error']}" if res["memory_error"] else ""))

    s_off = review.summary(review.run_batch("batch2", False))
    out["runs"].append(line(s_off, "batch 2, memory OFF"))
    s_on = review.summary(review.run_batch("batch2", True))
    out["runs"].append(line(s_on, "batch 2, memory ON"))
    print()
    for i in s_on["items"]:
        if i["route"] in ("memory", "review"):
            sc = f"{i['recall_score']:.2f}" if i["recall_score"] is not None else "  - "
            print(f"  {i['file']:36s} {i['route']:7s} {str(i['decision'] or ''):7s} cite={str(i['cited_ruling'] or '-'):6s} "
                  f"score={sc} expected={i.get('expected_decision')} auto_ok={i.get('may_auto_settle')}")
            print(f"      {i['recall_note']}")
    out["review_load_memory_off"] = s_off["review_load"]
    out["review_load_memory_on"] = s_on["review_load"]
    out["wrong_settlements"] = s_on["wrong_settles"]
    out["auto_settlements_checked"] = s_on["auto_settles_checked"]
    print(f"\nReview load on batch 2: {s_off['review_load']} with memory off, {s_on['review_load']} with memory on. "
          f"Wrong settlements: {s_on['wrong_settles']} of {s_on['auto_settles_checked']} checked against the answer sheet.")
    (ROOT / "eval" / "results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
