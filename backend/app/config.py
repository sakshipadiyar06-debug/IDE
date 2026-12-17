from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_env: str = "development"
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""
    frontend_origin: str = "http://localhost:5173"
    database_url: str = "postgresql+psycopg://firmware:firmware@localhost:5432/firmware"
    redis_url: str = "redis://localhost:6379/0"
    storage_backend: str = "local"
    storage_root: str = "./.storage"
    supabase_storage_bucket: str = "project-files"
    supabase_service_role_key: str = ""
    auto_create_schema: bool = False
    max_project_name_length: int = Field(default=120, ge=1, le=120)
    max_project_file_bytes: int = Field(default=1_048_576, ge=1, le=10_485_760)
    max_project_files: int = Field(default=2000, ge=1, le=10000)

    @property
    def auth_issuer(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1" if self.supabase_url else ""

    @property
    def auth_jwks_url(self) -> str:
        return f"{self.auth_issuer}/.well-known/jwks.json" if self.auth_issuer else ""

    @property
    def secure_cookies(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
