"""FastAPI dependencies: database session, freelancer owner authentication, client rate limits."""
from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.models import Project
from app.services.project_service import get_owned_project
from app.utils.errors import OwnerKeyInvalidError, OwnerKeyRequiredError, RateLimitedError


def get_db(request: Request) -> Iterator[Session]:
    factory = request.app.state.session_factory
    db: Session = factory()
    try:
        yield db
    finally:
        db.close()


def _bearer(authorization: str | None) -> str:
    if not authorization:
        raise OwnerKeyRequiredError("A project owner key is required. Create a project or recover it with your recovery code.")
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise OwnerKeyInvalidError("The owner key format is invalid.")
    return parts[1].strip()


def require_owner_key(authorization: str | None = Header(default=None)) -> str:
    return _bearer(authorization)


def get_project(
    project_id: str,
    owner_key: str = Depends(require_owner_key),
    db: Session = Depends(get_db),
) -> Project:
    return get_owned_project(db, project_id, owner_key)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def enforce_rate_limit(request: Request, bucket: str, limit: int) -> None:
    limiter = getattr(request.app.state, "client_rate_limiter", None)
    if limiter is None:
        return
    allowed, retry_after = limiter.check(f"{bucket}:{client_ip(request)}", limit=limit)
    if not allowed:
        raise RateLimitedError(
            "Too many requests from your connection. Please wait a moment and try again.",
            details={"retry_after": retry_after},
        )
