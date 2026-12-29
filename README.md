# HookRelay

A fault-tolerant webhook delivery service built with Python, FastAPI and PostgreSQL.

Applications send HookRelay an event. HookRelay stores it durably, then delivers it as a signed HTTP request to a receiver URL, retrying with backoff when the receiver is down, recovering work from crashed workers, and dead-lettering events that keep failing.

> Status: core delivery pipeline and Docker Compose are implemented. Metrics, load-test measurements and Kubernetes are remaining roadmap work (see [Roadmap](#roadmap)).

## Why this exists

Sending a notification straight from request-handling code loses it if the receiver is down or slow, and blocks the caller while you wait. Services like Stripe and GitHub solve this with a delivery system. HookRelay is a small version of that, built to explore the hard parts: durability, retries, concurrency and crash recovery.

## How it works

```mermaid
sequenceDiagram
    participant S as Sender app
    participant A as HookRelay API
    participant D as PostgreSQL
    participant W as Worker
    participant R as Receiver

    S->>A: POST /events
    A->>D: INSERT event (pending)
    A-->>S: 202 Accepted (event id)
    W->>D: claim due event (SKIP LOCKED, lease 30s)
    W->>R: POST signed webhook
    alt 2xx
        W->>D: mark delivered
    else failure
        W->>D: record attempt, schedule retry or mark dead
    end
```

Event lifecycle:

```
pending -> in_progress -> delivered
              |-> pending   (retry with backoff, or lease expired after a crash)
              |-> dead      (too many failures; can be replayed)
```

## Features

- **Durable acceptance.** An event is written to PostgreSQL before the API replies `202`.
- **At-least-once delivery.** Retries with exponential backoff and jitter. Every request carries a unique `X-Event-Id` so receivers can ignore duplicates.
- **Safe concurrency.** Workers claim jobs with `SELECT ... FOR UPDATE SKIP LOCKED`, so several workers can run without taking the same event.
- **Crash recovery.** Claimed jobs hold a time-limited lease. If a worker dies, the lease expires and another worker picks the job up.
- **Dead-letter and replay.** Events that exhaust their attempts become `dead`, and can be replayed through the API.
- **Signed requests.** Each delivery is signed with HMAC-SHA256 using a per-endpoint secret, so receivers can verify the sender.
- **Attempt history.** Every delivery try is recorded with status code, error and duration.

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| PostgreSQL as the queue | Event data and job state live in one place, so there is nothing to keep in sync and one system to run | Will not scale as far as a dedicated broker such as Kafka |
| Separate worker processes | A slow receiver never blocks the API, and workers scale independently | More moving parts than in-process background tasks |
| At-least-once, not exactly-once | After a timeout or crash the sender cannot know whether the receiver got the message, and resending is safer than losing it | Receivers must handle duplicates |
| Leases instead of long locks | A crashed worker cannot hold a job forever | A very slow delivery could outlive its lease, so the HTTP timeout is kept well below it |
| Raw SQL with psycopg 3 | The claim query and lock behaviour are the interesting part, and an ORM would hide them | More SQL to write and test by hand |
| No Celery or Kafka | Implementing retries and recovery directly is the point of the project | Fewer ready-made features |

A fuller discussion, including failure cases, is in `DESIGN.md`.

## Tech stack

Python 3.11+, FastAPI, Uvicorn, PostgreSQL 16, psycopg 3 (async pool), httpx, Pydantic, pytest, Docker Compose. Planned: Prometheus, Grafana, k6, Kubernetes (kind).

## Project structure

```
app/
  api/       FastAPI routes: endpoints, events, request schemas
  worker/    poll loop, HTTP delivery, retry/backoff rules
  db/        connection pool, schema setup, all SQL queries
  signing.py HMAC signing
receiver/    fake receiver with ok / fail / slow modes, for demos and tests
tests/       pytest tests
load/        k6 load-test scripts (planned)
```

## Getting started
## Run locally on Windows

### Prerequisites

- Python 3.11 or newer
- PostgreSQL running locally

Create a PostgreSQL database named `hookrelay` using pgAdmin or `createdb`.

### Install and configure

Open PowerShell in the project directory and create a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirement.txt
```

Create a `.env` file in the project root and set your PostgreSQL connection
string (replace the username and password with your local PostgreSQL values):

```text
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/hookrelay
```

Initialize the database tables:

```powershell
python -m app.db.schema
```

### Start the services

Run each service in its own PowerShell terminal, from the project directory.
Activate the virtual environment in each terminal with
`.\.venv\Scripts\Activate.ps1`.

**Terminal 1 — API:**

```powershell
python -m uvicorn app.api.main:app --reload --port 8000
```

The interactive API docs are at <http://127.0.0.1:8000/docs>. There is no
homepage at `/`, so a 404 for `http://127.0.0.1:8000/` is expected.

**Terminal 2 — create an endpoint:**

Run this after the API starts. The response includes the endpoint `id` and
generated `secret`. Save both; the secret is shown only when the endpoint is
created.

```powershell
$endpoint = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/endpoints `
  -ContentType "application/json" `
  -Body '{"url":"http://127.0.0.1:9000/hook"}'

$endpoint
```

**Terminal 3 — test receiver:**

Paste the secret returned when creating the endpoint into this terminal. This
secret is for verifying webhook signatures; it is not stored in the `events`
table. If you lose it, create a new endpoint and use its new ID and secret.

```powershell
$env:WEBHOOK_SECRET = "PASTE_THE_ENDPOINT_SECRET_HERE"
python -m uvicorn reciver.main:app --reload --port 9000
```

The receiver folder is currently named `reciver` (one `e` after `r`), so use
`reciver.main` in the command.

**Terminal 4 — worker:**

```powershell
python -m app.worker.main
```

### Send a test event

In Terminal 2, where `$endpoint` was created, run:

```powershell
$body = @{
  endpoint_id = $endpoint.id
  event_type = "demo"
  payload = @{ message = "hello" }
} | ConvertTo-Json -Depth 10

$event = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/events `
  -ContentType "application/json" `
  -Body $body

$event
```

Check the event status and receiver statistics:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/events/$($event.id)"
Invoke-RestMethod "http://127.0.0.1:9000/stats"
```

The event should eventually show `delivered`. The receiver and endpoint must
use the same `WEBHOOK_SECRET`, or signature verification will reject delivery.

### Run tests

With the virtual environment activated:

```powershell
pytest
```
## API reference

| Method | Path | Description |
|---|---|---|
| POST | `/endpoints` | Register a destination URL. Returns id and secret (shown once) |
| GET | `/endpoints/{id}` | Destination details (no secret) |
| POST | `/events` | Accept an event for delivery. `202` with the event id |
| GET | `/events/{id}` | Status, attempt count and next run time |
| POST | `/events/{id}/replay` | Re-queue a `dead` event. `409` if it is not dead |

The outgoing webhook is a JSON POST with two headers: `X-Event-Id` (unique per event, use it to deduplicate) and `X-Signature` (`sha256=<hex>`, the HMAC-SHA256 of the raw request body using the endpoint's secret). Verify the signature against the raw bytes before parsing the body, and compare in constant time.

## Failure behaviour

| Situation | What happens |
|---|---|
| Receiver returns non-2xx or times out | Attempt recorded, retry scheduled with backoff |
| Receiver keeps failing | After the maximum attempts the event becomes `dead` and can be replayed |
| Worker crashes mid-delivery | Lease expires, another worker claims the event. It may be delivered twice, never lost |
| Two workers poll at the same time | `SKIP LOCKED` gives each a different event |
| Database unavailable | API requests fail; no event is accepted that was not stored |

## Testing

```bash
pytest
```

Priority scenarios: crash recovery after a killed worker, retry and backoff behaviour, no event claimed twice under concurrency, dead-letter and replay, and signature verification.

## Results

Fill these in only from real runs.

| Measurement | Value |
|---|---|
| Events sent in test | TBD |
| Events delivered | TBD |
| Duplicates observed at receiver | TBD |
| Throughput with 1 worker | TBD |
| Throughput with 3 workers | TBD |
| p95 delivery latency | TBD |
| Events lost after killing a worker | TBD |

## Roadmap

- [x] Database schema and queries
- [x] Ingestion API, replay, attempt history
- [x] Signing, retry rules, delivery, worker loop
- [x] Test receiver with ok / fail / slow modes
- [ ] Automated failure and concurrency tests
- [x] Docker Compose (API, workers, receiver, database)
- [ ] Prometheus metrics and Grafana dashboard
- [ ] k6 load test with published numbers
- [ ] Demo recording
- [ ] Alembic migrations
- [ ] Kubernetes manifests (kind)

## Limitations

- Delivery is at-least-once; receivers must deduplicate by event ID.
- No ordering guarantees between events.
- PostgreSQL as the queue is suited to moderate throughput; a much higher volume would call for a dedicated broker for ingestion.
- No authentication on the API yet.