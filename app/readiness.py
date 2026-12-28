"""How ready a college's files are: what is accepted in each department and metric, and what to fix in the rest.

It counts files, from the latest check of each batch. It is not an accreditation score."""
import io
from datetime import datetime, timedelta, timezone
from html import escape

import engine
import review

IST = timezone(timedelta(hours=5, minutes=30))


def report(institution: str) -> dict:
    if institution not in review.institutions():
        raise ValueError("Unknown institution.")
    cells: dict[tuple, dict] = {}
    for it in review._latest_items(institution):
        dept, metric = it["department"] or "No department given", review._metric_of(it["batch"])
        c = cells.setdefault((dept, metric), {"department": dept, "metric": metric, "files": 0, "accepted": 0,
                                              "returned": 0, "waiting": 0, "fixes": []})
        c["files"] += 1
        if it["decision"] == "accept":
            c["accepted"] += 1
            continue
        returned = it["decision"] == "reject"
        c["returned" if returned else "waiting"] += 1
        c["fixes"].append({
            "batch": it["batch"], "file": it["file"], "title": it["title"] or it["file"],
            "ruling": it["cited_ruling"] or "", "status": "Returned" if returned else "Waiting",
            "why": it["decision_reason"] or it["reason"] or review.defect_label(it["defect_class"] or ""),
            "todo": review.FIX.get(it["defect_class"], "Fix what the reviewer said and submit it again.") if returned
            else "The reviewer has to decide this one."})
    for c in cells.values():
        c["percent"] = round(100 * c["accepted"] / c["files"])
        c["fixes"].sort(key=lambda f: (f["status"] != "Returned", f["title"]))
    total = {k: sum(c[k] for c in cells.values()) for k in ("files", "accepted", "returned", "waiting")}
    return {"institution": institution, "cells": sorted(cells.values(), key=lambda c: (c["percent"], c["department"])),
            "total": total, "generated": datetime.now(IST).strftime("%d %b %Y, %H:%M IST")}


def pdf(data: dict) -> bytes:
    """The same report to print or send to departments. Text that came from documents is escaped."""
    t, e = data["total"], lambda x: escape(str(x))
    out = [f"<h1>Files to fix before submission</h1><p><b>{e(data['institution'])}</b><br>{data['generated']}</p>",
           f"<p>{t['accepted']} of {t['files']} files accepted, {t['returned']} returned, {t['waiting']} waiting for the "
           "reviewer. This counts files. It is not an accreditation score.</p>"]
    for c in data["cells"]:
        out.append(f"<h2>{e(c['department'])}</h2><p>{e(c['metric'])}: {c['accepted']} of {c['files']} accepted</p>")
        out += [f"<p><b>{e(f['title'])}</b> ({f['status'].lower()}{', ruling ' + e(f['ruling']) if f['ruling'] else ''})<br>"
                f"{e(f['why'])}<br><b>To do:</b> {e(f['todo'])}</p>" for f in c["fixes"]]
    fitz, buf = engine.fitz, io.BytesIO()
    story = fitz.Story(html="".join(out), user_css="body{font:10.5pt sans-serif;color:#182238}h2{color:#4338a3}")
    writer, page, more = fitz.DocumentWriter(buf), fitz.paper_rect("a4"), True
    while more:
        device = writer.begin_page(page)
        more, _ = story.place(page + (42, 42, -42, -42))
        story.draw(device)
        writer.end_page()
    writer.close()
    return buf.getvalue()
