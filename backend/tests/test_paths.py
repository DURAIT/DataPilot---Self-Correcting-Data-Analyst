"""Relative paths in .env follow the repo root, not the shell's cwd."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import (
    REPO_ROOT,
    anchored_path,
    get_settings,
    prepare_database_url,
    resolve_database_url,
)

RELATIVE_SQLITE = "sqlite+aiosqlite:///./backend/datapilot.db"


def test_relative_sqlite_url_is_the_same_from_either_directory(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "backend").mkdir(parents=True)
    monkeypatch.chdir(root)
    from_root = resolve_database_url(RELATIVE_SQLITE, root=root)
    monkeypatch.chdir(root / "backend")
    from_backend = resolve_database_url(RELATIVE_SQLITE, root=root)
    assert from_root == from_backend
    database = Path(make_url(from_backend).database)
    assert database == (root / "backend" / "datapilot.db").resolve()
    # The broken reading of the same URL from backend/ would be this path.
    assert database != (root / "backend" / "backend" / "datapilot.db").resolve()


def test_absolute_sqlite_postgres_and_memory_urls_stay_put():
    absolute = "sqlite+aiosqlite:////tmp/keep-me.db"
    assert resolve_database_url(absolute) == absolute
    windows = "sqlite+aiosqlite:///C:/Users/titu/datapilot.db"
    assert resolve_database_url(windows) == windows
    memory = "sqlite+aiosqlite:///:memory:"
    assert resolve_database_url(memory) == memory
    postgres = "postgresql+asyncpg://datapilot:datapilot@postgres:5432/datapilot"
    assert resolve_database_url(postgres) == postgres


def test_prepare_creates_the_parent_directory(tmp_path):
    resolved = prepare_database_url("sqlite+aiosqlite:///./nested/dir/app.db", root=tmp_path)
    assert (tmp_path / "nested" / "dir").is_dir()
    assert Path(make_url(resolved).database) == (tmp_path / "nested" / "dir" / "app.db").resolve()
    assert not (tmp_path / "nested" / "dir" / "app.db").exists()


@pytest.mark.asyncio
async def test_resolved_sqlite_opens_when_cwd_is_backend(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "backend").mkdir(parents=True)
    monkeypatch.chdir(root / "backend")
    url = prepare_database_url(RELATIVE_SQLITE, root=root)
    engine = create_async_engine(url, connect_args={"check_same_thread": False})
    async with engine.begin() as connection:
        await connection.exec_driver_sql("create table if not exists paths_ok (id integer)")
    await engine.dispose()
    assert (root / "backend" / "datapilot.db").is_file()
    assert not (root / "backend" / "backend").exists()


def test_sandbox_and_data_dir_ignore_cwd(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "backend").mkdir(parents=True)
    monkeypatch.chdir(root / "backend")
    sandbox = anchored_path("./sandbox/runs", root=root)
    data = anchored_path(".\\backend\\data", root=root)
    monkeypatch.chdir(root)
    assert anchored_path("./sandbox/runs", root=root) == sandbox == (root / "sandbox" / "runs").resolve()
    assert anchored_path("./backend/data", root=root) == data == (root / "backend" / "data").resolve()


def test_settings_from_the_env_example_do_not_follow_cwd(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", RELATIVE_SQLITE)
    monkeypatch.setenv("SANDBOX_ROOT", "./sandbox/runs")
    monkeypatch.setenv("DATA_DIR", "./backend/data")
    monkeypatch.chdir(REPO_ROOT)
    from_root = get_settings()
    monkeypatch.chdir(REPO_ROOT / "backend")
    from_backend = get_settings()
    assert from_root.sandbox_path == from_backend.sandbox_path == (REPO_ROOT / "sandbox" / "runs").resolve()
    assert from_root.data_path == from_backend.data_path == (REPO_ROOT / "backend" / "data").resolve()
    assert from_root.resolved_database_url == from_backend.resolved_database_url
    database = Path(make_url(from_backend.resolved_database_url).database)
    assert database == (REPO_ROOT / "backend" / "datapilot.db").resolve()
