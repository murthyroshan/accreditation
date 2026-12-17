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
- The document does not carry its own explanation. A report that says it is digitally signed is not treated
  like a report that is simply unsigned.

The screen shows the document on the left and its flags on the right. Other tabs show every ruling and how
often it has been applied, Hindsight's own statement of the rules it has learned, and an audit trail. A
rejection report can be exported as CSV.

## Measured results

Produced by `python eval/run_before_after.py` and saved in `eval/results.json`. Every automatic settlement is
compared with a hand-written answer sheet (`truth.csv` in each batch folder).

| Set | Reviewer rulings made | Second batch, memory off | Second batch, memory on | Wrong settlements |
|---|---|---|---|---|
| Synthetic reports, 20 documents | 3 | 6 sent to reviewer | 2 sent to reviewer, 4 settled | 0 of 4 |
| Real public photographs, 24 documents | 1 | 5 sent to reviewer | 1 sent to reviewer, 4 settled | 0 of 4 |

In the synthetic set, the two documents still sent to the reviewer with memory on are the ones that should be:
a report with no seal that states it is digitally signed, and a proposal for an activity that never took
place, which no ruling covers.

### What these numbers do not show

- **They are small.** Eight automatic settlements in total were checked.
- **The synthetic documents were written for this test**, with the defects planted. They show the mechanism,
  not real-world accuracy.
- **The checker is much weaker on real photographs.** Its defect class matched the hand label on 20 of 20
  synthetic documents and on 14 of 24 real photographs. Six undated outreach photos were rejected outright
  instead of being sent to a reviewer.
- **The rulings were made by the authors**, not by someone who reviews accreditation evidence for a living.
- **For an exact repeat, a lookup table would reach the same answer.** Recall by meaning matters when the
  repeat is worded differently or needs the reviewer's reason to be applied, and this test is too small to
  measure how much.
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

`app/.env` needs a Gemini API key for the checker and a Hindsight Cloud API key for memory.

## Using the screen

1. Choose **Batch 1** and press **Check batch**. Three documents need a ruling.
2. Give each a decision and a reason, leaving **Apply to similar documents** ticked.
3. Choose **Batch 2**, switch **Memory** off, and check it: six documents need a ruling.
4. Switch **Memory** on and check it again: four are settled, each citing the ruling it came from.
5. Open the **Memory** tab and press **Ask Hindsight what it has learned**.

**New demo** starts again with an empty memory bank. Earlier banks are left as they are.

## Layout

| Path | Contents |
|---|---|
| `app/engine.py` | Document checker: model verdict, quote verification, date and duplicate checks |
| `app/review.py` | Routing, reviewer rulings, the memory consult and its guards |
| `app/memory.py` | Hindsight: retain a ruling, recall rulings, state the learned rules |
| `app/store.py` | SQLite system of record and audit trail |
| `app/main.py`, `app/index.html` | Server and reviewer screen |
| `data/` | Batches, answer sheets, reviewer rulings used in the evaluation |
| `eval/` | The before/after script and its results |

## Data

- `data/batch1`, `batch2`, `batch3`: synthetic documents for fictional institutions. Every page says so.
- `data/real_photos_a`, `real_photos_b`: real photographs from Wikimedia Commons, unmodified, split
  alphabetically by original file name. Authors and licences are listed in `data/PHOTO_ATTRIBUTION.md`.

## Origin

The document-checking pipeline in `app/engine.py` (model verdict, quote verification, date and duplicate
checks) comes from an earlier project by the same author. The reviewer rulings, the Hindsight memory loop, the
guards on automatic settlement and the evaluation here are new.
