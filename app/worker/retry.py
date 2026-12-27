import random
from datetime import datetime, timedelta, timezone

MAX_ATTEMPTS = 5
BASE_DELAY_SECONDS = 5


def should_give_up(attempts: int, max_attempts: int = MAX_ATTEMPTS) -> bool:
    """Return True when the event has reached the maximum number of attempts."""
    return attempts >= max_attempts


def next_run_at(attempts: int, base_delay: int = BASE_DELAY_SECONDS) -> datetime:
    """Compute the next retry timestamp with exponential backoff and random jitter."""
    delay = base_delay * (2 ** max(0, attempts - 1))
    jitter = random.uniform(0, delay * 0.25)
    return datetime.now(timezone.utc) + timedelta(seconds=delay + jitter)
