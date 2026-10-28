"""Google-specific protocol stays here. Never echo SDK exceptions to clients."""
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import os
from .provider import VoiceEvent

INSTRUCTIONS = (
    'You are Focus, a concise voice-operated computer interface, not a companion. '
    'Give short, clear answers and accept natural follow-up questions. '
    'No email, calendar, web, device operations, or other tools are connected. '
    'Never claim to have performed an external action. Explain that it is not connected.'
)
MODELS = {'gemini-3.8-live', 'gemini-3.1-flash-live-preview'}


@dataclass(frozen=True)
class VoiceConfig:
    model: str
    api_key: str = field(repr=False)

    @classmethod
    def from_env(cls):
        if os.getenv('FOCUS_AI_PROVIDER') != 'gemini':
            raise ValueError('Set FOCUS_AI_PROVIDER=gemini; no fallback is available.')
        model = os.getenv('FOCUS_GEMINI_LIVE_MODEL', '')
        if model not in MODELS:
            raise ValueError('Select a documented Gemini Live model explicitly; see the voice README.')
        if os.getenv('FOCUS_GEMINI_FREE_TIER_CONFIRMED') != '1':
            raise ValueError('Verify project billing is disabled and free model access, then confirm locally.')
        key = os.getenv('GEMINI_API_KEY', '')
        if not key:
            raise ValueError('GEMINI_API_KEY is missing on the backend.')
        return cls(model, key)


class GeminiSession:
    def __init__(self, session):
        self.session = session

    async def send_pcm16(self, chunk):
        from google.genai import types
        await self.session.send_realtime_input(
            audio=types.Blob(data=chunk, mime_type='audio/pcm;rate=16000'))

    async def receive_events(self):
        # SDK receive() ends at each turn; keep receiving for follow-ups.
        while True:
            received = False
            async for message in self.session.receive():
                received = True
                if message.go_away is not None:
                    yield VoiceEvent('closed')
                    return
                content = message.server_content
                if content is None:
                    continue  # Ignore text, tool calls and metadata; never execute them.
                if content.interrupted:
                    yield VoiceEvent('interrupted')
                    continue  # Do not replay audio from an interrupted event.
                if content.model_turn:
                    for part in content.model_turn.parts or []:
                        blob = part.inline_data
                        if blob and blob.data:
                            if blob.mime_type not in ('audio/pcm;rate=24000', 'audio/pcm;rate=24000;channels=1'):
                                raise RuntimeError('Unexpected provider audio format')
                            if len(blob.data) % 2:
                                raise RuntimeError('Unaligned provider audio')
                            yield VoiceEvent('audio', blob.data)
                if content.turn_complete:
                    yield VoiceEvent('turn_complete')
            if not received:
                yield VoiceEvent('closed')
                return


class GeminiLiveProvider:
    def __init__(self, config, client_factory=None):
        self.config = config
        self.client_factory = client_factory

    @asynccontextmanager
    async def open(self):
        from google import genai
        from google.genai import types
        factory = self.client_factory or genai.Client
        # Explicit Developer API, no Vertex/Cloud credentials or SDK HTTP retries.
        client = factory(api_key=self.config.api_key, vertexai=False,
                         http_options=types.HttpOptions(
                             retry_options=types.HttpRetryOptions(attempts=1)))
        try:
            async with client.aio.live.connect(model=self.config.model, config={
                'response_modalities': ['AUDIO'],
                'system_instruction': INSTRUCTIONS,
                'tools': [],
                'realtime_input_config': {'automatic_activity_detection': {'disabled': False}},
            }) as session:
                yield GeminiSession(session)
        finally:
            await client.aio.aclose()
            client.close()
