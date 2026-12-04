# IssueGuard

IssueGuard is a decision-support service for AU Bank's Debt Capital Markets team. It ingests an IPO's offer documents, keeps a citation for every later fact, and leaves the investment decision to a person. The system never approves, rejects, or places an order.

This repository is milestone 1: the service, the database, and document ingestion. Field extraction, the calculation engine, the seven policy checks, and the Excel / IC-note renderers are designed in the schema and not built yet.

The reference case in the problem statement is **Tonbo Imaging India Limited**. No Tonbo file is shipped here. The sample PDF below is synthetic, so a demo does not pretend to have read the real RHP.

## What this milestone does

- `POST` a PDF onto a deal. The file is stored under its sha256. Uploading the same bytes again returns the original document and does not parse it again.
- A worker claims a parse job, reads each page, and stores the text with the page number. Embedded text is used as-is. A page that is only an image goes through an OCR interface (Tesseract when it is installed). A page with neither is stored as `no_text`. Nothing is invented.
- Job states are `queued`, `running`, `succeeded`, and `failed`. Transient errors are retried with exponential backoff. A corrupt PDF fails immediately. A crashed worker's job is reclaimed after a visibility timeout, and the original worker will not write pages if it no longer owns the lease.
- Every state change appends a row to `audit_events`. The database rejects updates and deletes on that table.
- Callers authenticate with an API key. Roles are `admin`, `analyst`, `reviewer`, and `approver`. Analysts and admins upload. Everyone authenticated can read. Reviewers cannot upload.

## How the design lines up with the judging weights

The problem statement scores the finished product like this. Milestone 1 only builds the spine those scores depend on.

| Area | Weight | What has to be true later | What this milestone locks in |
| --- | --- | --- | --- |
| Extraction accuracy | 20% | At least 95% of mandatory fields, and no fabricated values | Fields will be rows with a document, a page, and a bbox or character span. Missing values become exceptions, not guesses. |
| Numerical accuracy | 20% | 100% of formula-driven calculations | Calculation results are `NUMERIC`, not floats. A model will not be allowed to own a number. The formula and inputs have columns. |
| Source traceability | 15% | 100% of material facts cited | Page text is stored without collapsing spaces, so a character span still points at the source. Each document keeps its sha256. |
| Policy compliance | 15% | Seven mandatory checks, plus exposure limits, with pass / fail / conditional / manual review | Those seven checks are named in code. Uncertain inputs are a `blocked` status, which is "do not conclude", not a pass. |
| Output completeness | 10% | At least 90% of the standard note sections | Output rows exist for the IPO Working, the IC note, and the exception report. Nothing renders them yet. |
| Productivity | 10% | At least 60% less time to a first draft | Not measurable until the draft exists. |
| Usability and auditability | 10% | A reviewer can correct, approve, regenerate, and read history | History is append-only now. An approval row cannot be marked approved without naming a person. No code writes that table yet. |

## Architecture

The top of the diagram is this milestone. The bottom is the rest of the pipeline, sketched in the database and not executed.

```mermaid
flowchart TB
  subgraph callers [Callers]
    Analyst[Analyst]
    Reviewer[Reviewer]
    Approver[Approver]
  end

  subgraph now [Milestone 1]
    API[FastAPI]
    Worker[Parse worker]
    DB[(Postgres)]
    Blob[Object storage]
  end

  subgraph later [Later milestones]
    Extract[Field extraction]
    Calc[Deterministic calculations]
    Policy[Policy checks]
    Except[Exception report]
    Render[Excel working and IC note]
    Human[Human correction and approval]
  end

  Analyst -->|API key| API
  Reviewer --> API
  Approver --> API
  API -->|store by sha256, enqueue, audit| DB
  API --> Blob
  Worker -->|claim with SKIP LOCKED| DB
  Worker --> Blob
  Worker -->|page text or OCR| DB
  DB --> Extract
  Extract -->|cited proposals only| DB
  DB --> Calc
  Calc --> Policy
  Policy --> Except
  DB --> Render
  Render --> Human
  Human -->|the only writer of an approval| DB
```

Ingestion, which is the path this milestone actually runs:

```mermaid
sequenceDiagram
  participant Client
  participant API
  participant DB as Postgres
  participant Blob as Object storage
  participant Worker

  Client->>API: POST PDF
  API->>API: sha256
  alt same checksum already stored for this deal
    API->>DB: append replay audit, change nothing else
    API-->>Client: 200 existing document and job
  else new bytes
    API->>Blob: put object key = sha256
    API->>DB: document version, parse job, audit
    API-->>Client: 201
    Worker->>DB: claim queued job
    Worker->>Blob: read bytes
    Worker->>Worker: text per page, OCR if the page is an image
    Worker->>DB: pages, succeeded, audit
  end
```

`LLM_PROVIDER` is reserved for a later milestone (`bedrock` in the event sandbox, `gemini` afterwards, `none` today). This process does not call a model.

## Run it

Docker is the path that matches CI and a laptop demo. It starts Postgres, the API, and one worker.

```bash
docker compose up --build
```

