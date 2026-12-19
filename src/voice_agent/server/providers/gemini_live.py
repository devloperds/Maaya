import logging
import os
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from typing import Any

from google import genai
from google.genai import types
from google.genai.live import AsyncSession

from voice_agent.config import Settings
from voice_agent.server.providers.base import (
    AudioEvent,
    ErrorEvent,
    InterruptedEvent,
    ProviderError,
    ProviderEvent,
    TextEvent,
    ToolCallEvent,
    TurnCompleteEvent,
    VoiceProvider,
)
from voice_agent.server.tools.registry import ToolRegistry
from voice_agent.shared import protocol

log = logging.getLogger(__name__)

DEFAULT_SYSTEM_INSTRUCTION = (
    "You are Maaya, a helpful, concise voice and text assistant. "
    "Use the available tools whenever the user asks for live information such as "
    "current weather or time."
)


class GeminiLiveProvider(VoiceProvider):
    """Gemini Live API provider built on google-genai's async live session."""

    def __init__(
        self,
        settings: Settings,
        tools: ToolRegistry | None = None,
        system_instruction: str = DEFAULT_SYSTEM_INSTRUCTION,
    ) -> None:
        self._settings = settings
        self._tools = tools
        self._system_instruction = system_instruction
        self._client: genai.Client | None = None
        self._ctx: AbstractAsyncContextManager[AsyncSession] | None = None
        self._session: AsyncSession | None = None
        self._closed = False

    def _build_client(self, *, vertexai: bool | None = None) -> genai.Client:
        use_vertex_env = os.getenv("GOOGLE_GENAI_USE_VERTEXAI")
        if vertexai is None and use_vertex_env is not None:
            vertexai = use_vertex_env.strip().lower() in {"1", "true", "yes"}

        http_options = None if vertexai else {"api_version": "v1beta"}
        return genai.Client(
            api_key=self._settings.gemini_api_key,
            vertexai=vertexai,
            http_options=http_options,
        )

    def _build_config(self) -> types.LiveConnectConfig:
        tool_list: list[types.Tool] = []
        if self._tools and len(self._tools.declarations()) > 0:
            tool_list.append(types.Tool(function_declarations=self._tools.declarations()))

        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription=types.AudioTranscriptionConfig(),
            system_instruction=self._system_instruction,
            tools=tool_list or None,
        )

    async def connect(self) -> None:
        if not self._settings.gemini_api_key:
            raise ProviderError(
                "GEMINI_API_KEY is missing. Add GEMINI_API_KEY=... to your .env file."
            )

        self._closed = False
        config = self._build_config()

        # Standard Gemini Developer API uses v1beta; Express Mode AQ. keys may require vertexai=True.
        try:
            self._client = self._build_client()
            self._ctx = self._client.aio.live.connect(
                model=self._settings.model, config=config
            )
            self._session = await self._ctx.__aenter__()
        except Exception as exc:
            await self._cleanup_connection()
            if (
                self._settings.gemini_api_key.startswith("AQ.")
                and os.getenv("GOOGLE_GENAI_USE_VERTEXAI") is None
            ):
                log.info("Developer API live connect failed (%s); retrying with vertexai=True", exc)
                try:
                    self._client = self._build_client(vertexai=True)
                    self._ctx = self._client.aio.live.connect(
                        model=self._settings.model, config=config
                    )
                    self._session = await self._ctx.__aenter__()
                    return
                except Exception as vertex_exc:
                    await self._cleanup_connection()
                    raise ProviderError(f"Gemini Live connection failed: {vertex_exc}") from vertex_exc
            raise ProviderError(f"Gemini Live connection failed: {exc}") from exc

    async def _cleanup_connection(self) -> None:
        ctx, self._ctx = self._ctx, None
        self._session = None
        if ctx is not None:
            try:
                await ctx.__aexit__(None, None, None)
            except Exception:
                log.debug("error closing Gemini Live context", exc_info=True)

    async def close(self) -> None:
        self._closed = True
        await self._cleanup_connection()

    async def send_text(self, text: str) -> None:
        if self._session is None:
            raise ProviderError("provider is not connected")
        await self._session.send_realtime_input(text=text)

    async def send_audio(self, chunk: bytes) -> None:
        if self._session is None:
            raise ProviderError("provider is not connected")
        await self._session.send_realtime_input(
            audio=types.Blob(
                data=chunk,
                mime_type=f"audio/pcm;rate={protocol.INPUT_SAMPLE_RATE}",
            )
        )

    async def send_tool_result(
        self, call_id: str, name: str, result: dict[str, Any]
    ) -> None:
        if self._session is None:
            raise ProviderError("provider is not connected")
        await self._session.send_tool_response(
            function_responses=[
                types.FunctionResponse(
                    id=call_id,
                    name=name,
                    response=result,
                )
            ]
        )

    async def events(self) -> AsyncIterator[ProviderEvent]:
        if self._session is None:
            raise ProviderError("provider is not connected")

        try:
            # AsyncSession.receive() exits at the end of each turn, so loop across turns.
            while not self._closed and self._session is not None:
                received_any = False
                async for message in self._session.receive():
                    received_any = True
                    for event in self._translate_message(message):
                        yield event
                if not received_any:
                    break
        except Exception as exc:
            if not self._closed:
                log.exception("Gemini Live receive loop failed")
                yield ErrorEvent(message=str(exc))

    def _translate_message(self, message: types.LiveServerMessage) -> list[ProviderEvent]:
        events: list[ProviderEvent] = []

        if message.tool_call and message.tool_call.function_calls:
            for call in message.tool_call.function_calls:
                events.append(
                    ToolCallEvent(
                        call_id=call.id or "",
                        name=call.name or "",
                        args=dict(call.args or {}),
                    )
                )

        content = message.server_content
        if content is None:
            return events

        if content.model_turn and content.model_turn.parts:
            for part in content.model_turn.parts:
                if part.text and not getattr(part, "thought", False):
                    events.append(TextEvent(text=part.text))
                if part.inline_data and part.inline_data.data:
                    events.append(AudioEvent(data=part.inline_data.data))

        if content.output_transcription and content.output_transcription.text:
            events.append(TextEvent(text=content.output_transcription.text))

        if content.interrupted:
            events.append(InterruptedEvent())

        if content.turn_complete:
            events.append(TurnCompleteEvent())

        return events
