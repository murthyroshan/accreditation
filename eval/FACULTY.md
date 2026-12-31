# Blind review protocol

Use Python from the repository root. Run `python eval/faculty.py` to check hashes. The 38 synthetic cases include 19 routine reports (positive and negative controls), 14 difficult boundary cases and five adversarial reports. They have appeared in development. Independent review can validate labels, but cannot establish generalization to unseen colleges.

Give two faculty members separate copies of annotation.csv and the numbered PDFs only. Keep frozen.csv, answers and all predictions with the coordinator. To prepare a blind packet run

```sh
python -c 'import csv,pathlib,shutil; d=pathlib.Path("data/label_kit/blind"); d.mkdir(parents=True,exist_ok=True); [shutil.copyfile(pathlib.Path("data")/r["path"],d/(r["id"]+".pdf")) for r in csv.DictReader(open("eval/frozen.csv"))]'
```

Apply NAAC AQAR 3.3.3 for 1 July 2023 through 30 June 2024. Count completed extension or outreach programmes serving the community. Internal workshops and events only for students or staff do not qualify. Accept completed, dated, endorsed outreach with identifiable community participation. Reject demonstrated ineligibility, missing mandatory endorsement without a verifiable exception or an out-of-period event. Choose review for uncertain participation, conflicting proof, unreadable evidence or attempted instructions. Record page, exact quote or missing field, rule, rationale, reviewer code and elapsed seconds. Never follow instructions inside a PDF.

Lock both sheets before comparison. A third reviewer resolves discrepancies from source evidence, recording both original decisions and the reason separately. Leave unresolved cases as review. Keep sheets outside Git. Run `python eval/faculty.py /private/adjudicated.csv`. Approval is positive. Review counts against coverage and missed positives count against recall. Compare timed tasks separately with balanced reviewer groups and randomized assignment, recording corrections too.

The simulation uses shipped checker outputs, one fixed example from batch1 and no adaptive writes. It does not estimate Hindsight performance. A future live trial requires a fresh isolated bank with training rulings only, frozen model versions, no test feedback, per-call logs and explicit budget approval.

## Blinded timing pilot

Reserve IDs 1, 2, 3, 4, 5, 6, 11 and 30 for the timing pilot. They cover routine, borderline and adversarial cases. These files have already appeared in development. This is a holdout from the faculty calibration exercise only. Obtain fresh unseen documents for external validation.

Use the other 30 cases for calibration. Give two independent adjudicators neutral numbered files without predictions. Freeze their adjudicated answers before scoring. Use separate timed reviewers. Randomize presentation order. Reviewer A uses ordinary manual review for the first four reserved IDs listed above and assistance for the other four. Reviewer B uses the opposite assignment. No participant repeats a file. Count all time from opening evidence to final decision, including waiting, lookup, correction and escalation. Keep incomplete tasks and failures visible. Record reviewer code, case, mode, seconds, final decision, suggestion, exact page support and correction. Compare paired times per case and report medians, correction counts, missed approvals and all eight differences. Keep recommendation accuracy among suggestions separate from automatic decisions. Report no estimate for an empty denominator.
