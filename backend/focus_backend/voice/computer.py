"""Explicitly started local mic/speaker client. Run with headphones; Ctrl+C stops."""
import asyncio
from contextlib import ExitStack
import json
import os
import queue
import sys
import threading
from .routes import START, FRAME_BYTES


class AudioBuffers:
    """Bounded, thread-safe callback buffers; overflow stops instead of losing speech."""
    def __init__(self):
        self.input = queue.Queue(maxsize=10)
        self.output = bytearray()
        self.lock = threading.Lock()
        self.failed = threading.Event()
        self.closed = False

    def capture(self, data):
        with self.lock:
            if self.closed or self.failed.is_set():
                return
            if len(data) != FRAME_BYTES:
                self.failed.set()
                return
            try:
                self.input.put_nowait(bytes(data))
            except queue.Full:
                self.failed.set()

    def enqueue_output(self, data):
        with self.lock:
            if self.closed:
                return
            if len(data) % 2 or len(self.output) + len(data) > 24000 * 2 * 5:
                self.failed.set()
                return
            self.output.extend(data)

    def playback(self, size):
        with self.lock:
            if self.closed or self.failed.is_set():
                return bytes(size)
            chunk = bytes(self.output[:size])
            del self.output[:size]
            return chunk + bytes(size - len(chunk))

    def interrupt(self):
        with self.lock:
            self.output.clear()

    def close(self):
        with self.lock:
            self.closed = True
            self.output.clear()
            while not self.input.empty():
                self.input.get_nowait()


async def conversation(ws, buffers, input_stream, output_stream):
    from .routes import race

    async def upload():
        sequence = 0
        while True:
            if buffers.failed.is_set():
                raise RuntimeError('Audio overflow or device error. Stopped; restart.')
            try:
                chunk = buffers.input.get_nowait()
            except queue.Empty:
                await asyncio.sleep(.005)
                continue
            await asyncio.wait_for(ws.send(sequence.to_bytes(4, 'big') + chunk), 2)
            sequence += 1

    async def download():
        async for message in ws:
            if isinstance(message, bytes):
                buffers.enqueue_output(message)
            else:
                event = json.loads(message)
                if event.get('type') == 'interrupted':
                    buffers.interrupt()
                    # Abort drops frames already submitted to PortAudio, not just our queue.
                    output_stream.abort()
                    output_stream.start()
                elif event.get('type') == 'error':
                    print('Voice service stopped. Check backend configuration, free quota or network.')
                    return
                elif event.get('type') == 'closed':
                    print('Provider session ended. Start again to reconnect.')
                    return
                elif event.get('type') == 'turn_complete':
                    # Generation complete is not proof playback completed.
                    print('Reply generated; follow-up speech is welcome.')

    try:
        output_stream.start()
        input_stream.start()
        print('MICROPHONE ON. Speak naturally. Ctrl+C stops. Five-minute maximum.')
        await race(upload(), download())
    finally:
        buffers.close()
        # Abort, rather than drain, pending speaker data on Stop/network failure.
        for stream in (input_stream, output_stream):
            try:
                stream.abort()
            except Exception:
                pass


async def run():
    import sounddevice as sd
    from websockets.asyncio.client import connect
    token = os.getenv('FOCUS_DEV_TOKEN', '')
    if not token:
        raise RuntimeError('Set the backend development token in this terminal.')
    if sys.byteorder != 'little':
        raise RuntimeError('This PCM client currently requires a little-endian computer.')
    port = int(os.getenv('FOCUS_VOICE_PORT', '8000'))
    if not 1024 <= port <= 65535:
        raise RuntimeError('Choose a local port between 1024 and 65535.')
    buffers = AudioBuffers()

    def capture(data, frames, timing, status):
        if status:
            buffers.failed.set()
        buffers.capture(data)

    def playback(data, frames, timing, status):
        if status:
            buffers.failed.set()
        data[:] = buffers.playback(len(data))

    # Open/preflight devices before provider use, but do not start recording yet.
    with ExitStack() as stack:
        mic = sd.RawInputStream(samplerate=16000, channels=1, dtype='int16',
                                blocksize=320, callback=capture)
        stack.callback(mic.close)
        speaker = sd.RawOutputStream(samplerate=24000, channels=1, dtype='int16',
                                     blocksize=480, callback=playback)
        stack.callback(speaker.close)
        try:
            async with connect(f'ws://127.0.0.1:{port}/v1/voice',
                               additional_headers={'X-Focus-Dev-Token': token},
                               open_timeout=5, close_timeout=2, max_size=16384,
                               max_queue=4, proxy=None) as ws:
                await ws.send(json.dumps(START))
                first = json.loads(await asyncio.wait_for(ws.recv(), 20))
                if first != {'type': 'ready', 'format': 'pcm_s16le', 'sample_rate': 24000, 'channels': 1}:
                    raise RuntimeError('Backend not ready. Check voice configuration and free model access.')
                await conversation(ws, buffers, mic, speaker)
        finally:
            buffers.close()


def main():
    print('Focus computer voice prototype. Use headphones and non-sensitive speech.')
    print('No recordings saved locally. Your voice is sent to the configured Gemini project.')
    if input('Press Enter to start, or type anything to exit: '):
        return
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except Exception:
        # Third-party exception strings can contain credentials or provider details.
        print('Could not continue: check mic/speaker permissions, 16/24 kHz support, '
              'backend, development token, model access and free quota. No automatic retry.')
    finally:
        print('MICROPHONE OFF. Voice connection closed.')


if __name__ == '__main__':
    main()
