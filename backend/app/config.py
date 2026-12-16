from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_env: str = "development"
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""
    database_url: str = "postgresql+psycopg://firmware:firmware@localhost:5432/firmware"
    redis_url: str = "redis://localhost:6379/0"
    auto_create_schema: bool = False
    max_project_name_length: int = Field(default=120, ge=1, le=120)

    @property
    def auth_issuer(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1" if self.supabase_url else ""

    @property
    def auth_jwks_url(self) -> str:
        return f"{self.auth_issuer}/.well-known/jwks.json" if self.auth_issuer else ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
