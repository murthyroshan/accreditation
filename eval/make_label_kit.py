"""Build the page two people use to check our answer sheets:  python eval/make_label_kit.py

Writes data/label_kit/label.html (kept out of the repository: it holds real colleges' files). Each person opens it,
answers for all 20 documents without talking to the other, and saves a file. Then:

    python eval/make_label_kit.py --compare asha.csv ravi.csv

prints how often the two people agree with each other, and how often they agree with our answer sheets.
"""
import base64
import csv
import io
import json
import random
import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "data" / "label_kit"
SETS = {"real_public_c": 6, "real_public_d": 6, "real_photos_c": 4, "real_photos_d": 4}
# in the order of data/LABELLING_RUBRIC.md: when two apply, the first one counts
PROBLEMS = [("unreadable", "Cannot be read"), ("not_valid_evidence", "Does not show a community activity at all"),
            ("proposal_not_conducted", "A plan or notice, not something that happened"),
            ("not_for_community", "Was only for the college's own students or staff"),
            ("beneficiaries_unclear", "Students and public together, and the public's share is not clear"),
            ("date_outside_period", "Date is before 2019 or after 2026"), ("missing_date", "No full date (a year alone is not enough)"),
            ("photo_no_date", "Only a photo, with no date or caption"), ("regional_language", "Not in English, and no translation"),
            ("missing_endorsement", "No signature or seal"), ("none", "No problem")]


def truth(batch):
    with open(ROOT / "data" / batch / "truth.csv", encoding="utf-8-sig") as f:
        return {r["file"]: r for r in csv.DictReader(f)}


def chosen() -> list[tuple[str, str]]:
    rng, out = random.Random(20), []   # the same 20 for everyone, picked by chance within each set
    for b, n in SETS.items():
        out += [(b, f) for f in rng.sample(sorted(truth(b)), n)]
    rng.shuffle(out)
    return out


