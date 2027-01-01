"""A sealed exam for "Would this be refused?": claims written by someone who never saw the map, marked by code.

    python eval/map_exam.py <exam.json>              run Hindsight (about $0.05 a claim), the plain prompt and the word match
    python eval/map_exam.py <exam.json> --free       only the two that cost nothing
    python eval/map_exam.py <exam.json> --first 10   ask only the first ten claims
    python eval/map_exam.py <exam.json> --open       show every claim beside its answers, once it is over

Beside the exam lies second.json, the answers of a second examiner who did not see the first one's. A claim the two
disagree on has no clear right answer, so the score is given on all claims and on the agreed ones.

Until --open it prints totals only, so the person who built the app stays blind. The exam's fingerprint is kept with the
result: if a claim or an answer is changed later, the numbers no longer belong to it. Answers are saved one by one, and a
claim already answered is never asked, or paid for, again.
"""
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import rejections  # noqa: E402
import store  # noqa: E402

REASONS: dict[str, dict] = {}


def by_hindsight(claim: str) -> str:
    out = rejections.would_refuse(claim)
    REASONS[claim] = {**out, "refusal": (out["refusal"] or {}).get("id", "")}     # a miss can be studied without paying twice
    return out["readers"]["hindsight"]["verdict"]


def by_prompt(claim: str) -> str:
    """Gemini with the whole map in one prompt and no memory. In the app this is the second reader."""
    (EXAM.parent / "answers").mkdir(exist_ok=True)
    said = rejections.second_reader(claim, EXAM.parent / "answers", tries=4)
    if not said:
        raise RuntimeError("Gemini did not answer.")
    return said["verdict"]


def by_words(claim: str) -> str:
    """What a search box could do: refused when a claim shares two telling words with a kind of refusal."""
    words = lambda s: {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", s.lower())}  # noqa: E731
    kinds = [words(p["name"] + " " + p["rule"] + " " + " ".join(p["quotes"])) for p in rejections.patterns().values()]
    return "refused" if any(sum(w in k and sum(w in x for x in kinds) <= 4 for w in words(claim)) >= 2 for k in kinds) else "fine"


def both(exam: list[dict], ans: dict) -> str:
    """What the app answers: only when its two readers agree. Sending a claim to a person is never counted as right."""
    done = [(e["answer"], ans["hindsight"][str(e["id"])], ans["prompt"][str(e["id"])]) for e in exam if str(e["id"]) in ans["hindsight"]]
    same = [(a, h) for a, h, p in done if h == p]
    return (f"answers {len(same)} of {len(done)}, right on {sum(a == h for a, h in same)} of those; {len(done) - len(same)} go to a person; "
            f"refusals called fine {sum(a == 'refused' and h == 'fine' for a, h in same)}, good claims called refused {sum(a == 'fine' and h == 'refused' for a, h in same)}")


def the_app(exam: list[dict], ans: dict) -> str:
    """What the page really answered, missing-facts check included. Only where every reader and check had answered."""
    full = [(e["answer"], rejections.READS.get(r["verdict"], "person")) for e in exam
            if (r := ans.get("reasons", {}).get(str(e["id"]))) and r.get("facts_checked") and r["readers"]["gemini"]]
    said = [(a, v) for a, v in full if v != "person"]
    return (f"answers {len(said)} of {len(full)}, right on {sum(a == v for a, v in said)} of those; {len(full) - len(said)} go to a person; "
            f"called fine when it was not {sum(v == 'fine' != a for a, v in said)}, good claims called refused {sum(a == 'fine' and v == 'refused' for a, v in said)}, "
            f"good claims asked a question {sum(a == 'fine' and v == 'depends' for a, v in said)}")


def marks(exam: list[dict], got: dict[str, str]) -> dict:
    done = [(e["answer"], got[str(e["id"])]) for e in exam if str(e["id"]) in got]
    return {"answered": len(done), "right": sum(a == b for a, b in done),
            "by_answer": {k: f"{sum(a == b == k for a, b in done)} of {sum(a == k for a, _ in done)}" for k in ("refused", "fine", "depends")},
            "refusal_missed": sum(a == "refused" and b == "fine" for a, b in done), "false_alarm": sum(a == "fine" and b == "refused" for a, b in done)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    EXAM = Path(sys.argv[1]).resolve()
    exam, seal = json.loads(EXAM.read_text(encoding="utf-8")), hashlib.sha256(EXAM.read_bytes()).hexdigest()
    saved = EXAM.with_name("exam_answers.json")
    ans = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {"seal": seal, "map": rejections._bank()}
    if ans["seal"] != seal:
        sys.exit("The exam was changed after it was first run.")
    if "--first" in sys.argv:
        exam = exam[:int(sys.argv[sys.argv.index("--first") + 1])]
    if "--open" in sys.argv:
        for e in exam:
            print(f"{e['id']:2} want {e['answer']:8}", {k: ans[k].get(str(e['id'])) for k in ("hindsight", "prompt", "words") if k in ans}, e["claim"], "|", e["reason"], "| Hindsight:", ans.get("reasons", {}).get(str(e["id"]), "not kept"))
        sys.exit()
    store.DB_PATH = Path(tempfile.gettempdir()) / f"map-exam-{seal[:8]}.db"      # never the demo's own database
    store.init()
    for name, fn in (("words", by_words), ("prompt", by_prompt), *(() if "--free" in sys.argv else (("hindsight", by_hindsight),))):
        got = ans.setdefault(name, {})
        for e in exam:
            if str(e["id"]) in got:
                continue
            try:
                got[str(e["id"])] = fn(e["claim"])
            except Exception as err:  # noqa: BLE001
                print(name, "stopped:", str(err).splitlines()[0][:120])
                break
            if e["claim"] in REASONS:
                ans.setdefault("reasons", {})[str(e["id"])] = REASONS[e["claim"]]
            saved.write_text(json.dumps(ans, indent=1), encoding="utf-8")
    second = json.loads(EXAM.with_name("second.json").read_text(encoding="utf-8"))
    agreed = [e for e in exam if second[str(e["id"])]["answer"] == e["answer"]]
    print("exam", seal[:16], "|", len(exam), "claims,", len(agreed), "with both examiners agreeing | map", ans["map"])
    for name in ("words", "prompt", "hindsight"):
        if ans.get(name):
            print(f"{name:10} all   ", marks(exam, ans[name]))
            print(f"{'':10} agreed", marks(agreed, ans[name]))
    if ans.get("hindsight") and ans.get("prompt"):
        print("two readers   ", both(exam, ans))
        print("the app       ", the_app(exam, ans))
