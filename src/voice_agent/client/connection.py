from collections.abc import AsyncIterator

from websockets.asyncio.client import ClientConnection, connect

from voice_agent.shared import protocol


class Connection:
    """Thin wrapper around the WebSocket so the rest of the client stays simple."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._ws: ClientConnection | None = None

    async def __aenter__(self) -> "Connection":
        self._ws = await connect(self._url)
        return self

    async def __aexit__(self, *exc_info) -> None:
        if self._ws is not None:
            await self._ws.close()

    async def send_event(self, msg_type: str, **fields) -> None:
        await self._ws.send(protocol.encode(msg_type, **fields))

    async def send_audio(self, chunk: bytes) -> None:
        await self._ws.send(chunk)

    async def messages(self) -> AsyncIterator[str | bytes]:
        async for message in self._ws:
            yield message