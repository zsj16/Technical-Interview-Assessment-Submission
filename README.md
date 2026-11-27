# Certificate Admin Console

Flask + SQLite + Vue 3 certificate administration demo, built for the AI-assisted portion of the assessment. All files and Git history are local. No email was sent and no repository was published.

## Start

Prerequisite: Python 3.11+ with pip/venv, an available port 8000, and Internet access on first run.

```sh
python bootstrap.py
```

This creates `.venv`, installs declared Python dependencies, downloads pinned Vue 3.5.13 into `static/vendor`, initializes `demo.sqlite3` idempotently, and serves the entire app at http://127.0.0.1:8000. No Node installation is needed. Subsequent starts preserve data. Stop with Ctrl+C.

On the current machine, if `python` opens the Microsoft Store, use:

```powershell
& 'C:/Users/朱思佳/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' bootstrap.py
```

## Verify

After bootstrap has installed dependencies, run in a second terminal:

```powershell
.\.venv\Scripts\python.exe verify.py
```

macOS/Linux: `.venv/bin/python verify.py`. Tests use temporary databases and do not mutate the interactive demo. Seven acceptance tests passed. The 100,000 matching-row HTTP exports took **3.273 s / 2.617 s**, with identical CSV bytes. A list request made while the first CSV response was open succeeded in **2.368 s**. Timing is machine-dependent. See `verification-results.txt`.

Frontend JavaScript syntax was checked with `node --check static/app.js`. Browser interaction/visual acceptance was **not completed**: browser tools timed out twice. API tests do not replace UI verification.

## Demo actors and data

| Actor | Header `X-Actor-Token` | Tenant / zone |
|---|---|---|
| alice@east.test | `east-demo-token` | East / Australia/Sydney |
| bob@west.test | `west-demo-token` | West / Australia/Perth |

These public demo tokens are simulated identities, not production authentication. Each tenant has Safety 101 and First Aid. Safety 101 has Alex Lee (completed), Sam Chen (incomplete), Jordan Park (already certified). First Aid is intentionally empty. Select **Safety 101** when demonstrating bulk issuance.

The UI provides actor selection, learner/serial search, sorting, pagination, bulk issue outcomes, details, confirmed revocation, audit history and CSV download. All dates are converted with IANA time zones. Search is a literal substring (SQL `%` and `_` are escaped).

## API

All API requests require `X-Actor-Token`. Certificate IDs are discovered from the list. Tenant identity always comes from the actor, never a client payload.

| Method | Path | Input / behavior |
|---|---|---|
| GET | `/api/courses` | Actor's courses |
| GET | `/api/certificates` | `search`, `sort`, `direction`, `page`, `page_size` |
| GET | `/api/certificates/{id}` | Certificate plus audit events; wrong tenant gets 404 |
| POST | `/api/bulk-issue` | JSON `{"course_id":"east-safety"}` and `Idempotency-Key` header |
| POST | `/api/certificates/{id}/revoke` | Repeated requests are safe |
| GET | `/api/export` | Same `search`, `sort`, `direction`; all matching rows, without pagination |

Sort fields: `learner`, `serial`, `course`, `issue_date`, `status`. Directions: `asc`, `desc`. Default: local issue date descending. Every sort uses certificate ID ascending as its deterministic tie-breaker, including descending sorts. Page size is 1–100; default 10.

Bulk issuance returns `operation_id`, `status: completed`, and per-learner `issued`, `skipped` or `failed` outcomes. Skips include `incomplete` and `already_certified`. Revoked certificates remain certified for uniqueness purposes; this demo does not reissue them.

## Reproduce A1–A7

Run all cases with the verification command above. Individual case names are shown in `verify.py` and can be selected with `python -m unittest verify.Acceptance.test_A1_tenant_isolation -v` using the virtual environment interpreter.

