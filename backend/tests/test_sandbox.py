"""The sandbox is a child process whose folder is the run directory."""

from __future__ import annotations

import os

import pytest

from app.sandbox import SandboxError, run_code, sandbox_root, work_dir_for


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
