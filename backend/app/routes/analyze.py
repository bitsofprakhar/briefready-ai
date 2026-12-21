"""Analysis endpoint: POST /api/analyze

Returns the full AnalysisResponse as JSON. When the client sends
`Accept: application/x-ndjson`, the same pipeline is streamed as newline-delimited
JSON events: {"type": "stage", ...StageReport} emitted ONLY after each backend stage
truly completes, followed by {"type": "result", "data": AnalysisResponse} or
{"type": "error", "error": ErrorDetail}.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.schemas.analysis import AnalysisResponse, AnalyzeRequest, ErrorDetail, StageReport
from app.services.pipeline import run_analysis
from app.utils.errors import AppError
from app.utils.logging import log_event

router = APIRouter(tags=["analysis"])


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def _error_response(exc: AppError, request_id: str | None = None) -> JSONResponse:
    detail = ErrorDetail(code=exc.code, message=exc.message, retryable=exc.retryable, details=exc.details)
    headers: dict[str, str] = {}
    retry_after = exc.details.get("retry_after")
    if isinstance(retry_after, int):
        headers["Retry-After"] = str(retry_after)
    if request_id:
        headers["X-Request-Id"] = request_id
    return JSONResponse(status_code=exc.status_code, content={"error": detail.model_dump()}, headers=headers)


def _wants_stream(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    return "application/x-ndjson" in accept


@router.post("/analyze", response_model=AnalysisResponse)
async def analyze(payload: AnalyzeRequest, request: Request):  # type: ignore[no-untyped-def]
    settings = request.app.state.settings
    limiter = request.app.state.rate_limiter
    extractor = request.app.state.extractor

    allowed, retry_after = limiter.check(_client_key(request))
    if not allowed:
        from app.utils.errors import RateLimitedError

        log_event("rate_limited")
        return _error_response(RateLimitedError(
            "Too many analyses from your connection. Please wait a moment and try again.",
            details={"retry_after": retry_after},
        ))

    if _wants_stream(request):
        return StreamingResponse(
            _stream_analysis(payload.text, settings, extractor),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    try:
        result = await run_analysis(payload.text, settings, extractor)
        return JSONResponse(
            content=result.model_dump(mode="json"),
            headers={"Cache-Control": "no-store", "X-Request-Id": result.request_id},
        )
    except AppError as exc:
        log_event("analysis_failed", code=exc.code, status=exc.status_code)
        return _error_response(exc)
    except Exception:  # noqa: BLE001
        log_event("analysis_unexpected_error")
        err = AppError("An unexpected error occurred while analysing the request. Please retry.")
        return _error_response(err)


async def _stream_analysis(text: str, settings, extractor) -> AsyncIterator[str]:  # type: ignore[no-untyped-def]
    import asyncio

    queue: asyncio.Queue = asyncio.Queue()

    def on_stage(report: StageReport) -> None:
        # run_analysis executes on the event loop; enqueue directly so stage events
        # are strictly ordered before the final result.
        queue.put_nowait(report)

    async def runner() -> None:
        try:
            result = await run_analysis(text, settings, extractor, on_stage=on_stage)
            queue.put_nowait(("result", result))
        except AppError as exc:
            log_event("analysis_failed", code=exc.code, status=exc.status_code, streamed=True)
            queue.put_nowait(("error", exc))
        except Exception:  # noqa: BLE001
            log_event("analysis_unexpected_error")
            queue.put_nowait(("error", AppError("An unexpected error occurred while analysing the request. Please retry.")))
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(runner())
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            if isinstance(item, StageReport):
                yield json.dumps({"type": "stage", "stage": item.model_dump(mode="json")}) + "\n"
            else:
                kind, payload = item  # type: ignore[misc]
                if kind == "result":
                    yield json.dumps({"type": "result", "data": payload.model_dump(mode="json")}) + "\n"
                else:
                    exc: AppError = payload
                    detail = ErrorDetail(code=exc.code, message=exc.message, retryable=exc.retryable, details=exc.details)
                    yield json.dumps({"type": "error", "error": detail.model_dump()}) + "\n"
    finally:
        if not task.done():
            task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
