from fastapi import APIRouter, HTTPException
from app.db import queries
from app.api.schemas import EventCreate
import uuid

router = APIRouter()

@router.post("/events", status_code=202)
async def insert_in(body: EventCreate):
    endpoint = await queries.get_endpoint(body.endpoint_id)
    
    if endpoint is None or not endpoint["is_active"]:
        raise HTTPException(status_code=404, detail="Endpoint not found or inactive")
    
    event = await queries.insert_event(
        body.endpoint_id, 
        body.event_type, 
        body.payload
    )
    return {"id" : event["id"]}


@router.post("/events/{event_id}/replay")
async def relay_event(event_id: uuid.UUID) -> str:
    event = await queries.get_event(event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    return event["status"]


@router.get("/events/{event_id}")
async def event_detail(event_id: uuid.UUID) -> dict:
    event = await queries.get_event(event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    return {
        "status": event["status"],
        "attempts": event["attempts"],
        "next_run_at": event["next_run_at"],
    }
