import json
from pathlib import Path

import pytest
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import (
    FLAG_FIRST,
    FLAG_LAST,
    Channel,
    Frame,
    FrameDecoder,
    encode_frame,
)
from padbridge.protocol.video import (
    MAX_CHUNK,
    SUBHEADER_SIZE,
    AccessUnit,
    Reassembler,
    chunk_access_unit,
)

VECTORS = Path(__file__).resolve().parents[2] / "protocol/test-vectors/v1/video.json"


def au(size, key=False):
    return AccessUnit(7, 123_456, bytes(i % 251 for i in range(size)), keyframe=key)


@pytest.mark.parametrize(
    "size", [1, MAX_CHUNK - SUBHEADER_SIZE, MAX_CHUNK - SUBHEADER_SIZE + 1, 200_000]
)
def test_chunking_round_trips_through_framing(size):
    unit = au(size, key=True)
    frames = chunk_access_unit(unit)
    assert frames[0].flags & FLAG_FIRST and frames[-1].flags & FLAG_LAST
    assert all(len(f.payload) <= MAX_CHUNK for f in frames)
    wire = b"".join(encode_frame(f) for f in frames)
    decoded = FrameDecoder().feed(wire)
    r = Reassembler()
    out = [r.push(f) for f in decoded]
    assert out[:-1] == [None] * (len(out) - 1) and out[-1] == unit


def test_single_chunk_has_both_flags():
    (frame,) = chunk_access_unit(au(10))
    assert frame.flags == FLAG_FIRST | FLAG_LAST


def test_missing_last_chunk_discards_unit_and_next_unit_survives():
    r = Reassembler()
    broken = chunk_access_unit(au(150_000))
    for f in broken[:-1]:
        assert r.push(f) is None
    good = au(10, key=True)
    assert r.push(chunk_access_unit(good)[0]) == good
    assert r.discarded == 1


def test_continuation_without_first_is_discarded():
    r = Reassembler()
    assert r.push(Frame(Channel.VIDEO, b"orphan", FLAG_LAST)) is None
    assert r.discarded == 1


def test_size_mismatch_is_discarded():
    first, *_ = chunk_access_unit(au(100))
    lying = Frame(Channel.VIDEO, first.payload[:-1], first.flags)  # one byte short
    r = Reassembler()
    assert r.push(lying) is None and r.discarded == 1


def test_bad_subheader_is_fatal():
    with pytest.raises(ProtocolError, match="malformed_frame"):
        Reassembler().push(Frame(Channel.VIDEO, b"short", FLAG_FIRST | FLAG_LAST))


def test_shared_vectors_match():
    vec = json.loads(VECTORS.read_text())
    for case in vec["access_units"]:
        unit = AccessUnit(case["stream_epoch"], case["pts_us"], bytes.fromhex(case["data_hex"]),
                          case["keyframe"], case["config_only"])  # fmt: skip
        frames = chunk_access_unit(unit, max_chunk=case["max_chunk"])
        assert [encode_frame(f).hex() for f in frames] == case["frames_hex"], case["name"]


def test_mirror_channel_uses_the_same_chunks():
    """§7.5: the tablet's screen travels on channel 4 in the §7.1 format."""
    unit = au(150_000, key=True)
    frames = chunk_access_unit(unit, channel=Channel.MIRROR)
    assert {f.channel for f in frames} == {Channel.MIRROR}
    wire = b"".join(encode_frame(f) for f in frames)
    r = Reassembler(Channel.MIRROR)
    assert [r.push(f) for f in FrameDecoder().feed(wire)][-1] == unit
    with pytest.raises(ValueError):
        Reassembler().push(frames[0])  # a video reassembler refuses mirror frames
