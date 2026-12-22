from contextlib import asynccontextmanager

from fastapi import FastAPI
from app.api.destinations import router as dest_router
from app.api.events import router as event_router 
from app.db.connection import close_db, init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield
    await close_db()


app = FastAPI(lifespan=lifespan)

app.include_router(dest_router)
app.include_router(event_router)
