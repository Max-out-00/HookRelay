# Failure-scenario runbook

These are local development exercises for checking worker failure behavior.
First follow the setup and start-up steps in [README.md](./README.md). Keep the
API, receiver, and worker running in separate PowerShell terminals. Use only
the local test receiver; these procedures intentionally create failed
deliveries and, in one case, duplicate deliveries.

The examples below assume `$endpoint` is the PowerShell response from creating
an endpoint with URL `http://127.0.0.1:9000/hook`. Keep that PowerShell terminal
open so its `$endpoint` and `$event` variables remain available. The receiver
must have the same `WEBHOOK_SECRET` as the endpoint.

Set the receiver mode with:

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:9000/mode `
  -ContentType "application/json" `
  -Body '{"mode":"ok"}'
```

Send one event with:

```powershell
$body = @{
  endpoint_id = $endpoint.id
  event_type = "failure-test"
  payload = @{ message = "local failure test" }
} | ConvertTo-Json -Depth 10

$event = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/events `
  -ContentType "application/json" `
  -Body $body

$event
```

Inspect its current state at any time:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/events/$($event.id)"
```

## 1. Worker process stops during a delivery

An ordinary bad URL or a receiver returning an error does not currently crash
the worker: delivery errors are recorded and retried, and unexpected
exceptions in the worker loop are logged and caught. This exercise simulates a
worker stopping while it owns an event, then checks lease-based recovery.

1. Put the receiver in slow mode:

   ```powershell
   Invoke-RestMethod -Method Post `
     -Uri http://127.0.0.1:9000/mode `
     -ContentType "application/json" `
     -Body '{"mode":"slow"}'
   ```

2. Send one event using the command above.
3. Wait until the receiver terminal logs `Received event_id=...`, then press
   **Ctrl+C** in the worker terminal while the request is still in progress.
4. The event should remain `in_progress` with its lease set. Restart the
   worker; it should reclaim the event after the 30-second lease expires.
5. Check the event status and receiver `/stats`. The event should eventually
   be delivered. A duplicate may be observed if the receiver accepted the
   first request before the worker stopped.

This tests recovery from a worker stopping mid-delivery; it does not demonstrate
an ordinary bad event crashing the worker.

## 2. Retries for many events arrive close together

The retry code adds random jitter, but jitter reduces synchronized retries; it
does not guarantee that retries will be widely spread out.

1. Set the receiver to fail:

   ```powershell
   Invoke-RestMethod -Method Post `
     -Uri http://127.0.0.1:9000/mode `
     -ContentType "application/json" `
     -Body '{"mode":"fail"}'
   ```

2. Submit several events in quick succession:

   ```powershell
   $events = 1..8 | ForEach-Object {
     $body = @{
       endpoint_id = $endpoint.id
       event_type = "retry-bunching-test"
       payload = @{ sequence = $_ }
     } | ConvertTo-Json -Depth 10

     Invoke-RestMethod -Method Post `
       -Uri http://127.0.0.1:8000/events `
       -ContentType "application/json" `
       -Body $body
   }
   ```

3. The worker will receive HTTP 500 responses and schedule retries. The first
   retry delay is 5-6.25 seconds, with a random value for each event.
4. In pgAdmin's Query Tool, connected to the `hookrelay` database, inspect the
   retry schedule for your endpoint (replace `ENDPOINT_ID` with its numeric
   ID):

   ```sql
   SELECT id, status, attempts, next_run_at
   FROM events
   WHERE endpoint_id = ENDPOINT_ID
     AND event_type = 'retry-bunching-test'
   ORDER BY next_run_at;
   ```

   Rows with nearby `next_run_at` timestamps illustrate retries that can still
   arrive close together despite jitter. Return the receiver to `ok` mode after
   the exercise if you do not want these events to keep retrying.

## 3. Lease expires while a delivery is still running

With the current settings, this should not happen naturally: the event lease
is 30 seconds, the outbound HTTP timeout is 10 seconds, and receiver slow mode
waits 5 seconds. The following test deliberately expires the lease early to
show what happens if a lease is shorter than an in-flight delivery.

1. Start **two worker processes** in separate terminals.
2. Set the receiver to slow mode and submit one event.
3. Wait for the first `Received event_id=...` receiver log. While the request
   is still waiting in slow mode, use pgAdmin's Query Tool to expire that
   event's lease manually (replace `EVENT_UUID` with `$event.id`):

   ```sql
   UPDATE events
   SET lease_until = now() - interval '1 second'
   WHERE id = 'EVENT_UUID'
     AND status = 'in_progress';
   ```

4. The second worker should reclaim the event and send it again before the
   first delivery completes. Check the receiver logs and `/stats` for a
   duplicate.
5. Return the receiver to `ok` mode.

The SQL update is only a local test trigger; it does not change the normal
30-second lease. To simulate a natural expiry instead, temporarily set the
receiver's sleep in `reciver/main.py` above 30 seconds and the HTTP timeout in
`app/worker/delivery.py` above that sleep, then restore both values after the
test. Do not use those temporary settings outside a local test.

## 4. Verify an event reaches `dead`

The worker allows five attempts. A failed fifth attempt should transition the
event to `dead`.

1. Set the receiver to fail using the mode command in scenario 2.
2. Submit one event and save its ID in `$event`.
3. Poll its status:

   ```powershell
   Invoke-RestMethod "http://127.0.0.1:8000/events/$($event.id)"
   ```

   The `attempts` count should increase on each claim. Backoff means the fifth
   failed attempt takes roughly 75-94 seconds from the first attempt to
   schedule; the worker should then report `dead`.
4. If `attempts` reaches 5 but the status is not `dead`, inspect the worker
   terminal for an error while recording the attempt or marking the event
   dead. In pgAdmin, check the event row and its attempt history:

   ```sql
   SELECT id, status, attempts, lease_until
   FROM events
   WHERE id = 'EVENT_UUID';

   SELECT status_code, error, created_at
   FROM attempts
   WHERE event_id = 'EVENT_UUID'
   ORDER BY created_at;
   ```

5. Return the receiver to `ok` mode when finished.