import ipaddress
from urllib.parse import urlparse

from pydantic import BaseModel, HttpUrl, field_validator

class EndpointCreate(BaseModel):
    url: HttpUrl

    @field_validator("url")
    @classmethod
    def validate_destination(cls, url: HttpUrl) -> HttpUrl:
        parsed = urlparse(str(url))
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("Destination URL must use http or https")

        host = parsed.hostname
        if not host:
            raise ValueError("Destination URL must include a host")
        if host.lower() == "localhost":
            raise ValueError("Localhost destinations are not allowed")

        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            return url
        if address.is_private or address.is_loopback or address.is_link_local:
            raise ValueError("Private and link-local destinations are not allowed")
        return url

class EventCreate(BaseModel):
    endpoint_id: int
    event_type: str
    payload: dict
