"""Start a run, stream its messages, and record the human's decision.

This is the web equivalent of a service class: routes stay thin and
call these functions.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path

from sqlalchemy import select

from app.agents.demo_runner import run_demo
from app.agents.human import human_says
from app.agents.live_runner import LiveModeError, run_live
from app.agents.review import explain_stop
from app.config import get_settings
from app.database import session_factory
from app.inspect_data import materialize_dataset
from app.models import Artifact, Dataset, Message, Run, utcnow
from app.rag import remember_finished_run
from app.sandbox import work_dir_for
from app.services.hub import RunHub

RUNNING = {"queued", "running"}


async def create_dataset(filename: str, stored_path: Path, info: dict) -> Dataset:
    dataset = Dataset(
        id=str(uuid.uuid4()),
        filename=filename,
        stored_path=str(stored_path),
        kind=str(info.get("kind", "csv")),
        row_count=int(info.get("row_count") or 0),
        meta_json=json.dumps(info),
    )
    async with session_factory()() as session:
        session.add(dataset)
        await session.commit()
        await session.refresh(dataset)
    return dataset


async def get_dataset(dataset_id: str) -> Dataset | None:
    async with session_factory()() as session:
        return await session.get(Dataset, dataset_id)


async def launch_run(hub: RunHub, dataset_id: str, question: str, mode: str, team_mode: str) -> Run:
    run = Run(
        id=str(uuid.uuid4()),
        dataset_id=dataset_id,
        question=question.strip(),
        status="running",
        mode=mode,
        team_mode=team_mode,
        stage="Ask",
    )
    async with session_factory()() as session:
        session.add(run)
        await session.commit()
        await session.refresh(run)
    _schedule(hub, run.id, followup=False)
    return run


def _schedule(hub: RunHub, run_id: str, followup: bool) -> None:
    task = asyncio.create_task(_execute(hub, run_id, followup))

    def _done(finished: asyncio.Task) -> None:
        if finished.cancelled():
            return
        error = finished.exception()
        if error is not None:
            # Already recorded when _execute handles it. Retrieving it
            # here stops asyncio from warning that nobody looked.
            return

    task.add_done_callback(_done)


async def _execute(hub: RunHub, run_id: str, followup: bool) -> None:
    delay = get_settings().demo_message_delay_ms / 1000
    try:
        async with session_factory()() as session:
            run = await session.get(Run, run_id)
            dataset = await session.get(Dataset, run.dataset_id) if run else None
        if run is None or dataset is None:
            return
        info = json.loads(dataset.meta_json or "{}")
        work = work_dir_for(run_id)
        if followup:
            await _clear_generated_files(hub, run_id, work)
        dataset_copy = _dataset_inside_sandbox(Path(dataset.stored_path), work, info)
        prior = run.final_answer or ""

        async def emit(event: dict) -> None:
            if event.get("event") == "message" and delay and run.mode == "demo":
                await asyncio.sleep(delay)
            await _record(hub, run_id, event)

        if run.mode == "live":
            outcome = await run_live(
                question=run.question,
                dataset=dataset_copy,
                work=work,
                info=info,
                team_mode=run.team_mode,
                prior_answer=prior if followup else "",
                emit=emit,
            )
        else:
            outcome = await run_demo(
                question=run.question,
                dataset=dataset_copy,
                work=work,
                info=info,
                team_mode=run.team_mode,
                followup=followup,
                emit=emit,
            )
        status = "awaiting_approval" if outcome.approved else "stopped"
        await _update_run(
            hub,
            run_id,
            status=status,
            stage="Answer",
            final_answer=outcome.answer,
            result=outcome.result,
            suggested=outcome.suggested_followup,
            error=None
            if outcome.approved
            else explain_stop(outcome.stop_reason, timed_out=outcome.timed_out),
        )
    except Exception as exc:
        message = str(exc) or exc.__class__.__name__
        await _update_run(hub, run_id, status="error", stage="Answer", error=message)
    finally:
        async with hub.lock:
            hub.publish(run_id, None)


async def _clear_generated_files(hub: RunHub, run_id: str, work: Path) -> None:
    """Drop the previous charts and tables so a follow-up shows its own files.

    The transcript stays. attempt_1.py stays, so the original error is
    still on disk. sales.csv is rewritten when the dataset is copied again.
    """

    keep = {"attempt_1.py", "sales.csv", "sales.xlsx"}
    async with hub.lock:
        async with session_factory()() as session:
            rows = (await session.scalars(select(Artifact).where(Artifact.run_id == run_id))).all()
            for row in rows:
                if row.filename in keep:
                    continue
                path = work / row.filename
                if path.is_file():
                    path.unlink()
                await session.delete(row)
            await session.commit()


def _dataset_inside_sandbox(source: Path, work: Path, info: dict) -> Path:
    """Copy the upload into the run folder and return the path agents should inspect."""

    materialize_dataset(source, work)
    sheets = info.get("sheet_names") or []
    if sheets and (work / "sales.xlsx").is_file():
        return work / "sales.xlsx"
    return work / "sales.csv"


async def _record(hub: RunHub, run_id: str, event: dict) -> None:
    async with hub.lock:
        async with session_factory()() as session:
            run = await session.get(Run, run_id)
            if run is None:
                return
            if event.get("event") == "message":
                current = await session.scalar(select(Message.seq).where(Message.run_id == run_id).order_by(Message.seq.desc()))
                seq = int(current or 0) + 1
                session.add(
                    Message(
                        run_id=run_id,
                        seq=seq,
                        agent=str(event.get("agent", "agent")),
                        kind=str(event.get("kind", "note")),
                        stage=str(event.get("stage", "Plan")),
                        content=str(event.get("content", "")),
                    )
                )
                run.stage = str(event.get("stage", run.stage))
                run.updated_at = utcnow()
                event = {**event, "seq": seq}
            elif event.get("event") == "artifact":
                filename = str(event["filename"])
                existing = await session.scalar(
                    select(Artifact).where(Artifact.run_id == run_id, Artifact.filename == filename)
                )
                if existing is None:
                    session.add(Artifact(run_id=run_id, filename=filename, kind=str(event.get("kind", "file"))))
                else:
                    await session.commit()
                    return
            await session.commit()
        hub.publish(run_id, event)


async def _update_run(
    hub: RunHub,
    run_id: str,
    *,
    status: str,
    stage: str,
    final_answer: str | None = None,
    result: dict | None = None,
    suggested: str | None = None,
    error: str | None = None,
) -> None:
    payload = {
        "event": "status",
        "status": status,
        "stage": stage,
        "final_answer": final_answer or "",
        "suggested_followup": suggested or "",
        "error": error or "",
    }
    async with hub.lock:
        async with session_factory()() as session:
            run = await session.get(Run, run_id)
            if run is None:
                return
            run.status = status
            run.stage = stage
            if final_answer:
                run.final_answer = final_answer
            if result is not None:
                run.result_json = json.dumps(result)
            if suggested:
                run.suggested_followup = suggested
            run.error = error
            run.updated_at = utcnow()
            await session.commit()
        hub.publish(run_id, payload)


async def snapshot(hub: RunHub, run_id: str):
    """History plus a live queue when the team is still working.

    The lock covers both the read and the subscribe, so a message cannot
    land in the gap between them.
    """

    async with hub.lock:
        async with session_factory()() as session:
            run = await session.get(Run, run_id)
            if run is None:
                return None
            messages = (
                await session.scalars(select(Message).where(Message.run_id == run_id).order_by(Message.seq))
            ).all()
            artifacts = (await session.scalars(select(Artifact).where(Artifact.run_id == run_id))).all()
            state = {
                "run": _run_dict(run),
                "messages": [_message_dict(message) for message in messages],
                "artifacts": [_artifact_dict(artifact) for artifact in artifacts],
            }
            status = state["run"]["status"]
        queue = hub.subscribe(run_id) if status in RUNNING else None
        return state, queue


async def approve_run(hub: RunHub, run_id: str) -> dict:
    async with session_factory()() as session:
        run = await session.get(Run, run_id)
        if run is None:
            raise KeyError(run_id)
        if run.status != "awaiting_approval":
            raise RuntimeError("This run is not waiting for approval.")
        dataset = await session.get(Dataset, run.dataset_id)
        info = json.loads(dataset.meta_json or "{}") if dataset else {}
        columns = [str(column) for column in info.get("columns", [])]
        answer = run.final_answer or ""
        question = run.question
        dataset_id = run.dataset_id
    text = await human_says("Approved by the business owner.")
    async with hub.lock:
        async with session_factory()() as session:
            run = await session.get(Run, run_id)
            current = await session.scalar(select(Message.seq).where(Message.run_id == run_id).order_by(Message.seq.desc()))
            seq = int(current or 0) + 1
            session.add(
                Message(run_id=run_id, seq=seq, agent="UserProxy", kind="user", stage="Answer", content=text)
            )
            run.status = "approved"
            run.stage = "Answer"
            run.updated_at = utcnow()
            await session.commit()
        hub.publish(
            run_id,
            {"event": "message", "seq": seq, "agent": "UserProxy", "kind": "user", "stage": "Answer", "content": text},
        )
        hub.publish(run_id, {"event": "status", "status": "approved", "stage": "Answer", "final_answer": answer})
    try:
        remember_finished_run(run_id, dataset_id, columns, question, answer)
    except Exception:
        # Memory is optional. A bad index must not undo the approval.
        pass
    return {"status": "approved", "message": text}


async def follow_up(hub: RunHub, run_id: str, question: str) -> dict:
    question = question.strip()
    if len(question) < 8:
        raise RuntimeError("Ask a full question so the planner has something to work with.")
    async with hub.lock:
        async with session_factory()() as session:
            run = await session.get(Run, run_id)
            if run is None:
                raise KeyError(run_id)
            if run.status in RUNNING:
                raise RuntimeError("The team is still working.")
            text = await human_says(question)
            current = await session.scalar(
                select(Message.seq).where(Message.run_id == run_id).order_by(Message.seq.desc())
            )
            seq = int(current or 0) + 1
            session.add(
                Message(run_id=run_id, seq=seq, agent="UserProxy", kind="user", stage="Ask", content=text)
            )
            run.question = question
            run.status = "running"
            run.stage = "Ask"
            run.error = None
            run.updated_at = utcnow()
            await session.commit()
            mode = run.mode
        hub.publish(
            run_id,
            {"event": "message", "seq": seq, "agent": "UserProxy", "kind": "user", "stage": "Ask", "content": text},
        )
        hub.publish(run_id, {"event": "status", "status": "running", "stage": "Ask", "final_answer": ""})
    if mode == "live":
        try:
            # Fail fast with the same message the live runner would raise,
            # before the background task leaves the request hanging.
            if not get_settings().openai_api_key.strip():
                raise LiveModeError(
                    "OPENAI_API_KEY is empty. Add it to .env for a live run, or switch the dashboard to demo mode."
                )
        except LiveModeError:
            await _update_run(hub, run_id, status="error", stage="Answer", error="OPENAI_API_KEY is empty.")
            async with hub.lock:
                hub.publish(run_id, None)
            raise
    _schedule(hub, run_id, followup=True)
    return {"status": "running", "question": question}


def _run_dict(run: Run) -> dict:
    return {
        "id": run.id,
        "dataset_id": run.dataset_id,
        "question": run.question,
        "status": run.status,
        "mode": run.mode,
        "team_mode": run.team_mode,
        "stage": run.stage,
        "final_answer": run.final_answer or "",
        "suggested_followup": run.suggested_followup or "",
        "error": run.error or "",
    }


def _message_dict(message: Message) -> dict:
    return {
        "seq": message.seq,
        "agent": message.agent,
        "kind": message.kind,
        "stage": message.stage,
        "content": message.content,
    }


def _artifact_dict(artifact: Artifact) -> dict:
    return {"filename": artifact.filename, "kind": artifact.kind}


async def run_state(run_id: str) -> dict | None:
    async with session_factory()() as session:
        run = await session.get(Run, run_id)
        if run is None:
            return None
        messages = (await session.scalars(select(Message).where(Message.run_id == run_id).order_by(Message.seq))).all()
        artifacts = (await session.scalars(select(Artifact).where(Artifact.run_id == run_id))).all()
        return {
            **_run_dict(run),
            "messages": [_message_dict(message) for message in messages],
            "artifacts": [_artifact_dict(artifact) for artifact in artifacts],
        }
