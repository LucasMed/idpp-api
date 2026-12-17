from __future__ import annotations

from pathlib import Path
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
    storage_root: Path = Path("data/private-documents")
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, gt=0)
    session_cookie_name: str = "idpp_session"
    login_nonce_cookie_name: str = "idpp_login_nonce"
    session_ttl_seconds: int = Field(default=28_800, ge=300, le=86_400)
    cookie_samesite: Literal["lax", "strict"] = "lax"
    device_access_token_ttl_seconds: int = Field(default=900, ge=30, le=3600)
    device_refresh_token_ttl_seconds: int = Field(default=2_592_000, ge=300, le=31_536_000)
    device_login_max_attempts: int = Field(default=5, ge=1, le=100)
    device_login_window_seconds: int = Field(default=900, ge=1, le=86_400)
    invoice_provider: Literal["ollama"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3.5:4b"
    ollama_timeout_seconds: int = Field(default=120, ge=1, le=600)
