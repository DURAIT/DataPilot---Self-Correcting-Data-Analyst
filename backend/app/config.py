"""Runtime settings.

Values come from environment variables or a `.env` file in the repo root.
Docker Compose points DATABASE_URL at PostgreSQL. A laptop without
Postgres can use the SQLite default and still run demo mode.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine.url import make_url


def find_repo_root() -> Path:
    """Walk up from this file until we see docker-compose.yml.

    Inside the backend image that file is not copied, so we fall back to
    the backend directory's parent when it exists, else the working directory.
    """

    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "docker-compose.yml").exists():
            return candidate
    if len(here.parents) >= 3:
        return here.parents[2]
    return Path.cwd()


REPO_ROOT = find_repo_root()


class Settings(BaseSettings):
    """One place for every knob the app reads.

    Field names are lowercase. Environment variables are the same words
    in uppercase, which is the usual pydantic-settings rule:
    `database_url` reads `DATABASE_URL`.
    """

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = f"sqlite+aiosqlite:///{(REPO_ROOT / 'backend' / 'datapilot.db').as_posix()}"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    sandbox_mode: str = "local"  # local | docker
    sandbox_root: str = str(REPO_ROOT / "sandbox" / "runs")
    enable_rag: bool = False
    demo_message_delay_ms: int = 550
    max_messages: int = 12
    cors_origins: str = "http://localhost:5173,http://localhost:8080,http://127.0.0.1:5173"
    data_dir: str = str(REPO_ROOT / "backend" / "data")
    code_timeout_seconds: int = 45

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def sandbox_path(self) -> Path:
        return anchored_path(self.sandbox_root)

    @property
    def data_path(self) -> Path:
        return anchored_path(self.data_dir)

    @property
    def resolved_database_url(self) -> str:
        """SQLite file URL with a relative path rewritten under the repo root."""

        return resolve_database_url(self.database_url)

    @property
    def sample_csv(self) -> Path:
        return self.data_path / "sales_2026.csv"

    @property
    def sample_xlsx(self) -> Path:
        return self.data_path / "sales_2026.xlsx"


def get_settings() -> Settings:
    """Read settings fresh so tests can change environment variables."""

    return Settings()


def path_is_absolute(value: str) -> bool:
    """True for POSIX absolute paths and for Windows drive paths.

    ``Path.is_absolute()`` on Linux does not treat ``C:/...`` as absolute.
    The check is written out so a Windows URL stays absolute on every OS.
    """

    if Path(value).is_absolute():
        return True
    return len(value) >= 3 and value[0].isalpha() and value[1] == ":" and value[2] in "/\\"


def anchored_path(value: str, root: Path | None = None) -> Path:
    """Resolve a folder setting against the repo root, not the shell cwd.

    ``./sandbox/runs`` in ``.env`` means ``<repo>/sandbox/runs`` whether
    uvicorn was started in the repo root or in ``backend/``.
    """

    if path_is_absolute(value):
        return Path(value).resolve()
    anchor = (root or REPO_ROOT).resolve()
    relative = value.replace("\\", "/")
    return (anchor / relative).resolve()


def resolve_database_url(url: str, root: Path | None = None) -> str:
    """Rewrite a relative SQLite URL so the file lives under ``root``.

    ``sqlite+aiosqlite:///./backend/datapilot.db`` is relative to the
    process working directory if it is passed through unchanged. Launching
    from ``backend/`` would open ``backend/backend/datapilot.db`` and SQLite
    raises ``unable to open database file`` when that folder does not exist.
    Postgres URLs, ``:memory:``, and absolute SQLite paths are unchanged.
    """

    if not url.startswith("sqlite"):
        return url
    parsed = make_url(url)
    database = parsed.database
    if not database or database == ":memory:":
        return url
    if path_is_absolute(database):
        return url
    absolute = anchored_path(database, root)
    return str(parsed.set(database=absolute.as_posix()))


def prepare_database_url(url: str, root: Path | None = None) -> str:
    """Resolve the URL and create the parent folder before SQLite connects."""

    resolved = resolve_database_url(url, root)
    if not resolved.startswith("sqlite"):
        return resolved
    database = make_url(resolved).database
    if database and database != ":memory:":
        Path(database).parent.mkdir(parents=True, exist_ok=True)
    return resolved


def clean_child_env() -> dict[str, str]:
    """Environment for a sandbox process.

    The analysis process needs PATH (and a few OS basics) so Python can
    start. It must not see API keys or the database URL. Those stay in
    the API process.
    """

    allow = {
        "PATH",
        "HOME",
        "USER",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TMP",
        "TEMP",
        "TMPDIR",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "APPDATA",
        "LOCALAPPDATA",
        # Matplotlib and os.path.expanduser on Windows need the profile.
        "USERPROFILE",
        "HOMEDRIVE",
        "HOMEPATH",
    }
    env = {key: value for key, value in os.environ.items() if key in allow}
    env["MPLBACKEND"] = "Agg"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env
