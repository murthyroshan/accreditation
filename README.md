# Accreditation

An evidence pre-audit engine for accreditation submissions. **Rule once, never again.**

Institutions submit evidence documents for every claim they make. The same avoidable defects get rejected
every cycle: a report with no seal or signature, an activity dated outside the assessment period, an event
held for the institution's own students counted as community outreach. A reviewer ends up answering the
same question hundreds of times.

Accreditation checks each document, sends the doubtful ones to a reviewer, and remembers every ruling the
reviewer makes, with the reason. The next time the same defect turns up, in another department's file and in
different words, it settles the case itself and cites the ruling it relied on.

## How it works

1. **Check.** Each document is read once by a model that returns a fixed-schema verdict with a quoted line.
   Code then verifies that the quoted line really exists in the document, that the date falls inside the
   assessment period, and that the file is not a duplicate.
2. **Flag.** A document with a defect is flagged with its defect class and the metric it belongs to.
3. **Rule.** A reviewer accepts or rejects the flag and must give a reason.
4. **Remember.** The ruling is retained in [Hindsight](https://github.com/vectorize-io/hindsight), one memory
   bank per institution.
5. **Recall.** Before deciding anything about a new flagged document, the agent recalls from that bank. A
   repeat of a ruled defect is settled automatically, with the ruling cited and an undo. Anything new,
   conflicting, or carrying its own explanation goes to the reviewer.

## Status

Work in progress. The data in `data/` is synthetic and says so on every page.

## Running it

```
pip install -r requirements.txt
python data/make_batches.py
```

Copy `app/.env.example` to `app/.env` and fill in the keys.

## Origin

The document-checking pipeline (model verdict, quote verification, date and duplicate checks) comes from an
earlier project by the same author. The reviewer rulings, the Hindsight memory loop and the evaluation here
are new.
