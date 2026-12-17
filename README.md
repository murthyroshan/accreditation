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

## What it does

| Step | What happens |
|---|---|
| Check | A model reads the document once and returns a fixed-schema verdict with a quoted line. Code then verifies that the quoted line exists in the document, that the date is inside the assessment period, and that the file is not a duplicate. |
| Flag | A defective document is flagged with its defect class and the metric it belongs to. |
| Rule | The reviewer accepts, rejects or escalates, and must give a reason. |
| Remember | The ruling is retained in Hindsight, one memory bank per institution. |
| Recall | Before deciding on a new flagged document the agent recalls from that bank. A repeat of a ruled defect is settled automatically, with the ruling cited and an undo. |

A flagged document is settled from memory only when all of these hold:

- Hindsight recalls a ruling for it.
- That ruling is a standing rule for the same defect class. This is checked in code, not left to the model.
- No other standing ruling on that defect disagrees.
- No reviewer has undone one of that ruling's settlements since it was last confirmed.
- If the document explains its own defect, only a ruling made on a document that also explained itself can
  cover it, and Hindsight has to judge that the explanation is the same kind and meets every condition the
  reviewer stated.

That last rule is how an exception is learned without being over-applied. A report with no seal is rejected.
A report with no seal that says it is digitally signed goes to the reviewer, who accepts it and says why.
After that, another digitally signed report with a verification code is accepted from memory, while a report
that says "the office was closed, the seal will be added later" still goes to a person.

The screen shows the document on the left and its flags on the right, with a line comparing what is claimed
with what the evidence proves so far. The Memory tab lists every ruling, how often it has been applied and
how often undone, lets the reviewer withdraw or reconfirm a ruling, and shows Hindsight's own statement of
the rules it has learned. There is an audit trail, and a rejection report can be exported as CSV.

## Measured results

Produced by `python eval/run_before_after.py` and saved in `eval/results.json`. Every automatic settlement is
compared with a hand-written answer sheet (`truth.csv` in each batch folder).

| Set | Batch | Sent to reviewer, memory off | Sent to reviewer, memory on | Settled from memory | Wrong settlements |
|---|---|---|---|---|---|
| Synthetic reports, 3 departments, 29 documents | Second department | 6 | 2 | 4 | 0 of 4 |
| | Third department | 6 | 1 | 5 | 0 of 5 |
| Real public photographs, 24 documents | Second set | 5 | 1 | 4 | 0 of 4 |
| Real evidence files published by colleges, 12 documents | Second set | 2 | 0 | 2 | 0 of 2 |

Rulings made by the reviewer: three after the first department, two more after the second, one for the
photographs and one for the college files.

In the synthetic set, the one document still sent to the reviewer in the third department is the one that
should be: the report whose missing seal is excused, not explained by a digital signature.

The college files are real supporting documents that eight colleges have published on their own websites.
They are not in this repository because they carry real names and signatures. Their source links are in
`data/real_public_sources.csv`, and the script includes them only when the files are present locally. One
ruling on an unsigned report from one college settled unsigned files from two other colleges.

### What these numbers do not show

- **They are small.** Fifteen automatic settlements in total were checked.
- **The synthetic documents were written for this test**, with the defects planted. They show the mechanism,
  not real-world accuracy.
- **The checker is weaker on real material.** Its defect class matched the hand label on 29 of 29 synthetic
  documents, on 14 of 24 real photographs, and on 8 of the 9 college files that were checked by eye. Six
  undated outreach photos were rejected outright instead of being sent to a reviewer. Three college files
  were not checked by eye and are left out of that count.
- **The rulings were made by the authors**, not by someone who reviews accreditation evidence for a living.
- **For an exact repeat, a lookup table would reach the same answer.** Recall by meaning matters when the
  repeat is worded differently, and the judgement on a document's own explanation is something a table
  cannot do. This test is too small to measure how often that matters in practice.
- **The exception test is one case each way**: one explanation that should be covered and one that should not.
- Only one metric is covered: extension and outreach programmes.

## Defect classes

