"""Deterministic provisional tap policy; firmware must enforce local STOP."""
from __future__ import annotations

def decide_tap(device_state: str, foreground_task_state: str | None,
               *, playing_foreground: bool = False) -> str:
    if device_state in {"idle", "sleeping"}:
        return "start_listening"
    if device_state == "listening":
        return "stop_local_capture"
    if device_state == "speaking" and not playing_foreground:
        return "stop_playback"
    if device_state in {"speaking", "processing"} and foreground_task_state in {
        "received", "working", "waiting_for_approval", "cancellation_requested"
    }:
        return "stop_foreground_and_request_cancel"
    return "start_listening" if device_state == "processing" else "stop_playback"
