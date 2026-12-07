"""Turn AutoGen messages into the small dicts the UI knows how to draw."""

from __future__ import annotations

from autogen_agentchat.messages import (
    SelectSpeakerEvent,
    TextMessage,
    ToolCallExecutionEvent,
    ToolCallRequestEvent,
    ToolCallSummaryMessage,
)

STAGE_FOR_AGENT = {
    "Planner": "Plan",
    "Coder": "Code",
    "Executor": "Run",
    "Reviewer": "Review",
    "Selector": "Plan",
    "UserProxy": "Answer",
}


def event_from_agent_item(item) -> dict | None:
    """Return one UI event, or None when the item is only bookkeeping."""

    if isinstance(item, SelectSpeakerEvent):
        chosen = item.content[0] if item.content else "the next agent"
        return {
            "event": "message",
            "agent": "Selector",
            "kind": "selector",
            "stage": STAGE_FOR_AGENT.get(str(chosen), "Plan"),
            "content": f"Selector picked {chosen} next.",
        }
    if isinstance(item, ToolCallRequestEvent):
        names = ", ".join(call.name for call in item.content)
        return {
            "event": "message",
            "agent": item.source or "Planner",
            "kind": "tool",
            "stage": STAGE_FOR_AGENT.get(item.source, "Plan"),
            "content": f"Calling MCP tool: {names}",
        }
    if isinstance(item, (ToolCallExecutionEvent, ToolCallSummaryMessage)):
        text = item.to_text() if hasattr(item, "to_text") else str(item)
        if len(text) > 2500:
            text = text[:2500] + "\n...[truncated]"
        return {
            "event": "message",
            "agent": getattr(item, "source", "Planner"),
            "kind": "tool",
            "stage": STAGE_FOR_AGENT.get(getattr(item, "source", ""), "Plan"),
            "content": text,
        }
    if isinstance(item, TextMessage):
        if item.source in {"user", "user_proxy"}:
            return None
        return _text_event(item.source, item.content)
    return None


def _text_event(agent: str, content: str) -> dict:
    kind = {
        "Planner": "plan",
        "Coder": "code",
        "Executor": "execution",
        "Reviewer": "review",
        "UserProxy": "user",
        "Selector": "selector",
    }.get(agent, "note")
    if agent == "Coder" and content.lstrip().startswith("Fixed"):
        kind = "fix"
    if agent == "Executor" and (
        "exited with an error" in content or "Traceback (most recent call last)" in content
    ):
        kind = "error"
    return {
        "event": "message",
        "agent": agent,
        "kind": kind,
        "stage": STAGE_FOR_AGENT.get(agent, "Plan"),
        "content": content,
    }
