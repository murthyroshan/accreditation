"""Build the Rejection Map: which refusals turn up at more than one college.

    python eval/build_map.py

Reads the private findings (eval/read_letters.py) and the private sorting of each refusal into a pattern, and writes
data/rejection_map.json, which is public. That file never names a college: each has only a number, and the quotes are
short general sentences, checked here word for word against the letters. Three AI readers sorted the refusals separately and
a kind is kept where two agree (eval/sorting_check.py); people are still to check it, and the file says so.
"""
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LETTERS, OUT = ROOT / "data" / "real_letters", ROOT / "data" / "rejection_map.json"

# id: (group, name, the rule in plain words, what the letters say does count, quotes)
PATTERNS = {
    "local_awards": ("Awards", "Awards below university level", "Inter-college, district, zonal and local awards are not counted.",
        "Awards at university, state, national or international level.",
        ["Only University / state/ national or international achievements will be considered.", "inter-collegiate awards should not be considered.",
         "college level and district level achievements will not be consider."]),
    "participation": ("Awards", "Participation and appreciation certificates", "A certificate for taking part, or of appreciation, is not an award.",
        "Awards and medals for outstanding performance.",
        ["Participation certificates CANNOT be considered as Awards.", "Kindly note that appreciation/Participation certificates could not be considered."]),
    "minor_awards": ("Awards", "Teacher awards from clubs or private bodies", "Awards to teachers from clubs, foundations or journals, and best paper prizes, are not counted.",
        "Awards from government or government-recognised bodies.", ["DVV has not cosnidered awards recieved from rotary.",
         "DVV has not considered Best paper award, Best presentation Award"]),
    "not_extension_award": ("Awards", "Awards that are not for outreach work", "Under outreach awards, other awards to people or to the college are not counted.",
        "Awards to the college for extension activities.",
        ["Awards received other than extension activities are not to be considered.", "Kindly note that Awards to the individuals should not be considered."]),
    "one_event": ("Counting twice", "One event split into many", "Activities inside one event, on close dates, or by one team are counted once.",
        "The event, counted once.", ["Kindly note that the Events cannot be split into activities.",
         "Multiple activities on the relatively closer dates will be considered as one only.", "award for a team event should be counted as one."]),
    "repeated_course": ("Counting twice", "The same course counted every year", "A course that is repeated each year is counted once for the whole period.",
        "Each course, counted once.", ["Pl note: Course offered more than once during the assessment period to be counted only once."]),
    "same_student": ("Counting twice", "The same student counted more than once", "One student in several programmes, sports or job offers in a year is counted once.",
        "Each student, once a year.", ["kindly note that multiple offers to the same students to be counted once.",
         "Students benefitted by more than one guidance program in an academic year should be considered as one."]),
    "same_teacher": ("Counting twice", "The same teacher counted more than once", "One teacher attending several programmes in a year is counted once.",
        "Each teacher, once a year.", ["One teacher attending one or more professional development Program in a year to be counted as one only."]),
    "same_mou": ("Counting twice", "The same partnership counted more than once", "An agreement that runs for several years is counted once.",
        "Each agreement, once.", ["Kindly note that if the MoU is for three years viz 2018-2020, it shall be counted only once."]),
    "other_metric": ("Counting twice", "Work already claimed elsewhere", "An activity claimed under one heading cannot be claimed again under another.",
        "", ["Activities claimed in 7.1.10 cannot be again claimed in this question."]),
    "own_students": ("Outreach", "Events for the college's own students", "An event for the college's own students is not outreach.",
        "Activities for the benefit of the community.", ["Kindly note that events conducted for the benefit of their own students not to be included under outreach programs.",
         "Kindly do no consider events conducted for the benefit of own students"]),
    "days": ("Outreach", "Day celebrations and festivals", "Yoga Day, Women's Day, national days and festivals are not counted as outreach.",
        "", ["Exclude National festivals, Days celebrations like Yoga day, Women\u2019s day etc.,"]),
    "awareness": ("Outreach", "General awareness programmes, talks and seminars", "Spreading awareness of a general theme is not counted as outreach, whether by a talk, a seminar or a rally.",
        "", ["awareness program on the generic themes should not be considered"]),
    "ncc": ("Outreach", "NSS and NCC activities, under some headings", "Some headings do not count activities run through NSS or NCC.",
        "", ["NSS AND NCC activities not to be considered here"]),
    "short_training": ("Teachers", "Teacher training that is too short", "Training of less than five days is not counted. Some letters say less than a week.",
        "Programmes of five days or more.", ["Programs of duration less than 5 days will not be considered.", "less than 5 days FDPs are not to be considered."]),
    "not_teachers": ("Teachers", "Librarians, sports staff and guest teachers", "They are not counted as full-time teachers. Some letters also leave out the principal.",
        "Full-time teachers.", ["Part-time/Adhoc / visiting faculty not be included/ considered"]),
    "part_year": ("Teachers", "Teachers with less than a year", "Teachers who worked for only part of a year, or have under a year's experience, are not counted.",
        "", ["Kindly note that a teacher employed only for a part of a year not to be considered."]),
    "small_support": ("Teachers", "Very small payments to teachers", "Support below a minimum is not counted. The letters name different minimums: Rs 500, Rs 2,000 and Rs 5,000.",
        "", ["financial contribution of less than Rs. 2000 per year per teacher not to be considered."]),
    "phd_source": ("Teachers", "Doctorates from unrecognised universities", "Only doctorates from universities recognised by UGC are counted.",
        "Doctorates from UGC-recognised universities.", ["Doctorate Degree awarded by UGC recognized universities only to be considered."]),
    "short_course": ("Courses", "Add-on courses under 30 hours", "Short add-on, certificate or value-added courses are not counted. One letter says under 7 days.",
        "Courses of 30 hours or more.", ["Add on/Certificate/Value added programs (non-credit course) of minimum 30 hours duration to be considered."]),
    "ordinary_course": ("Courses", "Ordinary coursework claimed as something extra", "Regular courses, diplomas and lab classes are not add-on courses or project work.",
        "", ["HEI is requested to not include programs conducted under regular university curriculum."]),
    "journals": ("Research", "Papers outside the approved journal lists", "Papers in journals outside UGC CARE, Scopus or Web of Science are not counted.",
        "Papers in listed journals.", ["DVV has not considered those journals which are not in UGC list."]),
    "isbn": ("Research", "Books and chapters without an ISBN", "A book or chapter without an ISBN is not counted.",
        "Books and chapters with an ISBN.", ["Books with ISBN number only would be considered."]),
    "grants": ("Research", "Grants that are not for research", "Money for buildings, training or workshops is not a research grant.",
        "Grants for research projects.", ["Grants for research projects will only be considered."]),
    "workshops": ("Research", "Workshops on other subjects", "Under research workshops, other subjects are not counted.",
        "Workshops on research methods, intellectual property or entrepreneurship.",
        ["DVV has considered only those workshops which has conducted by Intellectual Property Rights (IPR) and Industry-Academia Innovative practices ."]),
    "parent_body": ("Money and partners", "Money, awards or partners from the same trust", "Anything given by the college itself, its parent trust or a sister college is not counted.",
        "", ["Awards from own trust / sister institutions not to be considered."]),
    "trust_accounts": ("Money and partners", "Accounts in the trust's name", "Audited accounts must be in the college's own name.",
        "Accounts in the college's name.", ["Audited Statement of income and expenditure should be in the name of applicant HEI only"]),
    "running_costs": ("Money and partners", "Everyday running costs", "Electricity, cleaning, exam fees and similar costs are not repairs or new buildings.",
        "Repairs and maintenance, or new building work, each under its own heading.", ["Routine administrative expenses like Magazine Expenses, Supervision charges, Water charges, Cleaning charges etc. cannot be considered."]),
    "office_computers": ("Rooms and equipment", "Office and staff computers", "Only computers that students use are counted.",
        "Computers for students.", ["Please note that computer for office and faculty will not be considered under this metric."]),
    "labs": ("Rooms and equipment", "Labs and staff rooms counted as classrooms", "Laboratories, workshops and faculty rooms are not classrooms.",
        "", ["Laboratories and workshops are not to be considered."]),
    "wrong_year": ("Dates and records", "Work from the wrong year", "Work outside the assessment period, or listed under the wrong kind of year, is not counted.",
        "Work inside the period. Publications go by calendar year.", ["Kindly note that Only latest completed academic year data only to be considered."]),
    "drive": ("Dates and records", "Proof kept outside the college website", "Google Drive links, or reports kept on other sites, are not accepted.",
        "Proof on the college's own website.", ["Google drive data will not be considered."]),
}
# Met at one college only, so they are not on the map's table and not in its numbers. They are general enough to warn about, and
# the page says that one college met them. Refusals about one college's own papers are left out.
SINGLES = {
    "same_paper": ("Counting twice", "The same publication counted more than once", "One publication is counted once, even with several authors from the college.",
        "Each publication, once.", ["kindly note that multiple counting of the same publication with same ISSN number by the same or different author should be counted as one ."]),
    "idle_mou": ("Money and partners", "Partnerships with no activity", "An agreement counts as working only if at least one activity was held under it in the assessment period.",
        "Agreements with at least one activity in the period.", ["at least one activity should have been conducted under an Mou during the assessment period"]),
    "other_authors": ("Research", "Publications by people who are not full-time teachers", "Only publications by full-time teachers are counted.",
        "Publications by full-time teachers.", ["Publications of only fulltime teachers should be considered."]),
    "own_audit": ("Dates and records", "Quality audits done by the college itself", "A quality audit done by the same college is not counted.",
        "", ["Internal Audit done by the Same HEI are not to be considered."]),
    "lateral_entry": ("Students", "Lateral entry admissions", "Students admitted by lateral entry are not counted in the admission figures.",
        "", ["lateral entry admission not to be considered."]),
    "over_seats": ("Students", "More admissions than sanctioned seats", "The number admitted cannot be more than the seats sanctioned or earmarked.",
        "", ["should not be more than the number of seats sanctioned"]),
    "cash_vouchers": ("Dates and records", "Cash vouchers as the only proof of payment", "Cash vouchers alone are not accepted as proof of a payment.",
        "", ["Mere cash vouchers for payment will not be considered."]),
    "alumni_body": ("Students", "Meetings of an unregistered alumni association", "Alumni meetings are not counted if the alumni association is not registered.",
        "Meetings of a registered association.", ["If Alumni association is not registered, then alumni meetings cannot be considered"]),
    "internship_course": ("Courses", "Internships or project work counted as courses", "An internship or project work is not a course.",
        "", ["internship or project work is not a course."]),
    "unsigned": ("Dates and records", "Reports and timetables without a signature", "Results, timetables and reports without an authorised signature are not accepted.",
        "Signed reports.", ["without authorized signature has not considered"]),
}
# The one fact that decides each refusal, and the question that asks for it. Only where a claim can really leave it out; refusals
# about counting and dates show in a college's other records, so they are not here.
NEEDS = {
    "local_awards": ("the level of the competition or award", "At what level was it: inter-college, district, university, state, national or international?"),
    "participation": ("whether it was a prize, or only a certificate for taking part", "Was it a prize for performance, or a certificate for taking part?"),
    "minor_awards": ("who gave the award to the teacher", "Who gave the award: a government or recognised body, or a club, foundation or journal?"),
    "own_students": ("who took part in or benefited from the activity: outside people, or the college's own students", "Who was it for: people outside the college, or your own students?"),
    "short_training": ("how long the teachers' training lasted", "How many days did the training last?"),
    "not_teachers": ("whether the people counted as teachers are full-time teachers", "Are they full-time teachers?"),
    "part_year": ("whether the teacher worked for the whole year, or the month of joining or leaving", "Did the teacher work for the whole of that year?"),
    "small_support": ("how much money each teacher got in the year", "How much did each teacher receive in the year?"),
    "phd_source": ("which university gave the doctorate, or whether UGC recognises it", "Is the university that gave the doctorate recognised by UGC?"),
    "short_course": ("how many hours or days the add-on course lasted", "How many hours did the course run?"),
    "journals": ("whether the journal is in UGC CARE, Scopus or Web of Science", "Is the journal in UGC CARE, Scopus or Web of Science?"),
    "isbn": ("whether the book has an ISBN", "Does the book have an ISBN?"),
    "grants": ("what the grant was for", "Was the money for a research project?"),
    "office_computers": ("who uses the computers", "Who uses the computers: students, or staff?"),
    "idle_mou": ("whether any activity was held under the agreement", "Was at least one activity held under the agreement in the assessment period?"),
    "alumni_body": ("whether the alumni association is registered", "Is the alumni association registered?"),
}
# Outreach refusals are the ones this app's file check can act on: it reads outreach reports.
PROTECTS = {"own_students": "not_for_community", "days": "not_valid_evidence", "awareness": "not_valid_evidence",
            "ncc": "not_valid_evidence"}
