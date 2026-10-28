import pytest
from fastapi.testclient import TestClient
from focus_backend.app import app
from focus_backend import store
from focus_backend.email_policy import EmailDraft, EmailApprovalError, matching_contacts

H = {"X-Focus-Dev-Token": "test-secret"}

@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("FOCUS_DB_PATH", str(tmp_path / "focus.sqlite3"))
    monkeypatch.setenv("FOCUS_DEV_TOKEN", "test-secret")
    monkeypatch.setenv("FOCUS_ENABLE_DEMO_ENDPOINTS", "1")
    with TestClient(app) as client:
        yield client

def session(api):
    response = api.post("/v1/sessions", json={"client_session_id": "wearer"}, headers=H)
    assert response.status_code == 201
    return response.json()["id"]

def task(api, key, sid):
    response = api.post("/v1/tasks", json={"client_request_id":key,"session_id":sid},headers=H)
    assert response.status_code == 201
    return response.json()["id"]

def device(api, sid, state, playback=None):
    response = api.put(f"/v1/sessions/{sid}/state",headers=H,
                       json={"state":state,"playback_task_id":playback})
    assert response.status_code == 200

def test_background_work_does_not_block_wakeup(api):
    s = session(api)
    first = task(api,"first",s)
    api.post(f"/v1/demo/tasks/{first}/begin",headers=H)
    device(api,s,"sleeping")
    assert api.get(f"/v1/sessions/{s}/tap",headers=H).json()["action"] == "start_listening"
    second = task(api,"second",s)
    assert store.get_task(first)["state"] == "working"
    assert store.get_session(s)["foreground_task_id"] == second

def test_old_task_readback_does_not_cancel_new_work(api):
    s = session(api)
    old = task(api,"old",s)
    new = task(api,"new",s)
    api.post(f"/v1/demo/tasks/{new}/begin",headers=H)
    device(api,s,"speaking",old)
    assert api.get(f"/v1/sessions/{s}/tap",headers=H).json()["action"] == "stop_playback"
    assert store.get_task(new)["state"] == "working"
    device(api,s,"speaking",new)
    assert api.get(f"/v1/sessions/{s}/tap",headers=H).json()["action"] == "stop_foreground_and_request_cancel"

def test_duplicate_does_not_change_foreground(api):
    s = session(api)
    old = task(api,"old",s)
    new = task(api,"new",s)
    assert api.post("/v1/tasks",json={"client_request_id":"old","session_id":s},headers=H).status_code == 200
    assert store.get_session(s)["foreground_task_id"] == new

def test_waiting_for_approval_cannot_claim_cancel_verified(api):
    s = session(api)
    t = task(api,"waiting",s)
    api.post(f"/v1/demo/tasks/{t}/begin",headers=H)
    store.transition(t,store.WAITING)
    assert api.post(f"/v1/tasks/{t}/cancel",headers=H).json()["state"] == "cancellation_requested"

def test_notifications_hold_during_sleep_and_listening(api):
    s = session(api)
    t = task(api,"long",s)
    api.post(f"/v1/demo/tasks/{t}/begin",headers=H)
    device(api,s,"sleeping")
    api.post(f"/v1/demo/tasks/{t}/resolve",headers=H,json={"outcome":"completed_verified"})
    url=f"/v1/sessions/{s}/notifications"
    assert api.get(url,headers=H).json() == []
    device(api,s,"listening")
    assert api.get(url,headers=H).json() == []
    device(api,s,"idle")
    queued=api.get(url,headers=H).json()
    assert len(queued)==1
    assert queued[0]["state"]=="completed_verified"
    assert api.post(f"{url}/{queued[0]['id']}/ack",headers=H).status_code==204
    assert api.get(url,headers=H).json()==[]

def test_draft_send_needs_approved_exact_revision_and_identity():
    draft=EmailDraft("test@example.com","Hello")
    digest=draft.digest()
    with pytest.raises(EmailApprovalError):
        draft.approve_send(explicit_approval=True,authenticated=False,reviewed_digest=digest)
    approved=draft.approve_send(explicit_approval=True,authenticated=True,reviewed_digest=digest)
    assert approved.ready_to_send()
    assert not approved.revise(body="Updated").ready_to_send()
    assert not approved.revise(recipient="other@example.com").ready_to_send()

