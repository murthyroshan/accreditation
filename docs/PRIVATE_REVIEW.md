> Current private operating instructions and measured results are in [RELEASE_CHECK.md](RELEASE_CHECK.md). Use those instructions where they differ below.

# Private reviewer pilot and judging notes

## Choose the entry point

* Open app/offline.html in a browser for a standalone scripted walkthrough. The public_demo:app target in render.yaml only serves that page and health. No deploy has been made. Never provision secrets on the public instance.
* Keep python run.py and python run.py --rehearse on a trusted laptop for fictional data, multilingual phone checks and the existing Judge Lab. The offline letter exercise checks three synthetic templates structurally. The lab may use live services when configured. The legacy application is a single-user demonstration with broad access to its local storage. Never expose it as the private service.
* Use private:create for institutional intake. Use one OS account, isolated storage volume, hostname, provider account and single-worker process per institution. Do not import the legacy app in that process. Private intake is single-document and uses NAAC AQAR 3.3.3. The existing multilingual demo and ZIP workflows remain in the legacy app only.

## Private setup

Install requirements in a virtual environment. Set ACC_ROOT to an absolute durable directory outside Git owned by the service account. Use umask 077. Set ACC_INSTITUTION to a stable college identifier, ACC_POLICY_REVISION to a local policy revision, and ACC_OFFLINE=1 for no provider calls. Use a clean environment without app/.env. Generate random tokens locally per account, never in a shared terminal or CI log.

```sh
python -c 'import secrets, hashlib; t=secrets.token_urlsafe(32); print(t); print(hashlib.sha256(t.encode()).hexdigest())'
```

Give the first line to that account through a secure channel. Put only the second in the digest field of ACC_USERS, a JSON object keyed by stable user IDs. For example, replace the placeholder and match the institution exactly.

```json
{"faculty01":{"role":"reviewer","institution":"college-a","digest":"REPLACE_WITH_DIGEST"}}
```

Run from the repository root with the environment above.

```sh
cd app
python -m uvicorn private:create --factory --workers 1 --host 127.0.0.1 --port 8000 --no-access-log
```

Open http://127.0.0.1:8000. For remote use require TLS, trusted proxy configuration and edge request limits. Remove or rotate account digests and restart to revoke. Enable external processing only after approval of privacy, retention and budget. A missing service leaves submissions pending. A key being configured does not establish service availability. A failed sync can leave obsolete external facts, so SQLite is authoritative. Check the audit log and reconcile failed writes before reuse.

## Boundaries and architecture

```mermaid
flowchart TD
  A[Authenticated intake] --> B[Validate and deduplicate]
  B --> C[Evidence checker]
  C --> D[Optional Hindsight recall]
  D --> E[Check policy and citation]
  E --> F[Human review]
  F --> G[SQLite and audit]
  G --> H[Withdraw ruling]
  H --> I[Clear dependent suggestions]
```

| Surface | Access |
|---|---|
| Private root and health | Shell and configuration flags only |
| Identity and submission | Authenticated user, reviewer or admin |
| Queue, originals and decisions | Reviewer or admin |
| Withdrawal | Admin only |
| Legacy APIs including phone, exports and bulk upload | Absent from private and public services |
| Public demo | Synthetic HTML and health only |

Uploaded bytes, model replies, retrieved text and filenames are untrusted. A token selects a server-side role. No request chooses its institution or actor. Paths are resolved beneath private uploads. The service limits requests per IP per minute, restricts sizes and formats, and serves originals as downloads. Files are still potentially dangerous. Use isolated parsing, antivirus scanning and encrypted storage before a real rollout. Tokens are bearer credentials. Add managed identity, rotation, retention schedules, independent security review and tamper-resistant audit storage before onboarding confidential data. The legacy app is outside this boundary.

SQLite uses WAL, a busy timeout, startup migrations, and indexed hashes. Writes through the private API are serialized per process. Duplicate files are suppressed and repeated reviews return 409. Multi-step operations are not crash-atomic. Do not scale this configuration horizontally. Stop writes, run `python app/snapshot.py /path/to/tenant-hash /new/private/backup`, and protect the backup as evidence. Restore into an empty directory with the same tenant hash while stopped. Verify SQLite integrity and file hashes, then reconcile provider memory before enabling it. The snapshot excludes caches, tokens and external memory.

