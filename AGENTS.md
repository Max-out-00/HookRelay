# AGENTS.md

Guidance for AI coding assistants working on HookRelay. Read this fully before changing anything.

## 1. What this project is

HookRelay is a fault-tolerant webhook delivery service. Applications send it events over an HTTP API. It stores each event in PostgreSQL before acknowledging, and background workers deliver the events as signed HTTP POST requests to receiver URLs that were registered earlier. Failed deliveries are retried with backoff, work abandoned by a crashed worker is recovered through leases, and events that keep failing are dead-lettered and can be replayed.

It is a portfolio project aimed at SWE roles. Correct behaviour under failure matters more than features or UI.

Core guarantees, in priority order:

1. An accepted event is never lost.
2. Delivery is at-least-once (never claimed to be exactly-once). Receivers deduplicate using the event ID.
3. Two workers never process the same event at the same time under normal operation.
4. A crashed worker's events are picked up by another worker.

## 2. Working style (important)

The owner is learning and wants to write the code themselves.

- Explain what to do and why. Do not hand over full finished files unless asked.
- Short snippets that illustrate one idea are fine.
- When reviewing code, list real bugs first (things that will break), then mismatches with the design, then style.
- Be direct and concise. Say plainly when something is wrong, including your own earlier advice.
- Do not invent measurements. Performance numbers must come from an actual run.

## 3. Stack

- Python 3.11+, FastAPI, Uvicorn
- PostgreSQL 16, accessed with psycopg 3 (`psycopg[binary,pool]`) using `AsyncConnectionPool`
- httpx (async) for outbound webhook requests
- Pydantic models for request validation
- pytest for tests; Testcontainers for a real Postgres in tests (planned)
- Docker Compose for the full stack (planned); k6 for load tests (planned)
- Prometheus and Grafana for metrics (planned); Kubernetes via kind as a later phase (planned)
- Alembic for migrations (planned; `app/db/schema.py` is a temporary stand-in)

Deliberately NOT used: Celery, Kafka, Redis, RabbitMQ, an ORM. Building the queue, retry and recovery logic directly on Postgres is the point of the project. Do not add any of these without discussion.

## 4. Architecture

```
Sender app --POST /events--> FastAPI --INSERT--> PostgreSQL <--claim/update-- Workers --POST (signed)--> Receiver
```

Event lifecycle:

```
pending --claim--> in_progress --2xx--> delivered
                       |--failure, attempts left--> pending (next_run_at pushed back)
                       |--failure, no attempts left--> dead
                       |--worker crash--> lease expires --> claimed again
dead --POST /events/{id}/replay--> pending
```

Two different things are called "POST" here:

- Inbound: callers POST to this API (`/endpoints`, `/events`).
- Outbound: workers POST the webhook to the registered receiver URL. This is the product.

"Endpoint" means a registered receiver destination (URL + secret), not an API route.

## 5. Repository layout

```
app/
  api/
    main.py        FastAPI app, lifespan opens/closes the pool, includes routers
    endpoints.py   POST /endpoints, GET /endpoints/{id}
    events.py      POST /events, GET /events/{id}, POST /events/{id}/replay
    schemas.py     Pydantic request models (EndpointCreate, EventCreate)
  worker/
    main.py        poll loop: claim, deliver, record, mark result; graceful shutdown
    delivery.py    one async function that sends the signed POST and returns the outcome
    retry.py       pure functions: give-up rule and next-run-time (backoff + jitter)
  db/
    connection.py  the shared async pool, reads DATABASE_URL
    schema.py      temporary table-creation script (replaced by Alembic)
    queries.py     ALL SQL lives here
  signing.py       HMAC-SHA256 signing
receiver/
  main.py          fake receiver for demos/tests (modes: ok, fail, slow)
tests/             pytest tests
load/              k6 scripts (planned)
DESIGN.md          design decisions and failure analysis
README.md
AGENTS.md
```

Some files or folders may not exist yet. Check the repo before assuming.

## 6. Data model

- `endpoints`: `id` (bigint identity), `url`, `secret`, `is_active`, `created_at`
- `events`: `id` (UUID), `endpoint_id` (FK), `event_type`, `payload` (JSONB), `status`, `attempts`, `next_run_at`, `lease_until`, `created_at`
- `attempts`: `id`, `event_id` (FK), `status_code`, `error`, `duration_ms`, `created_at`

`events.status` is one of `pending`, `in_progress`, `delivered`, `dead` (CHECK constraint). All timestamps are `TIMESTAMPTZ`. The index `idx_events_claim` on `(status, next_run_at)` supports the claim query; do not drop it.

## 7. HTTP interfaces

API (port 8000):

- `POST /endpoints` body `{"url": "..."}` returns `201` with `id`, `url`, `secret`. The secret is shown only here.
- `GET /endpoints/{id}` returns id, url, is_active (never the secret).
- `POST /events` body `{"endpoint_id", "event_type", "payload"}` returns `202` with `{"id": <uuid>}`. 404 if the endpoint is missing or inactive.
- `GET /events/{id}` returns status, attempts, next_run_at. 404 if missing.
- `POST /events/{id}/replay` returns `"pending"`. 404 if missing, 409 unless the event is `dead`.

