import asyncio
import contextlib

from voice_agent.client.connection import Connection
from voice_agent.client.microphone import Microphone
from voice_agent.client.speaker import Speaker
from voice_agent.config import load_settings, setup_logging
from voice_agent.shared import protocol


class Client:
    def __init__(self, conn: Connection, mic: Microphone, speaker: Speaker) -> None:
        self._conn = conn
        self._mic = mic
        self._speaker = speaker
        self._ready = asyncio.Event()
        self._pending: dict[str, str] = {}  # transcript text per role, until the turn ends

    async def send_audio(self) -> None:
        # Start the mic only once the model is connected, so no stale audio is sent.
        await self._ready.wait()
        self._mic.start()
        async for chunk in self._mic.chunks():
            await self._conn.send_audio(chunk)

    async def receive(self) -> None:
        async for message in self._conn.messages():
            if isinstance(message, bytes):
                self._speaker.play(message)
                continue
            try:
                msg = protocol.decode(message)
            except protocol.ProtocolError as exc:
                print(f"[bad message from server] {exc}")
                continue
            self._handle_event(msg)

    def _handle_event(self, msg: dict) -> None:
        kind = msg["type"]
        if kind == protocol.READY:
            self._ready.set()
            print("Connected. Start talking. Press Ctrl+C to quit.")
        elif kind == protocol.TRANSCRIPT:
            role = msg.get("role", "agent")
            self._pending[role] = self._pending.get(role, "") + msg.get("text", "")
        elif kind == protocol.INTERRUPTED:
            self._speaker.clear()  # stop talking immediately
            self._flush()
        elif kind == protocol.TURN_COMPLETE:
            self._flush()
        elif kind == protocol.TOOL_CALL:
            print(f"[tool] {msg.get('name')}")
        elif kind == protocol.ERROR:
            print(f"[error] {msg.get('message')}")

    def _flush(self) -> None:
        for role in ("user", "agent"):
            text = self._pending.pop(role, "").strip()
            if text:
                print(f"[{role}] {text}")


async def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    url = f"ws://{settings.host}:{settings.port}"

    mic = Microphone()
    speaker = Speaker()
    async with Connection(url) as conn:
        client = Client(conn, mic, speaker)
        await conn.send_event(protocol.START)
        speaker.start()
        tasks = [
            asyncio.create_task(client.receive()),
            asyncio.create_task(client.send_audio()),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()  # re-raise any error instead of hiding it
        finally:
            for task in tasks:
                task.cancel()
            with contextlib.suppress(Exception):
                await conn.send_event(protocol.STOP)
            mic.stop()
            speaker.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass