# Accreditation

An evidence pre-audit engine for accreditation submissions. **Rule once, never again.**

An institution preparing for accreditation backs every claim with evidence documents, and the same avoidable
defects are turned down every cycle: a report with no seal or signature, a photograph with no date, an event
held for the institution's own students counted as community outreach. The person reviewing the file answers
the same question hundreds of times, once per department.

Accreditation checks each document, sends the doubtful ones to a reviewer, and remembers every ruling the
reviewer makes, with the reason. When the same defect turns up again, in another department's file and in
different words, it settles the case itself and cites the ruling it relied on. Anything new, anything that
conflicts with an earlier ruling, and anything that explains itself still goes to a person.

Memory is provided by [Hindsight](https://github.com/vectorize-io/hindsight). With memory switched off, every
flagged document goes back to the reviewer.

What is different about it:

- **It learns from a person's decision, with the reason.** Not from outcomes written into a seed file.
- **It knows when not to act.** A document that explains its defect, a scanned page, a defect two rulings
  disagree on, and anything a standing instruction covers all go to a person.
- **Hindsight writes the rulebook.** Nobody types it. Hindsight rewrites the page by itself as rulings arrive,
  and the app checks that page against its own record and says what the page left out.
- **It can un-learn.** Withdrawing a ruling invalidates the facts Hindsight extracted from it, with the reason,
  and the rulebook is rewritten without it.
- **The decision stays in code.** Memory proposes; checks that can be read and tested decide.
- **It reports its own failures.** See "What went wrong" below.

```mermaid
flowchart LR
  D[Department] -->|uploads a document| P[Pre-check]
  B[Batch of evidence] --> C[Checker: model verdict + code checks]
  P --> C
  C -->|clean| OK[Passed]
  C -->|fixed rule| RJ[Rejected]
  C -->|flagged| G{Guards in code}
  G -->|a standing ruling covers it| S[Settled, ruling cited, undo]
  G -->|new, excused, scanned, disputed| R[Reviewer]
  R -->|ruling + reason + scope| REC[(Record: SQLite)]
  R -->|retain| H[(Hindsight bank, one per institution)]
  H -->|recall before every verdict| G
  H -->|judges an explanation| G
  H -->|consolidates| O[Observations with proof counts]
  O -->|rewrites by itself| RB[Rulebook page]
  REC -->|checked against| RB
  S -->|retain: rule applied| H
```

## What it does

| Step | What happens |
|---|---|
| Check | A model reads the document once and returns a fixed-schema verdict with a quoted line. Code then verifies that the quoted line exists in the document, that the date is inside the assessment period, that the file is not a duplicate, and whether the page is written in English. |
| Flag | A defective document is flagged with its defect class and the metric it belongs to. |
| Rule | The reviewer accepts, rejects or escalates, must give a reason, and chooses how far the ruling reaches: the whole institution, this department, or this document only. |
| Remember | The ruling is retained in Hindsight, one memory bank per institution. |
| Recall | Before deciding on a new flagged document the agent recalls from that bank. A repeat of a ruled defect is settled automatically, with the ruling cited and an undo. |

### When a document may be settled from memory

All of these have to hold. They are checked in code, in `app/review.py`, and each has a test.

- Hindsight recalls a ruling for it.
- The ruling is a standing rule for the same defect class, and its scope covers this department.
- A ruling about a document's form (seal, date, language) carries over to other metrics. A ruling about what
  an activity was, or who it was for, applies only within the metric it was made under.
- No other standing ruling on that defect disagrees.
- No reviewer has undone one of that ruling's settlements since it was last confirmed.
- If the document is a scanned page with no text layer, a ruling that something is missing (a seal, a date) is
  never applied to it. The checker may simply not have seen it.
- If the document explains its own defect, only a ruling made on a document that also explained itself can
  cover it, and Hindsight has to judge that the explanation is the same kind and meets every condition the
  reviewer stated.

That last rule is how an exception is learned without being over-applied. A report with no seal is rejected.
A report with no seal that says it is digitally signed goes to the reviewer, who accepts it and says why.
After that, another digitally signed report with a verification code is accepted from memory, while a report
that says "the office was closed, the seal will be added later" still goes to a person.

### What Hindsight does here

| Hindsight feature | Use |
|---|---|
| Bank missions | Each institution's bank is told to keep rules, reasons and exceptions and to ignore one-off details (`app/bank-template.json`, in the template format Hindsight's own example agents use) |
| Retain | Every ruling, with its reason, scope and metric. Also each time a ruling is applied to a later document, overturned or withdrawn |
| Recall | Before every verdict on a flagged document |
| Reflect with a schema | Judges whether a document's own explanation is the kind an earlier exception covers |
| Observations | The belief behind each settlement is shown with how many facts support it and which rulings they came from |
| Mental model | The reviewer's rulebook, refreshed after each consolidation |
| Memory invalidation | Withdrawing a ruling invalidates its facts, with the reason |
| Directives | Standing instructions the reviewer sets are stored as directives |

Two of these are not trusted on their own, because they were wrong in testing:

- **The rulebook page.** Hindsight's page once cited one ruling where two applied and left a ruling number out.
  The app compares the page with its record and lists what is missing. The record decides what is applied.
- **Applying an instruction.** When Hindsight was asked whether a standing instruction covered a document, an
  instruction about one department also blocked a different department. Instructions are now matched on the
  department and the defect in code, and stored in Hindsight as well.

### The screen

The front page tells the story in one view: review load run by run, the latest decisions made from memory with
the rulings they cite, the rulebook Hindsight has written, and a **Run the story** button that plays three
departments in six captioned steps.

In the Review tab the document is on the left and its flags are on the right, with a line comparing what is claimed with what
the evidence proves so far. The Memory tab shows the review load run by run as a chart, lists every ruling
with how often it has been applied and how often undone, lets the reviewer withdraw or reconfirm a ruling,
and shows Hindsight's own statement of the rules it has learned. There is an audit trail, and a rejection
report can be exported as CSV.

Three more things use the same memory:

- **Before a ruling becomes a rule**, the reviewer is shown what it would change: the documents still
  waiting that it would settle, any similar documents already decided the other way, and any standing
  ruling it would contradict.
- **Department pre-check.** A department uploads one document before submitting it and is told what the
  reviewer has already ruled for documents like it: ready, will be returned and why, or a reviewer will need
  to look. Nothing is decided and nothing is added to memory. This is where a ruling stops a defect from
  being submitted at all.
- **The reviewer's handbook.** Every standing rule, its reason, its exceptions, where it came from and how
  often it has been applied, exported as a Markdown document, followed by Hindsight's own restatement of the
  same rules for comparison.

## Measured results

Produced by `python eval/run_before_after.py` and saved in `eval/results.json`. Every automatic settlement is
compared with a hand-written answer sheet (`truth.csv` in each batch folder). "Reviewer" is the number of
documents sent to the reviewer.

| Set | Batch | Reviewer, memory off | Reviewer, memory on | Settled from memory | Wrong settlements |
|---|---|---|---|---|---|
| Synthetic reports, one institution | Second department | 6 | 2 | 4 | 0 of 4 |
| | Third department | 6 | 1 | 5 | 0 of 5 |
| | Fourth department, a different metric | 4 | 1 | 3 | 0 of 3 |
| | Scanned copies of the third department | 8 | 6 | 2 | 0 of 2 |
| Hindi and Telugu documents, same institution | Second set | 3 | 1 | 2 | 0 of 2 |
| A different field: supplier onboarding | Second set | 3 | 1 | 2 | 0 of 2 |
| Real public photographs | Second set | 8 | 0 | 8 | 1 of 8 |
| Real evidence files published by colleges | Second set | 2 | 0 | 2 | 0 of 2 |

Twenty-eight automatic settlements were checked. One was wrong: a logo image among the photographs was
returned under the ruling on photographs without captions and dates. Rejecting it is the right outcome, but
the ruling cited is not the reason, and the answer sheet counts that as wrong.

What each row tests:

- **Second and third departments.** Repeats of ruled defects in different wording, then a learned exception.
  The one document left for the reviewer in the third department is the report whose missing seal is excused,
  not explained by a digital signature.
- **A different metric.** Skills programmes for students, not outreach. The seal, date and digital-signature
  rulings carried over. A ruling that a proposal is not a completed activity, made under the outreach metric,
  was not applied.
- **Scanned copies.** The same nine pages as the third department, tilted, blurred, speckled and saved as
  low-quality greyscale images.
- **Hindi and Telugu.** A ruling on a Telugu report (return it, attach a certified English translation) settled
  a Hindi report and another Telugu one. A Hindi report that already carries a certified translation went to
  the reviewer.
- **A different field.** Supplier acknowledgements for a fictional company, with a metric pack of its own. The
  same engine and guards, nothing about accreditation.
- **Real public photographs.** Twenty-four photographs from Wikimedia Commons.
- **Real college files.** Twelve supporting documents that eight colleges have published on their own
  websites. They are not in this repository because they carry real names and signatures. Their source links
  are in `data/real_public_sources.csv`, and the script includes them only when the files are present
  locally. One ruling on an unsigned report from one college settled unsigned files from two other colleges.

### The same documents, in order, four ways

`python eval/replay.py` sends all 98 documents through the system in order, starting from an empty memory:
13 submission cycles from four organisations, each with its own memory. Every document the system sends to
the reviewer gets a ruling, and the next cycle is checked with what has been ruled so far. The same run is
made four ways:

- **Memory off.** Everything the checker flags goes to the reviewer.
- **Lookup table, no checks.** The latest ruling on the same defect is applied to the next document with that
  defect.
- **Lookup table, same checks.** The same table behind every check this system makes (scope, metric, scanned
  pages, rulings that disagree), but it cannot weigh what a document says about its own defect.
- **Hindsight.** The product: rulings recalled from Hindsight, the same checks, and a judgement on a
  document's own explanation against earlier exception rulings.

![Documents sent to the reviewer so far, four ways](eval/replay_curve.svg)

| | Sent to the reviewer | Settled automatically | Wrong settlements |
|---|---|---|---|
| Memory off | 57 of 98 | 0 | 0 |
| Lookup table, no checks | 19 | 38 | 11 of 38 |
| Lookup table, same checks | 31 | 26 | 1 of 26 |
| Hindsight | 29 | 28 | 1 of 28 |

What this shows, plainly:

- **Memory halves the reviewer's work.** 57 documents to read with memory off, 29 with it on.
- **Reusing rulings without checks is dangerous.** The plain lookup table looks best on workload and is wrong
  on 11 of its 38 settlements: digitally signed reports, a report that excuses its missing seal, a proposal,
  a Hindi report that already carries its translation, three scanned pages, a supplier's e-signed form and
  the logo. Most of the safety comes from the checks, not from memory.
- **Hindsight adds two documents over the checked table on this data.** Both are reports that explain a
  missing seal (digitally signed through e-office) and were settled under an earlier exception ruling,
  which a table cannot weigh. On these documents the defects are named consistently, so finding the right
  ruling by meaning rarely beats finding it by defect class. Wording that varies more, and more exceptions,
  would test that properly; this set does not.
- **The one wrong settlement in both is the logo** among the photographs, described above.
- **No settlement cited a ruling made after its cycle was checked**, and every ruling reached Hindsight.

How the reviewer is simulated, because it shapes these numbers: each document sent to the reviewer is decided
as the answer sheet says. Where a batch has a hand-written ruling (`rulings.csv`), its reason and reach are
used. Otherwise the reason is a fixed sentence for the defect and the ruling stands for the whole
organisation, except where the checker itself was unsure; those are ruled for that one document only. Results
are in `eval/replay_results.json`.

### What went wrong, and what these numbers do not show

- **Rulings were silently not stored.** Run through the web server, the memory client failed when called from
  a second worker thread, so the first three rulings of a session never reached Hindsight and nothing on
  screen said so. Earlier tests through the server had passed by chance. Every memory call now runs on one
  dedicated thread, and the guided run stops with an error if a ruling is not stored.
- **Scans broke it once.** On the first run of the scanned copies, two valid, stamped reports were rejected
  from memory: the checker could not see the stamp through the blur, reported it missing with high
  confidence, and the "no seal" ruling was applied. Two of six settlements were wrong. The guard on scanned
  pages was added because of that, and it has a cost: on scans, memory now settles almost nothing about seals
  or dates, so review load only fell from 8 to 6.
- **The numbers are small.** Twenty-eight settlements, and one case each way for each kind of exception.
- **The synthetic documents were written for this test**, with the defects planted. They show the mechanism,
  not real-world accuracy.
- **The checker is weaker on real material.** Its defect class matched the hand label on 59 of 62 synthetic
  documents (the three misses are scanned pages), on 20 of 24 real photographs, and on 8 of the 9 college
  files that were checked by eye. An earlier version matched only 14 of the 24 photographs, because it
  rejected undated outreach photos outright. Sending photographs it cannot place to a reviewer fixed that, and
  the first attempt at that fix was itself wrong: it swept six photos of an internal event under the photo
  ruling, seven wrong settlements of fifteen, before it was narrowed. Three college files were not checked by eye and are left out of that count.
- **The rulings were made by the authors**, not by someone who reviews accreditation evidence for a living.
- **For an exact repeat, a lookup table would reach the same answer.** Recall by meaning matters when the
  repeat is worded differently, and the judgement on a document's own explanation is something a table cannot
  do. This test is too small to measure how often that matters in practice.
- **The Hindi and Telugu pages are short and typed.** Real regional-language evidence is often handwritten or
  scanned, which this does not cover.
- **The second field is illustrative.** Its one requirement is not taken from any published standard.
- Two accreditation metrics are covered: extension and outreach programmes, and skills programmes for students.

## Defect classes

| Defect | Decided by | Basis |
|---|---|---|
| No seal or signature | Reviewer, then memory | Published accreditor queries ask for documents "duly signed by competent authority" |
| Photo with no date or caption | Reviewer, then memory | Published accreditor queries ask that photographs "have proper captions and dates" |
| Not in English | Reviewer, then memory | Published accreditor queries note that regional-language documents may not be considered |
| No date on the document | Reviewer, then memory | Evidence has to fall inside the assessment period |
| Mixed audience: own students and the community | Reviewer, then memory | Events for the institution's own students are not counted as extension |
| A proposal, not a completed activity | Reviewer, then memory | Only activities that took place can be counted |
| Dated outside the assessment period | Fixed rule | Evidence has to fall inside the assessment period |
| Not an extension or outreach activity | Fixed rule | Events for the institution's own students are not counted as extension |
| Same file submitted twice | Fixed rule | Duplicates are counted once |
| Quoted line not found in the document | Reviewer | Checked in code against the page text |

The quotations are from data validation queries that colleges have published on their own websites.

## Running it

Built and tested with Python 3.14 on Windows.

```
pip install -r requirements.txt
copy app\.env.example app\.env        (then fill in the two keys)
cd app
python -m uvicorn main:app --port 8000
```

Open `http://localhost:8000`. To reproduce the table above:

```
python eval/run_before_after.py
```

