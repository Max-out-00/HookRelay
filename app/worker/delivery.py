import json
import time
from dataclasses import dataclass
import httpx
from app.signing import sign_payload


@dataclass
class DeliveryResult:
    success: bool
    status_code: int | None
    duration_ms: int
    error: str | None = None


async def deliver_event(
    client: httpx.AsyncClient,
    endpoint: dict,
    event: dict,
) -> DeliveryResult:
    """Serialize once, sign, and POST an event payload to the target endpoint."""
    payload = event["payload"]
    if isinstance(payload, str):
        raw_body = payload.encode("utf-8")
    else:
        raw_body = json.dumps(payload).encode("utf-8")

    signature = sign_payload(endpoint["secret"], raw_body)

    headers = {
        "Content-Type": "application/json",
        "X-Event-Id": str(event["id"]),
        "X-Signature": f"sha256={signature}",
    }

    start = time.perf_counter()
    try:
        response = await client.post(
            endpoint["url"],
            content=raw_body,
            headers=headers,
            timeout=10.0,
        )
        duration_ms = int((time.perf_counter() - start) * 1000)

        is_success = 200 <= response.status_code < 300
        error_msg = None if is_success else f"HTTP {response.status_code}: {response.text[:200]}"

        return DeliveryResult(
            success=is_success,
            status_code=response.status_code,
            duration_ms=duration_ms,
            error=error_msg,
        )

    except httpx.TimeoutException:
        duration_ms = int((time.perf_counter() - start) * 1000)
        return DeliveryResult(
            success=False,
            status_code=None,
            duration_ms=duration_ms,
            error="Request timed out after 10s",
        )
    except httpx.RequestError as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        return DeliveryResult(
            success=False,
            status_code=None,
            duration_ms=duration_ms,
            error=f"Connection error: {exc}",
        )
    