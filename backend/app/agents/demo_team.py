"""Demo team: real AutoGen turns, no OpenAI call.

Planner and Coder speak from a short script so the UI can run without an
API key. The Executor is the real CodeExecutorAgent, so the buggy script
and the fixed script both run in the sandbox. The Reviewer reads that
output and is the only speaker allowed to say APPROVED.
"""

from __future__ import annotations

from pathlib import Path

from autogen_agentchat.agents import CodeExecutorAgent
from autogen_agentchat.agents._base_chat_agent import BaseChatAgent
from autogen_agentchat.base import Response
from autogen_agentchat.messages import BaseChatMessage, TextMessage
from autogen_agentchat.teams import RoundRobinGroupChat, SelectorGroupChat
from autogen_core import CancellationToken
from autogen_core.models import ChatCompletionClient
from autogen_ext.models.openai import OpenAIChatCompletionClient

from app.agents.review import review_outputs
from app.agents.team import build_termination, make_executor_agent
from app.config import get_settings


class ScriptedAgent(BaseChatAgent):
    """Speaks the next prepared reply. Like a stub collaborator in a test."""

    def __init__(self, name: str, description: str, replies: list[str]) -> None:
        super().__init__(name=name, description=description)
        self._replies = replies
        self._cursor = 0

    @property
    def produced_message_types(self) -> list[type[BaseChatMessage]]:
        return [TextMessage]

    async def on_messages(
        self, messages: list[BaseChatMessage], cancellation_token: CancellationToken
    ) -> Response:
        index = min(self._cursor, len(self._replies) - 1)
        self._cursor += 1
        return Response(chat_message=TextMessage(content=self._replies[index], source=self.name))

    async def on_reset(self, cancellation_token: CancellationToken) -> None:
        self._cursor = 0


class CheckingReviewer(BaseChatAgent):
    """Looks at the Executor output and the files in the sandbox folder."""

    def __init__(self, work: Path) -> None:
        super().__init__(
            name="Reviewer",
            description="Checks the sandbox output and approves it or sends it back.",
        )
        self.work = work
        self.last_answer = ""
        self.last_result: dict | None = None
        self.approved = False

    @property
    def produced_message_types(self) -> list[type[BaseChatMessage]]:
        return [TextMessage]

    async def on_messages(
        self, messages: list[BaseChatMessage], cancellation_token: CancellationToken
    ) -> Response:
        output = "\n".join(
            message.content for message in messages if isinstance(message, TextMessage) and message.source == "Executor"
        )
        verdict = review_outputs(self.work, output)
        self.approved = verdict.approved
        self.last_answer = verdict.answer
        self.last_result = verdict.result
        return Response(chat_message=TextMessage(content=verdict.message, source=self.name))

    async def on_reset(self, cancellation_token: CancellationToken) -> None:
        self.approved = False
        self.last_answer = ""
        self.last_result = None


def _selector(messages) -> str:
    """Pick the next demo speaker without calling a model.

    This is the stretch-goal path: SelectorGroupChat delegates the choice
    here. An error goes back to the Coder. A clean run goes to the Reviewer.
    """

    if not messages:
        return "Planner"
    last = messages[-1]
    source = getattr(last, "source", "")
    # The Reviewer always speaks after a run, including a failed run.
    # A revision then goes straight back to the Coder, which is the
    # point of letting the selector choose instead of waiting for a full lap.
    if source == "Executor":
        return "Reviewer"
    if source == "Reviewer":
        return "Coder"
    if source == "Planner":
        return "Coder"
    if source == "Coder":
        return "Executor"
    if not any(getattr(message, "source", "") == "Planner" for message in messages):
        return "Planner"
    return "Planner"


def build_demo_team(
    *,
    plan_replies: list[str],
    code_replies: list[str],
    executor: CodeExecutorAgent,
    reviewer: CheckingReviewer,
    team_mode: str,
    model_client: ChatCompletionClient | None = None,
):
    planner = ScriptedAgent(
        "Planner",
        "Reads the question and the columns, then writes a short plan.",
        plan_replies,
    )
    coder = ScriptedAgent(
        "Coder",
        "Writes pandas and matplotlib, and repairs the script after an error.",
        code_replies,
    )
    agents = [planner, coder, executor, reviewer]
    termination = build_termination()
    if team_mode == "selector":
        if model_client is None:
            # selector_func returns every turn, so this client is never called.
            # SelectorGroupChat still requires one in its constructor.
            model_client = OpenAIChatCompletionClient(
                model=get_settings().openai_model,
                api_key=get_settings().openai_api_key or "demo-not-used",
            )
        return SelectorGroupChat(
            agents,
            model_client=model_client,
            termination_condition=termination,
            selector_func=_selector,
            emit_team_events=True,
        )
    return RoundRobinGroupChat(agents, termination_condition=termination)


def make_demo_executor(code_executor) -> CodeExecutorAgent:
    return make_executor_agent(code_executor)
