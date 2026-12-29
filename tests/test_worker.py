import hashlib
import hmac
import json
from datetime import datetime, timezone
import httpx
import pytest
from pydantic import ValidationError

from app.signing import sign_payload
from app.worker.delivery import deliver_event
from app.worker.retry import next_run_at, should_give_up
from app.api.schemas import EndpointCreate


# --- 1. Test app/signing.py ---
def test_sign_payload_matches_standard_hmac():
    secret = "my-secret-key"
    body = b'{"event":"order.paid","amount":500}'

    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    assert sign_payload(secret, body) == expected


def test_sign_payload_changes_if_serialization_changes():
    secret = "my-secret-key"
    body_compact = b'{"a":1,"b":2}'
    body_spaced = b'{"a": 1, "b": 2}'

    assert sign_payload(secret, body_compact) != sign_payload(secret, body_spaced)


@pytest.mark.parametrize("url", [
    "http://localhost/hook",
    "http://127.0.0.1/hook",
    "http://10.0.0.1/hook",
    "http://169.254.169.254/hook",
])
def test_destination_rejects_local_and_private_urls(url):
    with pytest.raises(ValidationError):
        EndpointCreate(url=url)


# --- 2. Test app/worker/retry.py ---
def test_should_give_up():
    assert should_give_up(1) is False
    assert should_give_up(4) is False
    assert should_give_up(5) is True
    assert should_give_up(6) is True


def test_next_run_at_increases_with_attempts():
    now = datetime.now(timezone.utc)
    t1 = next_run_at(1, base_delay=5)
    t3 = next_run_at(3, base_delay=5)

    # Attempt 1 delay is ~5-6.25s; Attempt 3 delay is ~20-25s
    assert (t1 - now).total_seconds() >= 5.0
    assert (t3 - now).total_seconds() >= 20.0


# --- 3. Test app/worker/delivery.py ---
@pytest.mark.asyncio
async def test_deliver_event_success_and_headers():
    captured_request = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_request["body"] = request.content
        captured_request["headers"] = dict(request.headers)
        return httpx.Response(200, text="OK")

    transport = httpx.MockTransport(handler)
    endpoint = {"url": "https://example.com", "secret": "test-secret"}
    event = {"id": "evt-123", "payload": {"hello": "world"}}

    async with httpx.AsyncClient(transport=transport) as client:
        result = await deliver_event(client, endpoint, event)

    assert result.success is True
    assert result.status_code == 200
    assert result.error is None
    assert captured_request["headers"]["x-event-id"] == "evt-123"

    # Verify the signature matches the exact bytes sent
    expected_sig = sign_payload("test-secret", captured_request["body"])
    assert captured_request["headers"]["x-signature"] == f"sha256={expected_sig}"


@pytest.mark.asyncio
async def test_deliver_event_handles_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Simulated timeout")

    transport = httpx.MockTransport(handler)
    endpoint = {"url": "https://example.com", "secret": "test-secret"}
    event = {"id": "evt-456", "payload": {"hello": "world"}}

    async with httpx.AsyncClient(transport=transport) as client:
        result = await deliver_event(client, endpoint, event)

    assert result.success is False
    assert result.status_code is None
    assert "timed out" in result.error.lower()
