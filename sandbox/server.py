"""Sandbox executor process.

This file is the only program the sandbox container runs. It has no
route to the public internet when Compose sets network_mode: none.
The API and this process share a folder:

    <run_id>/analysis.py     written by the API
    <run_id>/request.json    written by the API when the script is ready
    <run_id>/result.json     written here after Python exits

The script's current directory is that run folder. A timeout kills it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("SANDBOX_ROOT", "/sandbox/runs")).resolve()
HEARTBEAT = ROOT.parent / "heartbeat"


def run_script(work: Path, filename: str, timeout: int) -> dict[str, object]:
    script = (work / filename).resolve()
    if script.parent != work.resolve() or script.suffix != ".py":
        return {"exit_code": 1, "output": "Refused: script is outside the run folder."}
    if not script.exists():
        return {"exit_code": 1, "output": f"Refused: {filename} is not in the run folder."}
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", "/tmp"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "MPLBACKEND": "Agg",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
    }
    extras: dict[str, object] = {}
    if sys.platform == "win32":
        extras["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        completed = subprocess.run(
            [sys.executable, script.name],
            cwd=str(work),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            **extras,
        )
    except subprocess.TimeoutExpired:
        return {"exit_code": 124, "output": f"Timeout: the script ran longer than {timeout} seconds."}
    output = (completed.stderr or "") + (completed.stdout or "")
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
        output = output[:20000] + "\n...[output truncated]"
    return {"exit_code": completed.returncode, "output": output}


def process_pending(root: Path = ROOT) -> int:
    """Run every waiting request once. Returns how many scripts ran."""

    if not root.exists():
        return 0
    ran = 0
    for request in list(root.glob("*/request.json")):
        work = request.parent
        claimed = work / "request.claimed"
        result_path = work / "result.json"
        if result_path.exists():
            continue
        try:
            os.replace(request, claimed)
        except FileNotFoundError:
            continue
        try:
            payload = json.loads(claimed.read_text(encoding="utf-8"))
            filename = str(payload.get("filename", "analysis.py"))
            timeout = int(payload.get("timeout", 45))
            outcome = run_script(work, filename, timeout)
        except Exception as exc:  # a bad request should not kill the watcher
            outcome = {"exit_code": 1, "output": f"Sandbox request failed: {exc}"}
        temporary = work / "result.json.tmp"
        temporary.write_text(json.dumps(outcome), encoding="utf-8")
        os.replace(temporary, result_path)
        ran += 1
    return ran


def watch_forever(root: Path = ROOT) -> None:
    root.mkdir(parents=True, exist_ok=True)
    while True:
        HEARTBEAT.parent.mkdir(parents=True, exist_ok=True)
        HEARTBEAT.write_text(str(time.time()), encoding="utf-8")
        process_pending(root)
        time.sleep(0.2)


if __name__ == "__main__":
    watch_forever()
