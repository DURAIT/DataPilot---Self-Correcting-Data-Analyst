"""Optional memory of past analyses.

Off unless ENABLE_RAG=true. When it is on, two small indexes are kept
on disk:

* a NetworkX graph linking datasets, columns, runs, and questions
* a FAISS index of those questions, using a local word hash as the
  vector so this works with no extra API key

This is a memory aid for the Planner, not the source of the numbers.
The numbers still come from the sandbox script.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import networkx as nx

from app.config import get_settings

DIM = 128


def _store_dir() -> Path:
    path = get_settings().data_path / "rag"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _embed(text: str):
    import numpy as np

    vector = np.zeros(DIM, dtype="float32")
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        digest = int(hashlib.sha256(token.encode()).hexdigest(), 16)
        vector[digest % DIM] += 1.0
    norm = float(np.linalg.norm(vector))
    if norm:
        vector /= norm
    return vector


class AnalysisMemory:
    def __init__(self) -> None:
        self.graph = nx.Graph()
        self.texts: list[str] = []
        self.labels: list[str] = []
        self._load()

    def _graph_path(self) -> Path:
        return _store_dir() / "knowledge.json"

    def _text_path(self) -> Path:
        return _store_dir() / "passages.json"

    def _load(self) -> None:
        if self._graph_path().exists():
            data = json.loads(self._graph_path().read_text(encoding="utf-8"))
            self.graph = nx.node_link_graph(data, edges="links")
        if self._text_path().exists():
            saved = json.loads(self._text_path().read_text(encoding="utf-8"))
            self.texts = list(saved.get("texts", []))
            self.labels = list(saved.get("labels", []))

    def _save(self) -> None:
        graph_data = nx.node_link_data(self.graph, edges="links")
        self._graph_path().write_text(json.dumps(graph_data), encoding="utf-8")
        self._text_path().write_text(
            json.dumps({"texts": self.texts, "labels": self.labels}),
            encoding="utf-8",
        )

    def remember_dataset(self, dataset_id: str, columns: list[str]) -> None:
        dataset_node = f"dataset:{dataset_id}"
        self.graph.add_node(dataset_node, kind="dataset")
        for column in columns:
            column_node = f"column:{column}"
            self.graph.add_node(column_node, kind="column")
            self.graph.add_edge(dataset_node, column_node, relation="has_column")
        passage = "Dataset columns: " + ", ".join(columns)
        self._add_passage(dataset_node, passage)
        self._save()

    def remember_run(self, run_id: str, dataset_id: str, question: str, answer: str) -> None:
        run_node = f"run:{run_id}"
        self.graph.add_node(run_node, kind="run", question=question)
        self.graph.add_edge(run_node, f"dataset:{dataset_id}", relation="used_dataset")
        passage = f"Question: {question}\nAnswer: {answer}"
        self._add_passage(run_node, passage)
        self._save()

    def _add_passage(self, label: str, text: str) -> None:
        if label in self.labels:
            index = self.labels.index(label)
            self.texts[index] = text
            return
        self.labels.append(label)
        self.texts.append(text)

    def search(self, query: str, limit: int = 3) -> list[dict[str, str]]:
        if not self.texts:
            return []
        import faiss
        import numpy as np

        matrix = np.vstack([_embed(text) for text in self.texts])
        index = faiss.IndexFlatIP(DIM)
        index.add(matrix)
        scores, ids = index.search(_embed(query).reshape(1, -1), min(limit, len(self.texts)))
        found: list[dict[str, str]] = []
        for score, row in zip(scores[0], ids[0]):
            if row < 0:
                continue
            label = self.labels[int(row)]
            neighbors = []
            if label in self.graph:
                neighbors = [node for node in self.graph.neighbors(label) if str(node).startswith("column:")]
            found.append(
                {
                    "label": label,
                    "score": f"{float(score):.3f}",
                    "text": self.texts[int(row)],
                    "related_columns": ", ".join(node.split(":", 1)[1] for node in neighbors),
                }
            )
        return found


def search_memory(query: str) -> str:
    if not get_settings().enable_rag:
        return json.dumps({"enabled": False, "note": "RAG is off. Set ENABLE_RAG=true to index past analyses."})
    memory = AnalysisMemory()
    return json.dumps({"enabled": True, "matches": memory.search(query)})


def remember_finished_run(run_id: str, dataset_id: str, columns: list[str], question: str, answer: str) -> None:
    if not get_settings().enable_rag:
        return
    memory = AnalysisMemory()
    memory.remember_dataset(dataset_id, columns)
    memory.remember_run(run_id, dataset_id, question, answer)