`app/.env` needs a Gemini API key for the checker and a Hindsight Cloud API key for memory. Without the
Hindsight key the app still runs: rulings are kept locally, a notice says memory is not configured, and
every flagged document goes to the reviewer. If memory cannot be reached during a run, it is tried once and
the rest of the batch goes to the reviewer without waiting.

The documents are already in `data/`. The scripts that made them are there too (`make_batches.py`,
`make_scanned.py`, `make_regional.py`, `make_vendor.py`); running them again writes new files with the same
content. `make_regional.py` needs a Chromium-based browser to print the Hindi and Telugu pages.

## Tests

```
python -m pytest tests -q
```

72 tests cover the checks that decide whether a document may be settled from memory: defect class, scope by
department, carry-over between metrics, conflicts, exceptions and excuses, scanned pages, undo and reconfirm,
withdrawal, another institution's rulings, the language check, and what happens when memory cannot be
reached. They also cover the ruling preview, the handbook, the department pre-check including uploads that
must be refused, un-learning, standing instructions, the check of Hindsight's rulebook against the record,
and the thread fault described above. Hindsight is replaced by a stand-in, so they need no key.

## Using the screen

The quickest way in is **Run the story** on the front page. To do the same by hand:

1. Open **Review**, press **New demo**, choose **Batch 1** and press **Check batch**. Three documents need a
   ruling.
2. Give each a decision and a reason, leaving the scope on the whole institution.
3. Choose **Batch 2**, switch **Memory** off, and check it: six documents need a ruling.
4. Switch **Memory** on and check it again: four are settled, each citing the ruling it came from. Rule on
   the two that remain, the digitally signed report and the proposal.
5. Choose **Batch 3** with memory on. Five are settled, including a digitally signed report accepted from the
   exception just made. The report with an excuse for its missing seal is left for the reviewer.
6. Open the **Memory** tab for the chart, the rulings, **Ask Hindsight what it has learned**, and the
   handbook export.
7. Open **Department pre-check** and upload any document from `data/` to see what a department would be told.

**Undo** on a settled flag sends it back to the reviewer and stops that ruling from being applied again
until it is reconfirmed in the Memory tab. **New demo** starts again with an empty memory bank; earlier banks
are left as they are.

## Layout

| Path | Contents |
|---|---|
| `app/engine.py` | Document checker: model verdict, quote verification, date and duplicate checks |
| `app/review.py` | Routing, reviewer rulings, the memory consult and its guards |
| `app/memory.py` | Hindsight: retain, recall, judge an explanation, the rulebook page, beliefs, invalidation, directives |
| `app/bank-template.json` | Bank missions and the rulebook mental model |
| `app/store.py` | SQLite system of record and audit trail |
| `app/main.py`, `app/index.html` | Server and reviewer screen |
| `app/metric_packs/` | The metrics and their rubrics, one file per framework |
| `data/` | Batches, answer sheets, reviewer rulings used in the evaluation |
| `eval/` | The before/after script and its results |
| `tests/` | Tests for the guards on automatic settlement |

## Data

| Folder | Contents |
|---|---|
| `batch1` to `batch4` | Synthetic reports for one fictional institution, four departments. Every page says so. |
| `scanned_batch3` | The third department's pages as degraded scans |
| `regional_a`, `regional_b` | Synthetic reports in Hindi and Telugu |
| `vendor_a`, `vendor_b` | Synthetic supplier documents for a fictional company |
| `real_photos_a`, `real_photos_b` | Real photographs from Wikimedia Commons, unmodified, split alphabetically by original file name. Authors and licences are in `PHOTO_ATTRIBUTION.md`. |
| `real_public_sources.csv` | Where the twelve published college files came from. The files themselves are kept out of the repository. |

## Origin

The document-checking pipeline in `app/engine.py` (model verdict, quote verification, date and duplicate
checks) comes from an earlier project by the same author. The reviewer rulings, the Hindsight memory loop, the
guards on automatic settlement and the evaluation here are new.
