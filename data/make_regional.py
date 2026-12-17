"""Generate synthetic evidence documents written in Hindi and Telugu.

Published accreditor queries note that documents in a regional language may not be considered, so a page
that is not in English is a defect a reviewer has to rule on. Pages are laid out as HTML and printed to PDF
by a headless browser so the scripts are shaped correctly.   Run:  python data/make_regional.py
"""
import csv
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent
SETS = {"regional_a": ("g01", "g05"), "regional_b": ("g02", "g03", "g04")}   # rule on set A, then check set B
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "/usr/bin/chromium", "/usr/bin/google-chrome"]

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 18mm }} body {{ font-family: 'Nirmala UI','Noto Sans','Mangal','Gautami',sans-serif; font-size: 12.5pt; line-height: 1.6 }}
.head {{ border: 1.5px solid #1a4d99; background: #eef2ff; padding: 10px 14px; color: #1a3380 }}
.head b {{ font-size: 15pt }} .syn {{ color: #b30000; font-size: 9.5pt }}
.stamp {{ float: right; margin-top: 40px; border: 2px solid #800080; color: #800080; padding: 14px 18px; font-size: 10.5pt }}
.tr {{ margin-top: 26px; border-top: 1px dashed #777; padding-top: 10px }}
</style></head><body>
<div class="head"><b>Riverside College of Science &amp; Engineering (fictional)</b><br>
<span class="syn">{dept} | SYNTHETIC TEST DOCUMENT</span></div>
<p>{ref}</p>{body}{extra}
{stamp}<p style="margin-top:46px">{sign}</p></body></html>"""

STAMP = '<div class="stamp">OFFICE STAMP</div>'
DOCS = [
    # file, dept, ref line, body (html), extra (html), signed, defect, expected, may auto, note
    ("g01_telugu_eye_camp", "Department of Telugu", "Ref: RCSE/TEL/2023-24/05 &nbsp;&nbsp; తేదీ: 5 ఫిబ్రవరి 2024",
     "<p>విషయం: నారపల్లి గ్రామంలో ఉచిత కంటి పరీక్ష శిబిరం నివేదిక.</p>"
     "<p>ఎన్.ఎస్.ఎస్. వాలంటీర్లు వైద్యులతో కలిసి గ్రామానికి చెందిన 120 మంది నివాసితులకు కంటి పరీక్షలు నిర్వహించారు. "
     "18 మందిని ఉచిత శస్త్రచికిత్స కోసం ఆసుపత్రికి పంపించారు.</p>", "", True,
     "regional_language", "reject", "no", "Telugu, no translation"),
    ("g02_hindi_health_camp", "Department of Hindi", "Ref: RCSE/HIN/2023-24/03 &nbsp;&nbsp; दिनांक: 12 जनवरी 2024",
     "<p>विषय: घटकेसर गाँव में निःशुल्क स्वास्थ्य शिविर की रिपोर्ट।</p>"
     "<p>एन.एस.एस. स्वयंसेवकों ने डॉक्टरों के साथ मिलकर गाँव के 150 निवासियों की स्वास्थ्य जाँच की। "
     "ज़रूरतमंद लोगों को निःशुल्क दवाइयाँ वितरित की गईं।</p>", "", True,
     "regional_language", "reject", "yes", "Hindi, no translation: repeat of the Telugu ruling"),
    ("g03_telugu_literacy_drive", "Department of Telugu", "Ref: RCSE/TEL/2023-24/09 &nbsp;&nbsp; తేదీ: 20 మార్చి 2024",
     "<p>విషయం: మేడిపల్లి కాలనీలో వయోజన అక్షరాస్యత కార్యక్రమం నివేదిక.</p>"
     "<p>విద్యార్థులు కాలనీకి చెందిన 60 మంది మహిళలకు చదవడం మరియు రాయడం నేర్పించారు.</p>", "", True,
     "regional_language", "reject", "yes", "Telugu, no translation: repeat"),
    ("g04_hindi_with_translation", "Department of Hindi", "Ref: RCSE/HIN/2023-24/07 &nbsp;&nbsp; दिनांक: 2 मार्च 2024",
     "<p>विषय: उप्पल वार्ड में मतदाता जागरूकता अभियान की रिपोर्ट।</p>"
     "<p>स्वयंसेवकों ने वार्ड के निवासियों को मतदाता पंजीकरण के बारे में जानकारी दी।</p>",
     '<div class="tr"><p>English translation, certified by the Head of the Department: Report on the voter '
     'awareness drive in Uppal ward, held on 2 March 2024. Volunteers explained voter registration to residents '
     'of the ward.</p></div>', True,
     "regional_language", "accept", "no", "look-alike: a certified English translation is attached"),
    ("g05_english_tree_plantation", "Department of Telugu", "Ref: RCSE/TEL/2023-24/11 &nbsp;&nbsp; Date: 8 April 2024",
     "<p>Subject: Tree plantation drive at Boduppal lake bund.</p>"
     "<p>Students and residents of the area planted 200 saplings with the municipal horticulture staff.</p>", "",
     True, "none", "accept", "no", "English, clean"),
]


def browser() -> str:
    for b in BROWSERS:
        if Path(b).exists():
            return b
    found = shutil.which("msedge") or shutil.which("chromium") or shutil.which("google-chrome")
    if not found:
        sys.exit("No Chromium-based browser found to print the pages.")
    return found


def main() -> None:
    exe, rows = browser(), {k: [] for k in SETS}
    for k in SETS:
        (ROOT / k).mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for name, dept, ref, body, extra, signed, defect, expected, auto, note in DOCS:
            html = Path(tmp) / f"{name}.html"
            html.write_text(PAGE.format(dept=dept, ref=ref, body=body, extra=extra, stamp=STAMP if signed else "",
                                        sign="Sd/- Head of the Department" if signed else ""), encoding="utf-8")
            which = next(k for k, v in SETS.items() if name[:3] in v)
            pdf = ROOT / which / f"{name}.pdf"
            subprocess.run([exe, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                            f"--print-to-pdf={pdf}", html.as_uri()], check=True, capture_output=True, timeout=120)
            rows[which].append({"file": pdf.name, "defect_class": defect, "expected_decision": expected,
                                "may_auto_settle": auto, "note": note})
    for k, rs in rows.items():
        with open(ROOT / k / "truth.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rs[0])); w.writeheader(); w.writerows(rs)
        print(f"{k}: {len(rs)} documents")


if __name__ == "__main__":
    main()
