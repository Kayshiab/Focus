# Focus backend — v0.1

Small, **local-only** prototype for Focus's backend task ledger. Based on the
[Focus living design specification](https://docs.google.com/document/d/1dCO9YZbGr0VSvAW0ZeoV7Gs98lONLFaMflQvwW78_U0/edit).

## What works

- Task creation with a client-generated request ID and duplicate-request protection.
- Durable, SQLite-backed task states independent of the ear device's connection.
- Multiple tasks without automatically abandoning older unfinished tasks.
- Cancellation addressed to a specific task; a remote cancellation request is **not**
  reported as a confirmed stop.
- Distinct `completed_verified`, `failed_confirmed`, and `outcome_unknown`
  states (in this version only simulated).
- Simple development-token check; API refuses task requests without the token.
- Optional demo endpoints and automated tests.

**Not built:** Wi-Fi device identity, cloud AI, microphone/audio transport, speech
recognition, speech synthesis, speaker verification, background workers, an external
provider's status reconciliation, email OAuth/drafts/send, and deployment security.
There is no actual external work happening in this prototype.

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

## Deliberately unresolved

Do not implement the tap-to-task selection rule before **Goldfish G01** is decided.
The backend requires an explicit task ID; device input mapping belongs in firmware.
**G02/G03/G04/G05/G06** (buffering, voice identity, sleep notifications, canonical
state model, speech endpointing) also require product decisions and hardware
experiments. Local SQLite storage is a **development choice**, not a decision about
consumer-data retention or deployed cloud infrastructure.

**Next engineering step:** integrate a single cloud AI request behind an interface,
then implement audio transport with measured XIAO ESP32-S3 capabilities. Real-world
action connectors must enforce permissions and independently verify results.
