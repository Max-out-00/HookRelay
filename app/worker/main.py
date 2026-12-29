import asyncio
import logging
import signal
import sys
import httpx
from dotenv import load_dotenv

from app.db import queries
from app.db.connection import pool
from app.worker.delivery import deliver_event
from app.worker.retry import next_run_at, should_give_up

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


async def process_one_event(client: httpx.AsyncClient) -> bool:
    """Claim and process a single event. Returns True if an event was claimed."""
    event = await queries.claim_next_event()
    if not event:
        return False

    event_id = event["id"]
    attempts = event["attempts"]

    endpoint = await queries.get_endpoint(event["endpoint_id"])
    if not endpoint or not endpoint["is_active"]:
        logger.warning(
            "Endpoint %s missing or inactive for event %s; marking dead",
            event["endpoint_id"],
            event_id,
        )
        await queries.mark_dead(event_id)
        return True

    result = await deliver_event(client, endpoint, event)

    await queries.record_attempt(
        event_id=event_id,
        status_code=result.status_code,
        duration_ms=result.duration_ms,
        error=result.error,
    )

    if result.success:
        await queries.mark_delivered(event_id)
        logger.info(
            "Event %s delivered (status=%s, %dms)",
            event_id,
            result.status_code,
            result.duration_ms,
        )
    elif should_give_up(attempts):
        await queries.mark_dead(event_id)
        logger.warning("Event %s marked dead after %d attempts", event_id, attempts)
    else:
        run_at = next_run_at(attempts)
        await queries.schedule_retry(event_id, run_at)
        logger.info("Event %s scheduled for retry at %s", event_id, run_at.isoformat())

    return True


async def run_worker() -> None:
    await pool.open()
    logger.info("Webhook worker started")
    stop_requested = asyncio.Event()
    loop = asyncio.get_running_loop()

    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(stop_signal, stop_requested.set)
        except NotImplementedError:
            pass

    try:
        async with httpx.AsyncClient() as client:
            while not stop_requested.is_set():
                try:
                    claimed = await process_one_event(client)
                    if not claimed:
                        await asyncio.sleep(1)

                except asyncio.CancelledError:
                    logger.info("Worker shutting down...")
                    break
                except Exception:
                    logger.exception("Unexpected error in worker loop; continuing")
                    await asyncio.sleep(1)
    finally:
        await pool.close()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.run(run_worker(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(run_worker())