| Case | Reproduction and expected result |
|---|---|
| A1 | List as Alice, copy an East ID, then request its detail/revoke as Bob: 404. Bob bulk-issuing `east-safety`: 404 and no certificates, operations, or audits added. Bob's list/export contains only West data. An East `tenant_id` query as Bob is rejected. |
| A2 | Send eight concurrent Alice bulk requests with key `test` and identical JSON; repeat sequentially and recreate the app. All return the same operation result. Only Alex receives a new certificate with one issuance audit. Different keys also cannot duplicate a learner certificate. |
| A3 | After A2, reuse key `test` with `east-other` or an extra payload field: 409. The original result remains intact. |
| A4 | Safety 101 produces Alex issued, Sam skipped/incomplete, Jordan skipped/already_certified. An isolated test injects an audit constraint failure: that learner gets failed and its certificate insert rolls back. |
| A5 | Both seeded Jordan certificates have `2026-01-10T13:30:00Z`. East shows `2026-01-11 00:30`; West shows `2026-01-10 21:30`. CSV exports the corresponding calendar date. The test also proves date-only sorting with same-date/different-time ties. |
| A6 | Generate 100,000 East load certificates in the isolated test DB; search `Load`, sort learner ascending, download twice. Verify exact row set, identical stable order, tenant-local dates, <60 s per export, and a successful overlapping list request. |
| A7 | Revoke an active certificate concurrently four times and once again sequentially. Status becomes REVOKED and exactly one revocation audit exists. |

## Separate 100,000-row dataset

```powershell
.\.venv\Scripts\python.exe seed_large.py --db load.sqlite3 --count 100000
$env:DATABASE_PATH = 'load.sqlite3'
.\.venv\Scripts\python.exe app.py
```

Stop the regular server first to free port 8000. This adds 100,000 generated East certificates plus the small seed dataset; searching `Load` matches exactly 100,000. Groups of ten learner names are equal, testing stable ties. Rerunning the generator is idempotent. `demo.sqlite3` is unchanged. Remove the `DATABASE_PATH` environment variable before returning to the default demo.

## Design and limits

- SQLite WAL, foreign keys and composite tenant constraints enforce persistent isolation. `BEGIN IMMEDIATE` serializes writers. The idempotency payload and completed result are stored atomically with issuance/audit. Same-key retries wait for the transaction; they cannot observe a partial operation.
- Each learner uses a savepoint. A constraint failure rolls back that learner's certificate and audit together. Unexpected operation failures roll back the whole operation and can be retried with the original key.
- CSV uses a read cursor, 500-row fetches and a separate connection. Waitress has eight request threads; exports do not hold a writer lock. Ordering is a single SQLite query with an ID tie-breaker. The result set is a read snapshot.
- SQLite serializes bulk writers and large bulk operations can time out under heavy write contention. The implementation is a local assessment demo, not a distributed job system. Idempotency results have no expiry/cleanup policy.
- Sorting by tenant-local date uses a SQLite function and may sort on disk; 100,000-row behavior was measured, larger scales were not.
- The browser downloads a Blob before saving; the backend streams but browser memory grows with CSV size. CSV preserves original text; untrusted spreadsheet-formula values are not neutralized, so this is not hardened for arbitrary production input.
- Demo authentication, localhost binding, no production login/deployment/notifications. Network access is needed for initial package and Vue download. Dependency versions are pinned at the top level; Python transitive dependencies are not locked.
- UI interaction and visual checks remain unverified owing to browser-tool failure. Check actor switching, Safety 101 issuance, search, sorting, pagination, download and revoke confirmation manually before submission.

## Candidate-only work and submission

**Section 6, all three questions, must be filled by you in `written-answers.md`.** Question 1 is on PDF page 4; questions 2 and 3 are on page 5. The requirement is a written Markdown answer, not pen-and-paper handwriting. This project leaves all three answers blank.

AI records and limits are documented in `ai/completeness.md`; `ai/decision-log.md` records actual agent decisions without claiming candidate acceptance or fabricated mistakes. Refresh the chronological record after the chat ends:

```powershell
.\.venv\Scripts\python.exe export_evidence.py
git add .
git commit -m "Complete candidate answers and refresh interaction evidence"
git rev-parse HEAD
git bundle create submission.bundle --all
```

Review exported evidence for credentials/private third-party data before sharing. No such credentials were intentionally used here. `submission.bundle` contains full local Git history and should not be committed back into the repository. Create/share a repository URL yourself when ready; no remote or email submission was performed. Timing compliance with the assessment's one-hour sitting has **not** been certified; don't present this as a certified timed attempt.
