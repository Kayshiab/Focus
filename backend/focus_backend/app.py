"""Local-only Focus API. Optional Gemini voice experiment; wearable audio and email are not wired."""
from __future__ import annotations
import os
import secrets
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field
from . import policy, store


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.initialize()
    yield


app = FastAPI(title="Focus backend prototype", version="0.2.0",
              description="Local-only task and device-session simulation", lifespan=lifespan)


def require_dev_token(x_focus_dev_token: str | None = Header(default=None)) -> None:
    expected = os.environ.get("FOCUS_DEV_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="Development token not configured")
    if not x_focus_dev_token or not secrets.compare_digest(x_focus_dev_token.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid development token")


def require_demo() -> None:
    if os.environ.get("FOCUS_ENABLE_DEMO_ENDPOINTS") != "1":
        raise HTTPException(status_code=404, detail="Demo endpoints disabled")


class NewTask(BaseModel):
    client_request_id: str = Field(min_length=1, max_length=128)
    session_id: str | None = None

class Task(BaseModel):
    id: str
    client_request_id: str
    state: str
    created_at: str
    updated_at: str

class NewSession(BaseModel):
    client_session_id: str = Field(min_length=1, max_length=128)

class DeviceState(BaseModel):
    state: Literal["idle", "listening", "processing", "speaking", "sleeping"]
    playback_task_id: str | None = None

class Session(BaseModel):
    id: str
    client_session_id: str
    state: str
    foreground_task_id: str | None
    playback_task_id: str | None
    updated_at: str

class Notification(BaseModel):
    id: str
    task_id: str
    state: str
    created_at: str

class TapResult(BaseModel):
    action: str
    foreground_task_id: str | None

class DemoResolution(BaseModel):
    outcome: Literal["completed_verified", "failed_confirmed", "canceled_verified", "outcome_unknown"]


def error(exc: Exception) -> HTTPException:
    if isinstance(exc, (store.TaskNotFound, store.SessionNotFound)):
        return HTTPException(status_code=404, detail="Not found")
    if isinstance(exc, store.InvalidTransition):
        return HTTPException(status_code=409, detail=str(exc))
    raise exc


def advance(task_id: str, new_state: str) -> dict:
    try:
        return store.transition(task_id, new_state)
    except (store.TaskNotFound, store.InvalidTransition) as exc:
        raise error(exc) from None


@app.get("/health")
def health() -> dict[str, str]:
    # This is only process liveness; it does not assert AI or provider progress.
    return {"service": "focus-backend", "status": "responsive"}


@app.post("/v1/sessions", response_model=Session, dependencies=[Depends(require_dev_token)])
def create_session(payload: NewSession, response: Response) -> dict:
    session, created = store.create_session(payload.client_session_id)
    response.status_code = 201 if created else 200
    return session


@app.get("/v1/sessions/{session_id}", response_model=Session,
         dependencies=[Depends(require_dev_token)])
def get_session(session_id: str) -> dict:
    try:
        return store.get_session(session_id)
    except store.SessionNotFound as exc:
        raise error(exc) from None


@app.put("/v1/sessions/{session_id}/state", response_model=Session,
         dependencies=[Depends(require_dev_token)])
def report_device_state(session_id: str, payload: DeviceState) -> dict:
    """Device/simulator reports state; server does NOT verify microphone is open."""
    try:
        return store.update_device_state(session_id, payload.state, payload.playback_task_id)
    except (store.SessionNotFound, store.TaskNotFound) as exc:
        raise error(exc) from None


@app.get("/v1/sessions/{session_id}/tap", response_model=TapResult,
         dependencies=[Depends(require_dev_token)])
def tap_policy(session_id: str) -> dict:
    """Advisory policy only. Firmware must handle local STOP even when offline."""
    try:
        session = store.get_session(session_id)
    except store.SessionNotFound as exc:
        raise error(exc) from None
    foreground = session["foreground_task_id"]
    current = store.get_task(foreground)["state"] if foreground else None
    return {"action": policy.decide_tap(
                session["state"], current,
                playing_foreground=(foreground is not None and
                    session["playback_task_id"] == foreground)),
            "foreground_task_id": foreground}


@app.post("/v1/tasks", response_model=Task, dependencies=[Depends(require_dev_token)])
def create_task(payload: NewTask, response: Response) -> dict:
    try:
        task, created = store.create_task(payload.client_request_id, payload.session_id)
    except (store.SessionNotFound, store.InvalidTransition) as exc:
        raise error(exc) from None
    response.status_code = 201 if created else 200
    return task


@app.get("/v1/tasks", response_model=list[Task], dependencies=[Depends(require_dev_token)])
def list_tasks() -> list[dict]:
    return store.list_tasks()


@app.get("/v1/tasks/{task_id}", response_model=Task, dependencies=[Depends(require_dev_token)])
def get_task(task_id: str) -> dict:
    try:
        return store.get_task(task_id)
    except store.TaskNotFound as exc:
        raise error(exc) from None


@app.post("/v1/tasks/{task_id}/cancel", response_model=Task,
          dependencies=[Depends(require_dev_token)])
def cancel_task(task_id: str) -> dict:
    try:
        return store.request_cancel(task_id)
    except store.TaskNotFound as exc:
        raise error(exc) from None


@app.get("/v1/sessions/{session_id}/notifications", response_model=list[Notification],
         dependencies=[Depends(require_dev_token)])
def get_notifications(session_id: str) -> list[dict]:
    try:
        return store.pending_notifications(session_id)
    except store.SessionNotFound as exc:
        raise error(exc) from None


@app.post("/v1/sessions/{session_id}/notifications/{notification_id}/ack",
          status_code=204, dependencies=[Depends(require_dev_token)])
def ack_notification(session_id: str, notification_id: str) -> Response:
    """Only the device calls this *after* successful playback."""
    try:
        found = store.acknowledge_notification(session_id, notification_id)
    except (store.SessionNotFound, store.InvalidTransition) as exc:
        raise error(exc) from None
    if not found:
        raise HTTPException(status_code=404, detail="Notification not found")
    return Response(status_code=204)


@app.post("/v1/demo/tasks/{task_id}/begin", response_model=Task,
          dependencies=[Depends(require_dev_token), Depends(require_demo)])
def demo_begin(task_id: str) -> dict:
    return advance(task_id, store.WORKING)


@app.post("/v1/demo/tasks/{task_id}/resolve", response_model=Task,
          dependencies=[Depends(require_dev_token), Depends(require_demo)])
def demo_resolve(task_id: str, payload: DemoResolution) -> dict:
    return advance(task_id, payload.outcome)


# Voice is isolated from task state and consequential actions.
from .voice.routes import router as voice_router
app.include_router(voice_router)
