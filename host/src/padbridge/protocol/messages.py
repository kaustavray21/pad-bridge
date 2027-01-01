"""JSON message (de)serialisation for the control and input channels (PROTOCOL.md §3)."""

from __future__ import annotations

import json
from typing import Any

from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import Channel, Frame

CONTROL_TYPES = frozenset(
    {
        "challenge", "hello", "welcome", "geometry", "geometry_ack", "stream_config",
        "keyframe_request", "mode", "status", "ping", "pong", "error", "bye",
        "volume", "volume_state",
        "camera_start", "camera_stop", "camera_state", "camera_wanted", "camera_keyframe_request",
        "displays", "mirror_start", "mirror_stop", "mirror_state", "mirror_keyframe_request",
        "audio_outputs", "audio_output", "open_url",
        "second_screen_start", "second_screen_state", "second_screen_stop", "second_screen_app",
        "second_screen_key",
        "tablet_audio", "tablet_audio_state", "text_focus",
        "pair_request", "pair_nonce", "pair_reveal", "pair_confirm", "pair_result",
    }
)  # fmt: skip
INPUT_TYPES = frozenset({"touch", "pointer", "key", "text", "input_ack"})
CHANNEL_OF: dict[str, Channel] = {t: Channel.CONTROL for t in CONTROL_TYPES} | {
    t: Channel.INPUT for t in INPUT_TYPES
}

Message = dict[str, Any]


def encode_message(message: Message) -> Frame:
    msg_type = message.get("type")
    if msg_type not in CHANNEL_OF:
        raise ValueError(f"unknown message type {msg_type!r}")
    payload = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode()
    return Frame(CHANNEL_OF[msg_type], payload)


def decode_message(frame: Frame) -> Message:
    if frame.channel in (Channel.VIDEO, Channel.AUDIO, Channel.MIRROR, Channel.CAMERA):
        raise ValueError(f"{frame.channel.name.lower()} frames are binary, not JSON")
    try:
        message = json.loads(frame.payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError("invalid_message", f"bad JSON: {exc}") from None
    if not isinstance(message, dict) or not isinstance(message.get("type"), str):
        raise ProtocolError("invalid_message", "payload must be an object with a string 'type'")
    msg_type = message["type"]
    expected = CHANNEL_OF.get(msg_type)
    if expected is None:
        raise ProtocolError("unknown_type", f"unknown type {msg_type!r}")
    if expected is not frame.channel:
        raise ProtocolError(
            "invalid_message", f"{msg_type!r} is not allowed on {frame.channel.name}"
        )
    return message
