import asyncio
from contextlib import asynccontextmanager
import json
import threading
from types import SimpleNamespace as NS
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from focus_backend.app import app
from focus_backend.voice import routes
from focus_backend.voice.provider import VoiceEvent
from focus_backend.voice.gemini import GeminiSession, GeminiLiveProvider, VoiceConfig
from focus_backend.voice.computer import AudioBuffers, conversation

H = {'X-Focus-Dev-Token': 'local-test'}
PCM = bytes(640)


class FakeProvider:
    def __init__(self, wait=False):
        self.opened = 0
        self.closed = threading.Event()
        self.entered = threading.Event()
        self.chunks = []
        self.wait = wait

    @asynccontextmanager
    async def open(self):
        self.opened += 1
        self.entered.set()
        self.queue = asyncio.Queue()
        try:
            if self.wait:
                await asyncio.Event().wait()
            yield self
        finally:
            self.closed.set()

    async def send_pcm16(self, chunk):
        self.chunks.append(chunk)
        await self.queue.put(VoiceEvent('audio', b'\x01\x00' * 20))
        await self.queue.put(VoiceEvent('interrupted'))
        await self.queue.put(VoiceEvent('turn_complete'))

    async def receive_events(self):
        while True:
            yield await self.queue.get()


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv('FOCUS_DB_PATH', str(tmp_path / 'db'))
    monkeypatch.setenv('FOCUS_DEV_TOKEN', 'local-test')
    fake = FakeProvider()
    monkeypatch.setattr(routes, 'provider_factory', lambda: fake)
    with TestClient(app, client=('127.0.0.1', 12345)) as client:
        yield client, fake


def start(ws):
    ws.send_json(routes.START)
    assert ws.receive_json()['sample_rate'] == 24000


def test_two_turns_normalized_without_task_writes(setup):
    client, fake = setup
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        start(ws)
        for seq in range(2):
            ws.send_bytes(seq.to_bytes(4, 'big') + PCM)
            assert ws.receive_bytes() == b'\x01\x00' * 20
            assert ws.receive_json() == {'type': 'interrupted'}
            assert ws.receive_json() == {'type': 'turn_complete'}
        ws.send_text('{"type":"stop"}')
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert fake.closed.wait(1)
    assert fake.chunks == [PCM, PCM]
    assert client.get('/v1/tasks', headers=H).json() == []


@pytest.mark.parametrize('headers', [{}, {'X-Focus-Dev-Token': 'wrong'}, {**H, 'Origin': 'http://evil.test'}])
def test_no_provider_for_unauthorized(setup, headers):
    client, fake = setup
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/v1/voice', headers=headers):
            pass
    assert fake.opened == 0


@pytest.mark.parametrize('frame', [b'', b'\0' * 5, (1).to_bytes(4, 'big') + PCM])
def test_invalid_or_missing_frame_closes(setup, frame):
    client, fake = setup
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        start(ws)
        ws.send_bytes(frame)
        assert ws.receive_json()['type'] == 'error'
    assert fake.closed.wait(1)


def test_duplicate_frame_closes(setup):
    client, fake = setup
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        start(ws)
        ws.send_bytes(bytes(4) + PCM)
        ws.receive_bytes(); ws.receive_json(); ws.receive_json()
        ws.send_bytes(bytes(4) + PCM)
        assert ws.receive_json()['type'] == 'error'
    assert fake.closed.wait(1)


def test_wrong_sample_rate_never_opens_provider(setup):
    client, fake = setup
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        ws.send_json({**routes.START, 'sample_rate': 48000})
        assert ws.receive_json()['type'] == 'error'
    assert fake.opened == 0


def test_stop_during_provider_setup_and_busy_guard(setup, monkeypatch):
    client, _ = setup
    fake = FakeProvider(wait=True)
    monkeypatch.setattr(routes, 'provider_factory', lambda: fake)
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        ws.send_json(routes.START)
        assert fake.entered.wait(1)
        with client.websocket_connect('/v1/voice', headers=H) as other:
            assert 'active' in other.receive_json()['message']
        ws.send_text('{"type":"stop"}')
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert fake.closed.wait(1)
    assert fake.opened == 1
    assert not routes._busy


