import asyncio
import logging
from collections.abc import AsyncIterator

import sounddevice as sd

from voice_agent.shared import protocol

log = logging.getLogger(__name__)


class Microphone:
    """Captures 16 kHz mono audio in 40 ms chunks."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=100)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stream: sd.RawInputStream | None = None

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        blocksize = protocol.INPUT_CHUNK_BYTES // protocol.SAMPLE_WIDTH_BYTES
        self._stream = sd.RawInputStream(
            samplerate=protocol.INPUT_SAMPLE_RATE,
            channels=protocol.CHANNELS,
            dtype="int16",
            blocksize=blocksize,
            callback=self._on_audio,
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._enqueue, None)

    def _on_audio(self, indata, frames, time_info, status) -> None:
        if status:
            log.warning("microphone status: %s", status)
        loop = self._loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._enqueue, bytes(indata))
            except RuntimeError:
                pass

    def _enqueue(self, chunk: bytes | None) -> None:
        if chunk is None:
            # Clear backlog so stop signal is seen promptly
            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
            try:
                self._queue.put_nowait(None)
            except asyncio.QueueFull:
                pass
            return

        try:
            self._queue.put_nowait(chunk)
        except asyncio.QueueFull:
            log.warning("microphone queue full, dropping a chunk")

    async def chunks(self) -> AsyncIterator[bytes]:
        while True:
            item = await self._queue.get()
            if item is None:
                break
            yield item