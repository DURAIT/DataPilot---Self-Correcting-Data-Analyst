"""Build the AutoGen team from section 3.4.

RoundRobinGroupChat gives every agent a turn in order.
SelectorGroupChat (the stretch goal) asks for the next speaker instead.
Both stop on TextMentionTermination("APPROVED") or after 12 messages.
"""

from __future__ import annotations

import json
from pathlib import Path

from autogen_agentchat.agents import AssistantAgent, CodeExecutorAgent
from autogen_agentchat.agents._code_executor_agent import ApprovalRequest, ApprovalResponse
from autogen_agentchat.base import TerminationCondition
from autogen_agentchat.conditions import MaxMessageTermination, TextMentionTermination
from autogen_agentchat.teams import RoundRobinGroupChat, SelectorGroupChat
from autogen_core import CancellationToken
from autogen_core.code_executor import CodeBlock, CodeExecutor, CodeResult

from app.agents.prompts import (
    CODER_PROMPT,
    EXECUTOR_DESCRIPTION,
    PLANNER_PROMPT,
    REVIEWER_PROMPT,
    SELECTOR_PROMPT,
)
from app.config import get_settings
from app.sandbox import ExecutionOutcome, run_code, write_script


def build_termination(max_messages: int | None = None) -> TerminationCondition:
    """The stop rule from the spec: the Reviewer says APPROVED, or 12 messages.

    DATAPILOT_STOP is an extra brake. A sandbox timeout is not a code bug,
    so the reviewer says this instead of sending the same script around
    until the 12-message limit.
    """

    limit = max_messages if max_messages is not None else get_settings().max_messages
    return (
        TextMentionTermination("APPROVED")
        | TextMentionTermination("DATAPILOT_STOP")
        | MaxMessageTermination(limit)
    )


def approve_python_only(request: ApprovalRequest) -> ApprovalResponse:
    """Allow Python into the sandbox. The human still approves the final answer.

    This is not a second copy of the Reviewer. It only blocks shell snippets
    so a code block cannot bypass the Python sandbox.
    """

    lowered = request.code.lower()
    if "```python" in lowered or "```py" in lowered:
        return ApprovalResponse(approved=True, reason="Python is allowed in the sandbox.")
    return ApprovalResponse(approved=False, reason="Only Python is allowed in the sandbox.")


class SandboxCodeExecutor(CodeExecutor):
    """CodeExecutor used by CodeExecutorAgent.

    Live runs pass an MCP workbench. The block is then executed by the
    execute_python tool, which itself calls the sandbox. Demo runs with
    no workbench call the same sandbox function directly.
    """

    def __init__(self, work: Path, workbench=None, timeout: int | None = None) -> None:
        self.work = work
        self.workbench = workbench
        self.timeout = timeout or get_settings().code_timeout_seconds
        self.attempts = 0

    async def execute_code_blocks(
        self, code_blocks: list[CodeBlock], cancellation_token: CancellationToken
    ) -> CodeResult:
        python_blocks = [block for block in code_blocks if block.language.lower() in {"python", "py", "python3"}]
        if not python_blocks:
            return CodeResult(exit_code=1, output="The sandbox only runs Python.")
        # One message can contain several blocks. The latest block is the one
        # the Coder wants run. Earlier blocks in that same message are drafts.
        code = python_blocks[-1].code
        self.attempts += 1
        # Keep the broken first draft. Later runs must not overwrite it.
        if "unitprice" in code and not (self.work / "attempt_1.py").exists():
            write_script(self.work, "attempt_1.py", code)
        write_script(self.work, "analysis.py", code)
        if self.workbench is not None:
            tool_result = await self.workbench.call_tool(
                "execute_python",
                {"code": code, "filename": "analysis.py"},
                cancellation_token=cancellation_token,
            )
            return _result_from_tool_text(tool_result.to_text())
        outcome = await run_code(self.work, code, "analysis.py", self.timeout)
        return CodeResult(exit_code=outcome.exit_code, output=outcome.output)

    async def start(self) -> None:
        self.work.mkdir(parents=True, exist_ok=True)

    async def stop(self) -> None:
        return None

    async def restart(self) -> None:
        self.attempts = 0


def _result_from_tool_text(text: str) -> CodeResult:
    try:
        data = json.loads(text)
        return CodeResult(exit_code=int(data["exit_code"]), output=str(data.get("output", "")))
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return CodeResult(exit_code=1, output=text)


def make_executor_agent(code_executor: CodeExecutor) -> CodeExecutorAgent:
    """The Executor from the spec. It runs code. It does not invent the analysis."""

    return CodeExecutorAgent(
        name="Executor",
        description=EXECUTOR_DESCRIPTION,
        code_executor=code_executor,
        sources=["Coder"],
        supported_languages=["python"],
        approval_func=approve_python_only,
        system_message=(
            "You are the Executor. Run the Coder's Python in the sandbox and "
            "return the output or the error. Do not rewrite the analysis. "
            "Never write the word APPROVED."
        ),
    )


def build_live_team(
    *,
    model_client,
    code_executor: CodeExecutor,
    team_mode: str,
    workbench=None,
    max_messages: int | None = None,
):
    """LLM Planner, Coder, and Reviewer, plus the sandbox Executor.

    Planner and Reviewer receive the MCP workbench, so schema lookup and
    file listing go through MCP. The Executor runs code through that same
    workbench when `code_executor` was given one.
    """

    planner = AssistantAgent(
        name="Planner",
        description="Reads the question and the real columns, then writes a short plan.",
        model_client=model_client,
        system_message=PLANNER_PROMPT,
        workbench=workbench,
        reflect_on_tool_use=True,
        max_tool_iterations=3,
    )
    coder = AssistantAgent(
        name="Coder",
        description="Writes pandas and matplotlib, and rewrites the script when it fails.",
        model_client=model_client,
        system_message=CODER_PROMPT,
        reflect_on_tool_use=False,
    )
    executor = make_executor_agent(code_executor)
    reviewer = AssistantAgent(
        name="Reviewer",
        description="Checks the answer, the numbers, and the chart labels, then approves or sends the work back.",
        model_client=model_client,
        system_message=REVIEWER_PROMPT,
        workbench=workbench,
        reflect_on_tool_use=True,
        max_tool_iterations=3,
    )
    agents = [planner, coder, executor, reviewer]
    termination = build_termination(max_messages)
    if team_mode == "selector":
        return SelectorGroupChat(
            agents,
            model_client=model_client,
            termination_condition=termination,
            selector_prompt=SELECTOR_PROMPT,
            allow_repeated_speaker=False,
            emit_team_events=True,
        )
    return RoundRobinGroupChat(
        agents,
        termination_condition=termination,
        emit_team_events=False,
    )


def tool_output_as_outcome(text: str) -> ExecutionOutcome:
    result = _result_from_tool_text(text)
    return ExecutionOutcome(result.exit_code, result.output)
