"""The mirror viewer's pipe format and element choice (PROTOCOL.md §7.5)."""

import io

import pytest
from padbridge.mirror.viewer import (
    choose_elements,
    encode_unit,
    pipeline_description,
    read_units,
)


class Trickle(io.RawIOBase):
    """Returns at most 3 bytes per read, like a pipe under load."""

    def __init__(self, data):
        self._data = io.BytesIO(data)

    def readable(self):
        return True

    def read(self, size=-1):
        return self._data.read(min(size, 3) if size >= 0 else 3)


def test_units_survive_short_reads():
    units = [b"\x00\x00\x00\x01\x67" + bytes(100), b"\x00\x00\x01\x41", bytes(range(256)) * 9]
    wire = b"".join(encode_unit(u) for u in units)
    assert list(read_units(Trickle(wire))) == units


def test_truncated_unit_ends_the_stream():
    wire = encode_unit(b"abcdef")[:-2]
    assert list(read_units(io.BytesIO(wire))) == []


@pytest.mark.parametrize("size", [0, 9 * 1024 * 1024])
def test_bad_unit_size_is_an_error(size):
    with pytest.raises(ValueError):
        list(read_units(io.BytesIO(size.to_bytes(4, "big"))))


@pytest.mark.parametrize(
    ("prefer", "available", "expected"),
    [
        ("auto", {"vah264dec", "gtk4paintablesink"}, ("vah264dec", "gtk4paintablesink")),
        ("cpu", {"vah264dec", "gtk4paintablesink"}, ("avdec_h264", "gtk4paintablesink")),
        ("auto", set(), ("avdec_h264", "appsink")),
    ],
)
def test_element_choice(prefer, available, expected):
    assert choose_elements(prefer, available.__contains__) == expected


def test_pipeline_shows_frames_without_waiting():
    desc = pipeline_description("avdec_h264", "gtk4paintablesink")
    assert "alignment=au" in desc and "sync=false" in desc and "name=sink" in desc


@pytest.mark.parametrize(
    ("point", "widget", "video", "expected"),
    [
        ((960, 540), (1920, 1080), (1920, 1072), (0.5, 0.5)),
        ((0, 4), (1920, 1080), (1920, 1072), (0.0, 0.0)),  # 4 px bar above the picture
        ((1920, 1080), (1920, 1080), (1920, 1072), (1.0, 1.0)),
        ((480, 0), (1920, 1080), (1372, 1920), (0.0, 0.0)),  # pillarbox: left of the picture
        ((960, 540), (0, 0), (1920, 1072), (0.0, 0.0)),
    ],
)
def test_window_points_map_to_the_picture(point, widget, video, expected):
    from padbridge.mirror.viewer import to_picture

    fx, fy = to_picture(*point, widget, video)
    assert (round(fx, 3), round(fy, 3)) == expected
