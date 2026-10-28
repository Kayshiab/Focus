"""One local voice stream per backend process. No writes to the task ledger."""
import asyncio
from contextlib import suppress
import json
import os
import secrets
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from .gemini import VoiceConfig, GeminiLiveProvider

router = APIRouter()
SETUP_SECONDS = 15
SESSION_SECONDS = 300
INPUT_IDLE_SECONDS = 10
FRAME_BYTES = 640  # 20 ms, 16 kHz mono int16
START = {'type': 'start', 'format': 'pcm_s16le', 'sample_rate': 16000, 'channels': 1}
_busy = False


class VoiceProblem(Exception):
    pass


def provider_factory():
    return GeminiLiveProvider(VoiceConfig.from_env())


async def race(*coroutines):
    tasks = [asyncio.create_task(c) for c in coroutines]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def receive_input(ws, queue):
    sequence = 0
    while True:
        message = await asyncio.wait_for(ws.receive(), INPUT_IDLE_SECONDS)
        if message['type'] == 'websocket.disconnect':
            return
        raw = message.get('bytes')
        if raw is None:
            text = message.get("text", "")
            if len(text) <= 128 and json.loads(text) == {"type": "stop"}:
                return
            raise VoiceProblem('Invalid control message. Restart the voice session.')
        if len(raw) != FRAME_BYTES + 4 or int.from_bytes(raw[:4], 'big') != sequence:
            raise VoiceProblem('Missing, late or invalid audio frame. Capture stopped; restart.')
        sequence += 1
        try:
            queue.put_nowait(raw[4:])
        except asyncio.QueueFull:
            raise VoiceProblem('Audio upload fell behind. Capture stopped; restart.') from None


async def bridge(ws, queue, provider):
    async with asyncio.timeout(SETUP_SECONDS):
        # The context manager remains owned by this coroutine for cancellation cleanup.
        context = provider.open()
        session = await context.__aenter__()
    try:
        await ws.send_json({'type': 'ready', 'format': 'pcm_s16le',
                            'sample_rate': 24000, 'channels': 1})

        async def send():
            while True:
                chunk = await queue.get()
                await asyncio.wait_for(session.send_pcm16(chunk), 5)

        async def receive():
            async for event in session.receive_events():
                if event.kind == 'audio':
                    # Bound individual frames on our wire without an outbound backlog.
                    for offset in range(0, len(event.audio), 9600):
                        await asyncio.wait_for(ws.send_bytes(event.audio[offset:offset+9600]), 2)
                else:
                    await asyncio.wait_for(ws.send_json({'type': event.kind}), 2)
                    if event.kind == 'closed':
                        return
        await race(send(), receive())
    finally:
        await context.__aexit__(None, None, None)


async def lifetime():
    await asyncio.sleep(SESSION_SECONDS)
    raise VoiceProblem('Five-minute session limit reached. Start again deliberately.')


@router.websocket('/v1/voice')
async def voice(ws: WebSocket):
    global _busy
    expected = os.getenv('FOCUS_DEV_TOKEN', '')
    supplied = ws.headers.get('x-focus-dev-token', '')
    # This milestone is a local Python client, not a browser or remote device.
    local = ws.client is not None and ws.client.host in {'127.0.0.1', '::1'}
    if (not local or ws.headers.get('origin') is not None or not expected or
            not secrets.compare_digest(supplied.encode(), expected.encode())):
        await ws.close(code=1008)
        return
    await ws.accept()
    if _busy:
        await ws.send_json({'type': 'error', 'message': 'Another voice session is active.'})
        await ws.close(code=1008)
        return
    _busy = True
    try:
        first = await asyncio.wait_for(ws.receive_text(), 5)
        if len(first) > 512 or json.loads(first) != START:
            raise VoiceProblem('Use 16 kHz mono PCM16 input and the documented start message.')
        try:
            provider = provider_factory()
        except ValueError as exc:
            raise VoiceProblem(str(exc)) from None  # Fixed configuration messages only.
        queue = asyncio.Queue(maxsize=10)
        await race(receive_input(ws, queue), bridge(ws, queue, provider), lifetime())
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        # Never expose SDK strings, credentials, URLs, transcripts or audio.
        messages = {
            400: 'Provider rejected the voice configuration. Check model support; no fallback was used.',
            401: 'Provider rejected the API key. Check the backend key; no fallback was used.',
            403: 'Provider access denied. Check key and free project access; do not enable billing.',
            404: 'Configured model unavailable. Verify free model access before changing it.',
            429: 'Provider quota or rate limit reached. Stop and check free quota; no paid fallback.',
        }
        message = (str(exc) if isinstance(exc, VoiceProblem) else messages.get(
            getattr(exc, 'code', None),
            'Voice connection failed or timed out. Check key, free quota, model access and network; no fallback was used.'))
        with suppress(Exception):
            await asyncio.wait_for(ws.send_json({'type': 'error', 'message': message}), 2)
    finally:
        _busy = False
        with suppress(Exception):
            await asyncio.wait_for(ws.close(), 2)