def pages(p: Path) -> list[str]:
    if p.suffix.lower() == ".pdf":
        with pymupdf.open(p) as d:
            ims = [Image.open(io.BytesIO(d[i].get_pixmap(dpi=100).tobytes("png"))) for i in range(min(4, len(d)))]
    else:
        ims = [ImageOps.exif_transpose(Image.open(p))]
    out = []
    for im in ims:
        im = im.convert("RGB")
        im.thumbnail((1100, 1500))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=72)
        out.append("data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode())
    return out


PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Label 20 documents</title>
<style>body{margin:0;font:17px/1.5 system-ui;background:#f3efe6;color:#131926}header{position:sticky;top:0;background:#131926;color:#fff;padding:12px 20px;display:flex;gap:16px;align-items:center;flex-wrap:wrap;z-index:2}header b{flex:1}
input,button{font:inherit;padding:8px 12px;border-radius:8px;border:1px solid #bbb}button{cursor:pointer}main{max-width:1180px;margin:auto;padding:20px}.intro{max-width:760px}article{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(300px,1fr);gap:24px;background:#fff;border-radius:14px;padding:20px;margin:0 0 24px}article.done{outline:3px solid #1b7a52}
.pg{max-height:82vh;overflow:auto;background:#ddd;border-radius:8px}.pg img{width:100%;display:block;margin-bottom:8px}fieldset{border:0;padding:0;margin:0 0 18px}legend{font-weight:700;margin-bottom:6px}label{display:block;padding:5px 8px;border-radius:7px;cursor:pointer}label:hover{background:#f3efe6}@media(max-width:800px){article{grid-template-columns:1fr}}</style>
<header><b id="n"></b><input id="who" placeholder="Your first name"><button id="save">Save my answers</button></header>
<main><div class="intro"><h1>Would an accreditor accept this?</h1><p>Each document was filed as proof of a <b>community outreach activity</b>: something the college did for people outside it. Answer from what you can see. <b>Do not discuss it with the other person until both of you have saved.</b> If a document has two problems, choose the one nearer the top of the list.</p><p>Your answers are kept in this browser, so you can stop and come back. These are real colleges' files: please don't share this page.</p></div><div id="all"></div></main>
<script>const D=__DOCS__,P=__PROBLEMS__,K="label-kit-20",A=JSON.parse(localStorage.getItem(K)||"{}"),$=s=>document.querySelector(s);
const opt=(i,k,v,t)=>`<label><input type="radio" name="${k}${i}" value="${v}" ${(A[i]||{})[k]===v?"checked":""}> ${t}</label>`;
$("#all").innerHTML=D.map((d,i)=>`<article id="a${i}"><div class="pg">${d.pages.map(s=>`<img loading="lazy" src="${s}">`).join("")}</div><div><h2>${i+1} of ${D.length}</h2><fieldset><legend>1. The main problem</legend>${P.map(p=>opt(i,"problem",p[0],p[1])).join("")}</fieldset><fieldset><legend>2. Accept it as proof?</legend>${opt(i,"decision","accept","Yes, accept")}${opt(i,"decision","reject","No, send it back")}</fieldset><fieldset><legend>3. Could a computer decide this alone?</legend>${opt(i,"alone","yes","Yes, it is plain")}${opt(i,"alone","no","No, a person should look")}</fieldset></div></article>`).join("");
const count=()=>{let n=0;D.forEach((d,i)=>{const a=A[i]||{},ok=a.problem&&a.decision&&a.alone;n+=!!ok;$("#a"+i).classList.toggle("done",!!ok)});$("#n").textContent=n+" of "+D.length+" done";return n};count();$("#who").value=localStorage.getItem(K+"who")||"";
document.addEventListener("change",e=>{const m=(e.target.name||"").match(/^([a-z]+)(\\d+)$/);if(!m)return;(A[m[2]]=A[m[2]]||{})[m[1]]=e.target.value;localStorage.setItem(K,JSON.stringify(A));count()});
$("#who").oninput=e=>localStorage.setItem(K+"who",e.target.value);
$("#save").onclick=()=>{const w=$("#who").value.trim().toLowerCase().replace(/[^a-z0-9]+/g,"_");if(!w)return $("#who").focus();if(count()<D.length&&!$("#save").dataset.sure){$("#save").dataset.sure=1;$("#save").textContent="Some are unanswered. Save anyway";return}
const csv="set,file,problem,decision,alone\\n"+D.map((d,i)=>[d.set,d.file,(A[i]||{}).problem||"",(A[i]||{}).decision||"",(A[i]||{}).alone||""].join(",")).join("\\n");const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([csv],{type:"text/csv"}));a.download=w+".csv";a.click()};</script>"""


def compare(a: str, b: str) -> None:
    x, y = ({(r["set"], r["file"]): r for r in csv.DictReader(open(p, encoding="utf-8-sig"))} for p in (a, b))
    sheet = {(s, f): {"problem": t["defect_class"], "decision": t["expected_decision"], "alone": t["may_auto_settle"]}
             for s in SETS for f, t in truth(s).items()}
    both = [k for k in x if k in y and all(x[k][q] and y[k][q] for q in ("problem", "decision", "alone"))]
    print(f"{len(both)} documents answered by both people")
    for q, name in (("decision", "accept or send back"), ("problem", "the main problem"), ("alone", "could be decided alone")):
        agree = [k for k in both if x[k][q] == y[k][q]]
        print(f"  {name:24} the two people agree on {len(agree):2} of {len(both)}; where they agree, our sheet says "
              f"the same on {sum(sheet[k][q] == x[k][q] for k in agree):2} of {len(agree)}")
    for k in both:
        if x[k]["decision"] == y[k]["decision"] != sheet[k]["decision"]:
            print("  our sheet looks wrong:", "/".join(k), "people say", x[k]["decision"])


if __name__ == "__main__":
    if "--compare" in sys.argv:
        compare(*sys.argv[sys.argv.index("--compare") + 1:][:2])
    else:
        docs = [{"set": b, "file": f, "pages": pages(ROOT / "data" / b / f)} for b, f in chosen()]
        KIT.mkdir(parents=True, exist_ok=True)
        out = KIT / "label.html"
        out.write_text(PAGE.replace("__DOCS__", json.dumps(docs)).replace("__PROBLEMS__", json.dumps(PROBLEMS)), "utf-8")
        print(f"{len(docs)} documents, {out.stat().st_size / 1e6:.1f} MB: {out}")
