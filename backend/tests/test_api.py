"""Prototype contract tests: no real email, voice, or external service calls."""

import pytest
from fastapi.testclient import TestClient

from focus_backend.app import app


HEADERS = {"X-Focus-Dev-Token": "test-secret"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("FOCUS_DB_PATH", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setenv("FOCUS_DEV_TOKEN", "test-secret")
    monkeypatch.setenv("FOCUS_ENABLE_DEMO_ENDPOINTS", "1")
    with TestClient(app) as client:
        yield client


def create(client, key):
    result = client.post(
        "/v1/tasks", headers=HEADERS, json={"client_request_id": key}
    )
    assert result.status_code == 201
    return result.json()


def test_health_does_not_claim_cloud_health(client):
    assert client.get("/health").json() == {
        "service": "focus-backend", "status": "responsive"
    }


def test_authentication_fails_closed(client, monkeypatch):
    assert client.get("/v1/tasks").status_code == 401
    assert client.get("/v1/tasks", headers={"X-Focus-Dev-Token": "wrong"}).status_code == 401
    monkeypatch.delenv("FOCUS_DEV_TOKEN")
    assert client.get("/v1/tasks", headers=HEADERS).status_code == 503


def test_duplicate_client_request_is_same_task(client):
    task = create(client, "request-1")
    again = client.post(
        "/v1/tasks", json={"client_request_id": "request-1"}, headers=HEADERS
    )
    assert again.status_code == 200
    assert again.json()["id"] == task["id"]
    assert len(client.get("/v1/tasks", headers=HEADERS).json()) == 1


def test_new_request_does_not_cancel_existing_work(client):
    first = create(client, "first")
    assert client.post(
        f"/v1/demo/tasks/{first['id']}/begin", headers=HEADERS
    ).json()["state"] == "working"
    second = create(client, "second")
    assert client.get(
        f"/v1/tasks/{first['id']}", headers=HEADERS
    ).json()["state"] == "working"
    assert client.get(
        f"/v1/tasks/{second['id']}", headers=HEADERS
    ).json()["state"] == "received"


def test_cancel_only_selected_task_and_does_not_claim_remote_stop(client):
    first = create(client, "first")
    second = create(client, "second")
    client.post(f"/v1/demo/tasks/{first['id']}/begin", headers=HEADERS)
    stopped = client.post(f"/v1/tasks/{first['id']}/cancel", headers=HEADERS)
    assert stopped.json()["state"] == "cancellation_requested"
    assert client.get(
        f"/v1/tasks/{second['id']}", headers=HEADERS
    ).json()["state"] == "received"
    # Even after a stop request, a provider might have completed the work.
    resolved = client.post(
        f"/v1/demo/tasks/{first['id']}/resolve",
        headers=HEADERS,
        json={"outcome": "completed_verified"},
    )
    assert resolved.json()["state"] == "completed_verified"


def test_local_unstarted_task_cancels_without_external_action(client):
    task = create(client, "draft")
    result = client.post(f"/v1/tasks/{task['id']}/cancel", headers=HEADERS)
    assert result.json()["state"] == "canceled_verified"


def test_waiting_for_approval_cancellation_requires_verification(client):
    task = create(client, "waiting-for-approval")
    client.post(f"/v1/demo/tasks/{task['id']}/begin", headers=HEADERS)
    # The underlying service may still be active while waiting for approval.
    from focus_backend import store
    waiting = store.transition(task["id"], store.WAITING)
    assert waiting["state"] == "waiting_for_approval"
    requested = client.post(f"/v1/tasks/{task['id']}/cancel", headers=HEADERS)
    assert requested.status_code == 200
    assert requested.json()["state"] == "cancellation_requested"
    confirmed = client.post(
        f"/v1/demo/tasks/{task['id']}/resolve",
        headers=HEADERS, json={"outcome": "canceled_verified"},
    )
    assert confirmed.json()["state"] == "canceled_verified"


def test_unknown_outcome_must_not_be_called_failure_or_retried(client):
    task = create(client, "uncertain")
    client.post(f"/v1/demo/tasks/{task['id']}/begin", headers=HEADERS)
    result = client.post(
        f"/v1/demo/tasks/{task['id']}/resolve",
        headers=HEADERS,
        json={"outcome": "outcome_unknown"},
    )
    assert result.json()["state"] == "outcome_unknown"
    assert client.post(
        f"/v1/tasks/{task['id']}/cancel", headers=HEADERS
    ).json()["state"] == "outcome_unknown"
    assert client.post(
        f"/v1/demo/tasks/{task['id']}/resolve",
        headers=HEADERS, json={"outcome": "completed_verified"},
    ).json()["state"] == "completed_verified"


def test_terminal_task_does_not_change_or_cancel_older_task(client):
    first = create(client, "older")
    second = create(client, "newer")
    client.post(f"/v1/tasks/{second['id']}/cancel", headers=HEADERS)
    assert client.post(
        f"/v1/tasks/{second['id']}/cancel", headers=HEADERS
    ).json()["state"] == "canceled_verified"
    assert client.get(
        f"/v1/tasks/{first['id']}", headers=HEADERS
    ).json()["state"] == "received"
    assert client.post(
        f"/v1/demo/tasks/{second['id']}/begin", headers=HEADERS
    ).status_code == 409


def test_demo_routes_disabled_by_default(client, monkeypatch):
    task = create(client, "demo-disabled")
    monkeypatch.setenv("FOCUS_ENABLE_DEMO_ENDPOINTS", "0")
    assert client.post(
        f"/v1/demo/tasks/{task['id']}/begin", headers=HEADERS
    ).status_code == 404


def test_status_survives_client_reconnect(client):
    task = create(client, "persist")
    with TestClient(app) as next_connection:
        result = next_connection.get(f"/v1/tasks/{task['id']}", headers=HEADERS)
    assert result.status_code == 200
    assert result.json()["id"] == task["id"]
