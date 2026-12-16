import pytest

from voice_agent.shared import protocol


def test_round_trip():
    raw = protocol.encode(protocol.TRANSCRIPT, role="user", text="hello")
    msg = protocol.decode(raw)
    assert msg == {"type": "transcript", "role": "user", "text": "hello"}


def test_encode_rejects_unknown_type():
    with pytest.raises(protocol.ProtocolError):
        protocol.encode("nonsense")


def test_decode_rejects_bad_json():
    with pytest.raises(protocol.ProtocolError):
        protocol.decode("{not json")


def test_decode_rejects_missing_type():
    with pytest.raises(protocol.ProtocolError):
        protocol.decode('{"text": "hi"}')


def test_chunk_size():
    assert protocol.INPUT_CHUNK_BYTES == 1280