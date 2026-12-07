"""HTTP API.

The browser uploads a file, starts a run, and listens on
`/runs/{id}/stream` for server-sent events. Approval and follow-up
are the human-in-the-loop step.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.agents.live_runner import LiveModeError
from app.config import get_settings
from app.inspect_data import inspect_path
from app.pdf_report import write_report
from app.sample_data import write_sample_files
from app.sandbox import work_dir_for
from app.services.orchestrator import (
    RUNNING,
    approve_run,
    create_dataset,
    follow_up,
    get_dataset,
    launch_run,
    run_state,
    snapshot,
)

router = APIRouter()
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class RunRequest(BaseModel):
    dataset_id: str
    question: str = Field(min_length=8, max_length=2000)
    mode: str = "demo"
    team_mode: str = "round_robin"


class FollowUpRequest(BaseModel):
    question: str = Field(min_length=8, max_length=2000)


@router.get("/health")
async def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "sandbox_mode": settings.sandbox_mode,
        "rag_enabled": settings.enable_rag,
        "openai_configured": bool(settings.openai_api_key.strip()),
        "demo_ready": True,
    }


@router.post("/datasets")
async def upload_dataset(file: UploadFile = File(...)) -> dict:
    name = Path(file.filename or "sales.csv").name
    suffix = Path(name).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xlsm"}:
        raise HTTPException(status_code=400, detail="Upload a .csv or .xlsx file.")
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="That file is empty.")
    if len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Files over 20 MB are refused.")
    return await _store_dataset(name, payload)


@router.post("/datasets/sample")
async def use_sample() -> dict:
    settings = get_settings()
    if not settings.sample_csv.is_file():
        write_sample_files(settings.data_path)
    payload = settings.sample_csv.read_bytes()
    return await _store_dataset("sales_2026.csv", payload)


async def _store_dataset(name: str, payload: bytes) -> dict:
    settings = get_settings()
    uploads = settings.data_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    # The id is created with the row. Write the bytes first under a temp
    # name, then move them next to a real id once the row exists.
    from uuid import uuid4

    folder = uploads / uuid4().hex
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(payload)
    try:
        info = inspect_path(path)
    except Exception as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not read that file: {exc}") from exc
    dataset = await create_dataset(name, path, info)
    return _dataset_payload(dataset, info)


def _dataset_payload(dataset, info: dict) -> dict:
    return {
        "id": dataset.id,
        "filename": dataset.filename,
        "kind": dataset.kind,
        "row_count": dataset.row_count,
        "columns": info.get("columns", []),
        "sheet_names": info.get("sheet_names", []),
    }


@router.post("/runs")
async def create_run(body: RunRequest, request: Request) -> dict:
    if body.mode not in {"demo", "live"}:
        raise HTTPException(status_code=400, detail="mode must be demo or live.")
    if body.team_mode not in {"round_robin", "selector"}:
        raise HTTPException(status_code=400, detail="team_mode must be round_robin or selector.")
    if body.mode == "live" and not get_settings().openai_api_key.strip():
        raise HTTPException(
            status_code=400,
            detail="OPENAI_API_KEY is empty. Use demo mode, or add the key to .env.",
        )
    dataset = await get_dataset(body.dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Upload a dataset first.")
    try:
        run = await launch_run(request.app.state.hub, dataset.id, body.question, body.mode, body.team_mode)
    except LiveModeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": run.id, "status": run.status}


@router.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict:
    state = await run_state(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    return state


@router.get("/runs/{run_id}/stream")
async def stream_run(run_id: str, request: Request) -> StreamingResponse:
    attached = await snapshot(request.app.state.hub, run_id)
    if attached is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    state, queue = attached

    async def events():
        for message in state["messages"]:
            yield _sse("message", message)
        for artifact in state["artifacts"]:
            yield _sse("artifact", artifact)
        run = state["run"]
        if run["status"] not in RUNNING or queue is None:
            yield _sse("status", run)
            yield _sse("done", {"status": run["status"]})
            return
        while True:
            if await request.is_disconnected():
                break
            incoming = await queue.get()
            if incoming is None:
                yield _sse("done", {"status": "closed"})
                break
            yield _sse(str(incoming.get("event", "message")), incoming)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/runs/{run_id}/approve")
async def approve(run_id: str, request: Request) -> dict:
    try:
        return await approve_run(request.app.state.hub, run_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Run not found.") from None
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/runs/{run_id}/follow-up")
async def follow(run_id: str, body: FollowUpRequest, request: Request) -> dict:
    try:
        return await follow_up(request.app.state.hub, run_id, body.question)
    except KeyError:
        raise HTTPException(status_code=404, detail="Run not found.") from None
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LiveModeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/runs/{run_id}/artifacts/{filename}")
async def download_artifact(run_id: str, filename: str) -> FileResponse:
    path = _safe_file(run_id, filename)
    media = "application/octet-stream"
    if path.suffix.lower() == ".png":
        media = "image/png"
    elif path.suffix.lower() == ".csv":
        media = "text/csv"
    elif path.suffix.lower() == ".py":
        media = "text/x-python"
    elif path.suffix.lower() == ".pdf":
        media = "application/pdf"
    return FileResponse(path, media_type=media, filename=path.name)


@router.get("/runs/{run_id}/report.pdf")
async def report(run_id: str) -> FileResponse:
    state = await run_state(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    if not state.get("final_answer"):
        raise HTTPException(status_code=409, detail="There is no answer to export yet.")
    work = work_dir_for(run_id)
    charts = [work / name for name in ("category_drop.png", "region_contribution.png", "discount_change.png", "region_year.png")]
    charts = [chart for chart in charts if chart.is_file()]
    target = work / "report.pdf"
    write_report(target, state["question"], state["final_answer"], charts[:2])
    return FileResponse(target, media_type="application/pdf", filename="datapilot-report.pdf")


def _safe_file(run_id: str, filename: str) -> Path:
    if "/" in filename or "\\" in filename or filename.startswith("."):
        raise HTTPException(status_code=404, detail="File not found.")
    try:
        work = work_dir_for(run_id)
    except Exception as exc:
        raise HTTPException(status_code=404, detail="File not found.") from exc
    path = (work / filename).resolve()
    if path.parent != work.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="File not found.")
    return path


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"
