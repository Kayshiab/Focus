"""Small provider boundary. No task IDs, tool execution, or transcript storage."""
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import AsyncIterator, Literal, Protocol


@dataclass(frozen=True)
class VoiceEvent:
    kind: Literal['audio', 'interrupted', 'turn_complete', 'closed']
    audio: bytes = b''


class VoiceSession(Protocol):
    async def send_pcm16(self, chunk: bytes) -> None: ...
    def receive_events(self) -> AsyncIterator[VoiceEvent]: ...


class VoiceProvider(Protocol):
    # Exiting the context closes the provider session, including on cancellation.
    def open(self) -> AbstractAsyncContextManager[VoiceSession]: ...
