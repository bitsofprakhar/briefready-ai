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
    # gemini-2.5-flash is no longer available to new API keys (404 NOT_FOUND), so the built-in
    # default is a current model that new keys can use. Override with GEMINI_MODEL if needed.
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")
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

    # ---- Round 3: persistence, sharing, uploads, semantic verification ----
    # SQLite by default (local dev/tests); set to postgresql+psycopg://... in production.
    database_url: str = Field(default="sqlite:///./data/briefready.db", alias="DATABASE_URL")
    # Public base URL used when building client clarification links (empty = derive from request).
    public_base_url: str = Field(default="", alias="PUBLIC_BASE_URL")
    share_token_default_expiry_days: int = Field(default=7, alias="SHARE_TOKEN_DEFAULT_EXPIRY_DAYS")
    share_token_max_expiry_days: int = Field(default=30, alias="SHARE_TOKEN_MAX_EXPIRY_DAYS")
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, alias="MAX_UPLOAD_BYTES")
    max_files_per_project: int = Field(default=5, alias="MAX_FILES_PER_PROJECT")
    max_sources_total_chars: int = Field(default=40000, alias="MAX_SOURCES_TOTAL_CHARS")
    max_pdf_pages: int = Field(default=100, alias="MAX_PDF_PAGES")
    max_docx_blocks: int = Field(default=2000, alias="MAX_DOCX_BLOCKS")
    max_image_pixels: int = Field(default=25_000_000, alias="MAX_IMAGE_PIXELS")
    processing_timeout_seconds: float = Field(default=20.0, alias="PROCESSING_TIMEOUT_SECONDS")
    ocr_enabled: bool = Field(default=True, alias="OCR_ENABLED")
    semantic_verification_enabled: bool = Field(default=True, alias="SEMANTIC_VERIFICATION_ENABLED")
    semantic_max_checks: int = Field(default=20, alias="SEMANTIC_MAX_CHECKS")
    semantic_timeout_seconds: float = Field(default=30.0, alias="SEMANTIC_TIMEOUT_SECONDS")
    semantic_confidence_threshold: float = Field(default=0.6, alias="SEMANTIC_CONFIDENCE_THRESHOLD")
    event_poll_ms: int = Field(default=500, alias="EVENT_POLL_MS")
    event_retention_days: int = Field(default=7, alias="EVENT_RETENTION_DAYS")
    client_rate_limit_per_minute: int = Field(default=60, alias="CLIENT_RATE_LIMIT_PER_MINUTE")
    client_submit_rate_limit_per_minute: int = Field(default=10, alias="CLIENT_SUBMIT_RATE_LIMIT_PER_MINUTE")
    upload_rate_limit_per_minute: int = Field(default=10, alias="UPLOAD_RATE_LIMIT_PER_MINUTE")
    max_answer_chars: int = Field(default=4000, alias="MAX_ANSWER_CHARS")

    @field_validator("gemini_model")
    @classmethod
    def _strip_model(cls, v: str) -> str:
        return v.strip() or "gemini-3.5-flash-lite"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def fallback_model_list(self) -> list[str]:
        return [m.strip() for m in self.gemini_fallback_models.split(",") if m.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.lower().startswith("sqlite")

    @property
    def is_postgres(self) -> bool:
        return self.database_url.lower().startswith(("postgresql", "postgres"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
