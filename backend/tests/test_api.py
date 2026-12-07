"""HTTP demo run: upload, stream, approve, follow up. No network calls."""

from __future__ import annotations

import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import init_db
from app.main import app
from app.services.hub import RunHub
from tests.conftest import sample_csv

QUESTION = (
    "Which category had the biggest revenue drop in September vs August, "
    "and which region caused most of it?"
)


@pytest.fixture
async def client():
    await init_db()
    app.state.hub = RunHub()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def _events(http: AsyncClient, run_id: str) -> list[tuple[str, dict]]:
    found: list[tuple[str, dict]] = []

    async def read() -> None:
        async with http.stream("GET", f"/api/runs/{run_id}/stream") as response:
            assert response.status_code == 200
            buffer = ""
            async for chunk in response.aiter_text():
                buffer += chunk
                while "\n\n" in buffer:
                    raw, buffer = buffer.split("\n\n", 1)
                    event = "message"
                    data = ""
                    for line in raw.split("\n"):
                        if line.startswith("event:"):
                            event = line.split(":", 1)[1].strip()
                        elif line.startswith("data:"):
                            data += line.split(":", 1)[1].strip()
                    if not data:
                        continue
                    found.append((event, json.loads(data)))
                    if event == "done":
                        return

    await asyncio.wait_for(read(), timeout=60)
    return found


@pytest.mark.asyncio
async def test_demo_stream_approve_and_follow_up(client: AsyncClient):
    health = await client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    upload = await client.post(
        "/api/datasets",
        files={"file": ("sales_2026.csv", sample_csv().read_bytes(), "text/csv")},
    )
    assert upload.status_code == 200
    body = upload.json()
    assert "category" in body["columns"]
    assert body["row_count"] > 100

    refused = await client.post(
        "/api/runs",
        json={"dataset_id": body["id"], "question": QUESTION, "mode": "live", "team_mode": "round_robin"},
    )
    assert refused.status_code == 400

    created = await client.post(
        "/api/runs",
        json={"dataset_id": body["id"], "question": QUESTION, "mode": "demo", "team_mode": "round_robin"},
    )
    assert created.status_code == 200
    run_id = created.json()["id"]
    events = await _events(client, run_id)
    messages = [payload for name, payload in events if name == "message"]
    kinds = [message["kind"] for message in messages]
    assert "error" in kinds
    assert "fix" in kinds
    assert any("Decision: APPROVED" in message["content"] for message in messages)
    names = {payload["filename"] for name, payload in events if name == "artifact"}
    assert "category_drop.png" in names
    assert "analysis.py" in names

    chart = await client.get(f"/api/runs/{run_id}/artifacts/category_drop.png")
    assert chart.status_code == 200
    assert chart.content.startswith(b"\x89PNG")
    script = await client.get(f"/api/runs/{run_id}/artifacts/analysis.py")
    assert script.status_code == 200
    assert b"unit_price" in script.content
    missing = await client.get(f"/api/runs/{run_id}/artifacts/..%2F..%2Fetc%2Fpasswd")
    assert missing.status_code == 404

    state = await client.get(f"/api/runs/{run_id}")
    assert state.json()["status"] == "awaiting_approval"
    assert "Electronics" in state.json()["final_answer"]
    assert "South" in state.json()["final_answer"]

    report = await client.get(f"/api/runs/{run_id}/report.pdf")
    assert report.status_code == 200
    assert report.content.startswith(b"%PDF")

    approved = await client.post(f"/api/runs/{run_id}/approve")
    assert approved.status_code == 200
    assert approved.json()["message"] == "Approved by the business owner."

    follow = await client.post(
        f"/api/runs/{run_id}/follow-up",
        json={"question": "Did discounts on EarBuds X2 change between August and September?"},
    )
    assert follow.status_code == 200
    follow_events = await _events(client, run_id)
    text = " ".join(payload.get("content", "") for name, payload in follow_events if name == "message")
    assert "EarBuds" in text or "discount" in text.lower()
    done = await client.get(f"/api/runs/{run_id}")
    assert done.json()["status"] == "awaiting_approval"
    assert "25" in done.json()["final_answer"] or "%" in done.json()["final_answer"]
