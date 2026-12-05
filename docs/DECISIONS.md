# Design notes

These are the choices in milestone 1 and the trade-off that comes with each one. They are written so they can be defended out loud. Later milestones should add a section here when they change one of these choices.

IssueGuard is the UC2 entry: an IPO working and IC-note assistant for AU Bank's DCM team. The reference case is Tonbo Imaging. The system prepares cited facts, formula results, policy checks, an exception report, and a draft. A person approves. The service does not decide and does not trade.

Judging puts 40% of the score on extraction accuracy and on calculations being exactly right, and another 15% on every material fact having a source. That is why the model is not allowed to own a number, and why ingestion keeps the original bytes and the page text stable before any model is called.

## A new service, not a merge of the old repos

FactScope already has the operational shape we want: health checks, configuration from the environment, Docker, CI, structured logs. SpecGuard already has the domain shape: documents in, page-level evidence, deterministic rules, a person reviewing the result. Both stay where they are.

FactScope is AGPL. Copying it into this repo would put that license on a hackathon project that may be shown to an employer. The patterns were reimplemented. SpecGuard's parser normalises whitespace because it was searching prose. This parser does not, because a character span has to land on the same characters the analyst sees. SpecGuard also refused scanned PDFs. The policy extract and the price-band advertisements in this problem are scanned, so OCR is a real path.

What we gave up: we did not start with a thousand tests or a deployed URL. We started with a schema and an ingestion path we can explain.

## FastAPI, Postgres, one worker process

The API is FastAPI because the next stages are HTTP plus long jobs, and the framework already gives request validation and OpenAPI. The database is Postgres because the queue, the audit log, and the financial rows want the same transactional store. SQLite or Turso would have been less to run and would have made `SKIP LOCKED`, check constraints, and an immutability trigger awkward or impossible.

The API and the worker are separate processes in `docker compose`. A parse of a 554-page RHP should not sit inside the request that accepted the upload. Scaling later means more worker processes. They are safe to run together because of the claim query below.

What we gave up: there is no gunicorn in front of uvicorn yet. One API process is enough while uploads are rare and the heavy work is in the worker. When we deploy, gunicorn with uvicorn workers is the usual next step. An in-process rate limiter was also left out. FactScope has one, and it is honest for a single process. Here it would be a lie the moment two API processes run, so it waits for a shared store.

## A Postgres queue, not Redis

Jobs live in the `jobs` table. A worker claims one with:

```sql
SELECT ... FROM jobs
WHERE status = 'queued' AND run_after <= now()
ORDER BY created_at
FOR UPDATE SKIP LOCKED
LIMIT 1
```

The claim is committed before the PDF is read. The row lock is not held during parsing, so a slow OCR cannot pin a database connection. If the worker dies, the row stays `running` until `JOB_VISIBILITY_TIMEOUT_SECONDS` (default five minutes). Another worker then treats that as a failed attempt and either schedules a retry or marks the job failed. When the original worker wakes up late, its success update is conditional on still owning the lease (`status = running` and `locked_by` is still itself). If it lost the lease, it throws away the pages it was about to write.

Enqueue, the document row, and the audit rows commit together. A crash between "file accepted" and "job exists" does not happen. A Redis queue would need an outbox or it would risk the opposite: a job with no document, or a document with no job.

What we gave up: Redis is better at very high rates and at pub/sub. This workload is large files and a small number of jobs. Polling once a second is a boring latency we can afford. `LISTEN/NOTIFY` would wake the worker faster and is easier to get wrong when connections drop. RQ or arq would have been less code and would have added a Redis service to run and to pay for. Celery would have been more machinery than the problem has.

Retries: a transient error goes back to `queued` with `run_after = now + backoff * 2^(attempt-1)`, capped at five minutes. The attempt counter increments when the job is claimed, so a crash still counts. A corrupt or encrypted PDF raises `PermanentJobError` and goes straight to `failed`. Waiting will not change the bytes. An operator retry is a separate, audited action that resets the counter. Uploading the same file is not a retry. That is the point of idempotency.

The job row is the current state. `audit_events` is the history. Resetting `attempt` on a manual retry does not erase the earlier `job.running` and `job.failed` rows.

Job kinds `extract_fields`, `calculate`, `evaluate_policy`, and `render_outputs` are in the check constraint already. The worker fails them closed until those handlers exist. An unknown kind must not sit in `queued` forever looking healthy.

## Idempotency and versions

The sha256 of the bytes is the identity of the file. The object key is that hash. Storing the same bytes twice does not rewrite the blob. Two deals can share one blob and still have two document rows, because a deal is a case and the audit trail is per case.

