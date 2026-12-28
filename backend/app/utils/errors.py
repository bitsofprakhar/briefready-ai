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


# --------------------------------------------------------------------------- Round 3: projects, links, uploads

class OwnerKeyRequiredError(AppError):
    status_code = 401
    code = "owner_key_required"


class OwnerKeyInvalidError(AppError):
    status_code = 401
    code = "invalid_owner_key"


class ProjectNotFoundError(AppError):
    status_code = 404
    code = "project_not_found"


class LinkInvalidError(AppError):
    status_code = 404
    code = "link_invalid"


class LinkExpiredError(AppError):
    status_code = 410
    code = "link_expired"


class LinkRevokedError(AppError):
    status_code = 410
    code = "link_revoked"


class RoundClosedError(AppError):
    status_code = 410
    code = "round_closed"


class QuestionNotInRoundError(AppError):
    status_code = 422
    code = "question_not_in_round"


class AnswerRequiredError(AppError):
    status_code = 422
    code = "answer_required"


class IdempotencyConflictError(AppError):
    status_code = 409
    code = "idempotency_conflict"


class AnswerLockedError(AppError):
    status_code = 409
    code = "answer_locked"


class VersionConflictError(AppError):
    status_code = 409
    code = "version_conflict"


class AnalysisInProgressError(AppError):
    status_code = 409
    code = "analysis_in_progress"


class FileTypeUnsupportedError(AppError):
    status_code = 415
    code = "file_type_unsupported"


class FileTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "payload_too_large"


class TooManyFilesError(AppError):
    status_code = 422
    code = "too_many_files"


class FileCorruptError(AppError):
    status_code = 422
    code = "file_corrupt"


class FileEncryptedError(AppError):
    status_code = 422
    code = "file_encrypted"


class ScannedPdfUnsupportedError(AppError):
    status_code = 422
    code = "scanned_pdf_unsupported"


class ProcessingTimeoutError(AppError):
    status_code = 422
    code = "processing_timeout"
    retryable = True


class OCRUnavailableError(AppError):
    status_code = 422
    code = "ocr_unavailable"


class DatabaseUnavailableError(AppError):
    status_code = 503
    code = "database_unavailable"
    retryable = True
