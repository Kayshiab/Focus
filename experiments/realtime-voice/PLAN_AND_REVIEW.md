# Voice v0 — plan and pre-implementation review

## Narrow goal

One natural live conversation using a **computer** microphone and speaker.
No wearable, no Gmail, no real tasks, and no merged changes to the existing
Focus backend.

## Architecture

Browser (WebRTC mic, playback, start/stop) ↔ OpenAI Realtime voice model.
Local Python HTTP server issues short-lived client credentials using
OPENAI_API_KEY from the environment. The browser never receives the main key.

## Design choices

- Isolate in experiments/realtime-voice and its own branch from \`main\`.
- Use native WebRTC, no JavaScript framework or local audio transcoding.
- Use semantic voice activity detection to support natural pauses, follow-ups,
  and model-supported interruption of speech.
- No model tools, database writes, transcription storage, or external actions.
- Start only on explicit click; Stop closes microphone tracks and connection.
- Local developer password, localhost-only binding, restrictive Host/Origin
  validation, and cache-disabled credential responses.
- Default to gpt-realtime-2.1-mini for cost-conscious experiments.

## Challenge the plan before implementation

1. **Conflict risk:** Claude is reviewing PR #1. Do not touch its branch; start
   from main and create a separate PR.
2. **Key leakage risk:** Do not commit keys, send a permanent API key to the
   browser, log secrets, or expose a token endpoint to another origin.
3. **Audio complexity:** A custom WebSocket/PCM bridge would introduce more
   failure modes. WebRTC is appropriate for this browser experiment, but cannot
   be assumed to run on the ESP32-S3 as-is.
4. **False readiness:** A unit test cannot verify real microphone permission,
   API authorization, sound output, latency, interruption, or battery life.
   Document manual tests separately.
5. **Scope creep:** Do not integrate email, existing task execution, contact
   resolution, speaker verification, or the live interview coach yet.
6. **User experience:** The microphone should be obviously on/off. Do not
   autoplay capture, and tear down the connection on tab close.
7. **Cost:** A session should never start automatically. Voice usage is billed
   by the provider; real spending limits need to be set in the API account.
8. **Provider changes:** Validate model and session settings against current
   official API docs, and isolate configuration for future updates.

## Acceptance checklist

- [ ] Python no-network tests and JS syntax check pass.
- [ ] Real browser connects and plays spoken replies (manual).
- [ ] Natural follow-up works (manual).
- [ ] Interruption during response works (manual).
- [ ] Stop reliably turns off microphone and disconnects (manual).
- [ ] Live usage/cost and failure recovery evaluated (manual).

Official sources:
- https://developers.openai.com/api/docs/guides/voice-webrtc
- https://developers.openai.com/api/docs/guides/realtime-vad
- https://developers.openai.com/api/reference/resources/realtime/subresources/client_secrets/methods/create
