"""The checklist: a run fixes its own code error, and the code runs in the sandbox."""

from __future__ import annotations

import json

import pytest

from app.agents.demo_runner import run_demo
from app.inspect_data import inspect_path, materialize_dataset
from app.sandbox import sandbox_root, work_dir_for
from tests.conftest import sample_csv


@pytest.mark.asyncio
async def test_demo_round_robin_fixes_a_real_error():
    info = inspect_path(sample_csv())
    work = work_dir_for("roundrobin")
    materialize_dataset(sample_csv(), work)
    events: list[dict] = []

    async def emit(event: dict) -> None:
        events.append(event)

    outcome = await run_demo(
        question="Which category had the biggest revenue drop in September vs August, and which region caused most of it?",
        dataset=work / "sales.csv",
        work=work,
        info=info,
        team_mode="round_robin",
        followup=False,
        emit=emit,
    )

    contents = [event.get("content", "") for event in events if event.get("event") == "message"]
    agents = [event.get("agent") for event in events if event.get("event") == "message"]
    assert "Executor" in agents
    assert any(event.get("kind") == "error" for event in events)
    assert any(event.get("kind") == "fix" for event in events)
    assert any("KeyError" in text for text in contents)
    assert any(text.startswith("Fixed.") or "\nFixed." in text or text.startswith("Fixed") for text in contents)
    assert outcome.approved
    assert outcome.result is not None
    assert outcome.result["biggest_drop_category"] == "Electronics"
    assert outcome.result["region"] == "South"
    assert "Electronics" in outcome.answer
    assert "South" in outcome.answer
    assert (work / "category_drop.png").is_file()
    assert (work / "region_contribution.png").is_file()
    assert (work / "analysis.py").is_file()
    assert (work / "attempt_1.py").read_text(encoding="utf-8").find("unitprice") > 0
    # The script's working directory is the sandbox run folder, not the API tree.
    assert sandbox_root() in work.resolve().parents or work.resolve().parent == sandbox_root()
    assert "APPROVED" in contents[-1] or any("Decision: APPROVED" in text for text in contents)


@pytest.mark.asyncio
async def test_selector_skips_the_extra_planning_lap():
    info = inspect_path(sample_csv())
    work = work_dir_for("selector")
    materialize_dataset(sample_csv(), work)
    events: list[dict] = []

    async def emit(event: dict) -> None:
        events.append(event)

    outcome = await run_demo(
        question="Which category dropped the most from August to September, and which region caused it?",
        dataset=work / "sales.csv",
        work=work,
        info=info,
        team_mode="selector",
        followup=False,
        emit=emit,
    )
    assert outcome.approved
    assert outcome.result["region"] == "South"
    selector_lines = [event["content"] for event in events if event.get("agent") == "Selector"]
    assert selector_lines
    assert any("Coder" in line for line in selector_lines)
    # The broken draft is still executed. Selector mode does not skip the error.
    assert any(event.get("kind") == "error" for event in events)
