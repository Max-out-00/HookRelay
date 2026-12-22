import asyncio
import os
from contextlib import asynccontextmanager

from psycopg_pool import AsyncConnectionPool


DATABASE = os.getenv("POSTGRES_DB", "pynative_db")
DATABASE_USER = os.getenv("POSTGRES_USER", "postgres")
DATABASE_PASSWORD = os.getenv("POSTGRES_PASSWORD")
DATABASE_HOST = os.getenv("POSTGRES_HOST", "localhost")
DATABASE_PORT = os.getenv("POSTGRES_PORT", "5432")

pool_kwargs = {
    "dbname": DATABASE,
    "user": DATABASE_USER,
    "host": DATABASE_HOST,
    "port": DATABASE_PORT,
}
if DATABASE_PASSWORD:
    pool_kwargs["password"] = DATABASE_PASSWORD

_pool: AsyncConnectionPool | None = None
_init_lock = asyncio.Lock()


async def init_db() -> None:
    global _pool

    async with _init_lock:
        if _pool is not None:
            return

        pool = AsyncConnectionPool(
            kwargs=pool_kwargs,
            min_size=1,
            max_size=5,
            open=False,
        )
        await pool.open(wait=True)

        async with pool.connection() as connection:
            await connection.execute(
                """
                CREATE TABLE IF NOT EXISTS endpoints (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    url TEXT NOT NULL,
                    secret TEXT NOT NULL,
                    is_active BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            await connection.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id UUID PRIMARY KEY,
                    endpoint_id BIGINT NOT NULL REFERENCES endpoints(id),
                    event_type TEXT NOT NULL,
                    payload JSONB NOT NULL,
                    status TEXT NOT NULL,
                    attempts INT NOT NULL DEFAULT 0,
                    next_run_at TIMESTAMP,
                    lease_until TIMESTAMP,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            await connection.execute(
                """
                CREATE TABLE IF NOT EXISTS attempts (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    event_id UUID NOT NULL REFERENCES events(id),
                    status_code INT,
                    error TEXT,
                    duration_ms INT,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

        _pool = pool


@asynccontextmanager
async def get_connection():
    await init_db()

    if _pool is None:
        raise RuntimeError("Database pool has not been initialized")

    async with _pool.connection() as connection:
        yield connection


async def close_db() -> None:
    global _pool

    if _pool is not None:
        await _pool.close()
        _pool = None


