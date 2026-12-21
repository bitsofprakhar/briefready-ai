"""Custom application errors mapped to structured HTTP responses."""
from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code = 500
    code = "internal_error"
    retryable = False

    def __init__(self, message: str, *, details: dict[str, Any] | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if status_code is not None:
            self.status_code = status_code


class InputValidationError(AppError):
    status_code = 422
    code = "invalid_input"


class InputTooLargeError(AppError):
    status_code = 413
    code = "input_too_large"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"
    retryable = True


class AINotConfiguredError(AppError):
    status_code = 503
    code = "ai_not_configured"


class AIExtractionError(AppError):
    status_code = 502
    code = "ai_extraction_failed"
    retryable = True


class AIRateLimitError(AppError):
    status_code = 429
    code = "ai_rate_limited"
    retryable = True


class AITimeoutError(AppError):
    status_code = 504
    code = "ai_timeout"
    retryable = True


class AIUnavailableError(AppError):
    status_code = 503
    code = "ai_unavailable"
    retryable = True


class AIInvalidResponseError(AppError):
    status_code = 502
    code = "ai_invalid_response"
    retryable = True
