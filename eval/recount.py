"""What two later rules change in the saved replay, without paying for a new one.

  python eval/recount.py      needs eval/replay.db from python eval/replay.py; writes eval/recount.json

Two rules came after the measured run: a file may pass unseen only if it shows who outside the college benefited
(or, for skills programmes, is more than one photo or certificate), and an undated photo is never settled from
memory. This reads every file again under the new rules and moves it accordingly. It is a recount, not a new run:
a file that changed is counted as read by a person, although memory might have settled some of them.
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import engine  # noqa: E402
import review  # noqa: E402


def main() -> None:
    c = sqlite3.connect(f"file:{(ROOT / 'eval' / 'replay.db').as_posix()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    rows = [dict(r) for r in c.execute("SELECT i.*, r.batch FROM items i JOIN runs r ON r.id=i.run_id")]
    saved = json.loads((ROOT / "eval" / "replay_results.json").read_text(encoding="utf-8"))
    settled_ids = {r["id"] for r in rows if r["route"] == "memory" or r["settled_by"]}
    wrong_names = set(saved["hindsight"]["wrong"])
    packs, now = engine.load_packs(), {}
    for b in dict.fromkeys(r["batch"] for r in rows if r["route"] == "clean"):
        cfg = review.BATCHES[b]
        key = cfg.get("metric", review.METRIC_KEY)
        files = sorted(p for p in review.batch_dir(b).iterdir() if p.suffix.lower() in review.MIME)
        for f, (_, out) in zip(files, review.read_all(files, key, packs[key], cfg.get("period", review.PERIOD))):
            now[b, f.name] = out["route"]
    result = {}
    for name in ("all", "real"):
        rs = [r for r in rows if name == "all" or r["batch"].startswith("real_")]
        should = {r["id"]: review.truth(r["batch"])[r["file"]]["expected_decision"] for r in rs}
        passed = [r for r in rs if r["route"] == "clean"]
        still = [r for r in passed if now[r["batch"], r["file"]] == "clean"]
        settled = [r for r in rs if r["id"] in settled_ids]
        kept = [r for r in settled if r["defect_class"] != "photo_no_date"]
        off = sum(s["reviewer"] for s in saved["off"]["steps"] if name == "all" or s["batch"].startswith("real_"))
        on = sum(s["reviewer"] for s in saved["hindsight"]["steps"] if name == "all" or s["batch"].startswith("real_"))
        held, photos = len(passed) - len(still), len(settled) - len(kept)
        count = lambda xs: sum(r["settled_by"] is not None and r["settled_by"] != "" for r in xs)  # noqa: E731
        result[name] = {
            "documents": len(rs),
            "before": {"without_memory": off, "with_memory": on, "settled": len(settled), "wrong": count(settled),
                       "passed_unseen": len(passed), "passed_bad": sum(should[r["id"]] == "reject" for r in passed)},
            "after": {"without_memory": off + held, "with_memory": on + held + photos, "settled": len(kept),
                      "wrong": count(kept), "passed_unseen": len(still),
                      "passed_bad": sum(should[r["id"]] == "reject" for r in still)}}
    assert result["all"]["before"]["wrong"] == len(wrong_names)
    (ROOT / "eval" / "recount.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
