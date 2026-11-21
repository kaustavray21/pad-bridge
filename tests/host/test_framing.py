import json
from pathlib import Path

import pytest
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import (
    HEADER_SIZE,
    MAX_PAYLOAD,
    Channel,
    Frame,
    FrameDecoder,
    encode_frame,
)

VECTORS = json.loads(
    (
        Path(__file__).resolve().parents[2] / "protocol/test-vectors/v1/framing-handshake.json"
    ).read_text()
)


@pytest.mark.parametrize("vec", VECTORS["frames"], ids=lambda v: v["name"])
def test_encode_matches_vector(vec):
    frame = Frame(Channel(vec["channel"]), bytes.fromhex(vec["payload_hex"]), vec["flags"])
    assert encode_frame(frame).hex() == vec["encoded_hex"]


@pytest.mark.parametrize("vec", VECTORS["frames"], ids=lambda v: v["name"])
def test_decode_matches_vector_byte_by_byte(vec):
    decoder = FrameDecoder()
    frames = []
    for byte in bytes.fromhex(vec["encoded_hex"]):
        frames += decoder.feed(bytes([byte]))
    assert frames == [
        Frame(Channel(vec["channel"]), bytes.fromhex(vec["payload_hex"]), vec["flags"])
    ]
    assert decoder.buffered == 0


@pytest.mark.parametrize("vec", VECTORS["decode_errors"], ids=lambda v: v["name"])
def test_decode_errors(vec):
    with pytest.raises(ProtocolError) as info:
        FrameDecoder().feed(bytes.fromhex(vec["bytes_hex"]))
    assert info.value.code == vec["code"]
    assert info.value.fatal


@pytest.mark.parametrize("vec", VECTORS["decode_ok_edge"], ids=lambda v: v["name"])
def test_decode_edge_cases(vec):
    assert len(FrameDecoder().feed(bytes.fromhex(vec["bytes_hex"]))) == vec["complete_frames"]


def test_many_frames_in_one_chunk_and_split_across_chunks():
    stream = b"".join(
        encode_frame(Frame(Channel.CONTROL, f'{{"n":{i}}}'.encode())) for i in range(50)
    )
    decoder = FrameDecoder()
    out = decoder.feed(stream[:7]) + decoder.feed(stream[7:300]) + decoder.feed(stream[300:])
    assert [json.loads(f.payload)["n"] for f in out] == list(range(50))


def test_oversized_header_rejected_before_payload_arrives():
    decoder = FrameDecoder()
    header = encode_frame(Frame(Channel.INPUT, b""))[:8] + (10**6).to_bytes(4, "big")
    with pytest.raises(ProtocolError, match="frame_too_large"):
        decoder.feed(header)


@pytest.mark.parametrize("channel", list(Channel))
def test_max_payload_round_trips(channel):
    frame = Frame(channel, b"x" * MAX_PAYLOAD[channel])
    assert FrameDecoder().feed(encode_frame(frame)) == [frame]


def test_encode_rejects_oversize_and_flags_on_json_channels():
    with pytest.raises(ProtocolError, match="frame_too_large"):
        encode_frame(Frame(Channel.INPUT, b"x" * (MAX_PAYLOAD[Channel.INPUT] + 1)))
    with pytest.raises(ValueError):
        encode_frame(Frame(Channel.CONTROL, b"{}", flags=1))


def test_header_size_is_twelve():
    assert HEADER_SIZE == 12
