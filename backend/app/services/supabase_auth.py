import httpx
from fastapi import HTTPException, status

from app.config import get_settings


async def _auth_request(path: str, payload: dict, access_token: str | None = None) -> dict:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth is not configured",
        )
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/{path}"
    headers = {"apikey": settings.supabase_anon_key, "Content-Type": "application/json"}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Authentication provider is unavailable") from exc

    if response.is_error:
        try:
            provider_error = response.json()
            message = provider_error.get("msg") or provider_error.get("message") or "Authentication request failed"
        except ValueError:
            message = "Authentication request failed"
        # Return the provider's validation message, but never log request credentials.
        raise HTTPException(status_code=response.status_code, detail=message[:300])
    if response.status_code == 204 or not response.content:
        return {}
    return response.json()


async def sign_up(email: str, password: str) -> dict:
    return await _auth_request("signup", {"email": email, "password": password})


async def sign_in(email: str, password: str) -> dict:
    return await _auth_request("token?grant_type=password", {"email": email, "password": password})


async def refresh_session(refresh_token: str) -> dict:
    return await _auth_request("token?grant_type=refresh_token", {"refresh_token": refresh_token})


async def sign_out(access_token: str) -> None:
    await _auth_request("logout", {}, access_token=access_token)
