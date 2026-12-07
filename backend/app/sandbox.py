"""Run model-written Python only inside the sandbox folder.

Two modes, chosen by SANDBOX_MODE:

* local: this API starts a child Python process whose current directory
  is the run folder. The child is not the API process. Secrets are
  removed from its environment.
* docker: the API does not start Python at all. It drops a request file
  in a shared folder. The sandbox container (no network) runs the file
  and writes result.json. See sandbox/server.py.

Neither mode uses exec() or eval() on the script.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from app.config import clean_child_env, get_settings

_RUN_ID = re.compile(r"^[A-Za-z0-9_-]+$")
_PY_NAME = re.compile(r"^[A-Za-z0-9_-]+\.py$")
_SKIP_NAMES = {
    "request.json",
    "request.json.tmp",
    "request.claimed",
    "result.json",
    "result.json.tmp",
    "sales.csv",
    "sales.xlsx",
}


@dataclass
class ExecutionOutcome:
    exit_code: int
    output: str


class SandboxError(RuntimeError):
    """The sandbox refused to run something, before any user code started."""


def sandbox_root() -> Path:
    root = get_settings().sandbox_path.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def work_dir_for(run_id: str) -> Path:
    """Return sandbox/<run_id> and refuse anything that would escape it."""

    if not _RUN_ID.fullmatch(run_id):
        raise SandboxError("Run id contains characters the sandbox will not use.")
    root = sandbox_root()
    work = (root / run_id).resolve()
    if work.parent != root:
        raise SandboxError("Sandbox path escaped the sandbox root.")
    work.mkdir(parents=True, exist_ok=True)
    return work


def _script_path(work: Path, filename: str) -> Path:
    if not _PY_NAME.fullmatch(filename):
        raise SandboxError("The sandbox only accepts a single Python filename.")
    script = (work / filename).resolve()
    if script.parent != work:
        raise SandboxError("The script path escaped the run folder.")
    return script


def write_script(work: Path, filename: str, code: str) -> Path:
    script = _script_path(work, filename)
    script.write_text(code, encoding="utf-8")
    return script


def _snapshot(root: Path) -> set[Path]:
    return {path.resolve() for path in root.rglob("*") if path.is_file()}


def _guard_escape(root: Path, work: Path, before: set[Path]) -> str | None:
    """Delete files the script created outside its own run folder."""

    escaped = [path for path in _snapshot(root) - before if work not in path.parents]
    if not escaped:
        return None
    for path in escaped:
        path.unlink(missing_ok=True)
    names = ", ".join(path.name for path in escaped)
    return f"The script tried to write outside its sandbox folder ({names}). Those files were removed."


async def run_code(work: Path, code: str, filename: str = "analysis.py", timeout: int | None = None) -> ExecutionOutcome:
    """Write `code` into the run folder and execute that file only."""

    settings = get_settings()
    timeout = timeout or settings.code_timeout_seconds
    script = write_script(work, filename, code)
    if settings.sandbox_mode == "docker":
        return await _run_via_queue(work, script.name, timeout)
    return await _run_local(work, script, timeout)


async def _run_local(work: Path, script: Path, timeout: int) -> ExecutionOutcome:
    root = sandbox_root()
    before = _snapshot(root)
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        script.name,
        cwd=str(work),
        env=clean_child_env(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return ExecutionOutcome(124, f"Timeout: the script ran longer than {timeout} seconds.")
    output = _trim(stderr.decode(errors="replace") + stdout.decode(errors="replace"))
    escape = _guard_escape(root, work, before)
    exit_code = process.returncode if process.returncode is not None else 1
    if escape:
        output = f"{output}\n{escape}".strip()
        exit_code = 1 if exit_code == 0 else exit_code
    return ExecutionOutcome(exit_code, output)


def _heartbeat_path() -> Path:
    return sandbox_root().parent / "heartbeat"


def _heartbeat_fresh() -> bool:
    path = _heartbeat_path()
    if not path.exists():
        return False
    return (time.time() - path.stat().st_mtime) < 8


async def _run_via_queue(work: Path, filename: str, timeout: int) -> ExecutionOutcome:
    """Ask the sandbox container to run a file that is already on the shared volume.

    The container has no network. It notices request.json, runs the script,
    and writes result.json. This process only watches the folder.
    """

    if not _heartbeat_fresh():
        raise SandboxError(
            "The sandbox container is not running. Start it with docker compose "
            "(the service is named sandbox) or set SANDBOX_MODE=local."
        )
    result_path = work / "result.json"
    claimed = work / "request.claimed"
    result_path.unlink(missing_ok=True)
    claimed.unlink(missing_ok=True)
    payload = {"filename": filename, "timeout": timeout}
    temporary = work / "request.json.tmp"
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(temporary, work / "request.json")

    deadline = time.time() + timeout + 20
    while time.time() < deadline:
        if result_path.exists():
            try:
                data = json.loads(result_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                await asyncio.sleep(0.1)
                continue
            return ExecutionOutcome(int(data.get("exit_code", 1)), _trim(str(data.get("output", ""))))
        await asyncio.sleep(0.2)
    raise SandboxError("The sandbox container did not return a result in time.")


def _trim(output: str) -> str:
    """Keep the part of a traceback that points at the script.

    Pandas wraps a missing column in several nested exceptions. The line
    in analysis.py plus the KeyError is what the coder needs.
    """

    if "Traceback (most recent call last)" in output:
        lines = output.splitlines()
        start = 0
        for index, line in enumerate(lines):
            if "analysis.py" in line or "/attempt_" in line:
                start = index
        tail = lines[start:]
        if len(tail) > 16:
            tail = [lines[start], "..."] + lines[-8:]
        output = "\n".join(tail).strip()
    if len(output) > 20000:
        return output[:20000] + "\n...[output truncated]"
    return output


def list_output_files(work: Path) -> list[dict[str, object]]:
    """Charts, tables, and scripts the run produced. Skips the input copy and queue files."""

    kinds = {".png": "chart", ".csv": "table", ".py": "code", ".pdf": "report", ".xlsx": "table"}
    found: list[dict[str, object]] = []
    if not work.exists():
        return found
    for path in sorted(work.iterdir()):
        if not path.is_file() or path.name in _SKIP_NAMES or path.name.startswith("."):
            continue
        kind = kinds.get(path.suffix.lower())
        if kind is None:
            continue
        found.append({"filename": path.name, "kind": kind, "bytes": path.stat().st_size})
    return found
