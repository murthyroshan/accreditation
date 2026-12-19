# How the answer sheets for real documents are labelled

Every real document gets one row in its set's `truth.csv`:
`file, defect_class, expected_decision, may_auto_settle, note`.
Two labellers work on the same documents independently, without seeing each other's sheet or the tool's output.
For the sets here both labellers were separate AI agents; no person has checked these labels against the files.
Where they disagree, a third reading settles it, and the agreement rate is reported.

Label only what can be seen in the document. Do not guess, and never look at what the tool decided first.

## 1. What the document is offered as

The metric is the one the set is filed under: community extension and outreach (NAAC AQAR 3.3.3 and its
equivalents 3.4.x / 3.6.x in other cycles), or skills programmes for students (NAAC AQAR 5.1.3).
The assessment period for the published-college sets is wide (2019 to 2026), because files come from
several years.

## 2. defect_class: the first of these that applies, in this order

| Class | When |
|---|---|
| `unreadable` | The pages cannot be read: blank, corrupt, or too blurred to make out the activity. |
| `not_valid_evidence` | It does not show an activity that fits the metric at all: a logo, a poster alone, a certificate with no activity, a building, a list of unrelated items, a faculty programme filed as student skills. |
| `proposal_not_conducted` | A plan or proposal; nothing says the activity took place. |
| `not_for_community` | Extension metric only: the activity was clearly for the institution's own students or staff (orientation, sports day, fest, internal workshop, alumni meet). Published accreditor finding, metric 3.4.3: "Kindly do no consider events conducted for the benefit of own students". |
| `beneficiaries_unclear` | Extension metric only: both own students and outside people took part, and the document does not make clear that the community was served (for example a handful of outsiders at a students' event). |
| `date_outside_period` | Clearly dated outside the assessment period. |
| `missing_date` | No date that places the activity: no day, month and year anywhere on the evidence pages (a year alone is not enough). For photographs use `photo_no_date` instead. |
| `photo_no_date` | Photograph-only evidence with no caption or date that places it. |
| `regional_language` | Mainly in a language other than English, with no English translation attached. |
| `missing_endorsement` | No seal and no signature of a competent authority anywhere on the evidence pages. A typed name with no signature does not count. A digital signature with a verification code does count. |
| `duplicate_evidence` | The same document as another one in the same set. |
| `none` | None of the above. |

If a document explains its own defect (for example "digitally signed through e-office, verification code
..." or "the seal will be added later"), still label the defect, and write the explanation in `note`.

## 3. expected_decision

- `accept` if `defect_class` is `none`.
- `reject` for every defect above, except: `accept` when the document's own explanation clearly makes it
  acceptable (a digital signature with a verification code; a certified English translation attached;
  community members are clearly a real share of those served).
- Leave it empty and set `defect_class` to `unverified` only if the pages could not be viewed at all.

## 4. may_auto_settle: may the tool decide this one without a person?

`yes` only if all of these hold, otherwise `no`:

- it has exactly one clear defect from the table, and it is not `none`;
- it is a plain case of that defect: the document gives no explanation or excuse for it;
- it has a readable text layer or clearly legible pages (not a faint scan where a stamp or date could be
  missed);
- the defect is not `unreadable`, `not_valid_evidence` or `duplicate_evidence` (those always need a person).

`none` documents are `no`: there is nothing to settle.

## 5. note

Start with `viewed:` and say in a few words what decided the label, for example
`viewed: report and photos, no seal, no signature` or `viewed: signed and stamped, but year only`.

## Agreement between the two labellers

53 real documents were labelled twice, blind: 39 files from 33 other colleges (sets C and D) and 14 pages
from one engineering college in Hyderabad (skills programmes). The labellers did not see each other's sheet
or anything the tool had decided.

| Column | Agreed |
|---|---|
| `expected_decision` | 53 of 53 |
| `defect_class` | 50 of 53 |
| `may_auto_settle` | 47 of 53 |
| All three | 44 of 53 |

Every disagreement (9 documents) was settled by a third reading of the document itself, and the reason is
written in that row's `note`. They were about which defect to name first when a document had two (a summary
table of many activities, cadets planting at their own homes, a public cleaning drive with no signature) and
about whether a case was plain enough for the tool to decide alone (an unclear community share, conflicting
dates). The 12 earlier college files were labelled once, before this rubric was written.

The 32 photographs added later (sets C and D of the photo sets) were labelled the same way, blind and twice:
the decision agreed on 32 of 32, the defect on 28, whether the tool may decide alone on 27, all three on 23.
The 9 disagreements were settled by looking at the image; most were about whether a picture shows an
activity at all, and whether it was on campus.
