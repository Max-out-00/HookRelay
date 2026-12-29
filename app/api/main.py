from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.api import endpoints,events
from app.db.connection import pool

@asynccontextmanager
async def lifespan(app: FastAPI):
    await pool.open()
    yield
    await pool.close()

app = FastAPI(title="HookRelay", lifespan=lifespan)
app.include_router(endpoints.router)
app.include_router(events.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}