"""The sandbox is a child process whose folder is the run directory."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from app.agents.review import explain_stop, review_outputs
from app.sandbox import SandboxError, _execute_in_sandbox, run_code, sandbox_root, work_dir_for


@pytest.mark.asyncio
async def test_script_runs_in_the_sandbox_without_secrets(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("DATABASE_URL", "postgresql://secret")
    work = work_dir_for("sandbox-local")
    code = (
        "import os\n"
        "from pathlib import Path\n"
        "print(Path.cwd().resolve())\n"
        "print('KEY=' + repr(os.environ.get('OPENAI_API_KEY')))\n"
        "print('DB=' + repr(os.environ.get('DATABASE_URL')))\n"
        "Path('marker.txt').write_text('ok', encoding='utf-8')\n"
    )
    outcome = await run_code(work, code, "where.py")
    assert outcome.exit_code == 0
    assert str(work.resolve()) in outcome.output
    assert "KEY=None" in outcome.output
    assert "DB=None" in outcome.output
    assert (work / "marker.txt").read_text(encoding="utf-8") == "ok"
    assert work.resolve().parent == sandbox_root()


@pytest.mark.asyncio
async def test_script_cannot_keep_files_outside_its_run_folder():
    work = work_dir_for("sandbox-escape")
    code = "from pathlib import Path\nPath('../escaped.txt').write_text('no', encoding='utf-8')\nprint('done')\n"
    outcome = await run_code(work, code, "escape.py")
    assert outcome.exit_code != 0
    assert "outside its sandbox folder" in outcome.output
    assert not (sandbox_root() / "escaped.txt").exists()


def test_rejects_paths_that_leave_the_sandbox():
    with pytest.raises(SandboxError):
        work_dir_for("../etc")
    with pytest.raises(SandboxError):
        work_dir_for("bad/name")


@pytest.mark.asyncio
async def test_only_python_filenames():
    work = work_dir_for("sandbox-name")
    with pytest.raises(SandboxError):
        await run_code(work, "print(1)", "notes.txt")


def test_launch_uses_venv_python_closed_stdin_and_agg(monkeypatch, tmp_path):
    """The Windows hang was a child that inherited stdin and could open Tk."""

    captured: dict[str, object] = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs

        class Result:
            returncode = 0
            stdout = b"ok\n"
            stderr = b""

        return Result()

    monkeypatch.setattr("app.sandbox.subprocess.run", fake_run)
    work = tmp_path / "run"
    work.mkdir()
    script = work / "analysis.py"
    script.write_text("print('ok')\n", encoding="utf-8")
    outcome = _execute_in_sandbox(work, script, timeout=5)
    assert outcome.exit_code == 0
    assert captured["args"] == [sys.executable, "analysis.py"]
    kwargs = captured["kwargs"]
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["cwd"] == str(work)
    assert kwargs["env"]["MPLBACKEND"] == "Agg"
    assert "OPENAI_API_KEY" not in kwargs["env"]
    if sys.platform == "win32":
        assert kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW


@pytest.mark.asyncio
async def test_script_does_not_block_on_stdin_and_uses_agg_backend():
    work = work_dir_for("sandbox-stdin")
    code = (
        "import os, sys\n"
        "import matplotlib\n"
        "print('BACKEND=' + matplotlib.get_backend())\n"
        "print('EXE=' + sys.executable)\n"
        "print('STDIN=' + repr(sys.stdin.read()))\n"
    )
    outcome = await run_code(work, code, "check.py", timeout=20)
    assert outcome.exit_code == 0, outcome.output
    assert "BACKEND=Agg" in outcome.output
    assert f"EXE={sys.executable}" in outcome.output
    assert "STDIN=''" in outcome.output


@pytest.mark.asyncio
async def test_input_returns_immediately_instead_of_waiting():
    work = work_dir_for("sandbox-input")
    outcome = await run_code(work, "print(input())\n", "asks.py", timeout=5)
    assert outcome.exit_code != 124
    assert "EOFError" in outcome.output


def test_timeout_stops_with_a_clear_message_not_the_message_cap():
    verdict = review_outputs(work_dir_for("sandbox-review"), "Timeout: the script ran longer than 45 seconds.")
    assert verdict.approved is False
    assert "DATAPILOT_STOP" in verdict.message
    assert "REVISE" not in verdict.message
    text = explain_stop("Maximum number of messages 12 reached, current message count: 12", timed_out=True)
    assert "time limit" in text
    assert "Maximum number of messages" not in text
    plain = explain_stop("Maximum number of messages 12 reached, current message count: 12", timed_out=False)
    assert "message limit" in plain
    assert "12 reached" not in plain
