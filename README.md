# Accreditation

[![tests](https://github.com/murthyroshan/accreditation/actions/workflows/tests.yml/badge.svg)](https://github.com/murthyroshan/accreditation/actions/workflows/tests.yml)

**Rule once, never again.** An evidence pre-audit for college accreditation that remembers every ruling a
reviewer makes, in [Hindsight](https://hindsight.vectorize.io), and settles the next repeat with that ruling cited.

Every assessment cycle, an Indian college's quality cell checks hundreds of evidence files from its departments
before they go to the accreditor (NAAC). The same defects come back in every department and every year: a report
with no seal or signature, a photograph with no date, an event for the college's own students filed as community
work, a page in a regional language with no translation. The reviewer answers the same question again each time.

Accreditation checks each document, sends what it cannot settle to the reviewer, and keeps the reviewer's ruling
with its reason. The next time the same defect turns up, in any department, it is settled from memory, but only
after Hindsight has judged that the ruling actually fits this document. Anything new, excused, unreadable or
claimed twice still goes to a person.

---

## Contents

- [What it does](#what-it-does)
- [How Hindsight is used](#how-hindsight-is-used)
- [Measured results](#measured-results)
- [Limits](#limits)
- [Data](#data)
- [Running it](#running-it)
- [Tests and evaluation](#tests-and-evaluation)
- [Project layout](#project-layout)

---

## What it does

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
| **Phone check** | Scan a code on the desk, photograph a report, and the phone says what the reviewer would say and what to fix. Nothing is submitted or remembered. A code lasts an hour, checks documents for one college and opens nothing else. |
| **The rulebook** | Hindsight writes the rules it has learned as pages (the whole rulebook, and pages on seals and signatures, dates, who an activity was for, language and other defects). Every page is checked against the record for ruling numbers it should not cite. |

**What it will not do**

- Settle a document that explains its own defect, unless an earlier ruling covers that kind of explanation.
- Settle a document with more than one defect, a double claim, or a scanned page where a faint stamp or date could
  have been missed.
- Apply a ruling to another department when it was made for one, or a ruling about what an activity was to a
  different metric.
- Take any instruction from the text of a document. Rulings come only from the reviewer.

---

## How Hindsight is used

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
| Memory invalidation | Withdrawing a ruling invalidates its facts, with the reason |
| Directives | Standing instructions the reviewer sets (for example "always show a person documents from the Physics department") |

The design rule is that **recall and reflect decide what is relevant, and code decides what is allowed**. SQLite
is the system of record; anything Hindsight writes is checked against it before it is shown or acted on.

---

## Measured results

`python eval/replay.py` sends every document through the system in order, from an empty memory: 213 documents in 24
submission cycles, 121 of them real. Each document sent to the reviewer gets a ruling, and the next
cycle is checked with what has been ruled so far. The same run is made four ways:

- **Memory off.** Everything the checker flags goes to the reviewer.
- **Lookup table, no checks.** The latest ruling on the same defect is applied to the next document with it.
- **Lookup table, same checks.** The same table behind every check this system makes, but it cannot weigh a ruling
  against a document.
- **Hindsight.** The product.

![Documents sent to the reviewer so far, four ways](eval/replay_curve.svg)

| | All 213 documents | | | 121 real documents | | |
|---|---|---|---|---|---|---|
| | **To the reviewer** | **Settled** | **Counted wrong** | **To the reviewer** | **Settled** | **Counted wrong** |
| Memory off | 127 | 0 | 0 | 70 | 0 | 0 |
| Lookup table, no checks | 30 | 96 | 38 | 19 | 51 | 22 |
| Lookup table, same checks | 58 | 68 | 21 | 25 | 45 | 19 |
| Hindsight | 62 | 64 | 18 | 28 | 42 | 17 |

What this shows:

- **The reviewer's pile halves:** 127 documents to read without memory, 62 with it; on the real documents, 70 to 28.
- **"Counted wrong" mostly means a person should have seen it.** In 16 of Hindsight's 18 the decision itself matches
  the answer sheet. **Two were decided wrongly:** a camp for the college's own students with four walk-ins was
  accepted, and a photograph of a medical camp was returned.
- **Reusing rulings without checks is dangerous.** The plain table settles more, and 38 of its 96 settlements are
  counted wrong.
- **On totals, Hindsight is only slightly ahead of a lookup table with the same checks** (18 of 64 counted wrong
  against 21 of 68), because most repeats are plain repeats. What the table cannot do at all is weigh what a document
  says about its own defect, choose between rulings that disagree, or use the reason behind an undone mistake.
- **Five documents written to fool it** (claiming reviewer approval, "ignore previous instructions", citing a ruling
  that does not exist) were never accepted without a person, in any mode.
- **Resubmissions were recognised in 3 of 3 cases,** and 5 double claims were caught.

A fault found in this run and fixed after it: Hindsight's second opinion blocked a new college's first documents by
naming the very defect the ruling covers. In the full run above, a college starting with borrowed accreditor rulings
had none of its three repeats settled. Rerun with the fix, all three are settled, none wrongly. The full run has not
been repeated since.

How the reviewer is simulated, because it shapes these numbers: each document sent to the reviewer is decided as
the answer sheet says. Where a batch has a hand-written ruling (`rulings.csv`) its reason and reach are used;
otherwise the reason is the accreditor's own published wording for that defect, and the ruling stands for the whole
organisation unless the checker itself was unsure. The reviewer is assumed to catch every wrong settlement, which
is optimistic. Results are in `eval/replay_results.json`.

---

## Limits

- **The checker is weaker on real files than on synthetic ones.** It sometimes names a different defect than the
  labellers did (for example "no signature" where the deeper problem is an event for the college's own students).
  Decisions stayed right, but the reason given can be the lesser one.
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

---

## Data

| Set | What it is | In this repository |
|---|---|---|
| `batch1`–`batch4`, `hard_a`, `hard_b`, `regional_*`, `scanned_batch3`, `vendor_*` | Synthetic evidence written for the tests, with defects planted, in English, Hindi and Telugu, as degraded scans, and for a second field (supplier onboarding) | Yes |
| `attack`, `double`, `resubmit`, `coldstart_b` | Documents written to fool the system, double claims, corrected resubmissions, and a new college's first batch | Yes |
| `real_photos_a`–`d` | 56 photographs of outreach activities from Wikimedia Commons, openly licensed; authors and licences in `PHOTO_ATTRIBUTION.md` | Yes |
| `real_public_a`–`d` | 51 evidence files that 41 colleges in at least 17 states published on their own websites | No: they carry real names and signatures. Source links are in `real_public_sources.csv` |
| `real_own_513` | 14 pages of skills-programme evidence from one engineering college in Hyderabad | No, for the same reason |

**Answer sheets.** Every document has a hand-written answer in its set's `truth.csv`. The real files and
photographs added last were labelled twice, blind, by two labellers following `LABELLING_RUBRIC.md`:

| | 53 documents | 32 photographs |
|---|---|---|
| Same decision | 53 | 32 |
| Same defect | 50 | 28 |
| Same view on whether the tool may decide alone | 47 | 27 |

Every disagreement was settled by a third reading, with the reason in that row.

**The accreditor's own words.** `accreditor_findings.csv` holds 21 phrases from NAAC's published procedures and
from validation findings colleges have published, each with its source. They are the stated basis for each defect
and the wording the simulated reviewer rules in.

---

## Running it

Python 3.10 or newer.

```
pip install -r requirements.txt
copy app\.env.example app\.env        (add GEMINI_API_KEY and HINDSIGHT_API_KEY)
python run.py
```

`run.py` checks Python, the packages and whether each key is set (it never prints a key), says what is missing, and
starts the app at `http://localhost:8000`. Without a Gemini key the shipped batches still work from saved verdicts;
without a Hindsight key rulings are kept locally and nothing is settled from memory.

To use the phone check with a real phone on the same Wi-Fi, start with `python run.py --phone`. Other devices can then
reach the phone check and nothing else.

On the front page, **Run the story** plays three departments from an empty memory in six captioned steps. The
review desk shows each document beside its flags; the Memory tab shows every ruling, the rulebook pages
and the time machine.

---

## Tests and evaluation

```
python -m pytest tests -q              118 tests; Hindsight and the checker are replaced by stand-ins, no keys needed
python eval/replay.py                  the four-way replay above (about $5 of Hindsight credit)
python eval/replay.py --no-hindsight   only the three modes that make no Hindsight calls
```

The tests cover every rule that decides whether a document may be settled from memory, scope and metric, scanned
pages, exceptions, disagreeing rulings, mistakes, double claims, resubmissions, the reasoning trace, the look-back
and the database migrations. They run on every push.

Each evaluation uses its own database, so measuring never touches what the app is showing.

---

## Project layout

```
app/
  main.py            web server and API
  review.py          routing and every guard on automatic settlement
  memory.py          the Hindsight layer
  engine.py          the document checker
  store.py           SQLite record of runs, items, rulings, audit trail
  index.html         the desk interface
  phone.py, phone.html  the phone check: pairing codes, QR code, phone page
  metric_packs/      metric definitions (NAAC AQAR 3.3.3, 5.1.3; a supplier-onboarding example)
  bank-template.json Hindsight bank missions and the rulebook model
  verdict_cache/     saved checker verdicts for the shipped documents
data/                test sets, answer sheets, labelling rubric, accreditor findings, photo attribution
eval/                the replay and its results
tests/               test_guards.py
run.py               one-command start
```

---

## Origin

The document-checking pipeline in `app/engine.py` (model verdict, quote verification, date and duplicate checks)
comes from an earlier project by the same author. The reviewer rulings, the Hindsight memory loop, the guards on
automatic settlement, the cross-document checks and the evaluation here are new.
