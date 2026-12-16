import json

# Audio format (see the doc's decisions table)
INPUT_SAMPLE_RATE = 16_000   # microphone -> Gemini
OUTPUT_SAMPLE_RATE = 24_000  # Gemini -> speaker
CHANNELS = 1
SAMPLE_WIDTH_BYTES = 2       # 16-bit
CHUNK_MS = 40
INPUT_CHUNK_BYTES = (
    INPUT_SAMPLE_RATE * CHUNK_MS // 1000 * SAMPLE_WIDTH_BYTES * CHANNELS
)  # 1280

# Client -> server
START = "start"
TEXT = "text"
STOP = "stop"

# Server -> client
READY = "ready"
TRANSCRIPT = "transcript"
INTERRUPTED = "interrupted"
TURN_COMPLETE = "turn_complete"
TOOL_CALL = "tool_call"
ERROR = "error"

ALL_TYPES = {
    START, TEXT, STOP,
    READY, TRANSCRIPT, INTERRUPTED, TURN_COMPLETE, TOOL_CALL, ERROR,
}


class ProtocolError(ValueError):
    """Raised when a message doesn't follow the protocol."""


def encode(msg_type: str, **fields) -> str:
    if msg_type not in ALL_TYPES:
        raise ProtocolError(f"unknown message type: {msg_type}")
    return json.dumps({"type": msg_type, **fields})


def decode(raw: str) -> dict:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProtocolError("message is not valid JSON") from exc
    if not isinstance(data, dict) or data.get("type") not in ALL_TYPES:
        raise ProtocolError("message has a missing or unknown type")
    return data