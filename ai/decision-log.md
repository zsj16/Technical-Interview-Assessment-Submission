# Actual agent decisions (candidate review pending)

Session for each entry: `01a21873-3dd1-7c43-bfec-8e17b5b3f1f4`; chronological evidence: `sessions/current-session.jsonl`.

1. **Implemented design:** Flask + SQLite WAL + Vue 3, with persisted tenant-scoped idempotency results and atomic issuance/audit transactions. This is an AI design choice implemented by the agent, not a fabricated statement that the candidate accepted it. Evidence: A1, A2, A3, A4, A7 in `verification-results.txt`; implementation commit `5a7f18f`, verification commit `0c0a9ca`.

2. **Observed correction:** The initial PDF extraction attempted `pymupdf`, which was not installed. The agent switched to the available `pypdf`; a GBK stdout encoding failure then required explicitly setting UTF-8. Both failures and the successful extraction are retained in the session transcript. This is a real tooling correction, not an invented product bug. Its effect was reliable access to the exact assessment requirements; product implementation commit `5a7f18f` followed the extraction. No material faulty AI product suggestion was observed; correctness was checked through the acceptance suite instead, as allowed by the assessment.

3. **Scope/design tradeoff:** Synchronous SQLite transactions and eight Waitress threads instead of a queue/job service. Bulk requests return a durable final operation result; CSV uses a separate read connection and bounded server buffers. This keeps startup to one command while accepting serialized writers and lack of distributed execution. Evidence: concurrent A2/A7 checks and the real 100,000-row HTTP test A6; commits `5a7f18f`, `0c0a9ca`.

4. **Verification limit disclosed:** Browser launch and browser inventory both timed out. The agent did not invent a successful screenshot/UI check and documented the remaining manual verification in README. JavaScript syntax and backend behavior were checked separately. Evidence: browser failures in session export, `verification-results.txt`; documentation commit follows these observations.

Before submission, the candidate should add only their own truthful acceptance/rejection decisions if applicable. The above does not assert candidate decisions that the agent cannot observe.
