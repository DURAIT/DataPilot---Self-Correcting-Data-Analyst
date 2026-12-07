"""The team is wired the way section 3.4 describes, without calling OpenAI."""

from __future__ import annotations

import pytest
from autogen_agentchat.agents import CodeExecutorAgent
from autogen_agentchat.conditions import MaxMessageTermination, TextMentionTermination
from autogen_agentchat.messages import TextMessage
from autogen_agentchat.teams import RoundRobinGroupChat, SelectorGroupChat
from autogen_ext.models.openai import OpenAIChatCompletionClient

from app.agents.human import human_says
from app.agents.team import SandboxCodeExecutor, build_live_team, build_termination
from app.sandbox import work_dir_for


@pytest.mark.asyncio
async def test_termination_is_approved_or_twelve_messages():
    termination = build_termination(12)
    assert type(termination).__name__ == "OrTerminationCondition"
    inner = termination._conditions
    assert isinstance(inner[0], TextMentionTermination)
    assert isinstance(inner[1], MaxMessageTermination)
    stop = await termination([TextMessage(content="Decision: APPROVED", source="Reviewer")])
    assert stop is not None
    assert "APPROVED" in stop.content

    fresh = build_termination(2)
    assert await fresh([TextMessage(content="still working", source="Coder")]) is None
    stop = await fresh([TextMessage(content="another note", source="Planner")])
    assert stop is not None
    assert "2" in stop.content


def test_live_team_shapes_do_not_call_the_model():
    client = OpenAIChatCompletionClient(model="gpt-4o-mini", api_key="sk-test-not-used")
    work = work_dir_for("team-shape")
    executor = SandboxCodeExecutor(work)
    round_robin = build_live_team(
        model_client=client,
        code_executor=executor,
        team_mode="round_robin",
        workbench=None,
    )
    selector = build_live_team(
        model_client=client,
        code_executor=executor,
        team_mode="selector",
        workbench=None,
    )
    assert isinstance(round_robin, RoundRobinGroupChat)
    assert isinstance(selector, SelectorGroupChat)
    names = [agent.name for agent in round_robin._participants]
    assert names == ["Planner", "Coder", "Executor", "Reviewer"]
    assert isinstance(round_robin._participants[2], CodeExecutorAgent)


@pytest.mark.asyncio
async def test_user_proxy_returns_the_human_text():
    spoken = await human_says("Approved by the business owner.")
    assert spoken == "Approved by the business owner."
    follow = await human_says("Did discounts on EarBuds X2 change between August and September?")
    assert "EarBuds" in follow
