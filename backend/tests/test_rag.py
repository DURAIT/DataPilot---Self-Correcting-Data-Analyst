"""Optional FAISS + NetworkX memory stays off unless the flag is set."""

from __future__ import annotations

import json

from app.rag import AnalysisMemory, search_memory


def test_search_is_a_no_op_when_the_flag_is_off(monkeypatch):
    monkeypatch.setenv("ENABLE_RAG", "false")
    payload = json.loads(search_memory("electronics drop"))
    assert payload["enabled"] is False


def test_index_links_columns_and_finds_a_past_answer(monkeypatch, tmp_path):
    monkeypatch.setenv("ENABLE_RAG", "true")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    memory = AnalysisMemory()
    memory.remember_dataset("sales", ["order_date", "region", "category", "product", "units", "unit_price", "discount"])
    memory.remember_run(
        "run-1",
        "sales",
        "Which category had the biggest revenue drop in September?",
        "Electronics had the biggest drop and the South caused most of it.",
    )
    matches = memory.search("biggest category drop September")
    assert matches
    assert "Electronics" in matches[0]["text"]
    assert memory.graph.has_edge("dataset:sales", "column:region")
    # A new object reads the same files back.
    again = AnalysisMemory()
    assert again.graph.has_node("run:run-1")
    assert again.search("September drop")
