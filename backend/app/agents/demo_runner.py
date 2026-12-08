"""Run one demo conversation.

The turns come from RoundRobinGroupChat or SelectorGroupChat. The code
execution is not scripted: the Executor really starts the script in the
sandbox, sees the KeyError, and then runs the corrected script.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

from autogen_agentchat.base import TaskResult
from autogen_ext.models.openai import OpenAIChatCompletionClient

from app.agents.demo_team import CheckingReviewer, build_demo_team, make_demo_executor
from app.config import get_settings
from app.agents.prompts import SUGGESTED_FOLLOWUP
from app.agents.team import SandboxCodeExecutor
from app.agents.transcript import event_from_agent_item
from app.mcp_client import workbench_for
from app.sandbox import list_output_files

Emit = Callable[[dict], Awaitable[None]]

LIBRARY = Path(__file__).resolve().parent / "library"
BUGGY_SCRIPT = """import pandas as pd

# First draft. The column in the file is unit_price, not unitprice.
df = pd.read_csv("sales.csv", parse_dates=["order_date"])
df["revenue"] = df["units"] * df["unitprice"] * (1 - df["discount"])
print(df["revenue"].sum())
"""


@dataclass
class RunOutcome:
    approved: bool
    answer: str
    result: dict | None
    stop_reason: str
    suggested_followup: str
    timed_out: bool = False


def choose_analysis(question: str) -> str:
    """Pick which real script should answer this question."""

    text = question.lower()
    if "earbud" in text or "discount" in text:
        return "discount"
    if "region" in text and "category" not in text and "drop" not in text:
        return "regions"
    return "category"


def _load_script(kind: str) -> str:
    filename = {
        "category": "category_analysis.py",
        "discount": "discount_analysis.py",
        "regions": "region_year.py",
    }[kind]
    return (LIBRARY / filename).read_text(encoding="utf-8")


def _fence(code: str) -> str:
    return f"```python\n{code.rstrip()}\n```"


def _plan(question: str, info: dict, kind: str) -> str:
    columns = ", ".join(str(column) for column in info.get("columns", []))
    sheets = info.get("sheet_names") or []
    sheet_line = ""
    if sheets:
        used = info.get("analysis_sheet", sheets[0])
        sheet_line = (
            f" The workbook has sheets {', '.join(sheets)}. "
            f"This question uses the {used} sheet, which is already saved as sales.csv."
        )
    focus = {
        "category": "compare September 2026 with August 2026 by category, then split the biggest drop by region",
        "discount": "compare the EarBuds X2 discount and revenue in September with August",
        "regions": "sum revenue for the whole year by region",
    }[kind]
    return (
        f"Question: {question}\n"
        f"Columns I read from the file: {columns}.{sheet_line}\n"
        "Plan:\n"
        "1. Revenue = units * unit_price * (1 - discount). If a discount is above 1, divide it by 100.\n"
        f"2. {focus[0].upper() + focus[1:]}.\n"
        "3. Save a csv table and a chart with a title and axis labels.\n"
        "4. Print the exact numbers. Do not guess them."
    )


def _reminder() -> str:
    return (
        "The plan is unchanged. The last script used a column that is not in the file. "
        "Coder, rewrite it with the real column names and run that version."
    )


async def run_demo(
    *,
    question: str,
    dataset: Path,
    work: Path,
    info: dict,
    team_mode: str,
    followup: bool,
    emit: Emit,
) -> RunOutcome:
    kind = choose_analysis(question)
    script = _load_script(kind)
    async with workbench_for(dataset, work) as workbench:
        inspected = await workbench.call_tool("inspect_dataset", {})
        summary = _short_inspect(inspected.to_text(), info)
        await emit(
            {
                "event": "message",
                "agent": "Planner",
                "kind": "tool",
                "stage": "Plan",
                "content": f"Calling MCP tool: inspect_dataset\n{summary}",
            }
        )
        code_executor = SandboxCodeExecutor(work, workbench=workbench)
        await code_executor.start()
        reviewer = CheckingReviewer(work)
        if followup:
            plan_replies = [_plan(question, info, kind)]
            code_replies = [
                "This follow-up uses a fresh script. There is nothing to repair from the last run.\n\n" + _fence(script)
            ]
        else:
            plan_replies = [_plan(question, info, kind), _reminder()]
            code_replies = [
                "I will compute revenue from the columns in the plan.\n\n" + _fence(BUGGY_SCRIPT),
                "Fixed. The error was KeyError: 'unitprice'. The column is unit_price.\n\n" + _fence(script),
            ]
        mode = team_mode if team_mode in {"round_robin", "selector"} else "round_robin"
        model_client = None
        if mode == "selector":
            model_client = OpenAIChatCompletionClient(
                model=get_settings().openai_model,
                api_key=get_settings().openai_api_key or "demo-not-used",
            )
        team = build_demo_team(
            plan_replies=plan_replies,
            code_replies=code_replies,
            executor=make_demo_executor(code_executor),
            reviewer=reviewer,
            team_mode=mode,
            model_client=model_client,
        )
        stop_reason = ""
        timed_out = False
        task = (
            f"Question: {question}\n"
            "The file sales.csv is in the working directory. "
            "Calculate the answer. Do not guess."
        )
        try:
            async for item in team.run_stream(task=task):
                if isinstance(item, TaskResult):
                    stop_reason = item.stop_reason or ""
                    continue
                event = event_from_agent_item(item)
                if event is not None:
                    if event.get("agent") == "Executor" and "Timeout:" in str(event.get("content", "")):
                        timed_out = True
                    await emit(event)
        finally:
            if model_client is not None:
                await model_client.close()
        for artifact in list_output_files(work):
            await emit({"event": "artifact", **artifact})
        await code_executor.stop()

    suggested = SUGGESTED_FOLLOWUP if kind == "category" else ""
    return RunOutcome(
        approved=reviewer.approved,
        answer=reviewer.last_answer,
        result=reviewer.last_result,
        stop_reason=stop_reason,
        suggested_followup=suggested,
        timed_out=timed_out,
    )


def _short_inspect(raw: str, info: dict) -> str:
    """Turn the MCP payload into one readable line for the transcript."""

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return raw[:1500]
    columns = ", ".join(str(column) for column in (parsed.get("columns") or info.get("columns") or []))
    rows = parsed.get("row_count", info.get("row_count", "?"))
    sheets = parsed.get("sheet_names") or []
    sheet_bit = f" Sheets: {', '.join(str(name) for name in sheets)}." if sheets else ""
    return f"{rows} rows. Columns: {columns}.{sheet_bit}"