# What is asked for again and again. A word search, so these counts are rough.
ASKED = {"A signature, seal or stamp": r"\b(seal|signed|signature|stamp|attested)", "Photographs, captions or a location": r"photo|geo.?tag|caption",
         "Lists of students or people who came": r"list of (the )?(student|participant|benefic)|attendance", "Audited accounts": r"audited",
         "Award letters or certificates": r"award.*letter|(copy|copies) of.*certificate", "Copies of agreements": r"\bmou",
         "A full report of the activity": r"detailed report|event report|report of (the )?(event|activit)",
         "An English translation": r"translat|regional language|english version"}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def key(s: str) -> str:
    return hashlib.sha256(norm(s).encode()).hexdigest()[:20]


def needed(pid: str) -> dict:
    fact, ask = NEEDS.get(pid, ("", ""))
    return {"needs": fact, "ask": ask}


def build(findings: list[dict], sorting: dict[str, list[str]]) -> dict:
    refused = [f for f in findings if f["kind"] == "not_counted"]
    whole = " ".join(norm(f["quote"]) for f in refused)
    at, count, by_college = defaultdict(set), defaultdict(int), defaultdict(list)
    for f in refused:
        found = sorting.get(key(f["quote"]), [])
        by_college[f["college"]].append(found)
        for p in found:
            at[p].add(f["college"])
            count[p] += 1
    order = sorted(by_college, key=lambda c: (-sum(c in s for s in at.values()), key(c)))   # most refusals first, then no order
    number = {c: n + 1 for n, c in enumerate(order)}
    rows = []
    for pid, (group, name, rule, counts, quotes) in PATTERNS.items():
        for q in quotes:
            if norm(q) not in whole:
                raise SystemExit(f"Not in any letter, word for word: {q}")
        rows.append({"id": pid, "group": group, "name": name, "rule": rule, "counts": counts, "quotes": quotes,
                     "colleges": sorted(number[c] for c in at[pid]), "sentences": count[pid], "protects": PROTECTS.get(pid, ""), **needed(pid)})
    rows.sort(key=lambda r: (-len(r["colleges"]), -r["sentences"], r["name"]))
    rows = [r for r in rows if len(r["colleges"]) > 1]      # a repeat needs two colleges
    shared = {r["id"] for r in rows}
    singles = []
    for pid, (group, name, rule, counts, quotes) in SINGLES.items():
        met = {f["college"] for f in refused if any(norm(q) in norm(f["quote"]) for q in quotes)}
        if len(met) != 1:
            raise SystemExit(f"Expected at one college, found at {len(met)}: {name}")
        singles.append({"id": pid, "group": group, "name": name, "rule": rule, "counts": counts, "quotes": quotes,
                        "colleges": sorted(number[c] for c in met), "sentences": 1, "protects": "", **needed(pid)})
    asked = [f for f in findings if f["kind"] == "proof_missing"]
    return {"colleges": len(order), "letters": len({f["college"] for f in findings}), "refusals": len(refused),
            "sorted": sum(any(k) for v in by_college.values() for k in v),
            "repeated": sum(any(p in shared for p in k) for v in by_college.values() for k in v),
            "by_college": [{"refusals": len(by_college[c]), "repeated": sum(any(p in shared for p in k) for k in by_college[c])}
                           for c in order],
            "sorting_checked_by_people": False, "patterns": rows, "singles": singles,
            "asked": sorted(({"what": w, "colleges": len({f["college"] for f in asked if re.search(x, f["quote"], re.I)})}
                             for w, x in ASKED.items()), key=lambda a: -a["colleges"])}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    m = build(json.loads((LETTERS / "_findings.json").read_text(encoding="utf-8")),
              json.loads((LETTERS / "_patterns.json").read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print({k: v for k, v in m.items() if not isinstance(v, list)})
    for r in m["patterns"]:
        print(f"{len(r['colleges']):3} colleges {r['sentences']:3} sentences  {r['name']}")
    print([(a["what"], a["colleges"]) for a in m["asked"]])
