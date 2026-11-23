import asyncio
import sys

from padbridge.audio import (
    CHUNK_BYTES,
    MAX_BACKLOG_BYTES,
    SILENCE_GRACE_BYTES,
    AudioBacklog,
    AudioOutput,
    Chunker,
    SilenceGate,
    record_command,
)
from padbridge.protocol.framing import Channel, Frame, FrameDecoder, encode_frame
from padbridge.protocol.handshake import HOST_CAPABILITIES


def test_chunker_keeps_whole_samples_within_the_frame_limit():
    c = Chunker()
    out = c.feed(b"\x01" * 10_001)
    assert [len(x) for x in out] == [4096, 4096, 1808]
    assert out[0] and all(len(x) % 4 == 0 for x in out)
    assert c.feed(b"\x01" * 3) == [b"\x01" * 4]


def test_silence_passes_briefly_then_stops_and_sound_resumes_at_once():
    gate, zero = SilenceGate(), bytes(CHUNK_BYTES)
    passed = [gate.passes(zero) for _ in range(SILENCE_GRACE_BYTES // CHUNK_BYTES + 5)]
    assert all(passed[: SILENCE_GRACE_BYTES // CHUNK_BYTES]) and not any(passed[-3:])
    assert gate.passes(b"\x00\x01" * 2048)


async def test_backlog_drops_the_oldest_audio():
    backlog = AudioBacklog()
    for n in range(MAX_BACKLOG_BYTES // CHUNK_BYTES + 3):
        backlog.push(bytes([n % 256]) * CHUNK_BYTES)
    assert backlog.dropped == 3
    assert (await backlog.next())[0] == 3


async def test_output_forwards_pcm_and_restarts_a_dead_recorder():
    script = "import sys; sys.stdout.buffer.write(b'\\x01' * 9000)"
    chunks = []
    out = AudioOutput(chunks.append, command=[sys.executable, "-c", script], restart_delay=0.05)
    out.start()
    for _ in range(200):
        if sum(map(len, chunks)) >= 18000:
            break
        await asyncio.sleep(0.01)
    await out.stop()
    assert sum(map(len, chunks)) >= 18000 and not out.running


async def test_missing_recorder_is_not_fatal():
    out = AudioOutput(lambda c: None, command=["/nonexistent/pw-record"])
    out.start()
    await asyncio.sleep(0.05)
    assert not out.running


def test_recorder_is_a_low_priority_sink_named_for_the_tablet():
    cmd = " ".join(record_command())
    assert "Audio/Sink" in cmd and "Pad Go speakers" in cmd and '"priority.session": 100' in cmd


def test_audio_frames_round_trip_and_capability_is_offered():
    frame = Frame(Channel.AUDIO, b"\x00\x01" * 2048)
    assert FrameDecoder().feed(encode_frame(frame)) == [frame]
    assert "audio.output" in HOST_CAPABILITIES
