"""Live team: Planner, Coder, and Reviewer call the OpenAI model.

The Executor is still CodeExecutorAgent. Its sandbox executor calls the
MCP tool execute_python, so model-written code does not run in this process.
"""

from __future__ import annotations

from pathlib import Path

from autogen_agentchat.base import TaskResult
from autogen_ext.models.openai import OpenAIChatCompletionClient

from app.agents.demo_runner import RunOutcome
from app.agents.prompts import SUGGESTED_FOLLOWUP
from app.agents.review import parse_result_block, prose_from_output
from app.agents.team import SandboxCodeExecutor, build_live_team
from app.agents.transcript import event_from_agent_item
from app.config import get_settings
from app.mcp_client import workbench_for
from app.sandbox import list_output_files


class LiveModeError(RuntimeError):
    """Raised when a live run is asked for and no model key is configured."""


async def run_live(
    *,
    question: str,
    dataset: Path,
    work: Path,
    info: dict,
    team_mode: str,
    prior_answer: str,
    emit,
) -> RunOutcome:
    settings = get_settings()
    if not settings.openai_api_key.strip():
        raise LiveModeError(
            "OPENAI_API_KEY is empty. Add it to .env for a live run, or switch the dashboard to demo mode."
        )
    model = OpenAIChatCompletionClient(model=settings.openai_model, api_key=settings.openai_api_key)
    try:
        async with workbench_for(dataset, work) as workbench:
            code_executor = SandboxCodeExecutor(work, workbench=workbench)
            await code_executor.start()
            team = build_live_team(
                model_client=model,
                code_executor=code_executor,
                team_mode=team_mode if team_mode in {"round_robin", "selector"} else "round_robin",
                workbench=workbench,
            )
            columns = ", ".join(str(column) for column in info.get("columns", []))
            sheets = info.get("sheet_names") or []
            sheet_note = ""
            if sheets:
                sheet_note = (
                    f" Workbook sheets: {', '.join(sheets)}. "
                    f"sales.csv is the {info.get('analysis_sheet', sheets[0])} sheet."
                )
            prior = f"\nPrevious finding (already calculated): {prior_answer}\n" if prior_answer else ""
            task = (
                f"Question: {question}\n"
                f"sales.csv is in the working directory. Columns: {columns}.{sheet_note}\n"
                f"{prior}"
                "Use the tools for the schema and the files. "
                "The Executor runs the code. Do not guess numbers."
            )
            stop_reason = ""
            executor_chunks: list[str] = []
            reviewer_chunks: list[str] = []
            async for item in team.run_stream(task=task):
                if isinstance(item, TaskResult):
                    stop_reason = item.stop_reason or ""
                    continue
                event = event_from_agent_item(item)
                if event is None:
                    continue
                if event.get("agent") == "Executor":
                    executor_chunks.append(event.get("content", ""))
                if event.get("agent") == "Reviewer":
                    reviewer_chunks.append(event.get("content", ""))
                await emit(event)
            for artifact in list_output_files(work):
                await emit({"event": "artifact", **artifact})
            await code_executor.stop()
    finally:
        await model.close()

    combined = "\n".join(executor_chunks)
    result = parse_result_block(combined)
    answer = prose_from_output(combined)
    timed_out = any("Timeout:" in chunk for chunk in executor_chunks) or "DATAPILOT_STOP" in (stop_reason or "")
    if not answer and reviewer_chunks and not timed_out:
        answer = reviewer_chunks[-1].replace("Decision: APPROVED", "").strip()
    # Stop reason is "Text 'APPROVED' mentioned" when the reviewer used the word.
    approved = "APPROVED" in (stop_reason or "") and "DATAPILOT_STOP" not in (stop_reason or "")
    suggested = SUGGESTED_FOLLOWUP if (result or {}).get("kind") == "category_drop" else ""
    return RunOutcome(
        approved=approved,
        answer=answer,
        result=result,
        stop_reason=stop_reason,
        suggested_followup=suggested,
        timed_out=timed_out,
    )
