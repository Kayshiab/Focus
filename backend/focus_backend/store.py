"""Local SQLite ledger: task execution, device session, notification receipts.

Prototype-only: no personal data isolation and no external providers.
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
    WAITING: {WORKING, CANCEL_REQUESTED, FAILED},
    CANCEL_REQUESTED: {CANCELED, COMPLETED, FAILED, UNKNOWN},
    UNKNOWN: {CANCELED, COMPLETED, FAILED},
    CANCELED: set(), COMPLETED: set(), FAILED: set(),
}
DEVICE_STATES = frozenset({"idle", "listening", "processing", "speaking", "sleeping"})

class TaskNotFound(Exception):
    pass

class SessionNotFound(Exception):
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
        db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                client_request_id TEXT NOT NULL UNIQUE,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                session_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at);
            CREATE TABLE IF NOT EXISTS device_sessions (
                id TEXT PRIMARY KEY,
                client_session_id TEXT NOT NULL UNIQUE,
                state TEXT NOT NULL,
                foreground_task_id TEXT,
                playback_task_id TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                acknowledged_at TEXT,
                UNIQUE(task_id, state)
            );
            CREATE INDEX IF NOT EXISTS idx_notifications_pending
                ON notifications(acknowledged_at, created_at);
        """)
        # Upgrade early prototype databases created before tasks had owners.
        # Existing unassigned tasks remain legacy/local-only data.
        columns = {row["name"] for row in db.execute("PRAGMA table_info(tasks)")}
        if "session_id" not in columns:
            db.execute("ALTER TABLE tasks ADD COLUMN session_id TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_session ON tasks(session_id)")
        db.commit()


def as_dict(row: sqlite3.Row) -> dict:
    return dict(row)


def require_session(db: sqlite3.Connection, session_id: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM device_sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise SessionNotFound(session_id)
    return row


def create_session(client_session_id: str) -> tuple[dict, bool]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM device_sessions WHERE client_session_id = ?", (client_session_id,)).fetchone()
        if row is not None:
            db.commit()
            return as_dict(row), False
        ident, now = str(uuid4()), utc_now()
        db.execute("INSERT INTO device_sessions VALUES (?, ?, ?, ?, ?, ?)",
                   (ident, client_session_id, "idle", None, None, now))
        row = require_session(db, ident)
        db.commit()
        return as_dict(row), True


def get_session(session_id: str) -> dict:
    with connect() as db:
        return as_dict(require_session(db, session_id))


def update_device_state(session_id: str, state: str, playback_task_id: str | None = None) -> dict:
    if state not in DEVICE_STATES:
        raise InvalidTransition("Invalid device state")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        require_session(db, session_id)
        if state == "speaking" and playback_task_id is not None:
            row = db.execute("SELECT id FROM tasks WHERE id = ? AND session_id = ?",
                             (playback_task_id, session_id)).fetchone()
            if row is None:
                raise TaskNotFound(playback_task_id)
        else:
            playback_task_id = None
        db.execute("UPDATE device_sessions SET state = ?, playback_task_id = ?, "
                   "updated_at = ? WHERE id = ?",
                   (state, playback_task_id, utc_now(), session_id))
        result = require_session(db, session_id)
        db.commit()
        return as_dict(result)


def create_task(client_request_id: str, session_id: str | None = None) -> tuple[dict, bool]:
    """Idempotent task creation; only a genuinely new task can become foreground."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if session_id is not None:
            require_session(db, session_id)
        row = db.execute("SELECT * FROM tasks WHERE client_request_id = ?", (client_request_id,)).fetchone()
        if row is not None:
            if row["session_id"] != session_id:
                raise InvalidTransition("Request ID already used in a different session")
            db.commit()
            return as_dict(row), False
        ident, now = str(uuid4()), utc_now()
        db.execute("INSERT INTO tasks (id, client_request_id, state, created_at, updated_at, session_id) "
                   "VALUES (?, ?, ?, ?, ?, ?)", (ident, client_request_id, RECEIVED, now, now, session_id))
        if session_id is not None:
            # Important: changing foreground never changes existing task states.
            db.execute("UPDATE device_sessions SET foreground_task_id = ?, updated_at = ? "
                       "WHERE id = ?", (ident, now, session_id))
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (ident,)).fetchone()
        db.commit()
        return as_dict(row), True


def get_task(task_id: str) -> dict:
    with connect() as db:
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise TaskNotFound(task_id)
    return as_dict(row)


def list_tasks() -> list[dict]:
    with connect() as db:
        return [as_dict(r) for r in db.execute("SELECT * FROM tasks ORDER BY created_at, id")]


def _enqueue(db: sqlite3.Connection, task_id: str, state: str) -> None:
    # Standalone simulator tasks have no device to receive an update.
    owner = db.execute("SELECT session_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if owner is None or owner["session_id"] is None:
        return
    if state in FINAL_STATES or state == UNKNOWN:
        db.execute("INSERT OR IGNORE INTO notifications VALUES (?, ?, ?, ?, NULL)",
                   (str(uuid4()), task_id, state, utc_now()))


def transition(task_id: str, new_state: str) -> dict:
    """Simulator/provider evidence only, never a model's unsupported assertion."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise TaskNotFound(task_id)
        if new_state not in ALLOWED[row["state"]]:
            raise InvalidTransition(f"{row['state']} -> {new_state} not allowed")
        db.execute("UPDATE tasks SET state = ?, updated_at = ? WHERE id = ?",
                   (new_state, utc_now(), task_id))
        _enqueue(db, task_id, new_state)
        result = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        db.commit()
        return as_dict(result)


def request_cancel(task_id: str) -> dict:
    """Received can be canceled locally; work/approval waits need verified stop."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise TaskNotFound(task_id)
        current = row["state"]
        if current == RECEIVED:
            new_state = CANCELED
        elif current in {WORKING, WAITING}:
            new_state = CANCEL_REQUESTED
        else:
            new_state = current
        if new_state != current:
            db.execute("UPDATE tasks SET state = ?, updated_at = ? WHERE id = ?",
                       (new_state, utc_now(), task_id))
            _enqueue(db, task_id, new_state)
        result = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        db.commit()
        return as_dict(result)


def pending_notifications(session_id: str) -> list[dict]:
    """Don't send speech during sleeping, recording, speaking, or processing.

    Returning a notification never marks it spoken; the device ACKs after playback.
    """
    with connect() as db:
        session = require_session(db, session_id)
        if session["state"] != "idle":
            return []
        rows = db.execute("SELECT n.id, n.task_id, n.state, n.created_at "
                          "FROM notifications n JOIN tasks t ON n.task_id = t.id "
                          "WHERE n.acknowledged_at IS NULL AND t.session_id = ? "
                          "AND n.state = t.state "
                          "ORDER BY n.created_at, n.rowid", (session_id,)).fetchall()
        return [as_dict(r) for r in rows]


def acknowledge_notification(session_id: str, notification_id: str) -> bool:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        # A receipt describes completed playback, regardless of current device state.
        require_session(db, session_id)
        row = db.execute("SELECT n.id FROM notifications n "
                         "JOIN tasks t ON n.task_id = t.id "
                         "WHERE n.id = ? AND t.session_id = ?",
                         (notification_id, session_id)).fetchone()
        if row is None:
            return False
        db.execute("UPDATE notifications SET acknowledged_at = COALESCE(acknowledged_at, ?) "
                   "WHERE id = ?", (utc_now(), notification_id))
        db.commit()
        return True