Inside one deal, `(deal_id, sha256)` is unique. A second upload returns HTTP 200, the original document, and the original parse job. It appends `document.ingest.idempotent_replay` so the attempt is visible, and it changes no other row. If the first parse failed, the upload still will not start another one. The retry endpoint does, and it records who asked.

A different checksum of the same document type is a new version. The previous current row is marked not current and points at the new id. Only one current row per deal and type is allowed, by a partial unique index. Re-uploading an older checksum does not make that older version current again. The client can see `is_current`.

`version` is our sequence. `version_date` is the date on the document or the snapshot, when the caller knows it. They are different facts.

What we gave up: we hash the file in memory, up to 100 MB. A 554-page RHP fits. A streaming hash to a temp file would handle larger files and is the change to make if the cap moves. Content-addressed storage also means a buggy writer that used the wrong key would not overwrite a good blob. That is safer than replacing bytes under a key.

`storage_key` and `sha256` are both stored. Today they are equal. If the object layout changes later, the checksum on the document row still says what the file was.

Local disk implements the store. `STORAGE_BACKEND=s3` uses the same `put` / `get` interface against any S3-compatible endpoint, including the sandbox's S3 or a free Cloudflare R2 bucket. The local implementation is the one CI runs.

## Page text and OCR

Each page is a row: page number, text, method, and how many images we saw.

- `pdf_text` when the embedded text is long enough (default 20 non-space characters).
- `ocr` when the text is short and pypdf can pull an image out of the page. The OCR engine is an interface. Production uses Tesseract. Tests use a fake. `OCR_ENABLED=false` swaps in an engine that fails the job instead of pretending.
- `no_text` when there is nothing to read. We store an empty string. We do not invent text, and we do not call that OCR.

The stored text only drops NUL bytes and turns newlines into `\n`. Spans in `extracted_fields` refer to that string. Collapsing spaces would make the spans lie.

What we gave up: some scanned PDFs are one image painted in a way pypdf cannot extract. Those pages are `no_text`, which is visible, and a later milestone can render them with poppler before OCR. Doing that now would add poppler to every environment for a case we have not met yet. Tesseract missing is a permanent job error, not a retry loop. Installing a binary does not happen because we waited four seconds. The operator installs it and hits retry.

Encrypted PDFs are rejected. The bytes will not become readable on retry.

## The schema covers the whole pipeline

Tables that milestone 1 actually writes: `users`, `deals`, `documents`, `pages`, `jobs`, `audit_events`.

Tables that are migrated and unused: `extracted_fields`, `calculations`, `policy_checks`, `exceptions`, `output_artifacts`, `approvals`.

Building them now means the citation shape is reviewed before a model starts filling it. An extracted field must have a value, and it must cite a page or a section. A calculation with `exception_status = none` must have a numeric result. An open exception cannot carry a resolution. A resolved exception must name a person and a rationale. An approval that says `approved` or `rejected` must name the approver and the time. A pending approval must not.

Money-like columns are `NUMERIC(24, 6)`. Floats are not a place to put crore.

Status columns are strings plus check constraints, not Postgres enums. Adding a status is a readable migration. Enums are painful to alter.

`deal_id` is repeated on the rows that will be listed by case. The source of truth is still the foreign key chain. The copy is there so the audit screen does not join five tables. A later constraint can check that the copy matches the parent. It is not there yet, so application code has to set both from the same parent.

What we gave up: a smaller first migration. The unused tables can drift if we are careless. `tests/test_audit.py` checks that every model column exists in the database, and it inserts one realistic row into each pipeline table.

## Source order is data, frozen on the row

When two documents disagree, the later code must not silently pick. The problem statement's order is: RHP, official exchange, issuer or lead-manager filing, anchor filing, investment policy, approved public snapshots, previous notes last. Previous notes are not evidence at all. Templates are not evidence. `other` is not evidence until someone classifies it. The exposure summary is an internal limit input, so it sits with the policy rather than ahead of the RHP.

`source_rank` is copied onto the document at ingest. If we later change the constant, old rows keep the rank they were stored with. History does not move.

`exchange_snapshot` and `public_snapshot` must have `source_retrieved_at`. The problem statement says changeable market data has to show when it was retrieved. The API checks it and the database checks it again.

## Seven policy checks are named and not run

The codes are `RATING_BBB_MINUS`, `POST_ISSUE_MCAP`, `PROFITABILITY_3Y`, `FREE_FLOAT_10`, `BANK_HOLDING_1`, `GROUP_CONCENTRATION_50CR`, and `STOP_LOSS_5`. A test fails if one of them disappears.

