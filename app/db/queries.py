import uuid
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db.connection import pool


async def insert_endpoint(url: str, secret: str) -> int:
    async with pool.connection() as conn:
        cur = await conn.execute(
            "INSERT INTO endpoints (url, secret) VALUES (%s, %s) RETURNING id",
            (url, secret),
        )
        row = await cur.fetchone()
        return row[0]


async def get_endpoint(endpoint_id: int) -> dict | None:
    async with pool.connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT id, url, secret, is_active FROM endpoints WHERE id = %s",
                (endpoint_id,),
            )
            return await cur.fetchone()


async def insert_event(endpoint_id: int, event_type: str, payload: dict) -> uuid.UUID:
    event_id = uuid.uuid4()
    async with pool.connection() as conn:
        await conn.execute(
            "INSERT INTO events (id, endpoint_id, event_type, payload) VALUES (%s, %s, %s, %s)",
            (event_id, endpoint_id, event_type, Jsonb(payload)),
        )
    return event_id


async def get_event(event_id: uuid.UUID) -> dict | None:
    async with pool.connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT * FROM events WHERE id = %s", (event_id,))
            return await cur.fetchone()


CLAIM_SQL = """
UPDATE events
SET status = 'in_progress',
    lease_until = now() + interval '30 seconds',
    attempts = attempts + 1
WHERE id = (
    SELECT id FROM events
    WHERE (status = 'pending' AND next_run_at <= now())
       OR (status = 'in_progress' AND lease_until <= now())
    ORDER BY next_run_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
RETURNING id, endpoint_id, event_type, payload, attempts
"""

async def claim_next_event() -> dict | None:
    async with pool.connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(CLAIM_SQL)
            return await cur.fetchone()


async def mark_delivered(event_id: uuid.UUID) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            "UPDATE events SET status = 'delivered', lease_until = NULL WHERE id = %s",
            (event_id,),
        )


async def schedule_retry(event_id: uuid.UUID, next_run_at) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            "UPDATE events SET status = 'pending', next_run_at = %s, lease_until = NULL WHERE id = %s",
            (next_run_at, event_id),
        )


async def mark_dead(event_id: uuid.UUID) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            "UPDATE events SET status = 'dead', lease_until = NULL WHERE id = %s",
            (event_id,),
        )


async def record_attempt(event_id: uuid.UUID, status_code: int | None,
                         duration_ms: int, error: str | None = None) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            "INSERT INTO attempts (event_id, status_code, error, duration_ms) VALUES (%s, %s, %s, %s)",
            (event_id, status_code, error, duration_ms),
        )


async def replay_event(event_id: uuid.UUID) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            "UPDATE events SET status = 'pending', attempts = 0, next_run_at = now(), lease_until = NULL WHERE id = %s AND status = 'dead'",
            (event_id,),
        )