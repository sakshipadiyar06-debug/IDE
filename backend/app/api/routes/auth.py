from fastapi import APIRouter, Depends

from app.api.dependencies import get_current_principal
from app.schemas.auth import Credentials
from app.services.authentication import Principal
from app.services.supabase_auth import sign_in, sign_up

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/signup")
async def create_account(credentials: Credentials) -> dict:
    """Create a Supabase Auth account; email confirmation follows project settings."""
    return await sign_up(str(credentials.email), credentials.password)


@router.post("/token")
async def create_session(credentials: Credentials) -> dict:
    """Exchange credentials for a Supabase session. Passwords are forwarded, never persisted."""
    return await sign_in(str(credentials.email), credentials.password)


@router.get("/me")
def current_user(principal: Principal = Depends(get_current_principal)) -> dict:
    return {"id": str(principal.id), "email": principal.email}
