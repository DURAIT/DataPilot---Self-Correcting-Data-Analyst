"""The human gate from the spec.

UserProxyAgent does not invent text. The input function returns whatever
the person typed in the dashboard: an approval, or a follow-up question.
This turn happens after the reviewer stops the team, so a code error never
waits on the human.
"""

from __future__ import annotations

from autogen_agentchat.agents import UserProxyAgent
from autogen_agentchat.messages import TextMessage
from autogen_core import CancellationToken


async def human_says(text: str) -> str:
    def input_func(prompt: str) -> str:
        del prompt
        return text

    proxy = UserProxyAgent(
        name="UserProxy",
        description="The human. Approves the final answer or asks a follow-up.",
        input_func=input_func,
    )
    response = await proxy.on_messages(
        [
            TextMessage(
                content="The analysis is ready. Approve it, or type a follow-up question.",
                source="DataPilot",
            )
        ],
        CancellationToken(),
    )
    return response.chat_message.content
