import hashlib
import hmac


def sign_payload(secret: str | bytes, body: bytes) -> str:
    """Return the HMAC-SHA256 hex digest for the given secret and raw body bytes."""
    if isinstance(secret, str):
        secret = secret.encode("utf-8")

    return hmac.new(secret, body, hashlib.sha256).hexdigest()
