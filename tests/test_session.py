import asyncio
import json

import pytest
from google.genai import types

from voice_agent.config import Settings
from voice_agent.server.providers.base import (
    ProviderError,
    ProviderEvent,
    TextEvent,
    ToolCallEvent,
    TurnCompleteEvent,
    VoiceProvider,
)
from voice_agent.server.providers.gemini_live import (
    DEFAULT_SYSTEM_INSTRUCTION,
    GeminiLiveProvider,
)
from voice_agent.server.session import AgentSession, OUTBOUND_CALL_START_PROMPT
from voice_agent.server.tools.basic import build_default_registry, get_current_time
from voice_agent.server.tools.registry import ToolRegistry
from voice_agent.shared import protocol


class FakeWebSocket:
    def __init__(self, incoming: list[str | bytes]) -> None:
        self._incoming = list(incoming)
        self.sent: list[str | bytes] = []

    async def send(self, message: str | bytes) -> None:
        self.sent.append(message)

    def __aiter__(self):
        return self._iter()

    async def _iter(self):
        for item in self._incoming:
            await asyncio.sleep(0)
            yield item
        # Give background provider pump a moment to flush events before closing.
        await asyncio.sleep(0.02)


class FakeProvider(VoiceProvider):
    def __init__(self, *, fail_connect: bool = False, use_tool: bool = False) -> None:
        self.fail_connect = fail_connect
        self.use_tool = use_tool
        self.connected = False
        self.closed = False
        self.sent_texts: list[str] = []
        self.tool_results: list[tuple[str, str, dict]] = []
        self._queue: asyncio.Queue[ProviderEvent | None] = asyncio.Queue()

    async def connect(self) -> None:
        if self.fail_connect:
            raise ProviderError("bad api key")
        self.connected = True

    async def close(self) -> None:
        self.closed = True
        await self._queue.put(None)

    async def send_text(self, text: str) -> None:
        self.sent_texts.append(text)
        if text == OUTBOUND_CALL_START_PROMPT:
            return
        if self.use_tool:
            await self._queue.put(
                ToolCallEvent(call_id="call-1", name="ping", args={"city": "Bangalore"})
            )
        else:
            await self._queue.put(TextEvent(text="Hello "))
            await self._queue.put(TextEvent(text="from Gemini"))
            await self._queue.put(TurnCompleteEvent())

    async def send_audio(self, chunk: bytes) -> None:
        pass

    async def send_tool_result(self, call_id: str, name: str, result: dict) -> None:
        self.tool_results.append((call_id, name, result))
        await self._queue.put(TextEvent(text=f"Weather in {result['city']}: sunny"))
        await self._queue.put(TurnCompleteEvent())

    async def events(self):
        while True:
            event = await self._queue.get()
            if event is None:
                break
            yield event


async def test_session_text_round_trip():
    ws = FakeWebSocket(
        [
            protocol.encode(protocol.START),
            protocol.encode(protocol.TEXT, text="hi"),
            protocol.encode(protocol.STOP),
        ]
    )
    provider = FakeProvider()
    session = AgentSession(ws, provider)

    await session.run()

    decoded = [json.loads(item) for item in ws.sent]
    assert decoded[0] == {"type": "ready"}
    assert {"type": "transcript", "role": "agent", "text": "Hello from Gemini"} in decoded
    assert {"type": "turn_complete"} in decoded
    assert provider.sent_texts == [OUTBOUND_CALL_START_PROMPT, "hi"]
    assert provider.closed is True


async def test_session_executes_tool_call():
    registry = ToolRegistry()
    registry.register(
        name="ping",
        description="Echo city",
        parameters={"type": "object", "properties": {"city": {"type": "string"}}},
        fn=lambda city: {"city": city, "ok": True},
    )
    ws = FakeWebSocket(
        [
            protocol.encode(protocol.START),
            protocol.encode(protocol.TEXT, text="weather in Bangalore"),
            protocol.encode(protocol.STOP),
        ]
    )
    provider = FakeProvider(use_tool=True)
    session = AgentSession(ws, provider, tools=registry)

    await session.run()

    decoded = [json.loads(item) for item in ws.sent]
    assert {
        "type": "tool_call",
        "name": "ping",
        "args": {"city": "Bangalore"},
    } in decoded
    assert {
        "type": "transcript",
        "role": "agent",
        "text": "Weather in Bangalore: sunny",
    } in decoded
    assert provider.sent_texts == [OUTBOUND_CALL_START_PROMPT, "weather in Bangalore"]
    assert provider.tool_results == [("call-1", "ping", {"city": "Bangalore", "ok": True})]


async def test_session_reports_connect_error():
    ws = FakeWebSocket([protocol.encode(protocol.START)])
    provider = FakeProvider(fail_connect=True)
    session = AgentSession(ws, provider)

    await session.run()

    decoded = [json.loads(item) for item in ws.sent]
    assert decoded == [{"type": "error", "message": "bad api key"}]


async def test_session_rejects_text_before_start():
    ws = FakeWebSocket([protocol.encode(protocol.TEXT, text="hello")])
    provider = FakeProvider()
    session = AgentSession(ws, provider)

    await session.run()

    decoded = [json.loads(item) for item in ws.sent]
    assert decoded[0]["type"] == "error"


def test_default_tools_and_gemini_config():
    registry = build_default_registry()
    names = {d.name for d in registry.declarations()}
    assert names == {"get_current_time", "get_weather"}

    now = get_current_time("UTC")
    assert now["timezone"] == "UTC"
    assert "datetime" in now

    local_now = get_current_time("local")
    assert "datetime" in local_now

    settings = Settings(
        gemini_api_key="test-key",
        host="localhost",
        port=8765,
        model="gemini-4-live",
        log_level="INFO",
    )
    provider = GeminiLiveProvider(settings=settings, tools=registry)
    config = provider._build_config()
    assert config.response_modalities == [types.Modality.AUDIO]
    assert config.output_audio_transcription is not None
    assert config.system_instruction == DEFAULT_SYSTEM_INSTRUCTION
    assert "Phase 2: EOI Cold Call Script" in DEFAULT_SYSTEM_INSTRUCTION
    assert "exclusive source" in DEFAULT_SYSTEM_INSTRUCTION
    assert "late November / early December" in DEFAULT_SYSTEM_INSTRUCTION
    assert config.tools is not None

    campaign_provider = GeminiLiveProvider(settings=settings)
    assert campaign_provider._build_config().tools is None

    msg = types.LiveServerMessage(
        server_content=types.LiveServerContent(
            output_transcription=types.Transcription(text="26C in Bangalore"),
            turn_complete=True,
        )
    )
    events = provider._translate_message(msg)
    assert events == [TextEvent(text="26C in Bangalore"), TurnCompleteEvent()]
