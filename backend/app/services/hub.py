"""In-memory fan-out for server-sent events.

The database is the record. The queue only wakes browsers that are
already listening. A lock keeps "write the row" and "subscribe" from
passing each other, so a late listener still sees the row in history
and an early listener still receives the wake-up.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict


class RunHub:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self._queues: dict[str, list[asyncio.Queue]] = defaultdict(list)

    def subscribe(self, run_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._queues[run_id].append(queue)
        return queue

    def publish(self, run_id: str, event: dict | None) -> None:
        for queue in list(self._queues.get(run_id, [])):
            queue.put_nowait(event)
