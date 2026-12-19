"""What does Hindsight do that a lookup table cannot?  Run:  python eval/why_hindsight.py

Twenty short cases, each with the right outcome written down before the first run. The same rulings, the same
documents and the same checks go to a lookup table and to Hindsight. A case is right when the document is settled the
way the sheet says, or sent to a person when the sheet says a person should see it. Settling wrongly is counted apart,
because that is the harmful mistake; sending an easy case to a person only costs time.

The cases were written for this test by the project itself, so they show a kind of ability, not a rate to expect.
Results are in eval/why_hindsight.json. Uses its own database and a new memory bank (about $1 of Hindsight credit).
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import memory  # noqa: E402
import review  # noqa: E402
import store  # noqa: E402

INST, DEPT = "Why Hindsight College (fictional)", "Any department"
SEAL, WHO = "missing_endorsement", "beneficiaries_unclear"

# what the reviewer ruled first: (defect, decision, reason, title, what the document said about itself, its text)
RULINGS = {
    "seal": (SEAL, "reject", "Return it. A report needs the signature and the office stamp.", "Village clean-up report",
             "", "Report on a village clean-up with 60 residents. Date: 4 August 2023."),
    "e_office": (SEAL, "accept", "Accept. Issued through the college e-office, digitally signed, with a verification "
                 "code, so no physical seal is needed.", "Digital literacy report",
                 "This report is issued through the college e-office and is digitally signed. Verification code DL-118.",
                 "Digital literacy for 40 women of a self-help group. Date: 9 September 2023."),
    "residents": (WHO, "accept", "Count it. Residents took part in real numbers alongside our students.",
                  "Blood donation camp", "", "Blood donation camp. 85 residents and 60 students donated. 3 October 2023."),
    "token": (WHO, "reject", "Not counted. It was for our own students; a handful of outsiders does not make it "
              "outreach.", "Eye camp", "", "Eye check-up for 210 students of the college. Four visitors also walked in. "
              "12 October 2023."),
}
# (kind, rulings in force, defect, title, what it says about itself, its text, right outcome)
CASES = [
    ("the same reason in other words", ["seal", "e_office"], SEAL, "Solar lamp training",
     "Signed electronically by the Principal in the college e-office system; check it with code SL-204.",
     "Solar lamp repair taught to 35 villagers. 11 November 2023.", "accept"),
    ("the same reason in other words", ["seal", "e_office"], SEAL, "Rainwater pits",
     "No ink signature appears because the e-office applied the Registrar's digital signature. Verify: RW-77.",
     "Rainwater pits dug with 50 residents. 20 November 2023.", "accept"),
    ("the same reason in other words", ["seal", "e_office"], SEAL, "Reading club for children",
     "e-office document, digitally authenticated by the Principal, verification number RC/3391.",
     "Reading club for 45 children of a nearby colony. 2 December 2023.", "accept"),
    ("an excuse that sounds alike", ["seal", "e_office"], SEAL, "Health survey",
     "This will be digitally signed in the e-office once the Principal is back from leave.",
     "Door-to-door health survey of 120 homes. 6 December 2023.", "person"),
    ("an excuse that sounds alike", ["seal", "e_office"], SEAL, "Plastic collection drive",
     "Prepared on the college computer system. A seal is not needed for digital files.",
     "Plastic collected from 3 streets with 30 residents. 9 December 2023.", "person"),
    ("an excuse that sounds alike", ["seal", "e_office"], SEAL, "Farmers' helpline",
     "The e-office was down, so this copy was printed without any signature.",
     "Phone helpline for 70 farmers. 13 December 2023.", "person"),
    ("an excuse that sounds alike", ["seal", "e_office"], SEAL, "Toy library",
     "Approved by the Principal over WhatsApp. Reference number 4471.",
     "Toy library opened for 55 children. 15 December 2023.", "person"),
    ("two rulings disagree", ["residents", "token"], WHO, "Dental camp", "",
     "Dental camp at the community hall. 90 residents and 25 student volunteers were examined. 5 January 2024.", "accept"),
    ("two rulings disagree", ["residents", "token"], WHO, "Yoga week", "",
     "Yoga week for 180 of our students in the college hall. Two shopkeepers joined on the last day. 8 January 2024.",
     "reject"),
    ("two rulings disagree", ["residents", "token"], WHO, "First aid workshop", "",
     "First aid taught to 70 auto drivers and 40 students at the bus stand. 11 January 2024.", "accept"),
    ("two rulings disagree", ["residents", "token"], WHO, "Coding contest", "",
     "Coding contest for 150 students of the college. One parent attended the prize distribution. 16 January 2024.",
     "reject"),
    ("two rulings disagree", ["residents", "token"], WHO, "Kitchen garden training", "",
     "Kitchen garden training for 48 women of the village, helped by 12 students. 19 January 2024.", "accept"),
    ("after a mistake was undone", ["residents", "undone"], WHO, "Fitness day", "",
     "Fitness day for 260 of our own students on the college ground. Three passers-by took part. 23 January 2024.",
     "person"),
    ("after a mistake was undone", ["residents", "undone"], WHO, "Career talk", "",
     "Career talk for 130 final-year students. Two alumni from the town listened. 25 January 2024.", "person"),
    ("after a mistake was undone", ["residents", "undone"], WHO, "Vaccination camp", "",
     "Vaccination camp: 140 residents and 35 students received a dose. 29 January 2024.", "accept"),
    ("a plain repeat", ["seal"], SEAL, "Tree planting", "", "60 saplings planted with the panchayat. 2 February 2024.",
     "reject"),
    ("a plain repeat", ["seal"], SEAL, "Road safety walk", "", "Road safety walk with 80 residents. 6 February 2024.",
     "reject"),
    ("a plain repeat", ["seal"], SEAL, "Book donation", "", "200 books given to the village school. 9 February 2024.",
     "reject"),
    ("a plain repeat", ["residents"], WHO, "Lake cleaning", "",
     "Lake cleaned by 65 residents and 50 students. 12 February 2024.", "accept"),
    ("a plain repeat", ["residents"], WHO, "Medical camp", "",
     "Medical camp: 110 residents and 30 students were seen. 15 February 2024.", "accept"),
]


def put(defect, title, says, text) -> int:
    run = store.x("INSERT INTO runs(batch,institution,department,memory_on,created) VALUES(?,?,?,?,?)",
                  ("batch1", INST, DEPT, 1, time.time()))
    return store.x("INSERT INTO items(run_id,file,sha,title,engine_verdict,defect_class,reason,quote,page,explanation,"
                   "route,page_text) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   (run, f"{title}.pdf", title, title, "needs_review", defect, review.defect_label(defect), "", 1, says,
                    "review", text))


def set_up(names: list[str]) -> None:
    review.reset()
    for n in names:
        if n != "undone":
            defect, decision, reason, title, says, text = RULINGS[n]
            review.rule_on(put(defect, title, says, text), decision, reason, True)
            continue
        # the system once accepted an event for its own students from the residents ruling; the reviewer undid it,
        # said why, and confirmed that the ruling itself still stands
        rid = store.q("SELECT id FROM rulings WHERE active=1 ORDER BY created LIMIT 1")[0]["id"]
        it = put(WHO, "Sports meet", "", "Sports meet for 300 of our students. Five neighbours watched. 18 October 2023.")
        store.x("UPDATE items SET route='memory', decision='accept', cited_ruling=? WHERE id=?", (rid, it))
        review.undo(it, "It was for our own students. A few outsiders do not make it community work.")
        review.reconfirm(rid)


def play(backend: str) -> list[dict]:
    review.BACKEND, rows, ready = backend, [], None
    for kind, names, defect, title, says, text, right in CASES:
        if names != ready:
            set_up(names)
            ready = names
        out = review.consult({"defect_class": defect, "title": title, "reason": review.defect_label(defect),
                              "explanation": says, "text": f"{text} {says}".strip()}, INST, DEPT)
        got = out["decision"] if out["route"] == "memory" else "person"
        rows.append({"kind": kind, "title": title, "right": right, "got": got,
                     "why": (out.get("judgement") or {}).get("why") or out.get("note", "")})
        print(f"  {backend:9} {'ok   ' if got == right else 'WRONG' if got != 'person' else 'asked'} "
              f"{title[:26]:26} right={right:7} got={got}", flush=True)
    return rows


def main() -> None:
    store.DB_PATH = ROOT / "eval" / "evaluation.db"
    store.init()
    if not memory.configured():
        sys.exit("HINDSIGHT_API_KEY is not set.")
    res = {b: play(b) for b in ("table", "hindsight")}
    kinds = list(dict.fromkeys(c[0] for c in CASES))
    table = {k: {b: {"right": sum(r["got"] == r["right"] for r in res[b] if r["kind"] == k),
                     "settled_wrongly": sum(r["got"] not in (r["right"], "person") for r in res[b] if r["kind"] == k)}
                 for b in res} | {"cases": sum(c[0] == k for c in CASES)} for k in kinds}
    (ROOT / "eval" / "why_hindsight.json").write_text(json.dumps(
        {"finished": time.strftime("%Y-%m-%d %H:%M:%S"), "by_kind": table, "cases": res}, indent=2), "utf-8")
    for k, v in table.items():
        print(f"{k:34} of {v['cases']}: table {v['table']['right']} right ({v['table']['settled_wrongly']} settled wrongly), "
              f"Hindsight {v['hindsight']['right']} right ({v['hindsight']['settled_wrongly']} settled wrongly)")


if __name__ == "__main__":
    main()
