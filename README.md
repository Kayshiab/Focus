# Focus

Focus is a concept for a screenless voice AI computer worn on one ear. This repo holds early prototypes that run on a regular computer, not on the wearable.

The code is in open draft pull requests, not on `main`. See [Where the code is](#where-the-code-is).

## What works today

These behaviors are covered by automated tests that pass locally:

- **Task backend (FastAPI + SQLite):** creates, tracks, and cancels simulated tasks. Task records persist across client reconnects.
- **Honest task states:** "cancel requested" is separate from "cancel verified", and an unknown outcome is never reported as a success or a failure.
- **Notifications:** updates wait until the simulated device is idle, and stay pending until playback is acknowledged.
- **Tap rules:** a provisional policy for what a tap does in each device state, written in Python and in portable C++.
- **Email approval check:** a draft needs explicit approval of the exact recipient and text. It is a basic standalone check, not a finished security control, and there is no code that sends email.
- **Voice prototypes:** session start, stop, and cleanup logic for Gemini Live and OpenAI Realtime, tested with fake or mocked providers.

## Not built or not tested yet

- Live voice conversations have not been verified: no confirmed audible replies, interruption timing, or latency numbers.
- Nothing runs on the wearable. The C++ code is tested on a computer only and is not connected to a microphone, touch sensor, or Wi-Fi.
- Tasks are simulated. No AI carries them out, and voice is not connected to them.
- No email sending, Gmail connection, or contacts.
- No real user or device login. The backend uses one shared development token and is for local use only.

## Where the code is

| PR | Branch | What it is |
| --- | --- | --- |
| [#1](https://github.com/Kayshiab/Focus/pull/1) | [`feature/backend-foundation`](https://github.com/Kayshiab/Focus/tree/feature/backend-foundation) | Task backend, C++ policy headers, tests |
| [#2](https://github.com/Kayshiab/Focus/pull/2) | [`feature/realtime-voice-computer-prototype`](https://github.com/Kayshiab/Focus/tree/feature/realtime-voice-computer-prototype) | Browser voice experiment (OpenAI Realtime) |
| [#3](https://github.com/Kayshiab/Focus/pull/3) | [`docs/gemini-live-backend-handoff`](https://github.com/Kayshiab/Focus/tree/docs/gemini-live-backend-handoff) | Plan for the Gemini voice work, docs only |
| [#4](https://github.com/Kayshiab/Focus/pull/4) | [`feature/gemini-live-computer-prototype`](https://github.com/Kayshiab/Focus/tree/feature/gemini-live-computer-prototype) | Gemini Live voice prototype, built on #1 |

## Run the backend

Needs Python 3.11+. No API keys required. These commands were tested on Linux with Python 3.13.

```bash
git clone --branch feature/backend-foundation https://github.com/Kayshiab/Focus.git
cd Focus/backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Run the tests:

```bash
pytest -q
```

Start the server:

```bash
export FOCUS_DEV_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
uvicorn focus_backend.app:app --host 127.0.0.1 --port 8000 &
```

Create a simulated task from the same terminal:

```bash
curl -H "X-Focus-Dev-Token: $FOCUS_DEV_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"client_request_id":"demo-1"}' \
  http://127.0.0.1:8000/v1/tasks
```

Stop the server with `kill %1`. Do not expose it to the internet.

## How it was built

I built Focus with AI coding tools.
