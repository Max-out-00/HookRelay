from fastapi import FastAPI
from app.api.destinations import router as dest_router
from app.api.events import router as event_router 

app = FastAPI()

app.include_router(dest_router)
app.include_router(event_router)
