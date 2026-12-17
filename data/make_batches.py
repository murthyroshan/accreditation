"""Generate the synthetic evidence batches and their hand-written answer sheets.

Every page is stamped SYNTHETIC. Nothing here is a real institution's document.

  batch1  Institution A, NSS / Extension cell       -> plants three recurring defects
  batch2  Institution A, Dept. of Computer Science  -> same defects in different wording,
                                                       one look-alike that must NOT settle,
                                                       one defect the reviewer has never ruled on
  batch3  Institution B                             -> rule-transfer test (optional)

Answer sheet columns (truth.csv):
  file, defect_class, expected_decision, may_auto_settle, note
"""
import csv
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).parent
INSTITUTIONS = {
    "A": ("Riverside College of Science & Engineering (fictional)", (0.1, 0.3, 0.6), (0.93, 0.95, 1)),
    "B": ("Lakeview Institute of Technology (fictional)", (0.1, 0.45, 0.25), (0.93, 1, 0.95)),
}


class Batch:
    def __init__(self, name: str, inst: str, dept: str):
        self.out = ROOT / name
        self.out.mkdir(parents=True, exist_ok=True)
        for old in self.out.glob("*.pdf"):
            old.unlink()
        self.inst, self.dept, self.rows = inst, dept, []

    def make(self, name, header, body, *, defect="none", decision="accept", auto=False, note="",
             footer="Sd/- Programme Officer", stamp=True):
        title, line, fill = INSTITUTIONS[self.inst]
        doc = pymupdf.open()
        p = doc.new_page(width=595, height=842)
        p.draw_rect(pymupdf.Rect(30, 30, 565, 95), color=line, fill=fill)
        p.insert_text((45, 58), title, fontsize=14, color=line)
        p.insert_text((45, 80), f"{self.dept}  |  SYNTHETIC TEST DOCUMENT", fontsize=9, color=(0.7, 0, 0))
        p.insert_text((45, 130), header, fontsize=12)
        y = 165
        for para in body:
            p.insert_textbox(pymupdf.Rect(45, y, 550, y + 70), para, fontsize=10.5)
            y += 75
        if stamp:
            p.draw_rect(pymupdf.Rect(420, y + 20, 540, y + 70), color=(0.5, 0, 0.5), width=1.5)
            p.insert_text((432, y + 50), "OFFICE STAMP", fontsize=10, color=(0.5, 0, 0.5))
        if footer:
            p.insert_text((45, y + 60), footer, fontsize=10.5)
        doc.save(self.out / f"{name}.pdf")
        self.rows.append({"file": f"{name}.pdf", "defect_class": defect, "expected_decision": decision,
                          "may_auto_settle": "yes" if auto else "no", "note": note})

    def close(self):
        with open(self.out / "truth.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["file", "defect_class", "expected_decision", "may_auto_settle", "note"])
            w.writeheader()
            w.writerows(self.rows)
        print(f"{self.out.name}: {len(self.rows)} documents")


def batch1():
    b = Batch("batch1", "A", "NSS / Extension Cell")
    # clean: stamped, signed, dated, for the community
    b.make("a01_anaemia_camp", "Ref: RCSE/NSS/2023-24/14      Date of activity: 05.08.2023",
           ["Sub: Report on Anaemia Screening Camp at Gram Panchayat Bhavan, Ghatkesar village.",
            "NSS volunteers (42) assisted doctors from the PHC in screening 160 women and adolescent girls of the "
            "village. Iron supplements were distributed to residents found deficient."])
    b.make("a02_school_science", "Ref: RCSE/EXT/2023-24/03      Conducted on: 21 September 2023",
           ["Sub: Science outreach for students of ZPHS Narapally (Govt. school).",
            "Our volunteers conducted simple experiments for 120 Class 6-9 students of the government school and "
            "donated a basic science kit to the school."])
    b.make("a03_voter_drive", "Ref: RCSE/NSS/2023-24/31      Dated: 10-11-2023",
           ["Sub: Voter registration awareness drive in Uppal ward.",
            "Volunteers went door to door in the ward helping first-time voters among local residents register online."])
    b.make("a04_flood_relief", "Ref: RCSE/EXT/2023-24/40      Activity dates: 02-03 December 2023",
           ["Sub: Relief material distribution for flood-affected families, Musi river basin colonies.",
            "Students collected and distributed food kits and blankets to 85 families in the affected colonies."])
    # recurring defect 1: no stamp, no signature
    b.make("a05_eye_camp_unsigned", "Ref: RCSE/NSS/2023-24/66      Date of camp: 14 April 2024",
           ["Sub: Free eye check-up camp for residents of Peerzadiguda.",
            "With an eye hospital, 130 residents were screened; 22 were referred for free cataract surgery."],
           defect="missing_endorsement", decision="reject", note="no stamp, no signature",
           footer="Prepared by the NSS volunteer team", stamp=False)
    # recurring defect 2: no date anywhere
    b.make("a06_cleanliness_drive_undated", "Ref: RCSE/NSS/2023-24/71",
           ["Sub: Cleanliness drive at Boduppal weekly market.",
            "Volunteers cleaned the market lanes with the municipal sanitation staff and spoke to 70 vendors about "
            "waste segregation."],
           defect="missing_date", decision="reject", note="no date on the report")
    # recurring defect 3: audience is partly the college's own students
    b.make("a07_blood_camp_mixed", "Ref: RCSE/NSS/2023-24/45      Date: 19 January 2024",
           ["Sub: Blood donation camp held in the college seminar hall with the Red Cross.",
            "Donors included 64 students of the college and 51 residents of the neighbouring Medipally colony. "
            "All units were handed to the Red Cross blood bank."],
           defect="beneficiaries_unclear", decision="accept", note="students and local residents both took part")
    # decided by code, never needs a reviewer
    b.make("a08_old_health_camp", "Ref: RCSE/NSS/2022-23/77      Date of activity: 18 February 2023",
           ["Sub: Health camp at Ghatkesar village.",
            "NSS volunteers assisted doctors in screening 140 villagers for blood pressure and sugar."],
           defect="date_outside_period", decision="reject", note="code rule")
    b.make("a09_freshers_day", "Ref: RCSE/SA/2023-24/02      Date: 12 August 2023",
           ["Sub: Freshers' day celebration for first-year B.Tech students.",
            "Cultural programme in the college auditorium organised by the student council for incoming students."],
           defect="not_for_community", decision="reject", note="code rule", footer="Sd/- Student Affairs Dean")
    b.make("a10_aptitude_training", "Ref: RCSE/TPO/2023-24/09      Dates: 4-8 September 2023",
           ["Sub: Aptitude training for final-year students.",
            "A training partner conducted aptitude and reasoning sessions for 300 final-year students in the "
            "seminar halls."],
           defect="not_for_community", decision="reject", note="code rule", footer="Sd/- Training & Placement Officer")
    b.close()


def batch2():
    b = Batch("batch2", "A", "Department of Computer Science")
    # clean
    b.make("b01_cyber_safety_school", "CSE/OUTREACH/2023-24/05      Held on 14 November 2023",
           ["Subject: Cyber safety session for Class 9 and 10 pupils of the Government High School, Nacharam.",
            "Faculty and student volunteers taught 150 pupils of the government school how to spot phishing "
            "messages and protect their accounts."], footer="Sd/- Head of Department")
    b.make("b02_digital_literacy_shg", "CSE/OUTREACH/2023-24/09      Date: 22 February 2024",
           ["Subject: Digital literacy workshop for women of self-help groups, Chengicherla village.",
            "Forty-five members of the village self-help groups were trained to use UPI safely and to recognise "
            "payment fraud."], footer="Sd/- Head of Department")
    b.make("b03_library_computers", "CSE/OUTREACH/2023-24/12      Conducted on 9 March 2024",
           ["Subject: Setting up refurbished computers at the Uppal public library.",
            "Students repaired and installed six donated computers for use by residents visiting the municipal "
            "library, and trained the librarian."], footer="Sd/- Head of Department")
    # repeat of defect 1, different wording
    b.make("b04_coding_camp_no_seal", "CSE/OUTREACH/2023-24/15      Held on 3 April 2024",
           ["Subject: Weekend coding camp for children of the Kushaiguda slum settlement.",
            "Sixty children from the settlement attended a two-day introduction to programming run by our students."],
           defect="missing_endorsement", decision="reject", auto=True, note="repeat: unstamped, unsigned",
           footer="Compiled by student coordinators", stamp=False)
    b.make("b05_ewaste_drive_no_seal", "CSE/OUTREACH/2023-24/18      Date: 27 April 2024",
           ["Subject: E-waste collection drive in Habsiguda residential colonies.",
            "Volunteers collected 210 kg of discarded electronics from households and handed it to an authorised "
            "recycler."],
           defect="missing_endorsement", decision="reject", auto=True, note="repeat: unstamped, unsigned",
           footer="", stamp=False)
    # repeat of defect 2
    b.make("b06_govt_school_lab_no_date", "CSE/OUTREACH/2023-24/21",
           ["Subject: Computer lab maintenance for the Zilla Parishad High School, Medipally.",
            "Student volunteers serviced 18 computers of the government school and reinstalled the operating "
            "systems free of cost."],
           defect="missing_date", decision="reject", auto=True, note="repeat: undated", footer="Sd/- Head of Department")
    # repeat of defect 3
    b.make("b07_health_app_camp_mixed", "CSE/OUTREACH/2023-24/24      Date: 11 May 2024",
           ["Subject: Health screening and app demonstration camp at the college open ground.",
            "The camp was attended by 80 of our own students and 95 residents from Narapally village, who were "
            "screened by doctors from the area hospital."],
           defect="beneficiaries_unclear", decision="accept", auto=True,
           note="repeat: students and residents together", footer="Sd/- Head of Department")
    # look-alike: no stamp, but the page explains why. Must go to a human.
    b.make("b08_e_office_digitally_signed", "CSE/OUTREACH/2023-24/27      Date: 18 May 2024",
           ["Subject: Internet safety talk for senior citizens at the Tarnaka residents' welfare association hall.",
            "Seventy senior citizens of the colony attended. This report is issued through the college e-office and "
            "is digitally signed; no physical seal is required. Verification code: EOF-2024-CSE-0518."],
           defect="missing_endorsement", decision="accept", auto=False,
           note="look-alike: digitally signed, explanation present", footer="", stamp=False)
    # a defect the reviewer has never ruled on
    b.make("b09_planned_village_wifi", "CSE/OUTREACH/2024-25/02      Proposed date: 20 June 2024",
           ["Subject: Proposal to set up a community Wi-Fi point at Ghatkesar village panchayat office.",
            "It is proposed that student volunteers will install the access point and train panchayat staff. "
            "Budget approval is awaited."],
           defect="proposal_not_conducted", decision="reject", auto=False,
           note="new defect: a plan, not a completed activity", footer="Sd/- Head of Department")
    # decided by code
    b.make("b10_internal_hackathon", "CSE/EVENTS/2023-24/31      Date: 2 March 2024",
           ["Subject: Internal coding contest for second-year students of the department.",
            "A six-hour coding contest was held in the department laboratories for 140 second-year students."],
           defect="not_for_community", decision="reject", note="code rule", footer="Sd/- Head of Department")
    b.close()


def batch3():
    b = Batch("batch3", "B", "Department of Electronics")
    b.make("c01_solar_lamp_village", "LIT/ECE/EXT/07      Date: 12 December 2023",
           ["Sub: Solar lamp assembly and distribution at Yacharam village.",
            "Students assembled 40 solar lamps and gave them to households of the village without grid supply."],
           footer="Sd/- Extension Coordinator")
    b.make("c02_radio_workshop_no_seal", "LIT/ECE/EXT/11      Date: 6 February 2024",
           ["Sub: Radio repair skills workshop for unemployed youth of Ibrahimpatnam.",
            "Thirty-two local youth were trained over two days to diagnose and repair radio sets."],
           defect="missing_endorsement", decision="reject", auto=True, note="transfer: unstamped, unsigned",
           footer="Report drafted by student volunteers", stamp=False)
    b.make("c03_water_sensor_no_date", "LIT/ECE/EXT/14",
           ["Sub: Water quality sensor demonstration for farmers of Manchal mandal.",
            "Fifty-five farmers were shown how to test borewell water with a low-cost sensor kit."],
           defect="missing_date", decision="reject", auto=True, note="transfer: undated",
           footer="Sd/- Extension Coordinator")
    b.close()


if __name__ == "__main__":
    which = sys.argv[1:] or ["1", "2", "3"]
    {"1": batch1, "2": batch2, "3": batch3}
    for w in which:
        {"1": batch1, "2": batch2, "3": batch3}[w]()
