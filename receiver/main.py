import asyncio
import hashlib
import hmac
import json
import logging
import os
from typing import Literal

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("receiver")

SECRET = os.environ.get("WEBHOOK_SECRET", "dev-secret").encode("utf-8")

app = FastAPI(title="HookRelay Test Receiver")
seen_event_ids: set[str] = set()
duplicate_count = 0
current_mode: Literal["ok", "fail", "slow"] = "ok"


class ModeRequest(BaseModel):
    mode: Literal["ok", "fail", "slow"]


def verify_signature(secret: bytes, raw_body: bytes, signature_header: str) -> bool:
    expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
    received = signature_header.removeprefix("sha256=").strip()
    return hmac.compare_digest(expected, received)


@app.post("/mode")
async def set_mode(payload: ModeRequest):
    global current_mode
    current_mode = payload.mode
    logger.info("Receiver mode switched to: %s", current_mode)
    return {"mode": current_mode}


@app.get("/stats")
async def get_stats():
    return {
        "mode": current_mode,
        "unique_events": len(seen_event_ids),
        "duplicate_count": duplicate_count,
    }


@app.post("/hook")
async def receive_hook(request: Request):
    global duplicate_count
    raw_body = await request.body()
    signature_header = (
        request.headers.get("X-Webhook-Signature")
        or request.headers.get("X-Signature")
        or ""
    )

    try:
        data = json.loads(raw_body) if raw_body else {}
    except json.JSONDecodeError:
        data = {}

    event_id = request.headers.get("X-Event-Id") or str(data.get("event_id") or data.get("id") or "unknown")
    logger.info("Received event_id=%s | signature=%s", event_id, signature_header)

    if not signature_header or not verify_signature(SECRET, raw_body, signature_header):
        logger.warning("Invalid signature for event_id=%s", event_id)
        raise HTTPException(status_code=401, detail="Invalid signature")

    if current_mode == "fail":
        return Response(content="Simulated server error", status_code=500)
    if current_mode == "slow":
        await asyncio.sleep(5)

    is_duplicate = event_id in seen_event_ids
    if is_duplicate:
        duplicate_count += 1
    else:
        seen_event_ids.add(event_id)

    return {"status": "received", "event_id": event_id, "duplicate": is_duplicate}


if __name__ == "__main__":
    uvicorn.run("receiver.main:app", host="0.0.0.0", port=9000, reload=True)
