"""SQLite-backed task ledger for the local Focus prototype.

The ledger records task IDs and truthful states, not dictated speech or email
content. Task transitions are atomic and all operations identify a specific task.
There is deliberately no global "cancel latest" gesture policy here.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from uuid import uuid4


RECEIVED = "received"
WORKING = "working"
WAITING = "waiting_for_approval"
CANCEL_REQUESTED = "cancellation_requested"
CANCELED = "canceled_verified"
COMPLETED = "completed_verified"
FAILED = "failed_confirmed"
UNKNOWN = "outcome_unknown"

FINAL_STATES = frozenset({CANCELED, COMPLETED, FAILED})
ALLOWED = {
    RECEIVED: {WORKING, CANCELED, FAILED},
    WORKING: {WAITING, CANCEL_REQUESTED, COMPLETED, FAILED, UNKNOWN},
    WAITING: {WORKING, CANCEL_REQUESTED, CANCELED, FAILED},
    CANCEL_REQUESTED: {CANCELED, COMPLETED, FAILED, UNKNOWN},
    UNKNOWN: {CANCELED, COMPLETED, FAILED},
    CANCELED: set(),
    COMPLETED: set(),
    FAILED: set(),
}


class TaskNotFound(Exception):
    pass


class InvalidTransition(Exception):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    location = Path(os.environ.get("FOCUS_DB_PATH", "focus-dev.sqlite3"))
    location.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(location), timeout=10)
    db.row_factory = sqlite3.Row
    try:
        yield db
    finally:
        db.close()


def initialize() -> None:
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                client_request_id TEXT NOT NULL UNIQUE,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at);
            """
        )
        db.commit()


def to_dict(row: sqlite3.Row) -> dict[str, str]:
    return dict(row)


def create_task(client_request_id: str) -> tuple[dict[str, str], bool]:
    """Return (task, was_created). Reusing the client key never creates a second task."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM tasks WHERE client_request_id = ?", (client_request_id,)
        ).fetchone()
        if row is not None:
            db.commit()
            return to_dict(row), False

        now = utc_now()
        task_id = str(uuid4())
        db.execute(
            "INSERT INTO tasks (id, client_request_id, state, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (task_id, client_request_id, RECEIVED, now, now),
        )
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        db.commit()
        return to_dict(row), True


def get_task(task_id: str) -> dict[str, str]:
    with connect() as db:
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise TaskNotFound(task_id)
    return to_dict(row)


def list_tasks() -> list[dict[str, str]]:
    with connect() as db:
        rows = db.execute("SELECT * FROM tasks ORDER BY created_at, id").fetchall()
    return [to_dict(row) for row in rows]


def transition(task_id: str, new_state: str) -> dict[str, str]:
    """Only a trustworthy provider/simulator outcome may advance a task."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            db.rollback()
            raise TaskNotFound(task_id)
        if new_state not in ALLOWED[row["state"]]:
            db.rollback()
            raise InvalidTransition(f"{row['state']} -> {new_state} not allowed")
        db.execute(
            "UPDATE tasks SET state = ?, updated_at = ? WHERE id = ?",
            (new_state, utc_now(), task_id),
        )
        result = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        db.commit()
    return to_dict(result)


def request_cancel(task_id: str) -> dict[str, str]:
    """Never treat a remote cancellation REQUEST as verified cancellation.

    A newly received task has not begun, so local cancellation is final.
    Working or approval-waiting tasks may have provider work in flight, so
    cancellation is only a request until separately confirmed. Unknown and
    terminal states are not silently reinterpreted.
    """
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            db.rollback()
            raise TaskNotFound(task_id)
        current = row["state"]
        if current == RECEIVED:
            new_state = CANCELED
        elif current in {WORKING, WAITING}:
            new_state = CANCEL_REQUESTED
        else:
            new_state = current
        if new_state != current:
            db.execute(
                "UPDATE tasks SET state = ?, updated_at = ? WHERE id = ?",
                (new_state, utc_now(), task_id),
            )
        result = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        db.commit()
    return to_dict(result)
