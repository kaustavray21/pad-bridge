"""PC volume control from the tablet (PROTOCOL.md §7.4)."""

import pytest
from padbridge.platform import WINDOWS
from padbridge.volume import SystemVolume, VolumeState, clamp_level, parse_description, parse_volume


def test_parse_volume():
    assert parse_volume("Volume: 0.28\n") == (0.28, False)
    assert parse_volume("Volume: 0.40 [MUTED]\n") == (0.40, True)
    assert parse_volume("Volume: 1.50\n") == (1.5, False)
    assert parse_volume("") is None
    assert parse_volume("Translate ID failed") is None


def test_parse_description():
    text = 'id 54, type PipeWire:Interface:Node\n  * node.description = "Aavante Bar 950"\n'
    assert parse_description(text) == "Aavante Bar 950"
    assert parse_description('    node.nick = "Speaker"\n') == "Speaker"
    assert parse_description("") == ""


@pytest.mark.parametrize(("value", "expected"), [(0.5, 0.5), (-1, 0.0), (3, 1.0), (1, 1.0)])
def test_clamp_level(value, expected):
    assert clamp_level(value) == expected


@pytest.mark.parametrize("value", [True, "0.5", None, float("nan")])
def test_clamp_level_rejects_non_numbers(value):
    with pytest.raises(ValueError):
        clamp_level(value)


def test_state_message_never_reports_amplification():
    msg = VolumeState(1.5, True, "x" * 100).to_message()
    assert msg == {"type": "volume_state", "level": 1.0, "muted": True, "device": "x" * 64}


def fake_wpctl(tmp_path):
    """A wpctl stand-in that keeps its volume in a file and logs every call."""
    state, calls = tmp_path / "state", tmp_path / "calls"
    state.write_text("0.30 0")
    script = tmp_path / "wpctl"
    script.write_text(f"""#!/bin/sh
echo "$@" >> {calls}
read level muted < {state}
case "$1" in
  get-volume) [ "$muted" = 1 ] && tag=" [MUTED]"; echo "Volume: $level$tag" ;;
  inspect) echo '  * node.description = "Test speakers"' ;;
  set-volume) echo "$5 $muted" > {state} ;;
  set-mute) echo "$level $3" > {state} ;;
  *) exit 1 ;;
esac
""")
    script.chmod(0o755)
    return str(script), calls


@pytest.mark.skipif(WINDOWS, reason="wpctl is Linux only")
async def test_system_volume_reads_and_applies(tmp_path):
    binary, calls = fake_wpctl(tmp_path)
    volume = SystemVolume(binary)
    assert await volume.read() == VolumeState(0.30, False, "Test speakers")
    assert await volume.apply(0.55, None) == VolumeState(0.55, False, "Test speakers")
    assert await volume.apply(None, True) == VolumeState(0.55, True, "Test speakers")
    assert "set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 0.5500" in calls.read_text()


async def test_missing_wpctl_is_unavailable(tmp_path):
    volume = SystemVolume(str(tmp_path / "missing"))
    assert await volume.read() is None
