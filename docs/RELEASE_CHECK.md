# Accreditation • Release check

**Verdict — controlled pilot with synthetic data.** Do not onboard confidential college records yet. This report supersedes earlier setup and benchmark notes for the private desk.

## Architecture and operating boundary

```mermaid
flowchart TD
 A[Institution account] --> B[Role and rate checks]
 B --> C[Bounded parser process]
 C --> D[Optional memory retrieval]
 D --> E[Policy, page and ruling checks]
 E --> F[Human decision]
 F --> G[SQLite transaction and audit]
 G --> H[Durable sync jobs]
 H --> I[Provider or deferred retry]
 G --> J[Withdrawal clears advice]
```

Follow PRIVATE_REVIEW.md for account provisioning. Use an owner-only ACC_ROOT outside Git, one private process with one worker per institution and TLS for remote access. In production require ACC_CYCLE_START and ACC_CYCLE_END as ISO dates supplied by the institution. Change ACC_POLICY_REVISION when policy changes and restart the process. Offline tests without configured dates use the synthetic reporting period. An active session must refresh after policy change. Mark an account revoked in ACC_USERS or ACC_REVOKED (comma-separated IDs) and restart. The private API returns up to 100 rows per queue request, with the smallest returned ID as the next exclusive before parameter.

Use ACC_OFFLINE=1 for demonstrations. ACC_DAILY_CALLS defaults to zero and limits application-level SDK calls per UTC day. Gemini document transfer also requires ACC_ALLOW_DOCUMENT_TRANSFER=1. Neither token usage nor invoice amounts are bounded by an operation count. Configure provider-side limits before live use. The private parser only receives an approved Gemini key when transfer is enabled. It runs as the same OS user. CPU, memory and output file limits use POSIX resource controls. Require a stronger OS sandbox for untrusted institutional files. Set TESSERACT_CMD to an absolute executable path if absent from PATH.

Back up before startup migration. Stop writes, use app/snapshot.py on the tenant directory and restore into a fresh tenant directory with the same hash. Include usage.db, uploads and desk.db. Reconcile usage since the snapshot before re-enabling providers. Investigate quarantined sets. Migration aborts on ambiguous duplicates or invalid references. Sync jobs survive restarts and retry on startup or later review/withdrawal actions with backoff up to five attempts. Inspect sync_jobs and audit if the health check indicates a backlog. No autonomous retry worker exists. Local withdrawal is authoritative. Provider-derived observation cleanup needs live verification.

## Regression evidence

| Defect at 430320e | Result after fixes |
|---|---|
| Escalation blocked final decision with 409 | Final decision succeeds once. Both ruling records survive. |
| Previous recommendation survived policy restart | Recheck clears stale citations and rejects confirmation under the old revision. |
| Processing exception left upload_sets row | Transaction rolls back, failed files are cleaned or quarantined, retry succeeds. |
| Upload validation used 2019–2026 | Test cycle 2027-07-01 through 2028-06-30 supplied by configuration. |
| Orphan inserts succeeded | Enforced private foreign keys and unique document hash. Injected audit error rolls back decision. |

The five new tests failed before implementation and passed after. Existing suite contained 205 tests. Final offline run passed 219, with one pytest plugin deprecation warning. A forced process exit tested SQLite rollback. A separate startup fixture tested orphan quarantine. Neither simulates full machine power loss.

Chromium exercised private submission, escalation, final rejection, withdrawal and logout plus the offline walkthrough at 1366 and 390 pixels wide. The private Uvicorn factory also returned healthy on loopback with explicit test dates and both providers disabled. All eleven direct runtime pins matched. pip check, compilation, undefined-name checks and focused Ruff checks passed. No clean-room transitive lock, hosted CI or live provider check was performed.

## Measurements

| Local measurement | Before | After |
|---|---:|---:|
| Empty queue median | 18.75 ms | 17.06 ms |
| Empty queue p95 | 43.33 ms | 32.80 ms |
| Cached combined evaluation per case | 4.02 ms | 4.21 ms |
| Automatic private confirmations | 0/38 | 0/38 |

One run per revision, same environment, 80 empty reads with eight threads. These are smoke tests, with no claim of a general speedup. No OCR throughput or provider latency is inferred.

| Source and mode | Human queue | Automatic coverage | Abstention |
|---|---:|---:|---:|
| Current cached checker | 25/38 | 34.2% | 65.8% |
| Current simulated single-rule lookup | 10/38 | 73.7% | 26.3% |
| Archived Hindsight replay | 7/38 | 81.6% | 18.4% |
| Current confirmation policy | 38/38 | 0% | 100% |

The archived replay covers the five corresponding batch names and counts. It learned during replay. Per-case outputs and original file hashes are unavailable for an independently paired comparison. Of 18 archived memory settlements, two were flagged for wrong or unsafe automation. This is not a false approval rate. All 38 cached quotes matched text on the cited page. Meaning, sufficiency and faculty agreement are unverified. No live evaluations, time savings, recommendation accuracy or faculty-based false approvals are claimed. All uploaded decisions still require a person. The potential benefit is less search time per case, which must be measured.

Reproduce with ACC_OFFLINE=1 and the commands in PRIVATE_REVIEW.md. Run python eval/faculty.py with no label file until adjudication. Use eval/FACULTY.md for the blinded protocol.

## Three-minute judging script

1. **0–35 s** Open app/offline.html. Identify the scripted synthetic walkthrough. Show submission and the missing seal.
2. **35–85 s** Return the report, teach R-001 and inspect the second case. Point out the difference between similarity and certainty. A database stores a ruling. Hindsight can retrieve related wording and judge whether circumstances match. The policy gate independently checks provenance.
3. **85–120 s** Open the digital exception and withdraw R-001. Show the dependent suggestion disappearing. Show test_dependent_suggestion_is_invalidated in tests/test_private.py as executable evidence using simulated retrieval, including an instruction-bearing third document.
4. **120–155 s** Show the results table. Explain the two historical flags, literal citation checks and why every uploaded case still goes to faculty.
5. **155–180 s** Show the private desk screenshots and explain the faculty timing study. Ask for a controlled pilot with non-sensitive documents.

**Judge questions.** Can memory approve a case? No. What if the service fails? Keep the decision local, mark sync pending and retry with a cap. What if a precedent is withdrawn? Drop local advice immediately, reject inactive records and reconcile remote facts. Does the pilot save time? Unknown until the timed comparison. Can another college retrieve evidence? Separate processes and stores, role checks and scoped lookup are required. Do not share a process across colleges.

## Release gates

- [x] Private regression, role denial, duplicate race, snapshot restoration, local crash and restart tests.
- [x] Offline two-page-size smoke tests and legacy Hindi/Telugu detection, metric scope and bulk ZIP regression tests.
- [ ] Genuine faculty decisions, semantic citation review and timed tasks on fresh held-out documents.
- [ ] Approved live provider validation, per-account budgeting, monitoring and reconciliation of failed jobs.
- [ ] Independent security review, encrypted volumes and backup rotation, parser sandbox and managed credential lifecycle.
- [ ] Realistic load, disaster recovery and end-to-end multilingual, multi-metric and bulk review in the private service. These workflows remain legacy-only.