| Defect | Decided by | Basis |
|---|---|---|
| No seal or signature | Reviewer, then memory | Published accreditor queries ask for documents "duly signed by competent authority" |
| Photo with no date or caption | Reviewer, then memory | Published accreditor queries ask that photographs "have proper captions and dates" |
| No date on the document | Reviewer, then memory | Evidence has to fall inside the assessment period |
| Mixed audience: own students and the community | Reviewer, then memory | Events for the institution's own students are not counted as extension |
| A proposal, not a completed activity | Reviewer, then memory | Only activities that took place can be counted |
| Dated outside the assessment period | Fixed rule | Evidence has to fall inside the assessment period |
| Not an extension or outreach activity | Fixed rule | Events for the institution's own students are not counted as extension |
| Same file submitted twice | Fixed rule | Duplicates are counted once |
| Quoted line not found in the document | Reviewer | Checked in code against the page text |

The two quotations are from data validation queries that colleges have published on their own websites.

## Running it

Built and tested with Python 3.14 on Windows.

```
pip install -r requirements.txt
copy app\.env.example app\.env        (then fill in the two keys)
python data/make_batches.py           (regenerates the synthetic batches)
cd app
python -m uvicorn main:app --port 8000
```

Open `http://localhost:8000`. To reproduce the table above:

```
python eval/run_before_after.py
```

`app/.env` needs a Gemini API key for the checker and a Hindsight Cloud API key for memory. Without the
Hindsight key the app still runs: rulings are kept locally, a notice says memory is not configured, and
every flagged document goes to the reviewer.

## Tests

```
python -m pytest tests -q
```

26 tests cover the checks that decide whether a document may be settled from memory: defect class, standing
rules, conflicts, exceptions and excuses, undo and reconfirm, withdrawal, another institution's rulings, and
what happens when memory cannot be reached. Hindsight is replaced by a stand-in, so they need no key.

## Using the screen

1. Press **New demo**, choose **Batch 1** and press **Check batch**. Three documents need a ruling.
2. Give each a decision and a reason, leaving **Apply to similar documents** ticked.
3. Choose **Batch 2**, switch **Memory** off, and check it: six documents need a ruling.
4. Switch **Memory** on and check it again: four are settled, each citing the ruling it came from. Rule on
   the two that remain, the digitally signed report and the proposal.
5. Choose **Batch 3** with memory on. Five are settled, including a digitally signed report accepted from the
   exception just made. The report with an excuse for its missing seal is left for the reviewer.
6. Open the **Memory** tab and press **Ask Hindsight what it has learned**.

**Undo** on a settled flag sends it back to the reviewer and stops that ruling from being applied again
until it is reconfirmed in the Memory tab. **New demo** starts again with an empty memory bank; earlier banks
are left as they are.

## Layout

| Path | Contents |
|---|---|
| `app/engine.py` | Document checker: model verdict, quote verification, date and duplicate checks |
| `app/review.py` | Routing, reviewer rulings, the memory consult and its guards |
| `app/memory.py` | Hindsight: retain a ruling, recall rulings, judge an explanation, state the learned rules |
| `app/store.py` | SQLite system of record and audit trail |
| `app/main.py`, `app/index.html` | Server and reviewer screen |
| `data/` | Batches, answer sheets, reviewer rulings used in the evaluation |
| `eval/` | The before/after script and its results |
| `tests/` | Tests for the guards on automatic settlement |

## Data

- `data/batch1`, `batch2`, `batch3`: synthetic documents for one fictional institution, three departments.
  Every page says so.
- `data/real_photos_a`, `real_photos_b`: real photographs from Wikimedia Commons, unmodified, split
  alphabetically by original file name. Authors and licences are listed in `data/PHOTO_ATTRIBUTION.md`.
- `data/real_public_sources.csv`: where the twelve published college files came from. The files themselves
  are kept out of the repository.

## Origin

The document-checking pipeline in `app/engine.py` (model verdict, quote verification, date and duplicate
checks) comes from an earlier project by the same author. The reviewer rulings, the Hindsight memory loop, the
guards on automatic settlement and the evaluation here are new.
