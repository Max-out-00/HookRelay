import secrets
from fastapi import APIRouter, HTTPException
from app.api.schemas import EndpointCreate
from app.db import queries

router = APIRouter()

@router.post("/endpoints", status_code=201)
async def create_endpoint(body: EndpointCreate):
    secret = secrets.token_urlsafe(32)
    endpoint_id = await queries.insert_endpoint(str(body.url), secret)
    return {"id": endpoint_id, "url": str(body.url), "secret": secret}

@router.get("/endpoints/{endpoint_id}")
async def read_endpoint(endpoint_id: int):
    endpoint = await queries.get_endpoint(endpoint_id)
    if endpoint is None:
        raise HTTPException(status_code=404, detail="Endpoint not found")
    return {"id": endpoint["id"], "url": endpoint["url"],
            "is_active": endpoint["is_active"]}