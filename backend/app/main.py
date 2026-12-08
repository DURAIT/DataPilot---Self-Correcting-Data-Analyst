"""DataPilot API.

Start it from the backend folder:

    uvicorn app.main:app --reload --port 8000

On Windows, uvicorn --reload switches the process to the Selector event
loop, which cannot start asyncio subprocesses. The sandbox does not use
that API: it runs the script with subprocess.run on a worker thread,
stdin closed, and Matplotlib forced onto the Agg backend. The policy
below still prefers Proactor for anything else that spawns a process.
"""

from __future__ import annotations

import asyncio
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.config import get_settings
from app.database import dispose_db, init_db
from app.services.hub import RunHub

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.data_path.mkdir(parents=True, exist_ok=True)
    settings.sandbox_path.mkdir(parents=True, exist_ok=True)
    await init_db()
    app.state.hub = RunHub()
    yield
    await dispose_db()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="DataPilot", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router, prefix="/api")
    return app


app = create_app()
