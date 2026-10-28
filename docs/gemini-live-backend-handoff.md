# Astra handoff: Gemini Live voice backend for Focus (Option A)

**Status:** IMPLEMENTATION PLAN ONLY — not yet built.  
**Date:** 2026-10-28. **Owner decision:** D47 in *Focus — Product & Firmware Design (Living)*.  
**Implementation base:** `feature/backend-foundation` (PR #1), not `main` (which still has only an initial README).  
**Objective:** Prove one natural, two-way spoken conversation on the computer through **Google Gemini Live**, with a **small, replaceable provider adapter**. After that, connect the XIAO ESP32-S3 Sense hardware. Do **not** build Option B automatic model selection now.

> **For Astra:** Review the current code and this plan before implementing. Use judgment to identify a smaller working approach if one exists. Keep this prototype lean. Preserve the existing task/permission/cancellation design. Do not claim integration, tests, or on-device functionality until demonstrated. Make implementation changes in a separate branch/PR and report disagreements with this plan rather than silently changing product decisions.

## 1. Confirmed product decisions (do not reinterpret)

- **Long-term vision (Option B, DEFERRED):** Focus automatically chooses an appropriate AI provider/model for a task. No end-user model selector is required.
- **Prototype (Option A, NOW):** One AI provider at a time, selected with backend configuration. **Gemini first** because we want to test an available **free API tier**; add other providers later, manually, without rewriting Focus's task-management core.
- **Voice-first, screenless device:** A single tap activates listening. Silence detection finishes an utterance. Follow-up speech may continue within an active session without another tap. User may interrupt spoken audio; local tap-to-stop is acceptable in the first device test. No chime or constantly illuminated LED is needed.
- **Separation of responsibility:** The XIAO handles touch, microphone, speaker and Wi-Fi. The Focus backend manages sessions, task state, authorization and external action boundaries. The AI provider produces reasoning and voice; it does **not** decide that a real-world task was verified complete or approved.
- **Consequential actions:** Email sends, cancellations of external work and other real actions require the existing approval/verification safeguards. **Voice milestone has no tools and no ability to send email or perform external actions.**
- **Cost:** Don't create a paid Google Cloud account, enable billing or begin the $300 Cloud trial merely to test this. No hidden paid fallback. If the account/model has no free access, fail visibly and ask before spending money.
- **Prototype reality:** The backend code currently has SQLite task/session simulation and shared dev-token protection; it is not connected to an AI, microphone or XIAO. The separate OpenAI browser experiment in PR #2 is **reference material**, not the chosen Gemini integration and not yet part of this backend.
- Do **not** spend time now on user-funded AI pricing, self-hosted/trained models or a production company backend. Those are separate business/research discussions.

## 2. Minimal architecture

```text
Computer mic/speaker (first test)           Later: XIAO mic/speaker + touch
              |                                         |
              +------ audio / control over local ------+
                             connection
                                  |
                        Focus Python backend
                    (existing FastAPI application)
                     |                  |
            task/state logic      voice coordinator
          (unchanged; no tool        |
             access yet)      VoiceProvider boundary
                                     |
                             GeminiLiveProvider
                                     |
                    Google Gemini Live API (WebSocket)
```

**Why this shape:** The device should not contain Gemini-specific code or API credentials. Swapping Gemini for a future OpenAI adapter should mostly affect the backend adapter, not microphone/tap firmware or the task ledger.

**Transport is NOT the provider interface.** The computer/XIAO ↔ backend connection carries audio and local controls. The backend ↔ Gemini connection implements Google's Live protocol. Keeping them separate avoids tying XIAO firmware to Google-specific event formats.

**For the prototype, use server-to-server Gemini Live**: the backend holds `GEMINI_API_KEY` and opens the Gemini Live WebSocket. This adds a network hop but keeps the hardware and test clients provider-neutral and keys off the device. Google also supports direct client-to-server connections using ephemeral tokens; that is a possible later optimization, **not** a required second architecture now.

## 3. Keep the provider boundary small

Implement only the voice operations we need; **not** a generic multi-agent framework, plugin registry, task router, or model-ranking engine.

Suggested conceptual contract (adapt exact async Python method signatures to the Google SDK and current code):

```python
class VoiceProvider:
    async def open(self, instructions: str) -> VoiceSession: ...

class VoiceSession:
    async def send_pcm16(self, chunk: bytes) -> None: ...
    async def receive_events(self): ...  # async stream of normalized events
    async def close(self) -> None: ...
```

Normalized events should cover **audio output chunks**, **speech interruption**, **turn complete/ready for follow-up**, and **connection/error status**. Keep provider-specific event details inside `GeminiLiveProvider`. The coordinator may forward audio frames and these few events without ever calling `store.transition` because Gemini claimed to have performed something.

Configuration (names are suggestions, not an API promise):
- `FOCUS_AI_PROVIDER=gemini` (the only implemented value; unsupported values fail clearly)
- `GEMINI_API_KEY` (backend environment only, never on device/browser/GitHub)
- `FOCUS_GEMINI_LIVE_MODEL` (explicit model ID from the **current** free-tier list and account access, default only after verification)
- Optional local voice-session timeout; no unattended or infinite sessions.

**No automatic provider fallback.** If Gemini disconnects or rate-limits, report a connection problem and safely close or reconnect **only with deliberate rules**; do not silently invoke a billable model.

## 4. First implementation slice: computer voice loop (required before XIAO)

1. **Check** the newest official Gemini Live API docs, model availability and free-tier quota for the owner's actual AI Studio project. Start from `gemini-3.8-live` or `gemini-3.1-flash-live-preview` **only if that model is available in the account's free tier**. Model IDs and quotas may change. Do not promise free use simply because Google publishes a pricing table.
2. Add the minimal Google Gen AI SDK dependency and a `GeminiLiveProvider`. Open one session with brief Focus instructions: concise voice tool, no unsupported claim of email/calendar/device actions, short responses, natural follow-ups.
3. Add a **local, explicitly started/stopped** audio path from computer microphone → FastAPI voice WebSocket endpoint → provider → computer speaker. Reuse simple existing Python server/development workflow. For audio capture/playback on the computer, use the smallest working approach; don't transplant the OpenAI WebRTC implementation (Gemini Live is WebSocket-based). A browser page is optional if a tiny local Python mic/speaker program is simpler.
4. Start with **one in-memory session** and no persistence of raw audio or transcripts. Do not introduce database schema changes unless a concrete failure demands them. The existing `/v1/sessions` and task ledger need not be involved in the very first audio experiment.
5. Keep the **permanent API key on the Python server**. Protect the local voice endpoint appropriately for this localhost-only development setup; the shared dev token is **not** production auth. No key in browser code, WebSocket URL, logs or Git.
6. **Input:** send 16-bit little-endian, mono PCM at **16 kHz**; resample computer-mic input if needed. Send short low-latency chunks instead of waiting for long recordings. **Output:** Gemini emits 16-bit little-endian PCM at **24 kHz**; play with correct sample rate (resample for hardware later if necessary).
7. Use Gemini's automatic speech turn detection for the first test instead of writing an additional VAD. Keep listening for follow-up utterances while the conversation session is active.
8. Handle model barge-in: on Gemini's interruption event, immediately clear/stop any queued output audio so Focus doesn't keep talking over the wearer. Also support an explicit local **Stop** that releases mic, speaker stream, WebSocket and provider session.
9. Fail intelligibly on mic permission error, network failure, invalid key, quota/rate limit or provider close. Do not claim an answer was spoken if the audio never played. Include simple local status logging that does not record private audio, secrets or verbatim transcripts.
10. Use **manual start**, clear on/off state and a bounded session lifetime to prevent accidental usage. Test only non-sensitive speech on a free-tier project; free-tier API submissions may be used to improve Google's products.

**Definition of the first success:** On a computer, the wearer clicks/starts listening, asks a question, hears a reply through the speaker, asks an immediate follow-up **without restarting**, and presses Stop to fully disconnect.

## 5. Second slice: screenless XIAO device (NOT part of initial computer proof)

Only after the computer voice loop works and its errors are understood:

- Use the actual XIAO ESP32-S3 Sense microphone/board layout; verify whether the mic expansion board is installed and working, do not assume the microphone is soldered or audio is already functional.
- Stream small audio chunks over Wi-Fi to **our** backend using a simple documented framing/sequence protocol. Define device audio packet type, format, sequence and end-of-stream semantics when implementing, not before hardware measurements. Keep Google API key **off the XIAO**.
- Backend streams Gemini's output audio back; XIAO plays to MAX98357A/speaker, with small bounded buffers and measured latency. Correct audio conversion/sample rate before playback.
- Implement tap state locally. Tap-to-stop playback should not silently cancel an independently running task; **the exact current-foreground tap cancellation policy is provisional and still needs a live test/decision**. Do not change the policy unnoticed.
- Silence detection/follow-up comes from the provider in V1; don't write a second device VAD unless tests prove it necessary.
- Network loss: stop capture appropriately and give a truthful local fallback status **if hardware permits**. Existing `firmware/include/audio_chunk_spool.h` only holds **RAM**; it is not durable storage and is not yet integrated. Do not promise speech survives reset or Wi-Fi loss.
- No camera, wake word, all-day continuous streaming, separate phone app or email action needed to prove the first wearable voice loop.

## 6. What Astra should preserve from the existing code

- `backend/focus_backend/store.py`: SQLite task IDs, transitions, notification ownership and acknowledgment.
- `backend/focus_backend/app.py`: current FastAPI app and local dev-token boundaries. Add voice functionality without rewriting task endpoints.
- `backend/focus_backend/policy.py` and `firmware/include/focus_input_policy.h`: provisional tap logic; do not reinterpret as confirmed physical-device behavior.
- `backend/focus_backend/email_policy.py`: approval logic; do not wire up actual Gmail or voice tools in this milestone.
- `firmware/include/audio_chunk_spool.h`: overflow-latching RAM component; do not conflate with reliable persistent dictation.
- `experiments/realtime-voice/*` exists **only** on the separate OpenAI experiment branch (PR #2); no need to merge it or pay for OpenAI Realtime.

## 7. Test plan and acceptance gates

### Automated / offline (no API key or billable calls)
- A fake `VoiceProvider` proves a client can start, send PCM chunks, receive mocked audio/turn events, interrupt and close **without depending on Google-specific event formats**.
- Unknown/missing provider configuration fails closed (no fallback to another model).
- No provider session is opened for an unauthorized request; secrets never appear in returned events, error responses or logs.
- Audio format metadata, wrong chunk/sample-rate handling, missing/late frames, queue overflow, disconnect cleanup and no leaked recording on Stop are tested at the appropriate boundary.
- An interruption clears queued playback and does **not** accidentally invoke the task-cancel endpoint.
- Existing backend Python tests and portable C++ tests remain green; document any deliberate compatibility changes.
- Keep tests deterministic; mock Google network I/O. No live AI call in CI.

### Manual computer acceptance (requires opted-in free-tier API key)
- Start → ask short question → get audible reply → ask follow-up without another Start.
- Interrupt while Focus speaks: old audio stops, user speech isn't talked over.
- Stop during setup, active capture, speaking and network error: mic turns off and connection closes.
- Quota exhausted / invalid credentials: useful error, **no paid upgrade or alternate model**.
- Measure approximate round-trip delay; note hardware/audio quality limitations without inventing a latency target.

### Manual wearable acceptance (later)
- Tap activates capture → XIAO mic sends audio over Wi-Fi → Gemini reply plays on open-ear speaker.
- Tap-to-stop works locally even without a cloud response.
- Wi-Fi disruption, replay/sequence handling and buffer overflow behave safely; headset remains truthful about uncompleted actions.
- Preserve background tasks and device sleep logic rather than tying their lifetime to one Live connection.

## 8. Risks and limitations to check before coding

| Risk | Smallest appropriate response |
| --- | --- |
| Gemini model/SDK identifiers, free tier or API quota change | Check current docs and account; one configurable model ID; no automatic billed fallback |
| Browser/XIAO audio uses a different rate or format | Explicit 16 kHz input / 24 kHz output conversion; assert assumptions |
| Gemini interruption event arrives after audio is buffered | Clear outbound playback buffer immediately; write regression test |
| Gemini Live connection expires or sends `GoAway` | For **first** voice demo, close/restart with clear status; plan session resumption only if it blocks useful testing |
| Continuous voice usage/privacy | Only stream after explicit Start/tap; Stop fully closes; no transcript persistence by default |
| One provider's tool semantics differ from another's | Keep tool execution **outside** the voice adapter; no tools in this milestone |
| Approval or cancellation inferred from model text | Never treat AI claims as verified external outcomes; retain backend task state rules |
| Trial/$300 Cloud credit started prematurely | Local backend; only use a verified free API project; no Cloud billing setup mandated |

Google's Live connection duration may be around ten minutes; an audio-only session without context compression can be limited to fifteen minutes. Handle closure cleanly before adding resumption. The provider interface is replaceable **in principle**, not guaranteed identical audio semantics across every future model.

## 9. Explicit non-goals for this handoff

**Do not build**: Option B automatic AI routing, OpenAI/Claude adapters, retries across paid models, a universal agent framework, cloud deployment, Azure infrastructure, custom trained intelligence, Gmail OAuth/sending, speaker verification, production account authentication, persistent recordings, wake-word activation, interview-coach software, production cost tracking, or a redesigned state database. These are later work, not prerequisites to proving audio.

## 10. Implementation order for Astra

1. Read this handoff and current backend branch, identify conflicts or outdated assumptions; report material mismatches.
2. Commit a narrowly scoped Gemini provider adapter and minimal computer mic/speaker round-trip **on a new implementation branch from the latest backend foundation**. Leave PR #1 and #2 untouched unless explicitly directed.
3. Add mocked tests and preserve existing tests; request manual audio test with the user's own API key (never paste a key into chat).
4. Report: implemented files, commands to run locally, automated-test results, limitations, any real audio test performed, and what remains for XIAO integration.
5. Stop after the computer proof. Discuss the wearable step and any required hardware changes before taking on a larger build.

## Official technical references (check again at implementation time)

- Gemini Live overview, server-to-server vs client-to-server and PCM format: https://ai.google.dev/gemini-api/docs/live-api
- Gemini Live best practices (audio chunks, interruptions): https://ai.google.dev/gemini-api/docs/live-api/best-practices
- Gemini Live session management: https://ai.google.dev/gemini-api/docs/live-api/session-management
- Gemini Live ephemeral tokens (alternative direct-client approach, not chosen now): https://ai.google.dev/gemini-api/docs/live-api/ephemeral-tokens
- Gemini API current free/paid tier and privacy distinctions: https://ai.google.dev/gemini-api/docs/pricing
- Gemini Live capability notes: https://ai.google.dev/gemini-api/docs/live-api/capabilities

**Historical product specification:** *Focus — Product & Firmware Design (Living)*, Decision D47 (28 Oct 2026); other V1 tap, interruption, offline and verification rules remain in that document. This GitHub handoff is the implementation reference, not an override of the product specification.
