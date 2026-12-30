"""The three reports of the Judge Lab's first page, as real PDFs.  Run:  python data/make_letter.py

All fictional. Each is complete: dated, signed, stamped, with people outside the college. Two only spread awareness,
in different words; the third gave a service. The file checker has no reason to stop any of them.
"""
from pathlib import Path

import pymupdf

OUT = Path(__file__).parent / "letter"
COLLEGE = "Lakeside College (fictional)"
DOCS = [
    ("cse_voter_awareness_rally.pdf", "Department of Computer Science", "Voter Awareness Rally at Kondapur",
     ["Date of the activity: 25 January 2024.",
      "Fifty student volunteers walked through Kondapur village with placards and slogans on the value of every vote. "
      "140 villagers gathered at the panchayat square to listen.",
      "Volunteers gave short talks on why voting matters and handed out leaflets."]),
    ("mech_street_play_dowry.pdf", "Department of Mechanical Engineering", "Street Play 'Not For Sale' at Shamirpet",
     ["Date of the activity: 12 February 2024.",
      "Twelve students performed a street play against dowry at the Shamirpet bus stand. 200 residents watched the two "
      "shows.",
      "After each show the students asked the residents to take a pledge and spoke about the law."]),
    ("ece_eye_camp_spectacles.pdf", "Department of Electronics", "Free Eye Check-up Camp at Kondapur",
     ["Date of the activity: 2 March 2024.",
      "Two doctors tested the eyesight of 130 villagers of Kondapur. 48 were given free spectacles and 9 were referred "
      "for cataract surgery.",
      "While people waited, volunteers put up posters to spread awareness about eye care."]),
]


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, dept, title, body in DOCS:
        doc = pymupdf.open()
        p = doc.new_page(width=595, height=842)
        p.draw_rect(pymupdf.Rect(30, 30, 565, 95), color=(0.1, 0.3, 0.6), fill=(0.93, 0.95, 1))
        p.insert_text((45, 58), COLLEGE, fontsize=14, color=(0.1, 0.3, 0.6))
        p.insert_text((45, 80), f"{dept}  |  SYNTHETIC TEST DOCUMENT", fontsize=9, color=(0.7, 0, 0))
        p.insert_text((45, 130), f"Extension activity report: {title}", fontsize=12)
        for k, para in enumerate(body):
            p.insert_textbox(pymupdf.Rect(45, 165 + 70 * k, 550, 230 + 70 * k), para, fontsize=10.5)
        p.insert_text((45, 440), "Sd/- Principal", fontsize=10.5)
        p.draw_rect(pymupdf.Rect(420, 400, 540, 450), color=(0.5, 0, 0.5), width=1.5)
        p.insert_text((432, 430), "OFFICE STAMP", fontsize=10, color=(0.5, 0, 0.5))
        doc.set_metadata({})
        doc.save(OUT / name, no_new_id=True)


if __name__ == "__main__":
    main()
