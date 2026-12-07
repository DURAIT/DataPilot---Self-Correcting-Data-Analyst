"""Point every test at a throwaway database and sandbox. No network."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="datapilot-test-"))
_TMP.joinpath("data").mkdir()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP / 'test.db'}"
os.environ["SANDBOX_ROOT"] = str(_TMP / "sandbox")
os.environ["SANDBOX_MODE"] = "local"
os.environ["DATA_DIR"] = str(_TMP / "data")
os.environ["ENABLE_RAG"] = "false"
os.environ["DEMO_MESSAGE_DELAY_MS"] = "0"
os.environ["OPENAI_API_KEY"] = ""
os.environ["CORS_ORIGINS"] = "http://localhost:5173"

# Sample files live in the repo, not the temp data dir. Point the sample
# endpoint at the real files by copying them if present, otherwise tests
# that need the csv read the repo path directly.
REPO_DATA = Path(__file__).resolve().parents[1] / "data"


def sample_csv() -> Path:
    return REPO_DATA / "sales_2026.csv"
