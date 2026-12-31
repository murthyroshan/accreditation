"""Offline comparison on frozen synthetic PDFs. No labels enter prediction."""

import csv
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "app"))
import decision_policy
import engine
import review

cases = list(csv.DictReader((HERE / "frozen.csv").open()))
assert len(cases) == len({c["sha256"] for c in cases}) == 38
metric = review.METRIC_KEY
pack = engine.load_packs()[metric]
training = {
    hashlib.sha256(p.read_bytes()).hexdigest()
    for p in (ROOT / "data/batch1").glob("*.pdf")
}
engine.CACHE_DIR = engine.SEED_DIR


os.environ["ACC_OFFLINE"] = "1"
outputs = {}
citations = []
for case in cases:
    path = ROOT / "data" / case["path"]
    data = path.read_bytes()
    assert (
        hashlib.sha256(data).hexdigest() == case["sha256"]
        and case["sha256"] not in training
    )
    start = time.perf_counter()
    item, out = review.read_document(
        path.name, data, ".pdf", metric, pack, review.PERIOD, {}
    )
    if item.get("quote"):
        pages = item.get("pages") or []
        page = item["page"]
        citations.append(
            1 <= page <= len(pages)
            and " ".join(item["quote"].split()) in " ".join(pages[page - 1].split())
        )
    baseline = out.get("decision") or "review"
    # Frozen simulated recall from batch1/a05 only. No in-test learning.
    if baseline == "review" and item["defect_class"] == "missing_endorsement":
        out = {
            "route": "memory",
            "decision": "reject",
            "cited_ruling": "a05",
            "recall_score": None,
        }
    memory = out.get("decision") or "review"
    strict = decision_policy.advise(item, out, "A", "D", metric, "frozen", [])
    outputs[case["id"]] = (
        baseline,
        memory,
        strict.get("decision") or "review",
        (time.perf_counter() - start) * 1000,
    )

labels = {}
if len(sys.argv) > 1:
    with open(sys.argv[1]) as sheet:
        rows = list(csv.DictReader(sheet))
    labels = {r["id"]: r["decision"] for r in rows}
    if (
        len(rows) != len(outputs)
        or labels.keys() != outputs.keys()
        or not set(labels.values()) <= {"accept", "reject", "review"}
    ):
        raise ValueError("Require one adjudicated decision per frozen case")
print(
    "Offline simulation | 0 Hindsight calls | combined mean ms",
    round(mean(r[3] for r in outputs.values()), 2),
)
for i, mode in enumerate(("cached baseline", "simulated recall", "human confirmation")):
    pending = sum(r[i] == "review" for r in outputs.values())
    print(
        mode,
        "review",
        pending,
        "coverage",
        round(1 - pending / 38, 3),
        "abstention",
        round(pending / 38, 3),
    )
    if labels:
        decided = [k for k, r in outputs.items() if r[i] != "review"]
        print(
            "decision agreement among covered cases",
            sum(outputs[k][i] == labels[k] for k in decided) / len(decided)
            if decided
            else None,
        )
        approvals = [k for k, r in outputs.items() if r[i] == "accept"]
        tp = sum(labels[k] == "accept" for k in approvals)
        positives = list(labels.values()).count("accept")
        print(
            "incorrect approvals",
            len(approvals) - tp,
            "precision",
            tp / len(approvals) if approvals else None,
            "recall",
            tp / positives if positives else None,
        )
    else:
        print(
            "incorrect approvals / precision / recall unavailable pending independent labels"
        )


print(
    "Literal page matches",
    sum(citations),
    "of",
    len(citations),
    "quoted. Semantic correctness unverified.",
)
historical = json.loads((HERE / "replay_results.json").read_text())
counts = Counter(c["path"].split("/")[0] for c in cases)
for mode in ("off", "hindsight"):
    steps = [r for r in historical[mode]["steps"] if r["batch"] in counts]
    assert (
        len(steps) == len(counts)
        and {r["batch"]: r["documents"] for r in steps} == counts
    )
    print(
        "Recorded batch totals only",
        mode,
        {
            k: sum(r[k] for r in steps)
            for k in ("documents", "reviewer", "settled_from_memory", "wrong")
        },
    )
