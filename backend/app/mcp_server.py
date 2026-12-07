"""MCP server the agents call.

Tools:
- inspect_dataset: columns, sheets, and a few rows. Read only.
- execute_python: run a script in the sandbox folder. This is the only
  tool that starts Python, and it starts it in the sandbox, not here.
- list_artifacts / read_artifact: charts and tables from that same folder.
- search_past_analyses: optional FAISS + NetworkX memory. Off by default.

AutoGen connects with McpWorkbench (stdio). Run this module only as a
tool server. A print() to stdout would break the MCP protocol.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from app.inspect_data import inspect_path
from app.rag import search_memory
from app.sandbox import list_output_files, run_code

mcp = FastMCP("datapilot")


def _dataset_path() -> Path:
    raw = os.environ.get("DATAPILOT_DATASET", "")
    if not raw:
        raise RuntimeError("DATAPILOT_DATASET is not set.")
    path = Path(raw).resolve()
    if not path.is_file():
        raise RuntimeError(f"Dataset not found: {path.name}")
    return path


def _run_dir() -> Path:
    raw = os.environ.get("DATAPILOT_RUN_DIR", "")
    if not raw:
        raise RuntimeError("DATAPILOT_RUN_DIR is not set.")
    path = Path(raw).resolve()
    root = Path(os.environ.get("SANDBOX_ROOT", path.parent)).resolve()
    if path != root and root not in path.parents:
        raise RuntimeError("Run folder is outside the sandbox root.")
    path.mkdir(parents=True, exist_ok=True)
    return path


@mcp.tool()
def inspect_dataset() -> str:
    """Describe the uploaded sales file: columns, sheets, row count, and three sample rows."""

    info = inspect_path(_dataset_path())
    return json.dumps(info)


@mcp.tool()
async def execute_python(code: str, filename: str = "analysis.py") -> str:
    """Run Python in the sandbox run folder. Returns JSON with exit_code and output."""

    if not code.strip():
        return json.dumps({"exit_code": 1, "output": "Refused: empty script."})
    outcome = await run_code(_run_dir(), code, filename)
    return json.dumps({"exit_code": outcome.exit_code, "output": outcome.output})


@mcp.tool()
def list_artifacts() -> str:
    """List charts, tables, and scripts written in the sandbox run folder."""

    return json.dumps(list_output_files(_run_dir()))


@mcp.tool()
def read_artifact(filename: str) -> str:
    """Read a text artifact from the run folder. Images are described, not inlined."""

    if "/" in filename or "\\" in filename or filename.startswith("."):
        return json.dumps({"error": "Filename must stay inside the run folder."})
    path = (_run_dir() / filename).resolve()
    if path.parent != _run_dir():
        return json.dumps({"error": "Filename must stay inside the run folder."})
    if not path.is_file():
        return json.dumps({"error": f"{filename} is not in the run folder."})
    if path.suffix.lower() == ".png":
        header = path.read_bytes()[:8]
        return json.dumps(
            {
                "filename": filename,
                "kind": "chart",
                "bytes": path.stat().st_size,
                "png": header.startswith(b"\x89PNG"),
            }
        )
    text = path.read_text(encoding="utf-8", errors="replace")
    if len(text) > 8000:
        text = text[:8000] + "\n...[truncated]"
    return json.dumps({"filename": filename, "content": text})


@mcp.tool()
def search_past_analyses(query: str) -> str:
    """Search the optional column graph and past-question index. Disabled unless ENABLE_RAG=true."""

    return search_memory(query)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
