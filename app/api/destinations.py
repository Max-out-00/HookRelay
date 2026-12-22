from fastapi import APIRouter, FastAPI
import secrets
from app.api.schemas import EndpointCreate
from app.db import queries

router = APIRouter()


@router.post('/destination')
async def post_data(body : EndpointCreate):
    secret = secrets.token_urlsafe(32)
    dest_id = await queries.insert_endpoint(body.url , secret);
    return {"id" : dest_id , "url" : body.url , "secret" : secret}