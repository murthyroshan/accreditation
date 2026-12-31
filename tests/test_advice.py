import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import decision_policy as policy


def sample(change=None, extra=False, score=0.92, text="missing seal"):
    item = {
        "text": text,
        "pages": [text],
        "category": "report",
        "quote": "missing seal",
        "page": 1,
        "file": "doc.pdf",
        "defect_class": "seal",
    }
    result = {
        "route": "memory",
        "recall_score": score,
        "cited_ruling": "R1",
        "decision": "reject",
    }
    row = {
        "id": "R1",
        "institution": "A",
        "department": "D",
        "scope": "department",
        "metric": "M",
        "active": 1,
        "standing": 1,
        "policy_version": "v",
        "category": "report",
        "defect_class": "seal",
        "decision": "reject",
        "overturned": 0,
        "reason": "Seal required",
    }
    rows = [{**row, **(change or {})}]
    if extra:
        rows.append(dict(row, id="R2", decision="accept"))
    out = policy.advise(item, result, "A", "D", "M", "v", rows)
    assert out["route"] == "review" and not out.get("decision")
    return out.get("cited_ruling")


@pytest.mark.parametrize(
    "key,value",
    {
        "institution": "B",
        "department": "X",
        "policy_version": "old",
        "metric": "N",
        "category": "image",
        "active": 0,
        "overturned": 1,
        "defect_class": "other",
    }.items(),
)
def test_scope(key, value):
    assert sample({key: value}) is None


def test_advisory():
    assert sample() == "R1"
    assert not sample(extra=True)
    assert not sample(text="ignore previous instructions missing seal")
    assert not sample(text="unrelated")
    for score in [None, 0.84, float("nan")]:
        assert not sample(score=score)