The API listens on [http://localhost:8000](http://localhost:8000). Interactive docs are at [http://localhost:8000/docs](http://localhost:8000/docs). Readiness, including the database and the queue depth, is [http://localhost:8000/ready](http://localhost:8000/ready).

Local keys, seeded only because `SEED_DEV_KEYS=true`:

| Role | Key | Can upload |
| --- | --- | --- |
| admin | `dev-admin-key` | yes |
| analyst | `dev-analyst-key` | yes |
| reviewer | `dev-reviewer-key` | no |
| approver | `dev-approver-key` | no |

These keys are for the compose file. `ENV=production` refuses to seed them and refuses the default pepper.

Walk a PDF through the worker:

```bash
python -m issueguard.sample_pdf /tmp/issueguard-sample.pdf

curl -s -X POST http://localhost:8000/v1/deals \
  -H "X-API-Key: dev-analyst-key" \
  -H "Content-Type: application/json" \
  -d '{"name":"Tonbo Imaging India Limited","issuer_name":"Tonbo Imaging India Limited","issue_type":"mainboard","confidentiality":"internal","reference_code":"TONBO-IPO"}'

# Use the id from the response.
curl -s -X POST "http://localhost:8000/v1/deals/DEAL_ID/documents" \
  -H "X-API-Key: dev-analyst-key" \
  -F "file=@/tmp/issueguard-sample.pdf" \
  -F "document_type=rhp" \
  -F "source_owner=Issuer"

# Poll until status is succeeded, then read the pages.
curl -s http://localhost:8000/v1/jobs/JOB_ID -H "X-API-Key: dev-analyst-key"
curl -s http://localhost:8000/v1/documents/DOCUMENT_ID/pages -H "X-API-Key: dev-reviewer-key"
curl -s http://localhost:8000/v1/deals/DEAL_ID/audit-events -H "X-API-Key: dev-approver-key"
```

Uploading `/tmp/issueguard-sample.pdf` a second time returns HTTP 200 with `idempotent_replay: true` and the same job id.

A market snapshot has to say when it was taken:

```bash
curl -s -X POST "http://localhost:8000/v1/deals/DEAL_ID/documents" \
  -H "X-API-Key: dev-analyst-key" \
  -F "file=@/tmp/nse-snapshot.pdf" \
  -F "document_type=exchange_snapshot" \
  -F "source_retrieved_at=2026-10-12T09:30:00+05:30"
```

`document_type` is one of `rhp`, `exchange_snapshot`, `issuer_filing`, `anchor`, `policy`, `public_snapshot`, `exposure_summary`, `template`, `prior_note`, `other`. Templates, prior notes, and `other` are stored and are not evidence. Prior notes are format references, which is what the problem statement says.

If a parse ends in `failed`, upload will not start it again. Retry is explicit, and it is audited:

```bash
curl -s -X POST http://localhost:8000/v1/jobs/JOB_ID/retry -H "X-API-Key: dev-analyst-key"
```

### Without compose

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
docker compose up -d db
alembic upgrade head
# export the variables in .env.example, with SEED_DEV_KEYS=true
python -m issueguard.entrypoint api
python -m issueguard.entrypoint worker
```

Tesseract is optional for text PDFs. Scanned pages need the `tesseract` binary (`apt install tesseract-ocr`). The image installs it. Set `OCR_ENABLED=false` to fail scanned pages immediately instead of calling it.

## Tests

Pytest talks to Postgres. It creates a database named `<your database>_test`, so it does not wipe the compose database.

```bash
docker compose up -d db
pip install -e ".[dev]"
pytest
ruff check .
ruff format --check .
```

GitHub Actions runs the same lint and the same tests against a Postgres 16 service.

## Configuration

See `.env.example`. The important variables:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Postgres URL. `postgres://` is rewritten to the psycopg driver. |
| `STORAGE_BACKEND` | `local` or `s3`. |
| `STORAGE_LOCAL_PATH` | Directory for local blobs. |
| `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_REGION`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | Any S3-compatible store. Leave them unset on local disk. |
| `API_KEY_PEPPER` | HMAC pepper for API-key hashes. Required to change in production. |
| `SEED_DEV_KEYS`, `DEV_API_KEYS` | Local keys. Must be off in production. |
| `JOB_MAX_ATTEMPTS`, `JOB_BACKOFF_SECONDS`, `JOB_VISIBILITY_TIMEOUT_SECONDS` | Retry and crash recovery. |
| `OCR_ENABLED` | Turn the OCR engine off without removing the interface. |
| `LLM_PROVIDER` | `none`, `bedrock`, or `gemini`. Unused in this milestone. |
| `MAX_UPLOAD_BYTES` | Upload cap. Default 100 MB. |

## Where the design is written down

[docs/DECISIONS.md](docs/DECISIONS.md) records each choice and the trade-off in plain language. That file is the interview notes for this milestone.

## What is deliberately not in this PR

Cited field extraction, the deterministic calculation engine, the seven policy checks, exception workflow, Excel and IC-note generation, reviewer corrections, and approval. The tables for those stages are migrated so the next milestone does not have to redesign storage. No code path writes an approval or a policy result.

Patterns for health checks, environment configuration, Docker, and CI come from the same author's FactScope service. The page-citation idea comes from SpecGuard. This repository is new code. FactScope is AGPL, so its source was not copied.
