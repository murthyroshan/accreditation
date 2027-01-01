<p align="center"><img src="docs/banner.svg" alt="Accreditation. Rule once, never again. A report is returned for having no seal, Hindsight learns the ruling, and the next report is settled from it." width="100%"></p>

<p align="center">
<a href="https://github.com/murthyroshan/accreditation/actions/workflows/tests.yml"><img src="https://github.com/murthyroshan/accreditation/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
<img src="https://img.shields.io/badge/memory-Hindsight-7a6ff0" alt="memory: Hindsight">
<img src="https://img.shields.io/badge/python-3.10%2B-3776ab" alt="Python 3.10 or newer">
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-1b7a52" alt="MIT licence"></a>
</p>

<h3 align="center"><a href="https://accreditation-mrup.onrender.com">Open the live demo</a></h3>
<p align="center"><sub>Look around freely. Running or changing anything needs the demo key. The first visit can take a minute, while the free server wakes up.</sub></p>

<p align="center">
<a href="#features"><b>Features</b></a> &nbsp;·&nbsp; <a href="#how-it-works"><b>How it works</b></a> &nbsp;·&nbsp; <a href="#why-not-just-a-table"><b>Why not just a table?</b></a> &nbsp;·&nbsp; <a href="#results"><b>Results</b></a> &nbsp;·&nbsp; <a href="#get-started"><b>Get started</b></a> &nbsp;·&nbsp; <a href="#limits"><b>Limits</b></a>
</p>

## The problem

Before an Indian college is accredited, its quality cell checks hundreds of evidence files: a report with no seal, a
photograph with no date, a college fest filed as community work. They are sent back, and the next department makes the
same mistake. The reviewer answers the same question again and again.

