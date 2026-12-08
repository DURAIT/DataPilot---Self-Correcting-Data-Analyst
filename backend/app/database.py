"""Async SQLAlchemy session.

PostgreSQL is the database in Docker (`postgresql+asyncpg://...`).
Tests and a laptop quick start can use `sqlite+aiosqlite:///...`.
The tables are the same either way.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings, prepare_database_url
from app.models import Base

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None
_engine_url: str | None = None


def get_engine() -> AsyncEngine:
    global _engine, _sessionmaker, _engine_url
    # Relative sqlite URLs are anchored at the repo root, and the parent
    # folder is created here so the first connection can open the file.
    url = prepare_database_url(get_settings().database_url)
    if _engine is not None and _engine_url == url:
        return _engine
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    _engine = create_async_engine(url, connect_args=connect_args)
    _engine_url = url
    _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def session_factory() -> async_sessionmaker[AsyncSession]:
    get_engine()
    assert _sessionmaker is not None
    return _sessionmaker


async def init_db() -> None:
    engine = get_engine()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


async def dispose_db() -> None:
    global _engine, _sessionmaker, _engine_url
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None
    _engine_url = None
