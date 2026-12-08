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
import subprocess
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


def _matplotlib_cache() -> Path:
    return sandbox_root() / ".matplotlib"


def _guard_escape(root: Path, work: Path, before: set[Path]) -> str | None:
    """Delete files the script created outside its own run folder.

    The Matplotlib font cache is the one exception. It lives next to the
    run folders so the first chart on Windows can build it once. It is
    not analysis output and it is not an escape.
    """

    cache = _matplotlib_cache()
    escaped: list[Path] = []
    for path in _snapshot(root) - before:
        if work in path.parents or path == work:
            continue
        if cache in path.parents or path == cache:
            continue
        escaped.append(path)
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


def _child_env(work: Path) -> dict[str, str]:
    """Environment for one analysis process.

    Matplotlib's default backend on Windows is TkAgg. Importing it opens a
    GUI and waits. The child also used to inherit the parent's stdin. Under
    uvicorn that stdin is a pipe, and on Windows the pipe is overlapped, so
    a heavier import (matplotlib) can block forever. Agg never opens a
    window. DEVNULL means the script cannot wait on the console.
    """

    env = clean_child_env()
    env["MPLBACKEND"] = "Agg"
    cache = _matplotlib_cache()
    cache.mkdir(parents=True, exist_ok=True)
    env["MPLCONFIGDIR"] = str(cache)
    # The font cache lives next to the run folders, not inside one run,
    # so the first chart pays to build it and the next run reuses it.
    env["PYTHONEXECUTABLE"] = sys.executable
    return env


def _launch_kwargs() -> dict[str, object]:
    """Flags that keep a Windows console or GUI from attaching to the child."""

    if sys.platform != "win32":
        return {}
    return {"creationflags": subprocess.CREATE_NO_WINDOW}


def _execute_in_sandbox(work: Path, script: Path, timeout: int) -> ExecutionOutcome:
    """Run the script with the venv interpreter. Does not use asyncio subprocess.

    uvicorn --reload on Windows installs the Selector event loop, which
    raises NotImplementedError for asyncio subprocesses. subprocess.run
    works on that loop when it is called from a worker thread.
    """

    try:
        completed = subprocess.run(
            [sys.executable, script.name],
            cwd=str(work),
            env=_child_env(work),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
            **_launch_kwargs(),
        )
    except subprocess.TimeoutExpired:
        return ExecutionOutcome(124, f"Timeout: the script ran longer than {timeout} seconds.")
    output = _trim((completed.stderr or b"").decode(errors="replace") + (completed.stdout or b"").decode(errors="replace"))
    return ExecutionOutcome(completed.returncode if completed.returncode is not None else 1, output)


async def _run_local(work: Path, script: Path, timeout: int) -> ExecutionOutcome:
    root = sandbox_root()
    before = _snapshot(root)
    outcome = await asyncio.to_thread(_execute_in_sandbox, work, script, timeout)
    if outcome.exit_code == 124:
        return outcome
    escape = _guard_escape(root, work, before)
    if escape:
        output = f"{outcome.output}\n{escape}".strip()
        exit_code = 1 if outcome.exit_code == 0 else outcome.exit_code
        return ExecutionOutcome(exit_code, output)
    return outcome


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
