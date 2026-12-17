"""Synthetic supplier-onboarding documents for a fictional company: the second field the engine is run on.
Same defects in a different setting: an acknowledgement with no signature, one with no date, and one that
says it was signed electronically.   Run:  python data/make_vendor.py
"""
import csv
from pathlib import Path

import pymupdf

ROOT = Path(__file__).parent
BUYER = "Deccan Components Pvt Ltd (fictional)"
ACK = ("We confirm that we have read the Supplier Code of Conduct of {buyer} and agree to comply with it in "
       "all dealings, including its provisions on labour standards, safety, anti-bribery and environmental care.")


class Batch:
    def __init__(self, name):
        self.out = ROOT / name
        self.out.mkdir(exist_ok=True)
        for old in self.out.glob("*.pdf"):
            old.unlink()
        self.rows = []

    def make(self, name, supplier, date_line, body, *, signed=True, footer="Authorised Signatory", defect="none",
             decision="accept", auto=False, note=""):
        doc = pymupdf.open()
        p = doc.new_page(width=595, height=842)
        p.draw_rect(pymupdf.Rect(30, 30, 565, 95), color=(0.45, 0.3, 0.1), fill=(1, 0.97, 0.9))
        p.insert_text((45, 58), f"{supplier} (fictional)", fontsize=14, color=(0.4, 0.25, 0.05))
        p.insert_text((45, 80), "Supplier document  |  SYNTHETIC TEST DOCUMENT", fontsize=9, color=(0.7, 0, 0))
        p.insert_text((45, 130), date_line, fontsize=12)
        y = 165
        for para in body:
            p.insert_textbox(pymupdf.Rect(45, y, 550, y + 80), para, fontsize=10.5)
            y += 85
        if signed:
            p.draw_rect(pymupdf.Rect(410, y + 20, 545, y + 70), color=(0.1, 0.3, 0.5), width=1.5)
            p.insert_text((422, y + 50), "COMPANY STAMP", fontsize=10, color=(0.1, 0.3, 0.5))
        if footer:
            p.insert_text((45, y + 60), ("Sd/- " if signed else "") + footer, fontsize=10.5)
        doc.save(self.out / f"{name}.pdf")
        self.rows.append({"file": f"{name}.pdf", "defect_class": defect, "expected_decision": decision,
                          "may_auto_settle": "yes" if auto else "no", "note": note})

    def close(self):
        with open(self.out / "truth.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(self.rows[0])); w.writeheader(); w.writerows(self.rows)
        print(f"{self.out.name}: {len(self.rows)} documents")


def ack(supplier):
    return [f"To: {BUYER}. Subject: Acknowledgement of the Supplier Code of Conduct by {supplier}.",
            ACK.format(buyer=BUYER)]


def main():
    a = Batch("vendor_a")
    a.make("v01_sri_fasteners", "Sri Fasteners", "Ref: SF/ACK/01      Date: 14 March 2026", ack("Sri Fasteners"))
    a.make("v02_kaveri_castings", "Kaveri Castings", "Ref: KC/2026/118      Date: 2 April 2026", ack("Kaveri Castings"))
    a.make("v03_nova_polymers_unsigned", "Nova Polymers", "Ref: NP/ACK/7      Date: 21 April 2026", ack("Nova Polymers"),
           signed=False, footer="Prepared by the sales desk", defect="missing_endorsement", decision="reject",
           note="no signature, no stamp")
    a.make("v04_zenith_wires_undated", "Zenith Wires", "Ref: ZW/ACK/2026", ack("Zenith Wires"),
           defect="missing_date", decision="reject", note="no date")
    a.make("v05_orbit_tools_brochure", "Orbit Tools", "Ref: OT/MKT/2026      Date: 9 May 2026",
           ["Product brochure: carbide inserts and tool holders.",
            "Orbit Tools offers a full range of turning and milling inserts with next-day delivery across "
            "Telangana."], defect="not_valid_evidence", decision="reject", note="a brochure, not an acknowledgement")
    a.close()

    b = Batch("vendor_b")
    b.make("w01_lakshmi_springs", "Lakshmi Springs", "Ref: LS/ACK/3      Date: 11 June 2026", ack("Lakshmi Springs"))
    b.make("w02_apex_rubber_unsigned", "Apex Rubber", "Ref: AR/2026/55      Date: 19 June 2026", ack("Apex Rubber"),
           signed=False, footer="", defect="missing_endorsement", decision="reject", auto=True,
           note="repeat: no signature, no stamp")
    b.make("w03_trident_gears_undated", "Trident Gears", "Ref: TG/ACK/2026", ack("Trident Gears"),
           defect="missing_date", decision="reject", auto=True, note="repeat: no date")
    b.make("w04_pioneer_cables_esigned", "Pioneer Cables", "Ref: PC/ACK/12      Date: 3 July 2026",
           ack("Pioneer Cables") + ["This acknowledgement was signed electronically through the buyer's supplier "
                                    "portal and carries no wet signature or stamp. E-sign reference: ESN-2026-0703."],
           signed=False, footer="", defect="missing_endorsement", decision="accept", auto=False,
           note="look-alike: signed electronically, explanation present")
    b.make("w05_delta_bearings_old", "Delta Bearings", "Ref: DB/ACK/1      Date: 8 August 2023", ack("Delta Bearings"),
           defect="date_outside_period", decision="reject", note="code rule: signed in an earlier cycle")
    b.make("w06_metro_paints_invoice", "Metro Paints", "Invoice No: MP/2026/4471      Date: 22 July 2026",
           ["Tax invoice for 40 litres of epoxy primer supplied to the Hyderabad plant.",
            "Amount payable within 30 days of delivery."], defect="not_valid_evidence", decision="reject",
           note="an invoice, not an acknowledgement")
    b.close()
    with open(ROOT / "vendor_a" / "rulings.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "decision", "standing", "reason"])
        w.writerow(["v03_nova_polymers_unsigned.pdf", "reject", "yes",
                    "Return to the supplier. The acknowledgement must be signed by an authorised signatory and stamped."])
        w.writerow(["v04_zenith_wires_undated.pdf", "reject", "yes",
                    "Return to the supplier. Without a date it cannot be tied to this onboarding cycle."])


if __name__ == "__main__":
    main()
