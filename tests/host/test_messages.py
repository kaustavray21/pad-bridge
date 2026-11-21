import pytest
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import Channel, Frame
from padbridge.protocol.messages import decode_message, encode_message


def test_round_trip_picks_channel_from_type():
    msg = {"type": "text", "seq": 1, "t_us": 2, "text": "héllo"}
    frame = encode_message(msg)
    assert frame.channel is Channel.INPUT
    assert decode_message(frame) == msg


def test_encode_unknown_type_is_a_programming_error():
    with pytest.raises(ValueError):
        encode_message({"type": "clipboard"})


@pytest.mark.parametrize(
    ("channel", "payload", "code"),
    [
        (Channel.CONTROL, b"{not json", "invalid_message"),
        (Channel.CONTROL, b"\xff\xfe", "invalid_message"),
        (Channel.CONTROL, b"[1,2]", "invalid_message"),
        (Channel.CONTROL, b'{"type":5}', "invalid_message"),
        (Channel.CONTROL, b'{"type":"clipboard"}', "unknown_type"),
        (Channel.CONTROL, b'{"type":"touch"}', "invalid_message"),
        (Channel.INPUT, b'{"type":"hello"}', "invalid_message"),
    ],
)
def test_decode_errors_are_non_fatal(channel, payload, code):
    with pytest.raises(ProtocolError) as info:
        decode_message(Frame(channel, payload))
    assert info.value.code == code
    assert not info.value.fatal


def test_error_to_message():
    err = ProtocolError("auth_failed", "proof rejected")
    assert err.to_message() == {
        "type": "error",
        "code": "auth_failed",
        "fatal": True,
        "message": "proof rejected",
    }
    assert ProtocolError("not_ready").to_message(ref_seq=3) == {
        "type": "error",
        "code": "not_ready",
        "fatal": False,
        "ref_seq": 3,
    }
