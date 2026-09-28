"""The board for the people who answer for a department: what Poiesis is building for it, what
waits for their decision, what is running, how delivery is going; and every run's lines as they
are said, so that the board keeps itself up to date.

    GET /api/executive?department=finance&days=30    the board
    GET /api/executive/departments                   the departments known here
    PUT /api/runs/{id}/department                    say which department a run is for
    WS  /ws/portfolio                                every run's lines, each with its run, its
                                                     department and what it means
"""
from __future__ import annotations

import asyncio
import contextlib
import time

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from .. import portfolio
from ..events import emit, subscribe_all
from ..graph import engine
from ..workspace import deployment as runtime

router = APIRouter(tags=["executive"])

_synced = 0.0
SYNC_EVERY = 20          # seconds between looks at what Docker is really running


async def _sync() -> None:
    """The deployments table is the platform's claim; Docker knows. Asked at most now and then."""
    global _synced
    if time.monotonic() - _synced < SYNC_EVERY:
        return
    _synced = time.monotonic()
    with contextlib.suppress(Exception):     # Docker being away must not blank the board
        await asyncio.wait_for(runtime.sync_statuses(), timeout=20)


@router.get("/api/executive")
async def board(department: str = "all", days: int = Query(30, ge=1, le=365)):
    await _sync()
    view = await asyncio.to_thread(portfolio.view, department, days)
    return {**view, "engine": engine.stats()}


@router.get("/api/executive/departments")
async def departments():
    return [{"key": d["key"], "title": d["title"], "library": d.get("library")} for d in portfolio.departments()]


class DepartmentIn(BaseModel):
    department: str


@router.put("/api/runs/{run_id}/department")
async def set_department(run_id: str, body: DepartmentIn):
    try:
        done = await asyncio.to_thread(portfolio.set_department, run_id, body.department)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if done is None:
        raise HTTPException(404, "run not found")
    title = next((d["title"] for d in portfolio.departments() if d["key"] == body.department), body.department)
    await emit(run_id, f"This idea is {title}'s", agent="governance", data=done)
    return done


@router.websocket("/ws/portfolio")
async def portfolio_stream(websocket: WebSocket):
    await websocket.accept()

    async def pump():
        async for event in subscribe_all():
            await websocket.send_json(await asyncio.to_thread(portfolio.told, event))

    task = asyncio.create_task(pump())
    try:
        while True:
            await websocket.receive_text()  # keepalive from the client
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