def test_setup_timeout_cleans_up(setup, monkeypatch):
    client, _ = setup
    fake = FakeProvider(wait=True)
    monkeypatch.setattr(routes, 'provider_factory', lambda: fake)
    monkeypatch.setattr(routes, 'SETUP_SECONDS', .01)
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        ws.send_json(routes.START)
        assert ws.receive_json()['type'] == 'error'
    assert fake.closed.wait(1)


def test_session_limit_closes(setup, monkeypatch):
    client, fake = setup
    monkeypatch.setattr(routes, 'SESSION_SECONDS', .02)
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        start(ws)
        assert 'limit' in ws.receive_json()['message']
    assert fake.closed.wait(1)


def test_disconnect_closes_provider(setup):
    client, fake = setup
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        start(ws)
    assert fake.closed.wait(1)


def test_upstream_secrets_not_returned(setup, monkeypatch, caplog):
    client, _ = setup
    class Broken(FakeProvider):
        async def send_pcm16(self, chunk):
            raise RuntimeError('secret-key private transcript')
    fake = Broken()
    monkeypatch.setattr(routes, 'provider_factory', lambda: fake)
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        start(ws)
        ws.send_bytes(bytes(4) + PCM)
        message = ws.receive_json()
        assert message['type'] == 'error'
        assert 'secret-key' not in json.dumps(message) + caplog.text
        assert 'private transcript' not in json.dumps(message) + caplog.text
    assert fake.closed.wait(1)


@pytest.mark.parametrize('variable,value', [('FOCUS_AI_PROVIDER','openai'), ('FOCUS_AI_PROVIDER',''),
    ('FOCUS_GEMINI_LIVE_MODEL',''), ('FOCUS_GEMINI_LIVE_MODEL','unknown'),
    ('GEMINI_API_KEY',''), ('FOCUS_GEMINI_FREE_TIER_CONFIRMED','0')])
def test_configuration_fails_closed(monkeypatch, variable, value):
    for k,v in {'FOCUS_AI_PROVIDER':'gemini','FOCUS_GEMINI_LIVE_MODEL':'gemini-3.8-live',
                'GEMINI_API_KEY':'not-a-real-key','FOCUS_GEMINI_FREE_TIER_CONFIRMED':'1'}.items():
        monkeypatch.setenv(k,v)
    monkeypatch.setenv(variable,value)
    with pytest.raises(ValueError):
        VoiceConfig.from_env()


def test_sdk_adapter_two_turns_all_parts_interrupt_and_goaway():
    from google.genai import types
    async def check():
        audio = types.Part(inline_data=types.Blob(data=b'\1\0', mime_type='audio/pcm;rate=24000'))
        responses = [
            types.LiveServerMessage(server_content=types.LiveServerContent(
                model_turn=types.Content(parts=[audio, audio]), turn_complete=True)),
            types.LiveServerMessage(server_content=types.LiveServerContent(interrupted=True, model_turn=types.Content(parts=[audio]))),
            types.LiveServerMessage(server_content=types.LiveServerContent(turn_complete=True)),
            types.LiveServerMessage(go_away=types.LiveServerGoAway(time_left='1s'))]
        class SDK:
            async def receive(self):
                yield responses.pop(0)
            async def send_realtime_input(self, **kwargs):
                assert kwargs['audio'].mime_type == 'audio/pcm;rate=16000'
                assert kwargs['audio'].data == PCM
        adapter = GeminiSession(SDK())
        await adapter.send_pcm16(PCM)
        events = [e.kind async for e in adapter.receive_events()]
        assert events == ['audio','audio','turn_complete','interrupted','turn_complete','closed']
    asyncio.run(check())


def test_provider_configuration_and_close_without_network():
    async def check():
        closed = []
        @asynccontextmanager
        async def connect(**kwargs):
            assert kwargs['model'] == 'gemini-3.8-live'
            assert kwargs['config']['tools'] == []
            assert not kwargs['config']['realtime_input_config']['automatic_activity_detection']['disabled']
            yield object()
        async def aclose():
            closed.append('async')
        def factory(**kwargs):
            assert kwargs['vertexai'] is False
            assert kwargs['http_options'].retry_options.attempts == 1
            return NS(aio=NS(live=NS(connect=connect), aclose=aclose), close=lambda: closed.append('sync'))
        async with GeminiLiveProvider(VoiceConfig('gemini-3.8-live','fake'),factory).open():
            pass
        assert closed == ['async','sync']
    asyncio.run(check())


