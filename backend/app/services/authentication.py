from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from uuid import UUID

import jwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWTError

from app.config import get_settings


@dataclass(frozen=True)
class Principal:
    id: UUID
    email: str | None


@lru_cache(maxsize=4)
def _jwks_client(url: str) -> PyJWKClient:
    return PyJWKClient(url, cache_keys=True, timeout=5)


def verify_access_token(token: str) -> Principal:
    settings = get_settings()
    if not settings.supabase_url:
        raise ValueError("Supabase Auth is not configured")

    try:
        if settings.supabase_jwt_secret:
            claims: dict[str, Any] = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
                issuer=settings.auth_issuer,
            )
        else:
            key = _jwks_client(settings.auth_jwks_url).get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["ES256", "RS256"],
                audience="authenticated",
                issuer=settings.auth_issuer,
            )
        subject = UUID(claims["sub"])
    except (PyJWTError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("Invalid or expired access token") from exc

    email = claims.get("email")
    return Principal(id=subject, email=email if isinstance(email, str) else None)
