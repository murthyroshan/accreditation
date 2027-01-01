"""Three readers sorted the Rejection Map's refusals separately. How far do they agree?

    python eval/sorting_check.py            compare them
    python eval/sorting_check.py --adopt    keep a kind only where at least two of the three chose it

All three were AI models, not people. Two of them had only the sentences and the list of kinds, not the first sorting. Agreement is counted on
each refusal's whole answer (the same kinds, or none) and on sharing at least one kind; kappa takes out agreement by luck.
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_map as B  # noqa: E402

refused = [f for f in json.loads((B.LETTERS / "_findings.json").read_text(encoding="utf-8")) if f["kind"] == "not_counted"]
sorting = json.loads((B.LETTERS / "_patterns_first.json").read_text(encoding="utf-8"))
who = {"reader 1, who made the kinds": [frozenset(sorting.get(B.key(f["quote"]), [])) for f in refused]}
for name, path in (("reader 2", "_labels_reader1.json"), ("reader 3", "_labels_reader2.json")):
    given = json.loads((B.LETTERS / path).read_text(encoding="utf-8"))
    who[name] = [frozenset(given[str(k)]) for k in range(len(refused))]


def compare(a: list, b: list) -> str:
    n = len(a)
    same = sum(x == y for x, y in zip(a, b))
    share = sum(x == y or bool(x & y) for x, y in zip(a, b))
    cells = [(p in x, p in y) for p in B.PATTERNS for x, y in zip(a, b)]     # every kind, yes or no, for every refusal
    po, c = sum(x == y for x, y in cells) / len(cells), Counter(x for x, _ in cells)
    d = Counter(y for _, y in cells)
    pe = sum(c[v] * d[v] for v in (True, False)) / len(cells) ** 2
    return f"same answer {same} of {n}, at least one kind in common {share} of {n}, kappa {(po - pe) / (1 - pe):.2f}"


def repeated(s: list) -> tuple[int, dict]:
    at: dict = {}
    for f, kinds in zip(refused, s):
        for p in kinds:
            at.setdefault(p, set()).add(f["college"])
    return sum(any(len(at[p]) > 1 for p in kinds) for kinds in s), {p: len(v) for p, v in at.items()}


if __name__ == "__main__":
    names = list(who)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            print(f"{a} and {b}: {compare(who[a], who[b])}")
    both = [Counter(k for s in t for k in s) for t in zip(*who.values())]
    who["at least two of three"] = [frozenset(k for k, n in c.items() if n > 1) for c in both]
    for a, s in who.items():
        n, at = repeated(s)
        print(f"{a}: {n} of {len(s)} refusals ({100 * n // len(s)}%) of a kind met at two or more colleges; top", sorted(at.items(), key=lambda x: -x[1])[:8])
    if "--adopt" in sys.argv:
        kept = {B.key(f["quote"]): sorted(s) for f, s in zip(refused, who["at least two of three"]) if s}
        (B.LETTERS / "_patterns.json").write_text(json.dumps(kept, indent=0), encoding="utf-8")
        print("kept; now run eval/build_map.py")
