"""The docker sandbox speaks through files, not through the API process."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

def _load_server():
    import importlib.util

    path = Path(__file__).resolve().parents[2] / "sandbox" / "server.py"
    spec = importlib.util.spec_from_file_location("sandbox_server", path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


server = _load_server()


def test_watcher_runs_the_script_and_writes_result(tmp_path: Path):
    work = tmp_path / "run1"
    work.mkdir()
    (work / "hello.py").write_text("print('from-the-sandbox')\n", encoding="utf-8")
    (work / "request.json").write_text(json.dumps({"filename": "hello.py", "timeout": 10}), encoding="utf-8")
    ran = server.process_pending(tmp_path)
    assert ran == 1
    result = json.loads((work / "result.json").read_text(encoding="utf-8"))
    assert result["exit_code"] == 0
    assert "from-the-sandbox" in result["output"]
    assert not (work / "request.json").exists()


def test_watcher_rejects_a_script_outside_the_run_folder(tmp_path: Path):
    work = tmp_path / "run2"
    work.mkdir()
    outcome = server.run_script(work, "../hello.py", 5)
    assert outcome["exit_code"] == 1
    assert "Refused" in str(outcome["output"])


def test_watcher_loop_in_a_thread_clears_a_queue(tmp_path: Path):
    root = tmp_path / "runs"
    root.mkdir()
    work = root / "run3"
    work.mkdir()
    (work / "hello.py").write_text("print(123)\n", encoding="utf-8")
    stop = threading.Event()

    def loop() -> None:
        while not stop.is_set():
            server.process_pending(root)
            time.sleep(0.05)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    request = {"filename": "hello.py", "timeout": 10}
    temporary = work / "request.json.tmp"
    temporary.write_text(json.dumps(request), encoding="utf-8")
    temporary.replace(work / "request.json")
    deadline = time.time() + 5
    result = None
    while time.time() < deadline:
        path = work / "result.json"
        if path.exists():
            result = json.loads(path.read_text(encoding="utf-8"))
            break
        time.sleep(0.05)
    stop.set()
    thread.join(timeout=2)
    assert result is not None
    assert result["exit_code"] == 0
    assert "123" in result["output"]