def test_contact_ambiguity_is_not_guessed():
    contacts=[("Alex Lee","one@example.com"),("Alex Lee","two@example.com")]
    assert len(matching_contacts("Alex",contacts))==2


def test_notifications_are_private_to_owning_session(api):
    one = session(api)
    response = api.post("/v1/sessions", json={"client_session_id":"other"}, headers=H)
    assert response.status_code == 201
    two = response.json()["id"]
    ident = task(api, "private-task", one)
    api.post(f"/v1/demo/tasks/{ident}/begin",headers=H)
    api.post(f"/v1/demo/tasks/{ident}/resolve", headers=H,
             json={"outcome":"completed_verified"})
    own = api.get(f"/v1/sessions/{one}/notifications", headers=H).json()
    assert len(own) == 1
    assert api.get(f"/v1/sessions/{two}/notifications",headers=H).json() == []
    assert api.post(
        f"/v1/sessions/{two}/notifications/{own[0]['id']}/ack", headers=H
    ).status_code == 404
    assert len(api.get(f"/v1/sessions/{one}/notifications", headers=H).json()) == 1
    assert api.put(f"/v1/sessions/{two}/state",headers=H,
                   json={"state":"speaking","playback_task_id":ident}).status_code == 404


def test_duplicate_request_id_cannot_be_reused_by_other_session(api):
    first = session(api)
    second = api.post("/v1/sessions",json={"client_session_id":"second"}, headers=H).json()["id"]
    original = task(api, "same-key", first)
    collision = api.post("/v1/tasks", headers=H,
                         json={"client_request_id":"same-key","session_id":second})
    assert collision.status_code == 409
    assert store.get_session(second)["foreground_task_id"] is None
    assert store.get_task(original)["session_id"] == first

@pytest.mark.parametrize('state', ['idle', 'listening', 'processing', 'speaking', 'sleeping'])
def test_playback_receipt_accepted_after_device_moves_on(api, state):
    sid = session(api)
    tid = task(api, 'receipt', sid)
    store.request_cancel(tid)
    notification = store.pending_notifications(sid)[0]
    device(api, sid, state)
    url = f"/v1/sessions/{sid}/notifications/{notification['id']}/ack"
    assert api.post(url, headers=H).status_code == 204
    assert api.post(url, headers=H).status_code == 204
    device(api, sid, 'idle')
    assert store.pending_notifications(sid) == []


def test_latest_status_replaces_stale_delivery_without_false_receipt(api):
    sid = session(api)
    tid = task(api, 'resolved', sid)
    store.transition(tid, store.WORKING)
    device(api, sid, 'sleeping')
    store.transition(tid, store.UNKNOWN)
    store.transition(tid, store.COMPLETED)
    device(api, sid, 'idle')
    pending = store.pending_notifications(sid)
    assert [n['state'] for n in pending] == [store.COMPLETED]
    with store.connect() as db:
        old = db.execute('SELECT acknowledged_at FROM notifications WHERE task_id = ? AND state = ?',
                         (tid, store.UNKNOWN)).fetchone()
        assert old['acknowledged_at'] is None
    assert api.post(f"/v1/sessions/{sid}/notifications/{pending[0]['id']}/ack", headers=H).status_code == 204
    assert store.pending_notifications(sid) == []


def test_standalone_simulator_task_has_no_undeliverable_notification(api):
    tid = api.post('/v1/tasks', headers=H, json={'client_request_id': 'standalone'}).json()['id']
    assert api.post(f'/v1/tasks/{tid}/cancel', headers=H).json()['state'] == store.CANCELED
    with store.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM notifications WHERE task_id = ?', (tid,)).fetchone()[0] == 0


def test_non_ascii_token_returns_authentication_error(api):
    assert api.get('/v1/tasks', headers={'X-Focus-Dev-Token': b'\xe9'}).status_code == 401
