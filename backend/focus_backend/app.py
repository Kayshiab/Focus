"""Local-only Focus task API.

This does not run cloud AI, verify speakers, control taps, or send email.
Demo endpoints simulate provider evidence and are disabled by default.
"""

from __future__ import annotations

import os
import secrets
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field

from . import store


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.initialize()
    yield


app = FastAPI(
    title="Focus backend prototype",
    version="0.1.0",
    description="A local prototype task ledger. No real external services.",
    lifespan=lifespan,
)


def require_dev_token(x_focus_dev_token: str | None = Header(default=None)) -> None:
    """Fail closed until a token is explicitly configured."""
    expected = os.environ.get("FOCUS_DEV_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="Development token not configured")
    if not x_focus_dev_token or not secrets.compare_digest(
        x_focus_dev_token, expected
    ):
        raise HTTPException(status_code=401, detail="Invalid development token")


def require_demo() -> None:
    if os.environ.get("FOCUS_ENABLE_DEMO_ENDPOINTS") != "1":
        raise HTTPException(status_code=404, detail="Demo endpoints disabled")


class NewTask(BaseModel):
    client_request_id: str = Field(min_length=1, max_length=128)


class Task(BaseModel):
    id: str
    client_request_id: str
    state: str
    created_at: str
    updated_at: str


class DemoResolution(BaseModel):
    # Only simulated provider outcomes; do not use this route for real actions.
    outcome: Literal[
        "completed_verified", "failed_confirmed", "canceled_verified", "outcome_unknown"
    ]


def not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Task not found")


def advance(task_id: str, new_state: str) -> dict[str, str]:
    try:
        return store.transition(task_id, new_state)
    except store.TaskNotFound:
        raise not_found() from None
    except store.InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@app.get("/health")
def health() -> dict[str, str]:
    # Only proves the local API process is responsive, not cloud AI progress.
    return {"service": "focus-backend", "status": "responsive"}


@app.post("/v1/tasks", response_model=Task, dependencies=[Depends(require_dev_token)])
def create_task(payload: NewTask, response: Response) -> dict[str, str]:
    task, created = store.create_task(payload.client_request_id)
    response.status_code = 201 if created else 200
    return task


@app.get("/v1/tasks", response_model=list[Task], dependencies=[Depends(require_dev_token)])
def list_tasks() -> list[dict[str, str]]:
    return store.list_tasks()


@app.get(
    "/v1/tasks/{task_id}", response_model=Task, dependencies=[Depends(require_dev_token)]
)
def get_task(task_id: str) -> dict[str, str]:
    try:
        return store.get_task(task_id)
    except store.TaskNotFound:
        raise not_found() from None


@app.post(
    "/v1/tasks/{task_id}/cancel",
    response_model=Task,
    dependencies=[Depends(require_dev_token)],
)
def cancel_task(task_id: str) -> dict[str, str]:
    # Explicit task ID required. G01 tap selection remains an open design decision.
    try:
        return store.request_cancel(task_id)
    except store.TaskNotFound:
        raise not_found() from None


@app.post(
    "/v1/demo/tasks/{task_id}/begin",
    response_model=Task,
    dependencies=[Depends(require_dev_token), Depends(require_demo)],
)
def demo_begin(task_id: str) -> dict[str, str]:
    """Pretend a remote service accepted work; only available in local demos."""
    return advance(task_id, store.WORKING)


@app.post(
    "/v1/demo/tasks/{task_id}/resolve",
    response_model=Task,
    dependencies=[Depends(require_dev_token), Depends(require_demo)],
)
def demo_resolve(task_id: str, payload: DemoResolution) -> dict[str, str]:
    """Simulate a provider-reported result; never evidence of a real action."""
    return advance(task_id, payload.outcome)
