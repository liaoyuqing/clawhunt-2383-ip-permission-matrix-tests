"""SQLAlchemy engine/session wiring (SQLite for tests, PostgreSQL in production)."""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import get_database_url


class Base(DeclarativeBase):
    pass


def build_engine(url: str | None = None):
    url = url or get_database_url()
    kwargs = {}
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    return create_engine(url, connect_args=connect_args, future=True, **kwargs)


_engine = None
_SessionLocal = None


def get_session_factory():
    global _engine, _SessionLocal
    if _SessionLocal is None:
        _engine = build_engine()
        Base.metadata.create_all(_engine)
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, future=True)
    return _SessionLocal


def get_db():
    """FastAPI dependency that yields a session (overridden in tests)."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