Statuses the table allows: `pass`, `fail`, `conditional`, `manual_review`, `blocked`. `blocked` means the policy version or the inputs are uncertain, so the service must not conclude. That is different from `fail`, which means the issuer missed a threshold. Nothing in this milestone inserts a `policy_checks` row. A test after ingestion asserts the table is empty, so a future change cannot quietly start deciding.

Exposure limits (issuer, annual, group) are additional rules, not an eighth member of this list. They will get their own codes when the engine exists.

## Humans approve

There is no approve endpoint. The `approvals` table exists so the workflow has a home, and the check constraint refuses an approved row with no approver. That constraint is a backstop. It cannot prove a person clicked a button. The workflow that collects the click is a later milestone. Until then, the honest statement is: the service has no code that writes an approval, a policy result, or a calculation.

Deal status stays `open`. The service does not move a case to `in_review` by itself. That would be the system advancing a decision.

## Auth is an API key and a role

Callers send `Authorization: Bearer <key>` or `X-API-Key`. The key is hashed with HMAC-SHA256 and a pepper, and only the hash is stored. API keys are random tokens, not passwords, so HMAC is enough. Passwords would use argon2 or bcrypt. Production must set `API_KEY_PEPPER` and must not set `SEED_DEV_KEYS`. The compose keys (`dev-analyst-key` and the others) are documentation, not credentials for a shared environment.

Roles: `analyst` and `admin` upload and retry. `reviewer` and `approver` read. Admin is included in every write check so there is one break-glass role. Confidentiality (`public`, `internal`, `confidential`, `restricted`) is stored on the deal and the document and is not enforced yet. Saying that it is enforced would be false. The problem statement asks for confidentiality-based access as a good-to-have, next to the review workflow.

JWT or bank SSO belongs with the review UI, when there is a person at a browser. This stub is what scripts and the demo use. Adding JWT now would be a second unused login system.

The raw key is not logged. Request logs record method, path, status, duration, and the request id.

## The audit log is append-only in the database

`record_audit` only inserts. A `BEFORE UPDATE OR DELETE` trigger raises if anything tries to change or remove a row. Truncate is not blocked by a row trigger. A locked-down production role should also have `TRUNCATE` revoked. The application user in compose is the table owner, which is normal for local Postgres and too powerful for production. That is called out so it is not described as a finished control.

Every transition we care about writes an event: deal created, document created, document superseded, idempotent replay, job queued, job running, job retry scheduled, job reaped, job failed, job succeeded, job retried, and the document status changes that go with those. System actions have `actor_type = system` and a null actor id. User actions copy the role onto the event, so a later role change does not rewrite history.

The audit row stores `before` and `after` as JSON. It does not try to be a foreign key to every table, because the target table depends on `entity_type`. We do not delete the entities, so a dangling id is a bug we do not have a path to create.

`occurred_at` is the clock the actor used. Two rows in one request often share that clock, and a random id is not an order. `seq` is a database identity, and the API returns the trail in that order. Sorting only by time would hide cause and effect when a test or a retry passes an earlier clock.

## Migrations, logs, and the container

Alembic is the schema. Tests upgrade to head and then compare model columns to the database, so the migration and the models cannot drift quietly. `create_all` is not used.

API and worker both call `prepare_database` on startup. A Postgres advisory lock stops them applying the migration at the same time. The driver connect timeout is five seconds, so a database that accepts the DNS name and then never answers fails the retry loop instead of wedging the process. The entrypoint starts as root only long enough to `chown` the blob volume, then `gosu` drops to the `app` user. Running the whole container as root would have been simpler and worse. A named volume is created as root, which is why the chown exists.

Logs are one JSON object per line. Request id comes from `X-Request-ID` or is generated, and it is written onto the audit rows for that request via `request.state`. Relying only on a context variable would be fragile, because FastAPI runs sync routes in a thread pool.

FastAPI 0.165 turns on OpenTelemetry inside the app. The call it makes does not match the OpenTelemetry package that pip installs beside it, and the first request crashes. Telemetry is switched off in `create_app`. The JSON logs stay. Wiring OpenTelemetry back in is a one-line change once those two packages agree, and it should be a conscious choice with a collector, not a default that fails closed in the wrong direction.

`/health` does not touch the database. `/ready` does, and it reports queue depth. A database blip should fail readiness, not kill the process. Compose uses readiness as the API healthcheck so we can see when the demo is actually up.

## What the next milestone should not undo

- Do not let the model write `calculations.result_numeric`.
- Do not update an extracted field in place. Insert a new row that points at the old one, with a reason.
- Do not treat a prior note as evidence.
- Do not pick a value when two sources disagree. Raise an exception and store the reviewer's choice.
- Do not mark a policy check `pass` when the policy version or an input is missing. Use `blocked`.
- Do not add an approval write that bypasses `approver_id` and `decided_at`.