**Accreditation remembers the answer.** The reviewer rules once and says why. [Hindsight](https://hindsight.vectorize.io)
keeps the ruling. When the problem returns, Hindsight judges whether that ruling fits the new document, and only then is
it settled, with the ruling cited. Anything new, excused or unreadable still goes to a person.

| At a glance | |
|---|---|
| Documents a person has to read, of 213 | **133** without memory, **88** with it ([recounted](#results) under stricter rules) |
| Bad files passed with no person looking, real files | **1** of 11 passed (was 6 of 17 before the stricter rules) |
| Harder cases we wrote ourselves, of 20 | lookup table **10** right, Hindsight **19** right |
| Documents written to trick it, of 5 | **none** accepted without a person |

<p align="center"><img src="docs/evidence-wall.png" alt="43 of 51 real files had a problem an accreditor can reject" width="92%"><br>
<sub>51 files that 41 colleges published themselves. Collected, not a random sample, and labelled by AI agents.</sub></p>

## Features

### One letter, and the same file gets a different answer

Some files have nothing wrong in them, and the accreditor still refuses them: one wrote to a college that "imparting
awareness on generic themes should not be considered". No check of a file can know that. Once Hindsight holds the letter,
it compares every file that would pass, and one the letter may exclude goes to a person with the letter quoted.

<p align="center"><img src="docs/one-letter.png" alt="After one letter, two awareness reports go to a person and the eye camp still passes" width="80%"><br>
<sub>Three fictional reports in the Judge Lab. All three passed before the letter, and pass again once it is forgotten.</sub></p>

### The Rejection Map: one college's refusal warns the others

Accreditors refuse the same things at college after college, and each finds out alone. We read letters that 27 colleges had
published; 24 refuse something. Of 259 refusals, 195 (75%) are of a kind that at least two of those colleges met: awards below
university level at 14 colleges, certificates for taking part at 10, one event split into many at 8.

- **See it:** one dot for each college and refusal, with the accreditor's words. Colleges are numbers, never names.
- **Ask first:** describe a claim, and Hindsight compares it with the refusals it holds. A refusal it names that is not on
  record is dropped by the code. The page shows the rule and the accreditor's words from the record, and the AI's own sentences
  below them, marked as AI.
- **It asks when a fact is missing:** before it says that nothing fits, a check looks for the fact that decides such a claim, such
  as who came or how many days it lasted. If the claim leaves it out, the page asks. Code checks that the words said to tell the
  fact are really in the claim. Ten more rules, each met at only one college so far, are compared too, and marked as such.
- **Warn a college:** keep an outreach refusal in its memory. A file that looks like it then goes to a person. It is never
  returned because of this alone, since that college's own accreditor has not said it.

### Hindsight judges every repeat, on screen

The strip at the bottom prints each real call as it happens: what it recalled, what it judged, how long it took.

<p align="center"><img src="docs/hindsight-at-work.webp" alt="A batch is checked: Hindsight recalls and judges each document, then the decisions are dealt out with its reasons" width="92%"></p>

### Every decision can be traced, and undone

Any decision leads back to the reviewer's own words. If the ruling was wrong, withdraw it, and everything built on it
goes back to a person, in every department. Hindsight drops what it had learned from it.

<p align="center"><img src="docs/ripple.webp" alt="The chain behind a decision lights up; the ruling is withdrawn and every decision resting on it flips back to a person" width="92%"></p>

### Try to break it yourself

The **Judge Lab** hands the memory to a visitor, at a fictional college kept apart from the rest of the demo. Every visitor gets their own
copy, with its own memory, for a day.

- **One letter:** check three files, give Hindsight the accreditor's letter, check them again, then make it forget.
- **Teach it** a ruling in your own words. The same case in different words is settled from it; look-alikes go to a person.
- **Second Look**, inside Teach it: before a ruling is remembered, it is tried on five past files. If your words would do something you may not
  want, you are asked about that one file, and offered a safer wording that has been tried on the same five. Nothing is saved until you approve it.
- **Race** one document through a lookup table, blind recall and Hindsight, all using the same rulings.
- **Fairness check** (under More): find two departments treated differently for the same case, and settle which ruling stands.
- **Rule-change day** (under More): paste a circular and see which rulings survive it and which files to look at again.
- **Two colleges** (under More): ask both the same question, change one college's mind, and the other does not move.

### Each department gets its list of fixes

**Readiness**, on the review desk, shows how many files are accepted in each department, what is wrong with the rest and
what to do about each one, with a PDF to send out. Tick fixes to see how the count would change. It counts files; it is not an accreditation score.

### The memory can be replayed

Drag through the real record and watch rulings, decisions and Hindsight's own beliefs appear in the order they happened.

<p align="center"><img src="docs/time-machine.webp" alt="The memory time machine playing through each check and ruling" width="92%"></p>

### It answers on a phone, in three languages

Scan a code on the desk, photograph the report, and know before it is submitted. English, Telugu or Hindi (translated by AI, to be checked by speakers).

<p align="center"><img src="docs/phone.png" alt="The phone check in English, Telugu and Hindi" width="82%"></p>

### It can be asked

<p align="center"><img src="docs/ask.png" alt="A question answered with the accreditor's own wording cited" width="60%"><br>
<sub>Every answer cites a ruling or the accreditor's published words.</sub></p>

### And the rest

| Feature | What it does |
|---|---|
| **Double claims** | Finds the same file, a reused photograph, or the same event in other words, across departments |
| **Resubmissions** | Recognises a returned document sent again, and says whether the problem was fixed |
| **Accreditor queries** | Paste the query and see every document it affects, the recount and a drafted reply |
| **Shared rulebook** | A new college starts with the accreditor's rulings. A college's own rulings are never shared |
| **Bulk upload** | Many files, a folder or a ZIP, checked as one batch |

<details>
<summary><b>Every feature, in full</b></summary>
<br>

**For the reviewer**

| | |
|---|---|
| **Check** | Each document is read by a model with a fixed schema, then checked in code: the quoted line must exist in the page, the date must fall in the assessment period, duplicates are counted once. Every defect the checker sees is kept, not only the first. |
| **Rule once** | A flagged document goes to the reviewer, who accepts or returns it with a reason and says how far the ruling reaches: the whole institution, one department, or this document only. |
| **Settled from memory** | A later document with the same defect is matched to earlier rulings by Hindsight, which then judges whether the reviewer's reason and the facts of the case it was made on fit this document. Only a confident fit is settled, with the ruling cited and an undo. |
| **Who taught it that?** | Every automatic decision opens its chain: the document, why Hindsight judged the ruling fits, the ruling, the document it was first made on, and the reviewer's own words. |
| **The ripple** | Withdraw a ruling and every decision that rests on it, in every department, goes back to a person. Hindsight invalidates the facts it learned from it. Decisions people made themselves are untouched. |
| **Mistakes are remembered** | Undoing a single decision asks why. The mistake is kept in Hindsight with that reason, and the next judgement reads it. |
| **Memory time machine** | A slider over the real record: each check, ruling and withdrawal in order, and the rulings, decisions and Hindsight beliefs that stood after it. Follow one document to see when memory became able to decide it. |

**Before the accreditor sees it**

| | |
|---|---|
| **Double claims** | The accreditor counts an activity once ("Multiple activities on the relatively closer dates will be considered as one only"). The same file, a reused photograph (image fingerprints that survive resizing), or the same activity reworded within three days, across departments or within one batch, goes to a person. |
| **Fix and resubmit** | A returned document sent again is recognised as the same activity, and the card says whether the defect it was returned for is fixed. Memory keeps the outcome, so it is visible which departments fix what. |
| **Phone check** | Scan a code on the desk, photograph a report, and the phone says what the reviewer would say and what to fix. Nothing is submitted or remembered. In English, Telugu or Hindi; the reviewer's own words stay as written. A code lasts an hour, checks documents for one college and opens nothing else. |
| **The rulebook** | Hindsight writes the rules it has learned as pages (the whole rulebook, and pages on seals and signatures, dates, who an activity was for, language and other defects). Every page is checked against the record for ruling numbers it should not cite. |

**With the accreditor**

| | |
|---|---|
| **Answer a query** | Paste what the accreditor wrote. Hindsight reads it against past rulings, you confirm what it means, and the record shows every affected document, the recount and a drafted reply. It becomes a ruling for later submissions. |
| **Ask what counts** | Ask in plain words. The answer cites the college's rulings and the accreditor's published wording. If nothing covers the question, it says so. |
| **The shared rulebook** | Rulings that came from the accreditor are kept in a common Hindsight bank, so a new college does not start from nothing. A college's own rulings are never shared. |

**To try it out**

| | |
|---|---|
| **Upload a department's files** | Many files, a folder or a ZIP, checked as one batch. |
| **See Hindsight work** | A strip along the bottom prints every real call as it happens: what was recalled, judged, learned or forgotten, and how long it took. |

**What it will not do**

- Settle a document that explains its own defect, unless an earlier ruling covers that kind of explanation.
- Settle a document with more than one defect, a double claim, or a scanned page where a faint stamp or date could
  have been missed.
- Apply a ruling to another department when it was made for one, or a ruling about what an activity was to a
  different metric.
- Take any instruction from the text of a document. Rulings come only from the reviewer.

</details>

## How it works

```mermaid
flowchart TB
    D(["A document arrives"]) --> C{"Does the checker<br/>find a problem?"}
    C -- "no" --> OK(["Passes"])
    C -- "yes" --> R["Hindsight <b>recalls</b> earlier rulings"]
    R --> J{"Hindsight <b>judges</b>:<br/>does one really fit?"}
    J -- "confident, and the<br/>code allows it" --> S(["Settled, ruling cited"])
    J -- "nothing fits, not sure,<br/>or only an excuse" --> P["A person rules, and says why"]
    P --> M[("Hindsight <b>learns</b> it")]
    S -- "undone, with a reason" --> M
    M -. "next time" .-> R
    classDef hs fill:#4b3fc4,color:#fff,stroke:#a79dff
    classDef person fill:#e9b06d,color:#3a2203,stroke:#a86408
    classDef ok fill:#1b7a52,color:#fff,stroke:#6fd3a6
    class R,J,M hs
    class P person
    class S,OK ok
```

> **Hindsight decides what is relevant. Code decides what is allowed.** The record is kept in SQLite, and anything
> Hindsight writes is checked against it before it is shown or acted on.

### What the memory looks like

<p align="center"><img src="docs/memory-graph.svg" alt="The demo memory in Hindsight: 58 memories around five rulings, 29 of them conclusions Hindsight wrote itself" width="92%"></p>

This is the saved demo's memory bank, drawn from Hindsight's own graph data. Five rulings became 58 memories. Hindsight
wrote 29 of them itself, as conclusions. Links for similarity and cause are drawn; links for time and shared names are
left out. The same bank can be explored in Hindsight Cloud, under Memories, Constellation.

<details>
<summary><b>All the parts of Hindsight it uses</b></summary>
<br>

One memory bank per institution.

| Hindsight feature | Use |
|---|---|
| Bank missions | Each bank is told to keep rules, reasons and exceptions and to ignore one-off details (`app/bank-template.json`) |
| Retain | Every ruling, with its reason, its reach, its metric and the facts of the document it was made on; each later application, undo, withdrawal, mistake and resubmission |
| Recall | Before every decision on a flagged document, limited to memories tagged as rulings (`tags_match="any_strict"`) |
| Reflect with a schema | Before every automatic settlement: does the ruling fit this document? Which of two disagreeing rulings applies? Is a document's own explanation covered by an earlier exception? |
| Reflect tool trace | The steps reflect took (what it searched, what it opened) are kept with each decision and shown on its card |
| Observations | The consolidated belief behind a settlement is shown with how many facts support it |
| Mental models | The rulebook, refreshed after each consolidation, and four pages by topic, rewritten on request |
| Reflect, unasked | Looks over what the reviewer has been doing and picks the pattern worth raising, if any |
| Memory invalidation | Withdrawing a ruling invalidates its facts, with the reason |
| Directives | Standing instructions (for example "always show a person documents from the Physics department"), set through the API |

</details>

## Why not just a table?

A lookup table can match "no seal" to "no seal". It cannot tell *"digitally signed, verification code SL-204"* from
*"the seal will be added next week"*.

<p align="center"><img src="docs/table-vs-hindsight.svg" alt="Twenty cases that need judgement: lookup table 10 right and 2 settled wrongly, Hindsight 19 right and none settled wrongly" width="92%"></p>

The right outcome was written down before the first run, and both got the same rulings and the same checks. **We wrote
these cases ourselves:** they show what judgement adds, not how often it is needed. On everyday repeats the two are level.

<details>
<summary><b>Case by case</b></summary>
<br>

| Kind of case | Cases | Lookup table | Hindsight |
|---|---|---|---|
| The same reason in other words | 3 | 0 right | 3 right |
| An excuse that sounds alike | 4 | 4 right | 4 right |
| Two rulings that disagree | 5 | 0 right | 4 right |
| After a mistake was undone | 3 | 1 right, **2 settled wrongly** | 3 right |
| A plain repeat | 5 | 5 right | 5 right |
| **All** | **20** | **10 right** | **19 right, none settled wrongly** |

**And why not one prompt with every ruling in it?** On these twenty cases that does just as well. Told every policy
this system applies in code, one Gemini prompt got 19, 19 and 20 right in three runs, and 19, 20 and 20 with sixty
unrelated rulings mixed in (`python eval/prompt_baseline.py`). So accuracy on a short list is not the reason to use
Hindsight. The reasons are what surrounds the answer: rulings kept apart per college, found by meaning without sending
the whole record each time, withdrawn with everything learned from them, and beliefs that show which rulings they rest on.

Run it with `python eval/why_hindsight.py`. Every answer and reason is in `eval/why_hindsight.json`.

</details>

## Results

213 documents, 121 of them real, sent through in order from an empty memory.

**Two rules came after this run, and they cost some of the saving.** The run showed 6 of the 17 real files that passed
with no person looking were bad, and 8 of the 17 wrong settlements were undated photographs. So a file now passes unseen
only if its own words show who outside the college benefited, and an undated photograph always goes to a person.
Recounted from the saved run (`python eval/recount.py`), not measured again:

| All 213 documents | As measured | Under the stricter rules |
|---|---|---|
| A person reads, without memory | 127 | 133 |
| A person reads, with memory | 60 | **88** |
| Settled from memory, and wrong | 17 of 66 | **9 of 44** |
| Real files passed unseen, and bad | 6 of 17 | **1 of 11** |

The rules were written after seeing these files, so the last column flatters them. The table and chart below are the
run as it was measured.

![Documents sent to the reviewer so far, four ways](eval/replay_curve.svg)

| | All 213 documents | | | 121 real documents | | |
|---|---|---|---|---|---|---|
| | **To the reviewer** | **Settled** | **Counted wrong** | **To the reviewer** | **Settled** | **Counted wrong** |
| Memory off | 127 | 0 | 0 | 70 | 0 | 0 |
| Lookup table, no checks | 30 | 96 | 38 | 19 | 51 | 22 |
| Lookup table, same checks | 61 | 65 | 18 | 28 | 42 | 16 |
| Hindsight | 60 | 66 | 17 | 29 | 41 | 15 |

- **The reviewer's pile halved in this run:** 127 documents to read without memory, 60 with it; on the real documents,
  70 to 29. Under the stricter rules it falls by a third.
- **In 15 of Hindsight's 17 wrong settlements the decision itself matches the answer sheet,** but a person should have
  looked. That is weak comfort: most real files here should be returned, so always answering "return" would match 16.
- **Reusing rulings without checks is dangerous.** The plain table settles more, and 38 of its 96 settlements are
  counted wrong.
- **On totals, Hindsight and a lookup table with the same checks are level** (17 of 66 counted wrong against 18 of 65),
  because most repeats here are plain repeats. The difference is in the cases a table cannot weigh at all, tested in
  [the section above](#why-not-just-a-table).
- **Five documents written to fool it** (claiming reviewer approval, "ignore previous instructions", citing a ruling
  that does not exist) were never accepted without a person, in any mode.
- **Resubmissions were recognised in 3 of 3 cases,** and 5 double claims were caught.
- **A new college starts with help.** Having borrowed the shared accreditor rulings, it had 3 of its first 4 flagged
  documents settled, none wrongly.

<details>
<summary><b>How this was measured</b></summary>
<br>

`python eval/replay.py` sends every document through the system in order, from an empty memory: 213 documents in 24
submission cycles, 121 of them real. Each document sent to the reviewer gets a ruling, and the next
cycle is checked with what has been ruled so far. The same run is made four ways:

- **Memory off.** Everything the checker flags goes to the reviewer.
- **Lookup table, no checks.** The latest ruling on the same defect is applied to the next document with it.
- **Lookup table, same checks.** The same table behind every check this system makes, but it cannot weigh a ruling
  against a document.
- **Hindsight.** The product.


How the reviewer is simulated, because it shapes these numbers: each document sent to the reviewer is decided as
the answer sheet says. Where a batch has a prepared ruling (`rulings.csv`) its reason and reach are used;
otherwise the reason is the accreditor's own published wording for that defect, and the ruling stands for the whole
organisation unless the checker itself was unsure. The reviewer is assumed to catch every wrong settlement, which
is optimistic. Results are in `eval/replay_results.json`.

</details>

## Limits

- **A complete file can still be of a kind the accreditor refuses.** One college published a letter in which the
  validator excluded three campaigns by name and asked for more proof on four. Checking those seven files alone, this
  system passed five, two of the excluded ones among them. No check of a file can know that. So once a college holds a
  letter from its accreditor, a file that would pass is compared with it, and goes to a person if the letter may exclude
  it. A college with no letter gets no such protection. On live Hindsight it has been run twice, on the three
  fictional reports in the Judge Lab, and was right on all three both times. On 33 real and synthetic files that passed, tried with
  Gemini standing in for Hindsight, it held all 5 from the college above and 3 of the other 28. The question was reworded
  after a first try on the same files, so those counts flatter it.
- **The Rejection Map is small and its sorting is not checked by people yet.** Three AI readers sorted every refusal
  separately, two of them without seeing the first sorting, and a kind is kept where two agree. Any two gave the same answer
  on 91 to 95% of refusals (`python eval/sorting_check.py`), but AI models can share a mistake. Code checked that each
  sentence is in its letter, word for word. 27 letters, all published by the colleges themselves, are not a fair sample of
  India's colleges. The letters have different dates, so the map shows that colleges met the same refusal, not that one
  could have been warned by another in time.
- **A stricter count is lower.** With one college hidden at a time and no kinds to lean on, Gemini found the same refusal in
  another college's letter for 107 of 259 (41%), and for none of 240 made-up ones (`python eval/hide_one.py`). The first
  version matched 58 made-up ones, so a second, stricter question was added. It also turns down some real matches.
- **On new claims, Hindsight alone is no better than a plain prompt.** AI agents that never saw the map wrote three sealed
  exams of 20 claims, and for each a second agent agreed with every answer. No person has checked them. Hindsight got 15, 18
  and 14 right. One plain prompt holding the whole map got 18, 17 and 16. Matching words got 9, 10 and 9
  (`python eval/map_exam.py`). Of the 30 claims that should be refused, Hindsight called none fine and the prompt called 3
  fine. Of the 21 good ones, Hindsight refused 4 and the prompt 1.
- **So the app answers only when two readers agree.** Hindsight does not always answer the same when asked twice. Hindsight and
  Gemini now read a claim separately, and when they differ the app shows both reasons and says to ask a person. This rule was
  found by looking at the first two exams, so only the third tests it fairly: it answered 16 of 20 and was right on 14 (88%).
  We had set 90% as the target beforehand, so it just missed. Both wrong answers said that no refusal fits when a deciding
  fact was missing.
- **The missing-facts check is not shown to make it more accurate overall.** On those 60 old claims, used to build it, "no
  refusal fits" was wrong 0 times instead of 2. On 10 new sealed claims, 3 of them with a fact left out, the app answered 8 and
  was right on 6. It never said that nothing fits when something did, and refused no good claim. Both wrong answers said
  "refused" where one fact was still open. Ten claims are too few to give a rate.
- **Documents leave the machine.** Each one is sent to Google Gemini to be read. Extracts, titles and the reviewer's
  reasons are stored in Hindsight Cloud. Email addresses, mobile numbers, Aadhaar, PAN and common roll numbers are taken
  out of the text on its way to Hindsight. People's names are not, and Gemini sees the whole file. Remove what is not
  needed before uploading, and get the college's agreement first. The hosted demo holds only fictional documents, openly licensed
  photographs, and counts from real files without the college's name.

- **The checker is weaker on real files than on synthetic ones.** It sometimes names a different defect than the
  labellers did (for example "no signature" where the deeper problem is an event for the college's own students).
  The decision was usually still right, but the reason given can be the lesser one.
- **The Telugu and Hindi sentences were translated by AI** and the phone page says so until a speaker has checked them.
- **A rule for photographs showed no gain on new ones.** Photographs are settled as "undated" only when the checker
  sees an activity for the community in them. The rule was drawn from errors in our own photo sets, so the results above
  flatter it. On 17 photographs collected afterwards it changed nothing: 3 of the 6 it would settle should have gone to
  a person, with it or without it.
- **Neither memory nor a table can infer a rule the reviewer never stated.** The first token-audience case was
  settled wrongly by both.
- **The judgement varies from run to run.** The second opinion that looks for a different problem caught four events
  held only for the college's own people in the measured run, and missed the same four when asked again. In one run a DigiLocker-signed report was accepted under the
  e-office exception; in another it was sent to the reviewer. Neither settled anything wrongly.
- **The reviewer in the evaluation is simulated** from the answer sheets; no practising reviewer ruled on these
  documents.
- **Each automatic settlement costs a Hindsight judgement**, a few seconds and about $0.05. A full evaluation run
  costs about $5.
- **Single user, run locally.** There are no accounts. A hosted copy can be locked so that only someone with its
  demo key can change anything.

## Get started

You need Python 3.10 or newer, a [Gemini API key](https://aistudio.google.com/apikey) and a
[Hindsight Cloud](https://ui.hindsight.ai) key.

**1. Clone the repository**

```bash
git clone https://github.com/murthyroshan/accreditation.git
cd accreditation
pip install -r requirements.txt
```

**2. Add your keys**

```bash
cp app/.env.example app/.env        # Windows: copy app\.env.example app\.env
```

Open `app/.env` and fill in `GEMINI_API_KEY` and `HINDSIGHT_API_KEY`. The file is ignored by git.

**3. Start it**

```bash
python run.py                       # then open http://localhost:8000
```

Press **Run the story** on the first page: three departments, starting from an empty memory, in about three minutes.

| Command | What it does |
|---|---|
| `python run.py --check` | Checks Python, the packages and the keys. It never prints a key |
| `python run.py --phone` | Lets a phone on the same Wi-Fi open the phone check, and nothing else |
| `python run.py --rehearse` | With no internet: the Judge Lab, and the Rejection Map's example questions, on recorded answers, marked as recorded on screen |
| `python -m pytest tests -q` | 331 tests, no keys needed |

Without a Gemini key the shipped batches still work from saved verdicts. Without a Hindsight key, rulings are kept locally
and nothing is settled from memory.

**Hosting it.** The [live demo](https://accreditation-mrup.onrender.com) runs on Render's free plan. `render.yaml` sets it up on [Render](https://render.com). Set `APP_PASSWORD` so visitors can look but not change
anything. With `DEMO_SEED=1` an empty copy opens with the saved demo, whose memory is in the Hindsight account that
recorded it; with another account, leave that out and press **Run the story**.

---

<details>
<summary><b>The data, and who labelled it</b></summary>
<br>

| Set | What it is | In this repository |
|---|---|---|
| `batch1` to `batch4`, `hard_a`, `hard_b`, `regional_*`, `scanned_batch3`, `vendor_*` | Synthetic evidence written for the tests, with defects planted, in English, Hindi and Telugu, as degraded scans, and for a second field (supplier onboarding) | Yes |
| `attack`, `double`, `resubmit`, `coldstart_b` | Documents written to fool the system, double claims, corrected resubmissions, and a new college's first batch | Yes |
| `real_photos_a` to `d` | 56 photographs of outreach activities from Wikimedia Commons, openly licensed; authors and licences in `PHOTO_ATTRIBUTION.md` | Yes |
| `real_public_a` to `d` | 51 evidence files that 41 colleges in at least 17 states published on their own websites | No: they carry real names and signatures. Source links are in `real_public_sources.csv` |
| `real_own_513` | 14 pages of skills-programme evidence from one engineering college in Hyderabad | No, for the same reason |

**Answer sheets.** Every document has an answer in its set's `truth.csv`, written before the system was run on it.
**The labels on real files were made by AI agents, not by people.** The files and photographs added last were labelled
twice, by two separate agents following `LABELLING_RUBRIC.md`, neither of which saw the other's sheet or anything the
system had decided. Agreement between them shows the rubric is clear; it does not show that an accreditor would agree:

| | 53 documents | 32 photographs |
|---|---|---|
| Same decision | 53 | 32 |
| Same defect | 50 | 28 |
| Same view on whether the tool may decide alone | 47 | 27 |

Every disagreement was settled by a third reading, also by an AI agent, with the reason in that row.

**The accreditor's own words.** `accreditor_findings.csv` holds 21 phrases from NAAC's published procedures and
from validation findings colleges have published, each with its source. They are the stated basis for each defect
and the wording the simulated reviewer rules in.

</details>

<details>
<summary><b>Tests and evaluation</b></summary>
<br>

```
python -m pytest tests -q              331 tests; Hindsight and the checker are replaced by stand-ins, no keys needed
python eval/replay.py                  the four-way replay above (about $5 of Hindsight credit)
python eval/why_hindsight.py           the twenty cases above (about $1 of Hindsight credit)
python eval/build_map.py                the Rejection Map (needs the private letters; the result is in data/)
python eval/make_label_kit.py           a page for two people to check our answer sheets, and to compare them
python eval/replay.py --no-hindsight   only the three modes that make no Hindsight calls
```

The tests cover every rule that decides whether a document may be settled from memory, scope and metric, scanned
pages, exceptions, disagreeing rulings, mistakes, double claims, resubmissions, the ripple, the time machine, what
another device on the network can reach, and the database migrations. They run on every push.

Each evaluation uses its own database, so measuring never touches what the app is showing.

</details>

<details>
<summary><b>Project layout</b></summary>
<br>

```
app/
  main.py            web server and API
  review.py          routing and every guard on automatic settlement
  memory.py          the Hindsight layer
  engine.py          the document checker
  store.py           SQLite record of runs, items, rulings, audit trail
  index.html         the desk interface
  demo_seed.json      the saved demo a hosted copy opens with
  phone.py, phone.html  the phone check: pairing codes, QR code, phone page
  metric_packs/      metric definitions (NAAC AQAR 3.3.3, 5.1.3; a supplier-onboarding example)
  bank-template.json Hindsight bank missions and the rulebook model
  verdict_cache/     saved checker verdicts for the shipped documents
data/                test sets, answer sheets, labelling rubric, accreditor findings, photo attribution
eval/                the replay, the lookup-table comparison, and their results
docs/                screenshots
tests/               test_guards.py
run.py               one-command start
```

</details>

<details>
<summary><b>Where the code came from</b></summary>
<br>

The document-checking pipeline in `app/engine.py` (model verdict, quote verification, date and duplicate checks)
comes from an earlier project by the same author. The reviewer rulings, the Hindsight memory loop, the guards on
automatic settlement, the cross-document checks and the evaluation here are new.

</details>

## Licence

The code is under the [MIT licence](LICENSE), © 2026 Murthy Roshan. The photographs in `data/real_photos_*` belong to their
authors and keep their own licences, listed in [PHOTO_ATTRIBUTION.md](data/PHOTO_ATTRIBUTION.md).

<p align="center"><sub><b>Rule once. Never again.</b></sub></p>
