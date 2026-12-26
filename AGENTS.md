# AGENTS.md

Guidance for AI coding assistants working on HookRelay.

## Project

HookRelay is a fault-tolerant webhook delivery service. Applications send it events over an HTTP API; it stores each event in PostgreSQL, then background workers deliver them as signed HTTP POST requests to registered receiver URLs. Failed deliveries are retried with backoff, abandoned work from crashed workers is recovered, and events that keep failing are dead-lettered and can be replayed.

This is a portfolio project for SWE roles. Reliability and correctness under failure matter more than features.

## Working style (important)

The owner is learning and wants to write the code themselves.

- Explain what to do and why. Do not hand over full finished files unless asked.
- Short snippets to illustrate one idea are fine.
- When reviewing their code, list real bugs first (things that will break), then design mismatches, then style.
- Be direct and concise. Say when something is wrong.

## Stack

- Python 3.11+, FastAPI, Uvicorn
- PostgreSQL, accessed with psycopg 3 (`psycopg[binary,pool]`) using an async connection pool
- httpx for outbound webhook requests
- pytest for tests; Docker Compose for the full stack; k6 for load tests (planned)
- Alembic for migrations (planned; `app/db/schema.py` is a temporary stand-in)

No Celery, Kafka or Redis. Building the queue, retry and recovery logic directly on Postgres is the point of the project.

## Layout

```
app/
  api/        FastAPI app: main.py, endpoints.py, events.py, schemas.py
  worker/     main.py (poll loop), delivery.py (HTTP send), retry.py (backoff rules)
  db/         connection.py (pool), schema.py (temporary), queries.py (all SQL)
  signing.py  HMAC signatures
  config.py
receiver/     fake receiver for demos and tests
tests/
load/         k6 scripts
DESIGN.md     high-level design and decisions
```

Some files are not written yet. Check what exists before assuming.

## Commands

Set the database URL first (no quotes, a single `=`):

```
export DATABASE_URL=postgresql://USER:PASSWORD@localhost:5432/HookRelay
```

```
python -m app.db.schema                   # create tables (one-off)
uvicorn app.api.main:app --reload         # API on :8000, docs at /docs
python -m app.worker.main                 # a worker (when written)
uvicorn receiver.main:app --port 9000     # fake receiver (when written)
pytest                                    # tests
```

## Data model

- `endpoints`: id, url, secret, is_active, created_at
- `events`: id (UUID), endpoint_id, event_type, payload (JSONB), status, attempts, next_run_at, lease_until, created_at
- `attempts`: id, event_id, status_code, error, duration_ms, created_at

Event status is one of `pending`, `in_progress`, `delivered`, `dead`, enforced by a CHECK constraint. Timestamps are `TIMESTAMPTZ`.

## Rules for code in this repo

**Database**
- All SQL lives in `app/db/queries.py`. Routes and workers call functions there and never write SQL.
- Always use `%s` placeholders. Never build SQL with f-strings or string concatenation.
- JSON payloads go in with `Jsonb(...)`.
- Open the pool once at startup (FastAPI `lifespan`, worker main) and close it at shutdown. Query functions only borrow connections.
- Never hold a connection open while making an HTTP call. Borrow, do the database step, release.
- Reads return dicts (`dict_row`) or `None`. Callers handle `None`.

**Delivery semantics**
- Delivery is at-least-once, not exactly-once. Every request carries the event ID (`X-Event-Id`) so receivers can ignore duplicates.
- An event is saved to Postgres before the API replies. The API returns `202 Accepted`.
- Workers claim jobs with a single `UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING ...`. This also reclaims `in_progress` rows whose `lease_until` has passed.
- The HTTP timeout for deliveries must stay well below the lease length (lease is 30s).
- Retry timing is decided in `worker/retry.py`, not in the database layer. After the maximum number of attempts, mark the event `dead`.
- Outbound requests are signed with HMAC-SHA256 using the endpoint's secret.

**API**
- Endpoint secrets are returned only once, when the endpoint is created.
- Validate destination URLs; reject non-HTTP schemes. In production-style config, reject localhost and private IP ranges.
- Event IDs are UUIDs; route parameters use `uuid.UUID`.
- Use accurate status codes: 201 for creating an endpoint, 202 for accepting an event, 404 for missing things, 409 for invalid state changes (for example replaying an event that is not dead).

**Python style**
- Type hints on function signatures.
- `async` all the way in API and worker code; no blocking calls (`requests`, `time.sleep`) inside async functions.
- Keep functions small; one job per function.

## Testing priorities

The tests that matter most are failure scenarios:

1. A worker is killed mid-delivery and the event is still delivered.
2. The receiver is down, then returns; retries back off and eventually succeed.
3. Two workers never claim the same event.
4. An event exceeding the attempt limit becomes `dead`, and replay makes it `pending` again.
5. Signatures verify, and tampered requests are rejected.

## Do not

- Add Celery, Kafka, Redis or an ORM without discussion.
- Commit secrets or real database passwords. Use environment variables and `.env.example`.
- Claim exactly-once delivery in code comments, docs or the README.
- Report throughput or latency numbers that were not measured.