import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Protocol

from voice_agent.server.providers.base import (
    AudioEvent,
    ErrorEvent,
    InterruptedEvent,
    TextEvent,
    ToolCallEvent,
    TurnCompleteEvent,
    VoiceProvider,
)
from voice_agent.server.tools.registry import ToolRegistry
from voice_agent.shared import protocol

log = logging.getLogger(__name__)

OUTBOUND_CALL_START_PROMPT = (
    "Begin the outbound call now using the approved opening in your system "
    "instructions. The prospect's name is unavailable, so omit the name and do not "
    "invent campaign details."
)


class WebSocketLike(Protocol):
    async def send(self, message: str | bytes) -> None: ...
    def __aiter__(self) -> AsyncIterator[str | bytes]: ...


class AgentSession:
    """Bridges a client WebSocket connection with a VoiceProvider and ToolRegistry."""

    def __init__(
        self,
        websocket: WebSocketLike,
        provider: VoiceProvider,
        tools: ToolRegistry | None = None,
    ) -> None:
        self._ws = websocket
        self._provider = provider
        self._tools = tools
        self._started = False
        self._pump_task: asyncio.Task[None] | None = None

    async def run(self) -> None:
        try:
            async for message in self._ws:
                if isinstance(message, bytes):
                    if self._started:
                        await self._provider.send_audio(message)
                    continue

                try:
                    msg = protocol.decode(message)
                except protocol.ProtocolError as exc:
                    await self._ws.send(protocol.encode(protocol.ERROR, message=str(exc)))
                    continue

                msg_type = msg["type"]
                if msg_type == protocol.START:
                    await self._handle_start()
                elif msg_type == protocol.TEXT:
                    await self._handle_text(msg.get("text", ""))
                elif msg_type == protocol.STOP:
                    break
        finally:
            await self.close()

    async def _handle_start(self) -> None:
        if self._started:
            await self._ws.send(protocol.encode(protocol.READY))
            return

        try:
            await self._provider.connect()
        except Exception as exc:
            log.exception("failed to start provider session")
            await self._ws.send(protocol.encode(protocol.ERROR, message=str(exc)))
            return

        self._started = True
        self._pump_task = asyncio.create_task(self._pump_provider_events())
        await self._handle_text(OUTBOUND_CALL_START_PROMPT)
        await self._ws.send(protocol.encode(protocol.READY))

    async def _handle_text(self, text: str) -> None:
        if not self._started:
            await self._ws.send(
                protocol.encode(protocol.ERROR, message="session has not started")
            )
            return
        if not text:
            return
        try:
            await self._provider.send_text(text)
        except Exception as exc:
            log.exception("failed to send text to provider")
            await self._ws.send(protocol.encode(protocol.ERROR, message=str(exc)))

    async def _pump_provider_events(self) -> None:
        text_chunks: list[str] = []
        try:
            async for event in self._provider.events():
                if isinstance(event, TextEvent):
                    text_chunks.append(event.text)
                elif isinstance(event, AudioEvent):
                    await self._ws.send(event.data)
                elif isinstance(event, ToolCallEvent):
                    await self._handle_tool_call(event)
                elif isinstance(event, InterruptedEvent):
                    text_chunks.clear()
                    await self._ws.send(protocol.encode(protocol.INTERRUPTED))
                elif isinstance(event, TurnCompleteEvent):
                    if text_chunks:
                        full_text = "".join(text_chunks).strip()
                        text_chunks.clear()
                        if full_text:
                            await self._ws.send(
                                protocol.encode(
                                    protocol.TRANSCRIPT, role="agent", text=full_text
                                )
                            )
                    await self._ws.send(protocol.encode(protocol.TURN_COMPLETE))
                elif isinstance(event, ErrorEvent):
                    text_chunks.clear()
                    await self._ws.send(
                        protocol.encode(protocol.ERROR, message=event.message)
                    )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("provider event pump crashed")
            try:
                await self._ws.send(protocol.encode(protocol.ERROR, message=str(exc)))
            except Exception:
                pass

    async def _handle_tool_call(self, event: ToolCallEvent) -> None:
        await self._ws.send(
            protocol.encode(protocol.TOOL_CALL, name=event.name, args=event.args)
        )
        if self._tools is None:
            result = {"error": f"no tool registry configured for {event.name}"}
        else:
            result = await self._tools.execute(event.name, event.args)
        await self._provider.send_tool_result(event.call_id, event.name, result)

    async def close(self) -> None:
        if self._pump_task is not None and not self._pump_task.done():
            self._pump_task.cancel()
            await asyncio.gather(self._pump_task, return_exceptions=True)
        self._pump_task = None
        if self._started:
            self._started = False
            await self._provider.close()

