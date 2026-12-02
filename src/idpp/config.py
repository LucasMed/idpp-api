from __future__ import annotations

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="IDPP_",
        env_file=".env",
        extra="ignore",
    )

    database_url: str
    csrf_secret: SecretStr = Field(min_length=32)
    session_cookie_name: str = "idpp_session"
    login_nonce_cookie_name: str = "idpp_login_nonce"
    session_ttl_seconds: int = Field(default=28_800, ge=300, le=86_400)
    cookie_samesite: Literal["lax", "strict"] = "lax"
