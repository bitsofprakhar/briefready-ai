"""Application configuration loaded from environment variables.

Secrets (GEMINI_API_KEY) are read on the backend only and are never sent to the client.
"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    # Optional comma-separated fallback models tried when the primary model is unavailable after retries.
    gemini_fallback_models: str = Field(default="", alias="GEMINI_FALLBACK_MODELS")
    max_input_chars: int = Field(default=12000, alias="MAX_INPUT_CHARS")
    min_input_chars: int = Field(default=20, alias="MIN_INPUT_CHARS")
    gemini_timeout_seconds: float = Field(default=45.0, alias="GEMINI_TIMEOUT_SECONDS")
    gemini_max_retries: int = Field(default=2, alias="GEMINI_MAX_RETRIES")
    # 0 disables model "thinking" (fastest, full output budget for JSON). Set to -1 for automatic
    # or a positive token budget (e.g. 1024) for stronger quote accuracy on harder requests.
    gemini_thinking_budget: int = Field(default=0, alias="GEMINI_THINKING_BUDGET")
    cors_origins: str = Field(default="", alias="CORS_ORIGINS")
    rate_limit_per_minute: int = Field(default=10, alias="RATE_LIMIT_PER_MINUTE")
    app_env: str = Field(default="development", alias="APP_ENV")
    # Optional: directory containing the built React bundle (index.html + assets).
    # Set in the single-service (Railway) image so FastAPI serves the SPA and the API
    # on the same origin. Empty in local development and in the Caddy compose stack.
    frontend_dist_dir: str = Field(default="", alias="FRONTEND_DIST_DIR")

    @field_validator("gemini_model")
    @classmethod
    def _strip_model(cls, v: str) -> str:
        return v.strip() or "gemini-2.5-flash"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def fallback_model_list(self) -> list[str]:
        return [m.strip() for m in self.gemini_fallback_models.split(",") if m.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
