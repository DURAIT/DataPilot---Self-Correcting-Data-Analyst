"""Open the DataPilot MCP server the way AutoGen expects.

McpWorkbench speaks MCP over stdio to `python -m app.mcp_server`.
The server process is ours. The analysis process is a further child
started by execute_python, with its current directory in the sandbox.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from autogen_ext.tools.mcp import McpWorkbench, StdioServerParams

from app.config import get_settings


def workbench_for(dataset: Path, work: Path) -> McpWorkbench:
    settings = get_settings()
    backend_dir = Path(__file__).resolve().parents[1]
    env = {key: value for key, value in os.environ.items() if isinstance(value, str)}
    env.update(
        {
            "PYTHONPATH": str(backend_dir),
            "PYTHONUNBUFFERED": "1",
            "DATAPILOT_DATASET": str(dataset.resolve()),
            "DATAPILOT_RUN_DIR": str(work.resolve()),
            "SANDBOX_ROOT": str(settings.sandbox_path.resolve()),
            "SANDBOX_MODE": settings.sandbox_mode,
            "ENABLE_RAG": "true" if settings.enable_rag else "false",
            "DATA_DIR": str(settings.data_path.resolve()),
        }
    )
    params = StdioServerParams(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        env=env,
        cwd=str(backend_dir),
        read_timeout_seconds=60,
    )
    return McpWorkbench(params)
