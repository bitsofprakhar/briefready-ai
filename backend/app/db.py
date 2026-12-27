"""Database engine and session helpers (SQLAlchemy 2).

Supports SQLite (local development, tests, and an optional Railway volume fallback) and
PostgreSQL (production when DATABASE_URL points at it). The application never relies on
in-memory state for project correctness: jobs, events, tokens, answers and versions live here.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings


def _ensure_sqlite_dir(url: str) -> None:
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return
    raw = url[len(prefix):]
    if not raw or raw.startswith(":memory:") or raw.startswith("file:"):
        return
    path = Path(raw)
    if path.parent and str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)


def make_engine(settings: Settings) -> Engine:
    url = settings.database_url
    if url.lower().startswith("sqlite"):
        _ensure_sqlite_dir(url)
        connect_args: dict[str, object] = {"check_same_thread": False, "timeout": 30}
        is_memory = url in ("sqlite://", "sqlite:///:memory:") or ":memory:" in url
        kwargs: dict[str, object] = {"connect_args": connect_args, "future": True}
        if is_memory:
            kwargs["poolclass"] = StaticPool
        engine = create_engine(url, **kwargs)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=30000")
                if not is_memory:
                    cursor.execute("PRAGMA journal_mode=WAL")
                    cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()

        return engine

    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5, future=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False, future=True)


def _head_revision() -> str | None:
    """Alembic head revision id (read from the migration scripts; None when unavailable)."""
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        ini = Path(__file__).resolve().parent.parent / "alembic.ini"
        if not ini.is_file():
            return None
        script = ScriptDirectory.from_config(Config(str(ini)))
        heads = script.get_heads()
        return heads[0] if len(heads) == 1 else None
    except Exception:  # noqa: BLE001
        return None


def init_db(engine: Engine) -> None:
    """Create tables if they do not exist (Alembic handles production migrations).

    When tables are created directly (for example a developer who starts the app before running
    `alembic upgrade head`), the schema is stamped with the current head revision so that a later
    `alembic upgrade head` / `alembic check` recognises it as up to date instead of failing with
    "Target database is not up to date" or re-creating existing tables.
    """
    from app import models  # noqa: F401  (register models on Base.metadata)
    from app.models import Base

    had_version_table = _has_table(engine, "alembic_version")
    Base.metadata.create_all(bind=engine)
    if had_version_table:
        return
    head = _head_revision()
    if not head:
        return
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
            existing = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
            if not existing:
                conn.execute(text("INSERT INTO alembic_version (version_num) VALUES (:rev)"), {"rev": head})
    except Exception:  # noqa: BLE001
        # Stamping is best-effort; the schema itself was created successfully.
        pass


def _has_table(engine: Engine, name: str) -> bool:
    from sqlalchemy import inspect

    try:
        return inspect(engine).has_table(name)
    except Exception:  # noqa: BLE001
        return False


def ping_db(engine: Engine) -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001
        return False


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
