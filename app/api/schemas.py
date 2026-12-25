from pydantic import BaseModel, HttpUrl

class EndpointCreate(BaseModel):
    url: HttpUrl


class EventCreate(BaseModel):
    endpoint_id: int
    event_type: str
    payload: dict
