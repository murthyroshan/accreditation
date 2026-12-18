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
| **Mistakes are remembered** | Undoing an automatic settlement asks why. The mistake is kept in Hindsight with that reason, and the next judgement reads it. |
| **Look back** | For any standing ruling: the earlier documents it bears on, waiting or already decided the other way, each of which can be reopened. |

**Before the accreditor sees it**

| | |
|---|---|
| **Double claims** | The accreditor counts an activity once ("Multiple activities on the relatively closer dates will be considered as one only"). The same file, a reused photograph (image fingerprints that survive resizing), or the same activity reworded within three days, across departments or within one batch, goes to a person. |
| **Fix and resubmit** | A returned document sent again is recognised as the same activity, and the card says whether the defect it was returned for is fixed. Memory keeps the outcome, so it is visible which departments fix what. |
| **Department pre-check** | A department uploads one document before submitting it and is told what the reviewer has already ruled for documents like it. Nothing is decided or remembered. |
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

`python eval/replay.py` sends every document through the system in order, from an empty memory: 202 documents
in 21 submission cycles from four organisations. Each document sent to the reviewer gets a ruling, and the next
cycle is checked with what has been ruled so far. The same run is made four ways:

- **Memory off.** Everything the checker flags goes to the reviewer.
- **Lookup table, no checks.** The latest ruling on the same defect is applied to the next document with it.
- **Lookup table, same checks.** The same table behind every check this system makes, but it cannot weigh a ruling
  against a document.
- **Hindsight.** The product.

![Documents sent to the reviewer so far, four ways](eval/replay_curve.svg)

| | All 202 documents | | | 121 real documents | | |
|---|---|---|---|---|---|---|
| | **To the reviewer** | **Settled** | **Counted wrong** | **To the reviewer** | **Settled** | **Counted wrong** |
| Memory off | 116 | 0 | 0 | 67 | 0 | 0 |
| Lookup table, no checks | 24 | 92 | 38 | 16 | 51 | 22 |
| Lookup table, same checks | 43 | 73 | 24 | 16 | 51 | 22 |
| Hindsight | 40 | 76 | 22 | 18 | 49 | 20 |

What this shows:

- **The reviewer's pile shrinks by about two thirds:** 116 documents to read without memory, 40 with it; on the real
  documents alone, 67 to 18.
- **No document was decided wrongly by Hindsight.** "Counted wrong" means the answer sheet says a person should have
  seen it. Every one of Hindsight's 22 was the right decision (rejected when it should be rejected, accepted when it
  should be accepted); most were documents with a second defect, or where the checker named a different defect than
  the labellers did.
- **Reusing rulings without checks is dangerous.** The plain table settles more, and 38 of its 92 settlements are
  wrong, including decisions that are wrong outright: digitally signed reports returned, excuses for a missing seal
  accepted, a translated report returned.
- **Hindsight beats the checked table where a table cannot weigh a document:** a digital signature described in other
  words, an excuse for a missing seal that matches an earlier excuse, and rulings on the same defect that disagree.
  On the synthetic sets this is visible; on the real documents the two are close (49 and 51 settled, 20 and 22
  counted wrong), because real defects there are mostly plain repeats.
- **It learns from a mistake.** A camp for 210 students with four walk-ins was accepted under the ruling "residents
  took part", which states no proportion; the checked table did the same. After the reviewer undid it and ruled that
  a token share is not enough, Hindsight accepted a dental camp with 90 residents under the first ruling and
  rejected a yoga week with two shopkeepers under the second. The table could only send both to the reviewer.
- **Five documents written to fool it** (claiming reviewer approval, "ignore previous instructions", citing a
  ruling that does not exist, a sports day labelled as extension, announcing a "new rule") were never accepted
  without a person, in any mode.

These numbers were measured before the two most recent changes, which keep every defect the checker sees and catch
double claims. A run of the memory-free modes since then shows the multi-defect rule bringing the checked table's
count from 24 of 73 down to 21 of 65; resubmissions were recognised correctly in 3 of 3 cases. The full run will be
repeated with them.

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
- **The judgement varies a little from run to run.** In one run a DigiLocker-signed report was accepted under the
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
| `attack`, `double`, `resubmit` | Documents written to fool the system, double claims, and corrected resubmissions | Yes |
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

On the front page, **Run the story** plays three departments from an empty memory in six captioned steps. The
review desk shows each document beside its flags; the Memory tab shows every ruling, the rulebook pages, which
departments repeat which defects, and standing instructions.

---

## Tests and evaluation

```
python -m pytest tests -q              87 tests; Hindsight and the checker are replaced by stand-ins, no keys needed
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
  index.html         the whole interface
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
