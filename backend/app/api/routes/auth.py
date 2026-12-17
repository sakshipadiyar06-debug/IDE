from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.dependencies import get_current_principal
from app.config import get_settings
from app.schemas.auth import Credentials
from app.services.authentication import Principal
from app.services.supabase_auth import refresh_session as refresh_provider_session
from app.services.supabase_auth import sign_in, sign_out, sign_up

router = APIRouter(prefix="/auth", tags=["authentication"])


ACCESS_COOKIE = "firmware_access"
REFRESH_COOKIE = "firmware_refresh"


def _set_session_cookies(response: Response, session: dict) -> bool:
    access_token = session.get("access_token")
    refresh_token = session.get("refresh_token")
    if not isinstance(access_token, str) or not isinstance(refresh_token, str):
        return False

    settings = get_settings()
    cookie_options = {
        "httponly": True,
        "secure": settings.secure_cookies,
        "samesite": "lax",
        "path": "/",
    }
    try:
        access_max_age = max(60, int(session.get("expires_in", 3600)))
    except (TypeError, ValueError):
        access_max_age = 3600
    response.set_cookie(ACCESS_COOKIE, access_token, max_age=access_max_age, **cookie_options)
    response.set_cookie(REFRESH_COOKIE, refresh_token, max_age=60 * 60 * 24 * 30, **cookie_options)
    return True


def _clear_session_cookies(response: Response) -> None:
    settings = get_settings()
    options = {"path": "/", "secure": settings.secure_cookies, "httponly": True, "samesite": "lax"}
    response.delete_cookie(ACCESS_COOKIE, **options)
    response.delete_cookie(REFRESH_COOKIE, **options)


@router.post("/signup")
async def create_account(credentials: Credentials, response: Response) -> dict:
    """Create a Supabase Auth account; email confirmation follows project settings."""
    result = await sign_up(str(credentials.email), credentials.password)
    session = result.get("session") if isinstance(result.get("session"), dict) else result
    authenticated = _set_session_cookies(response, session)
    user = result.get("user") or session.get("user")
    return {
        "authenticated": authenticated,
        "user": user,
        "message": "Account created. Check your email to confirm it, then sign in." if not authenticated else "Account created.",
    }


@router.post("/token")
async def create_session(credentials: Credentials, response: Response) -> dict:
    """Exchange credentials for a Supabase session. Passwords are forwarded, never persisted."""
    session = await sign_in(str(credentials.email), credentials.password)
    if not _set_session_cookies(response, session):
        raise HTTPException(status_code=502, detail="Authentication provider returned an incomplete session")
    return {"authenticated": True, "user": session.get("user"), "expires_in": session.get("expires_in")}


@router.post("/refresh")
async def refresh_access(request: Request, response: Response) -> dict:
    refresh_token = request.cookies.get(REFRESH_COOKIE)
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired; sign in again")
    try:
        session = await refresh_provider_session(refresh_token)
        if not _set_session_cookies(response, session):
            raise HTTPException(status_code=502, detail="Authentication provider returned an incomplete session")
    except HTTPException:
        _clear_session_cookies(response)
        raise
    return {"authenticated": True, "expires_in": session.get("expires_in")}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response) -> Response:
    access_token = request.cookies.get(ACCESS_COOKIE)
    if access_token:
        try:
            await sign_out(access_token)
        except HTTPException:
            # The local browser session must still be cleared if the provider is unavailable.
            pass
    _clear_session_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me")
def current_user(principal: Principal = Depends(get_current_principal)) -> dict:
    return {"id": str(principal.id), "email": principal.email}
