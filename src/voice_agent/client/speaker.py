import threading

import sounddevice as sd

from voice_agent.shared import protocol


class Speaker:
    """Plays 16-bit mono PCM. Defaults to 24 kHz, Gemini's output rate."""

    def __init__(self, sample_rate: int = protocol.OUTPUT_SAMPLE_RATE) -> None:
        self._buffer = bytearray()
        self._lock = threading.Lock()
        self._stream = sd.RawOutputStream(
            samplerate=sample_rate,
            channels=protocol.CHANNELS,
            dtype="int16",
            callback=self._on_audio,
        )

    def start(self) -> None:
        self._stream.start()

    def stop(self) -> None:
        self._stream.stop()
        self._stream.close()

    def play(self, pcm: bytes) -> None:
        with self._lock:
            self._buffer.extend(pcm)

    def clear(self) -> None:
        """Drop everything not yet played (used when the user interrupts)."""
        with self._lock:
            self._buffer.clear()

    def _on_audio(self, outdata, frames, time_info, status) -> None:
        # Runs on the audio thread. Fill with queued audio, pad with silence.
        needed = frames * protocol.SAMPLE_WIDTH_BYTES * protocol.CHANNELS
        with self._lock:
            chunk = bytes(self._buffer[:needed])
            del self._buffer[:needed]
        outdata[: len(chunk)] = chunk
        outdata[len(chunk):] = bytes(needed - len(chunk))