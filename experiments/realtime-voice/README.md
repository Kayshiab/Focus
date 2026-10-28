# Focus — computer-only Realtime voice experiment

**Scope:** a small, isolated computer microphone → AI voice → computer speaker
experiment. It does not alter the backend being reviewed in PR #1, has no email
or task tools, and does not connect to the ESP32-S3 yet.

This is not a product setup page or production authentication system.
The browser uses WebRTC directly with OpenAI; the Python server **only**
serves local files and requests short-lived credentials. When Focus moves to
the XIAO, the audio transport will need a separate design and testing.

## Setup (Mac, Linux, or Windows, Python 3.11+)

1. In a terminal, move to this folder:

   `cd experiments/realtime-voice`

2. Set environment variables in **the same terminal**. Never add secrets
   to code, GitHub, screenshots, or chat:

   ```sh
   export OPENAI_API_KEY="YOUR_OWN_API_KEY"
   export FOCUS_VOICE_DEV_PASSWORD="USE_A_LONG_UNIQUE_PASSWORD"
   python3 server.py
   ```

   On Windows PowerShell, use `$env:OPENAI_API_KEY = "..." ` and
   `$env:FOCUS_VOICE_DEV_PASSWORD = "..." `, then `python server.py`.

   The default model is `gpt-realtime-2.1-mini` (requires API access and
   billing enabled). This is **not** included with a ChatGPT subscription.

3. Open http://127.0.0.1:8765 in a browser on the same computer.
4. Enter the development password, then click **Start conversation**.
5. Allow microphone access; talk and listen. Use **Stop & disconnect**
   when done. The browser automatically disconnects after 10 minutes of connection
   to reduce the chance of accidental API usage. Stop the Python process with Ctrl-C.

The browser only starts capture after Start, and Stop closes the peer
connection and audio tracks. Use headphones to reduce echo.

## Tests

```sh
cd experiments/realtime-voice
python3 -m unittest -v test_server.py
node --check app.js
node test_app.js
```

Tests require no API key and make no live OpenAI requests. Two browser-simulation
checks ensure a canceled or denied microphone prompt leaves capture off. Browser audio,
authentication with your actual API account, latency, cost, microphone,
speaker output, and barge-in still require a real manual test.

## Security and limitations

- **Localhost only**; server rejects external Host and cross-origin requests.
- Password is a small development gate, **not** secure multi-user login.
- Permanent OpenAI key is only read by the Python server, never returned to
  JavaScript. Browser receives a **temporary** credential.
- No raw audio, transcripts, or passwords are intentionally saved locally.
  Spoken audio is streamed to the provider when connected.
- No external tool calling, Gmail, calendar actions, or irreversible operations.
- No reconnect, local speech buffering, hardware tap control, speaker verification,
  account sessions, spend quota, or device authentication yet.
- Provider can charge for voice usage. Use a low account spend limit and stop
  the session when finished. Never expose this local app on public networking.