Outbound webhook request (worker to receiver):

- Method POST, JSON body (serialized once; the same bytes are signed and sent)
- Headers: `X-Event-Id: <uuid>`, `X-Signature: sha256=<hex hmac of the raw body>`
- Success is any 2xx. Everything else, including timeouts and connection errors, is a failure.

Test receiver (port 9000):

- `POST /hook` verifies the signature against `WEBHOOK_SECRET`, tracks seen event IDs
- `POST /mode` body `{"mode": "ok" | "fail" | "slow"}`
- `GET /stats` returns mode, `unique_events`, `duplicate_count`

## 8. Commands

Set the database URL first (single `=`, no quotes; the same URL is used by the API, the worker, and the schema script):

```
# macOS/Linux
export DATABASE_URL=postgresql://USER:PASSWORD@localhost:5432/HookRelay
# PowerShell
$env:DATABASE_URL = "postgresql://USER:PASSWORD@localhost:5432/HookRelay"
```

```
python -m app.db.schema                          # create tables (once)
uvicorn app.api.main:app --reload                # API on :8000, docs at /docs
python -m app.worker.main                        # a worker (run several to scale)
uvicorn receiver.main:app --port 9000            # test receiver (set WEBHOOK_SECRET first)
pytest                                           # tests
```

The receiver's `WEBHOOK_SECRET` must equal the secret returned when the endpoint was registered. A mismatch shows up as 401s and endless retries.

## 9. Rules for code in this repo

Database
- All SQL lives in `app/db/queries.py`. Routes and workers call functions there and never write SQL.
- Always use `%s` placeholders. Never build SQL with f-strings or concatenation.
- Wrap JSON payloads with `Jsonb(...)` on insert.
- Open the pool once at startup and close it at shutdown. Query functions only borrow connections.
- Never hold a connection while making an HTTP call. Borrow, do the database step, release.
- Read functions return dicts (`dict_row`) or `None`. Callers must handle `None`.
- Job claiming is one statement: `UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING ...`. It also reclaims `in_progress` rows whose `lease_until` has passed. Do not split it into a SELECT followed by an UPDATE.
- Every state-finishing query (delivered, retry, dead) clears `lease_until`.

Delivery
- Save to Postgres before replying `202`.
- Serialize the payload once; sign and send exactly those bytes.
- HTTP timeout must stay well below the lease length (lease 30s, request timeout 10s).
- Backoff timing and the give-up rule live in `worker/retry.py`, not in the database layer. Add jitter so failures do not retry in lockstep.
- A bad event must not crash a worker: catch errors per iteration and log them.
- On SIGTERM a worker finishes its current event, then exits.
- If an endpoint is deleted or deactivated after an event was queued, the worker must still resolve the event (retry or dead), never leave it `in_progress`.

API
- Return the right status codes: 201 create endpoint, 202 accept event, 404 missing, 409 invalid state change.
- Route parameters for event IDs use `uuid.UUID`.
- Validate destination URLs: HTTP(S) only. Production-style config should reject localhost and private IP ranges (SSRF protection).
- Never return an endpoint's secret after creation.

Python
- Type hints on function signatures.
- `async` throughout API and worker code. No blocking calls (`requests`, `time.sleep`) inside async functions.
- Small functions with one job; descriptive names.

## 10. Testing priorities

1. A worker is killed mid-delivery and the event is still delivered after the lease expires.
2. The receiver is down, then recovers; retries back off and the event is delivered.
3. Concurrent claimers never claim the same event.
4. An event exceeding the attempt limit becomes `dead`; replay makes it `pending`; replaying a non-dead event gives 409.
5. Signatures verify; tampered bodies are rejected.
6. Pure functions (`retry.py`, `signing.py`) have fast unit tests with no database.

## 11. Common pitfalls (already seen in this project)

- Empty `DATABASE_URL`, stray quotes, or a leading `=` in the value breaks the pool with "invalid connection option".
- `insert_event` returns a UUID, not a row.
- `(id)` is not a tuple; parameters need `(id,)`.
- Checking replay state after calling `replay_event` lets non-dead events through. Check before.
- In the receiver, record an event ID as seen only after accepting it, otherwise retries of failed events count as duplicates.
- Signature mismatches are usually caused by signing a different serialization than the one sent.

## 12. Roadmap and status

Done: database schema and queries, API (endpoints, events, replay), signing, retry rules, delivery, worker loop, test receiver, happy-path delivery verified.

Next, in order: failure-case verification, automated tests, Docker Compose (API, worker, receiver, db; scale workers with `--scale`), Prometheus metrics (delivery outcomes, delivery duration, queue depth) with a Grafana dashboard, k6 load test with measured numbers, README demo, then Kubernetes (kind) as an optional phase two.

## 13. Do not

- Add Celery, Kafka, Redis or an ORM without discussion.
- Commit secrets, real passwords or `.env` files. Use environment variables and `.env.example`.
- Claim exactly-once delivery in code, comments or docs.
- Report throughput, latency or reliability numbers that were not measured.
- Rewrite working modules wholesale when a targeted fix will do.