def test_buffers_overflow_interrupt_and_stop():
    b = AudioBuffers()
    for _ in range(11):
        b.capture(PCM)
    assert b.failed.is_set() and b.input.qsize() == 10
    b = AudioBuffers()
    b.enqueue_output(b'\1\0'*100)
    assert b.playback(2) == b'\1\0'
    b.interrupt()
    assert b.playback(10) == bytes(10)
    b.enqueue_output(bytes(24000*2*5+2))
    assert b.failed.is_set()
    b.close(); b.capture(PCM); b.enqueue_output(b'\1\0')
    assert b.input.empty() and b.playback(2) == bytes(2)


def test_computer_interruption_and_stop_release_devices():
    async def check():
        b = AudioBuffers()
        b.enqueue_output(b'\1\0' * 10)
        class Stream:
            def __init__(self): self.starts = self.aborts = 0
            def start(self): self.starts += 1
            def abort(self): self.aborts += 1
        class Socket:
            async def __aiter__(self):
                yield '{"type":"interrupted"}'
                assert b.playback(2) == bytes(2)
                yield '{"type":"closed"}'
            async def send(self, data): pass
        mic, speaker = Stream(), Stream()
        await conversation(Socket(), b, mic, speaker)
        assert mic.aborts == 1 and speaker.aborts == 2
        assert b.closed and speaker.starts == 2
    asyncio.run(check())


def test_server_queue_overflow_is_explicit():
    async def check():
        class WS:
            async def receive(self):
                return {'type':'websocket.receive', 'bytes':bytes(4)+PCM}
        q = asyncio.Queue(maxsize=1)
        q.put_nowait(PCM)
        with pytest.raises(routes.VoiceProblem, match='fell behind'):
            await routes.receive_input(WS(),q)
    asyncio.run(check())


def test_missing_audio_timeout_closes(setup, monkeypatch):
    client, fake = setup
    monkeypatch.setattr(routes, 'INPUT_IDLE_SECONDS', .02)
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        start(ws)
        assert ws.receive_json()['type'] == 'error'
    assert fake.closed.wait(1)


@pytest.mark.parametrize('code, expected', [(401,'API key'), (403,'access denied'), (429,'quota')])
def test_safe_provider_error_categories(setup, monkeypatch, code, expected):
    client, _ = setup
    class UpstreamError(Exception):
        pass
    class Broken(FakeProvider):
        async def send_pcm16(self, chunk):
            error = UpstreamError('SECRET never expose')
            error.code = code
            raise error
    monkeypatch.setattr(routes,'provider_factory',lambda:Broken())
    with client.websocket_connect('/v1/voice', headers=H) as ws:
        start(ws)
        ws.send_bytes(bytes(4)+PCM)
        error = ws.receive_json()
        assert expected in error['message'] and 'SECRET' not in str(error)


def test_computer_stop_during_active_capture():
    async def check():
        b = AudioBuffers()
        started = asyncio.Event()
        aborted = []
        class Stream:
            def start(self): started.set()
            def abort(self): aborted.append(True)
        class Socket:
            async def __aiter__(self):
                await asyncio.Event().wait()
                yield b''
            async def send(self, data): pass
        task = asyncio.create_task(conversation(Socket(),b,Stream(),Stream()))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(aborted) == 2 and b.closed
    asyncio.run(check())


def test_gemini_open_cancellation_closes_clients():
    async def check():
        entered = asyncio.Event()
        closed = []
        @asynccontextmanager
        async def connect(**kwargs):
            entered.set()
            try:
                await asyncio.Event().wait()
                yield None
            finally:
                closed.append('session')
        async def aclose(): closed.append('async')
        def factory(**kwargs):
            return NS(aio=NS(live=NS(connect=connect),aclose=aclose),close=lambda:closed.append('sync'))
        async def run():
            async with GeminiLiveProvider(VoiceConfig('gemini-3.8-live','fake'),factory).open():
                pass
        task = asyncio.create_task(run())
        await entered.wait(); task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        assert closed == ['session','async','sync']
    asyncio.run(check())
