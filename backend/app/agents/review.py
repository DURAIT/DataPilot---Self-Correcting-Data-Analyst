"""Checks a sandbox run the same way the Reviewer is told to check it.

Demo mode uses this directly so the decision is based on the files and
the printed numbers. Live mode asks the model to apply the same checklist.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Review:
    approved: bool
    message: str
    result: dict | None
    answer: str


def parse_result_block(output: str) -> dict | None:
    start = output.find("=== DATAPILOT_RESULT ===")
    end = output.find("=== END ===")
    if start < 0 or end < 0 or end < start:
        return None
    raw = output[start + len("=== DATAPILOT_RESULT ===") : end].strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def prose_from_output(output: str) -> str:
    lines: list[str] = []
    for line in output.splitlines():
        if line.startswith("ANSWER:") or line.startswith("CAUSE:"):
            lines.append(line.split(":", 1)[1].strip())
    return " ".join(lines).strip()


# The team stops when it sees this token. It is not a code fix.
STOP_TOKEN = "DATAPILOT_STOP"


def is_sandbox_timeout(output: str) -> bool:
    return "Timeout:" in output or "exit code: 124" in output or "exit code 124" in output


def explain_stop(stop_reason: str, *, timed_out: bool = False) -> str:
    """Turn AutoGen's stop line into a sentence a business owner can read."""

    if timed_out or STOP_TOKEN in (stop_reason or ""):
        return (
            "The sandbox stopped the script because it ran longer than the time limit. "
            "The charts were not finished, so there is no approved answer. "
            "Run the analysis again. If it stops in the same place, the script is waiting "
            "on a window or on input instead of printing the result."
        )
    if "Maximum number of messages" in (stop_reason or ""):
        return (
            "The team used its message limit before the reviewer approved an answer. "
            "The last script did not get a clean approval, so there is no final number to trust yet."
        )
    return stop_reason or "The team stopped before approval."


def _failed(output: str) -> bool:
    markers = ("Traceback (most recent call last)", "KeyError", "exited with an error")
    return any(marker in output for marker in markers)


def review_outputs(work: Path, executor_output: str) -> Review:
    """Approve only when the script printed numbers and saved labelled charts."""

    if is_sandbox_timeout(executor_output):
        return Review(
            approved=False,
            message=(
                "The sandbox stopped the script because it ran longer than the time limit. "
                "Sending the same script back to the coder would only time out again. "
                f"{STOP_TOKEN}"
            ),
            result=None,
            answer="",
        )

    if _failed(executor_output) or "Decision: REVISE" in executor_output:
        return Review(
            approved=False,
            message=(
                "The script failed before it could answer the question. "
                "There are no checked numbers and no labelled charts yet. "
                "Decision: REVISE. Coder, repair the code and run it again."
            ),
            result=None,
            answer="",
        )

    result = parse_result_block(executor_output)
    answer = prose_from_output(executor_output)
    problems: list[str] = []
    if result is None:
        problems.append("the script did not print a DATAPILOT_RESULT block")
    if not answer:
        problems.append("the script did not print ANSWER and CAUSE lines")

    charts = list(result.get("charts", [])) if result else []
    tables = list(result.get("tables", [])) if result else []
    for name in charts + tables:
        path = work / str(name)
        if not path.is_file() or path.stat().st_size == 0:
            problems.append(f"{name} is missing")
        elif str(name).endswith(".png") and not path.read_bytes().startswith(b"\x89PNG"):
            problems.append(f"{name} is not a PNG")

    script = work / "analysis.py"
    if not script.is_file():
        problems.append("analysis.py was not saved")
    else:
        source = script.read_text(encoding="utf-8")
        for needed in ("set_title", "set_xlabel", "set_ylabel"):
            if needed not in source:
                problems.append(f"the chart code never calls {needed}")

    if problems:
        return Review(
            approved=False,
            message=(
                "This does not pass the check yet: "
                + "; ".join(problems)
                + ". Decision: REVISE."
            ),
            result=result,
            answer=answer,
        )

    assert result is not None
    return Review(
        approved=True,
        message=(
            "I checked the script output against the question. "
            f"{answer} "
            "The chart files exist, they are PNGs, and the code sets a title and both axis labels. "
            "Decision: APPROVED"
        ),
        result=result,
        answer=answer,
    )
