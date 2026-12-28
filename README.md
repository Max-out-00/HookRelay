# HookRelay

HookRelay accepts events from an application and delivers them as signed HTTP
requests to other servers. It stores each event before sending, retries failed
deliveries, and recovers work from crashed workers. It is built with Python,
FastAPI, and PostgreSQL.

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