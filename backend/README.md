# Focus backend — provisional V1 v0.2

This branch now includes a local-only backend task ledger and simulated device sessions.

## Implemented prototype behavior

- Separate device state from task state. Backend task records survive session changes.
- Idle or sleeping tap starts a new conversation even when cloud work is ongoing.
- A tap during active foreground processing requests cancellation of that task only;
  a tap during another task's spoken update stops playback only.
- Store important verified/uncertain task updates and queue them until the simulated
  device is idle; updates remain pending until a playback acknowledgment.
- Email policy helpers prevent send approval without explicit authentication
  and approval of the exact recipient and draft revision. **No real email can send.**
- An optional fixed-capacity audio chunk queue exists as portable C++ logic.
  It is **RAM only**, not integrated into ESP32 microphone/Wi-Fi hardware,
  and **cannot** preserve speech through power loss.
- Tests for task, notification, approval, and tap policies (Python and portable C++).

## Astra's next milestone: Gemini Live voice

The **approved build handoff** is [Gemini Live backend implementation plan](../docs/gemini-live-backend-handoff.md).
It specifies **Option A now** (one configurable AI provider, Gemini first), a
small replaceable voice adapter, computer microphone/speaker proof first, and
XIAO integration only after the computer demo works. Automatic multi-model
selection (**Option B**) is deferred. This plan is **documentation only**;
no Gemini integration is implemented in this branch yet.

## Important unfinished work

No cloud AI API, streaming speech-to-text, actual device firmware, real device
authentication, account-isolated notifications, contact integration, Gmail OAuth
or verified email sending is implemented. The task API uses a shared development
token; task and notification access still uses a single shared token; session-scoped
notification filtering is not equivalent to account authentication.
This remains suitable only for a single-user local simulation. Do not deploy it publicly or use real private
conversation content. Goldfish defaults remain revisable; see
[implementation defaults](../docs/v1-implementation-defaults.md).

## Run locally

Requires Python 3.11+ on a development computer.

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
export FOCUS_DEV_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export FOCUS_DB_PATH="focus-dev.sqlite3"
export FOCUS_ENABLE_DEMO_ENDPOINTS="1"  # local simulator ONLY
uvicorn focus_backend.app:app --host 127.0.0.1 --port 8000 &
FOCUS_SERVER_PID=$!
```

For a quick manual request, use the **same terminal**, which already has the
development token exported. Run:

```bash
curl http://127.0.0.1:8000/health
curl -H "X-Focus-Dev-Token: $FOCUS_DEV_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"client_request_id":"my-first-demo-1"}' \
  http://127.0.0.1:8000/v1/tasks
```

When finished, stop the local server with `kill "$FOCUS_SERVER_PID"`.
Alternatively, run `uvicorn` in the foreground and supply the **same**
development token in any separate terminal; environment variables are not
automatically shared between terminal windows.

Use the returned task ID with `GET /v1/tasks/{id}` and
`POST /v1/tasks/{id}/cancel`. For the simulator only,
`POST /v1/demo/tasks/{id}/begin` and
`POST /v1/demo/tasks/{id}/resolve` let you model provider responses; the latter
takes `{"outcome":"completed_verified"}`, `failed_confirmed`,
`canceled_verified`, or `outcome_unknown`.

The local API docs are at http://127.0.0.1:8000/docs.
Never expose this development server to the internet. The token is
**prototype-only**, not device authentication or production access control.

## Tests

```bash
cd backend
python -m pip install -e ".[dev]"
pytest -q
```

## Engineering still pending

The G01 tap rule is implemented as a **provisional policy**, not yet tested on
the XIAO. The backend requires an explicit task ID for cancellation; the
physical tap selection must be implemented and tested in firmware.
**G02/G03/G04/G05/G06** (buffering, voice identity, sleep notifications, canonical
state model, speech endpointing) also require product decisions and hardware
experiments. Local SQLite storage is a **development choice**, not a decision about
consumer-data retention or deployed cloud infrastructure.

**Next engineering step:** integrate a single cloud AI request behind an interface,
then implement audio transport with measured XIAO ESP32-S3 capabilities. Real-world
action connectors must enforce permissions and independently verify results.