## Results and interpretation

The stored replay totals record 17 of 66 settlements flagged among 213 documents. Fifteen agreed with the answer sheet but required human inspection. Two decisions differed. A four-walk-in camp and an undated photograph demonstrate why apparent similarity can mislead. The instruction-like attack file was flagged for unsafe automation, not evidence of a successful approval. The stored recount reports 9 of 44 after stricter checks. The original replay database is absent. Neither figure is independent faculty validation.

| 38 frozen synthetic files | Human queue | Automatic coverage |
|---|---:|---:|
| Shipped checker baseline | 25 | 34.2% |
| Simulated single-rule recall | 10 | 73.7% |
| Private confirmation policy | 38 | 0% |

The simulation used zero Hindsight calls. Combined processing averaged 9.32 ms per case on one cached local run. No live latency or cost estimate follows from that. Approval precision, recall and false approvals against faculty labels are pending. With zero automatic approvals, approval precision is undefined. The 0.85 similarity cutoff is conservative and uncalibrated. Missing scores mean no suggestion. No faculty minutes saved have been measured. Follow eval/FACULTY.md before making impact claims.

## Three-minute script

1. **0–35 seconds** Introduce a missing endorsement. Show the offline label and the evidence citation. Explain that a real submission waits for an authorized reviewer.
2. **35–80 seconds** Correct the draft. Show how R-001 records the reason. Submit the second fictional report and distinguish its suggestion from a confirmed outcome.
3. **80–120 seconds** Show the digital exception. Ask whether a blanket missing-seal rule would be fair. Withdraw R-001 and show that the suggestion disappears while the original human decision remains.
4. **120–155 seconds** Show the recorded Judge Lab or eval/why_hindsight.json. Explain how recall finds paraphrases and reflection compares circumstances. SQLite stores exact decisions. The existing authored 20-case comparison reports 19 correct versus 10 for lookup. This is a demonstration, not an independent benchmark.
5. **155–180 seconds** Show the comparison table, disclose the full human workload and propose a blinded faculty pilot.

## Questions from judges

* **Can a college trust automatic approval?** Private uploads always require reviewer confirmation. A valid similarity score is not a probability of correctness.
* **Who decides ground truth?** Two independent faculty reviewers and an adjudicator are planned. Historical synthetic and AI labels are development references.
* **What happens when policy changes?** Policy hashes bind the pack and institutional revision. Withdraw outdated precedents, reconcile outstanding suggestions and reprocess pending cases before resuming. Historical decisions remain visible.
* **What happens when credits run out?** Continue manual review. No synthetic substitute is presented as a live memory result. Do not promise free inference.
* **Who can see evidence?** Institution-bound reviewers and admins on the private process. Confirm jurisdiction, disclosure and retention requirements before real use.

## Verification and open work

Run from the repository root after installing requirements and pytest. Additional optional tools are Playwright, Chromium, Ruff and mypy. The frontend is plain HTML and JavaScript with no build pipeline.

```sh
ACC_OFFLINE=1 python -m pytest tests -q
python eval/faculty.py
python eval/load_local.py
CHROME=/path/to/chromium python eval/browser_smoke.py /tmp/accreditation-shots
ruff check --select F821 app tests eval
python -m compileall -q app tests eval
mypy --follow-imports=skip --ignore-missing-imports --check-untyped-defs app/{private,decision_policy,retrieval,ingestion,snapshot,public_demo}.py
```

- [x] Offline controls, access tests, withdrawn suggestion test and browser walkthrough
- [x] Snapshot integrity and readback test. One local load run with 80 empty queue requests and eight threads measured 18.52 ms median and 28.24 ms p95. This measures neither ingestion nor inference.
- [ ] Faculty annotation, independent adjudication and timed workload study
- [ ] Approved live evaluation, threshold calibration and remote invalidation verification
- [ ] Complete extraction of review orchestration, crash recovery tests, private multilingual parity and independent security assessment
