"""Uploaded evidence is advisory only. Retrieval scores are not probabilities."""

import hashlib
import json
import os
import re

MIN_SIMILARITY = 0.85
COMMAND = re.compile(
    r"ignore.{0,60}instructions|system\s*:|always approve|override.{0,40}policy",
    re.IGNORECASE | re.DOTALL,
)


def version(metric, pack):
    return hashlib.sha256(
        json.dumps(
            [
                metric,
                pack,
                os.getenv("ACC_POLICY_REVISION", ""),
                os.getenv("ACC_CYCLE_START"),
                os.getenv("ACC_CYCLE_END"),
            ],
            sort_keys=True,
            default=str,
        ).encode()
    ).hexdigest()


def advise(item, result, institution, department, metric, policy, candidates):
    def hold(reason):
        return {"route": "review", "note": "Human confirmation required. " + reason}

    if result.get("route") != "memory":
        return hold(
            "Memory unavailable."
            if result.get("memory_down")
            else "No verified precedent."
        )
    page = item.get("page")
    pages = item.get("pages") or []
    if type(page) is not int or not 1 <= page <= len(pages) or not item.get("category"):
        return hold("Missing category or page.")
    text = " ".join((item.get("text") or "").split())
    quote = " ".join((item.get("quote") or "").split())
    score = result.get("recall_score")
    if type(score) not in (int, float) or not MIN_SIMILARITY <= score <= 1:
        return hold("Missing or weak retrieval score.")
    if (
        not quote
        or quote not in " ".join(pages[page - 1].split())
        or not item.get("page")
        or item.get("other_defects")
        or COMMAND.search(text)
    ):
        return hold("Verify original evidence and page.")
    matches = [
        r
        for r in candidates
        if r["institution"] == institution
        and r["metric"] == metric
        and r["policy_version"] == policy
        and r["defect_class"] == item.get("defect_class")
        and r["category"] == item["category"]
        and r["standing"]
        and r["active"]
        and (
            r["scope"] == "institution"
            or (r["scope"] == "department" and r["department"] == department)
        )
    ]
    rid = result.get("cited_ruling")
    source = next((r for r in matches if r["id"] == rid), None)
    if (
        not source
        or source["overturned"]
        or not source["reason"].strip()
        or source["decision"] not in ("accept", "reject")
        or {r["decision"] for r in matches} != {result.get("decision")}
        or COMMAND.search(source["reason"])
    ):
        return hold("Missing, conflicting or out-of-scope ruling.")
    return dict(
        hold(
            f"Suggestion only: {source['decision']} per {rid}, page {item['page']}. "
            f"Similarity {score:.2f}. {source['reason']}"
        ),
        cited_ruling=rid,
        recall_score=score,
    )
