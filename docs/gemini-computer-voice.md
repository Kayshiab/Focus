# Gemini computer voice prototype

Status: implemented for offline validation; **live audio acceptance is pending**.
This is the first computer slice of `gemini-live-backend-handoff.md`. No XIAO,
email, task execution, cloud deployment, or automatic provider selection.

## Plan review before implementation (28 October 2026)

- Base: backend foundation `50e8244`; separate implementation branch and draft PR.
  PR #1 and the OpenAI experiment in PR #2 remain untouched.
- Use a small Python/sounddevice computer client instead of a browser UI. This
  avoids WebRTC, browser authentication workarounds, and custom browser resampling.
- Keep the provider boundary to an async session context, PCM input and normalized
  audio/interruption/turn-complete/closed events. No plugin framework or tools.
- Preserve the existing task ledger, approval logic and provisional tap policy.
  The voice connection has no authority to mark tasks complete or cancel them.
- Checked Google's official SDK, capabilities, session-management and pricing
  documentation. Published free access exists for `gemini-3.8-live` and
  `gemini-3.1-flash-live-preview`; this does **not** establish the owner's project
  billing, model access, or quota. No account access or live provider call was made.
- Deliberate safety gate: no default model; require an explicit supported model,
  API key, provider selection, and local free-project confirmation. This flag is
  an operator assertion, **not automatic billing enforcement**. Never set it for
  an unverified or billed project. No paid fallback, retry, or upgrade flow.
- Choose a five-minute session cap, 15-second provider setup deadline and bounded
  audio queues. These are experiment defaults, not new product decisions.
- Rate mismatch fails visibly. The first client requests 16 kHz input and 24 kHz
  output from the OS audio stack; it does not mislabel 48 kHz input or implement a
  new resampler. If the selected device cannot provide these rates, select a
  compatible audio device or add measured conversion before claiming live success.
- Headphones are recommended: this tiny native client has no acoustic echo
  cancellation. Test speaker echo separately before wearable work.

## Install and configure locally

Python 3.11+ and an input/output device supported by PortAudio are required.
On Linux you may need your distribution's PortAudio runtime (e.g. `libportaudio2`).
Use a virtual environment and run these commands from `backend/`:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev,voice]'
```

Before enabling live access, inspect your **own** Google AI Studio project:
confirm its tier is free, billing is not enabled, and the selected Live model has
available quota. Do not start a Cloud trial or enable billing. If free access is
unavailable, stop; do not upgrade or use an alternate paid model. Never paste an
API key into chat, GitHub, a URL, or a committed `.env` file.

In the backend terminal (Bash examples; input is hidden):

```sh
export FOCUS_DEV_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
read -rsp 'Gemini API key: ' GEMINI_API_KEY; export GEMINI_API_KEY; echo
export FOCUS_AI_PROVIDER=gemini
# Example only: choose this only after verifying your own free project access.
export FOCUS_GEMINI_LIVE_MODEL=gemini-3.8-live
export FOCUS_GEMINI_FREE_TIER_CONFIRMED=1
uvicorn focus_backend.app:app --host 127.0.0.1 --port 8000 \
  --workers 1 --ws websockets --ws-max-size 4096 --ws-max-queue 4 --no-access-log
```

The server must bind to loopback, use one worker, and keep transport limits.
No reverse proxy or deployment is supported. Voice additionally rejects nonlocal
peers and all browser Origins, and requires the development token in a header.
The token is local-development protection, not production authentication.

In a second terminal activate the same virtual environment, then enter the
**same development token** (not the Gemini API key). The backend terminal's
variables are not automatically inherited by another terminal.

```sh
read -rsp 'Focus development token: ' FOCUS_DEV_TOKEN; export FOCUS_DEV_TOKEN; echo
python -m focus_backend.voice.computer
```

Press Enter to start. Capture begins only after the backend reports readiness.
**Ctrl+C is Stop**, including during setup. It aborts microphone and speaker
streams and closes the connection. Nothing starts on import/server startup.
If setup fails, check the token, microphone permission, sample-rate support,
network, model access and free quota. There is no automatic retry. The backend
returns fixed error messages; SDK exceptions and secrets are not exposed.
Optional `FOCUS_VOICE_PORT` changes the computer client's localhost port; run
uvicorn on that same port. No key is sent to the computer client.

## Local wire contract (not a finalized XIAO protocol)

- `GET /v1/voice` WebSocket upgrade, `X-Focus-Dev-Token` header; no URL credentials.
- First message: JSON `{"type":"start","format":"pcm_s16le","sample_rate":16000,"channels":1}`.
- Backend `ready`: PCM16 little-endian, mono, 24000 Hz. Client must wait for it.
- Input binary messages: unsigned big-endian 32-bit sequence starting at zero,
  then exactly 640 audio bytes (320 mono samples, 20 ms). Sequence gaps, duplicates,
  malformed frames, upload stalls and queue overflow terminate the session.
- Output binary messages: raw PCM16 little-endian, mono, 24000 Hz. Control JSON:
  `interrupted`, `turn_complete`, `closed`, or `error` with a safe message.
- `interrupted` clears the playback queue and aborts/restarts the PortAudio output
  stream. Already-heard audio cannot be undone. `turn_complete` means generation
  finished, not that every sample was played or a task succeeded.
- Stop: close the WebSocket, or send `{"type":"stop"}`. Stop affects only this
  voice connection, never independently running tasks.
- One in-memory stream per process; no raw audio/transcript files or DB writes.
  Local input queue: 200 ms. Playback queue: at most five seconds. Overflow stops
  rather than continuing with missing speech. Network sends have deadlines.
- Provider GoAway/close ends the session with no resumption or model fallback.

## Validation and remaining manual gates

Offline tests use a fake provider and actual SDK message models without a key.
Run `pytest -q` from `backend/`. The existing portable C++ checks are unchanged.
CI installs the voice extra but never opens hardware or an external AI session.

**Not yet demonstrated:** audible replies, live multi-turn conversation,
real interruption timing, actual account quota/access, mic permissions on the
owner's computer, and latency. Automated tests are not proof of these.

Manual acceptance, using non-sensitive speech on the verified free project:

- [ ] Start, ask a short question, hear a complete answer.
- [ ] Ask an immediate follow-up without restarting.
- [ ] Interrupt an answer: old queued speech stops and the new utterance is heard.
- [ ] Ctrl+C during setup, capture and playback: microphone indicator goes off,
      sound stops, backend releases the provider and a new connection can start.
- [ ] Disconnect network: capture closes; no success claim, retry or paid fallback.
- [ ] Invalid key or exhausted quota: clear failure; no upgrade flow.
- [ ] Record measured response delay and audio device/sample-rate limitations.

Do not deliberately burn quota to test exhaustion; use mocked failures or an
already exhausted test project. Free-tier submissions may be used by Google to
improve products. Nothing here guarantees provider-side non-retention.

Stop after this computer proof. XIAO capture/playback, resampling as needed,
Wi-Fi transport, tap behavior and hardware measurements are a later milestone.

Official sources checked 2026-10-28:
- https://ai.google.dev/gemini-api/docs/live-api/get-started-sdk
- https://ai.google.dev/gemini-api/docs/live-api/capabilities
- https://ai.google.dev/gemini-api/docs/live-api/session-management
- https://ai.google.dev/gemini-api/docs/pricing
