from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TextEvent:
    text: str


@dataclass(frozen=True)
class AudioEvent:
    data: bytes


@dataclass(frozen=True)
class ToolCallEvent:
    call_id: str
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class TurnCompleteEvent:
    pass


@dataclass(frozen=True)
class InterruptedEvent:
    pass


@dataclass(frozen=True)
class ErrorEvent:
    message: str


ProviderEvent = (
    TextEvent
    | AudioEvent
    | ToolCallEvent
    | TurnCompleteEvent
    | InterruptedEvent
    | ErrorEvent
)


class ProviderError(RuntimeError):
    """Raised when the upstream model provider fails to connect or respond."""


class VoiceProvider(ABC):
    """Abstract interface for bidirectional conversational model providers."""

    @abstractmethod
    async def connect(self) -> None:
        """Open the session with the upstream model."""

    @abstractmethod
    async def close(self) -> None:
        """Close the upstream model session."""

    @abstractmethod
    async def send_text(self, text: str) -> None:
        """Send a user text turn to the model."""

    @abstractmethod
    async def send_audio(self, chunk: bytes) -> None:
        """Send a raw PCM audio chunk to the model."""

    @abstractmethod
    async def send_tool_result(
        self, call_id: str, name: str, result: dict[str, Any]
    ) -> None:
        """Return a tool execution result to the model."""

    @abstractmethod
    def events(self) -> AsyncIterator[ProviderEvent]:
        """Yield normalized events emitted by the model."""

