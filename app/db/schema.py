import asyncio
from app.db.connection import pool
import sys


SCHEMA = """
CREATE TABLE IF NOT EXISTS endpoints (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    url TEXT NOT NULL,
    secret TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS events (
    id UUID PRIMARY KEY,
    endpoint_id BIGINT NOT NULL REFERENCES endpoints(id),
    event_type TEXT NOT NULL,
    payload JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'in_progress', 'delivered', 'dead')),
    attempts INT NOT NULL DEFAULT 0,
    next_run_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    lease_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS attempts (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id UUID NOT NULL REFERENCES events(id),
    status_code INT,
    error TEXT,
    duration_ms INT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_events_claim ON events (status, next_run_at);
CREATE INDEX IF NOT EXISTS idx_attempts_event ON attempts (event_id);
"""

async def init_db():
    await pool.open()
    async with pool.connection() as conn:
        await conn.execute(SCHEMA)
    await pool.close()

# if __name__ == "__main__":
#     asyncio.run(init_db())


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.run(init_db(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(init_db())