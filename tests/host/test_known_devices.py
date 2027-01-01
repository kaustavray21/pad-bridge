import json
import stat

import pytest
from padbridge import known_devices
from padbridge.known_devices import KnownDevice, KnownDevices
from padbridge.platform import WINDOWS


@pytest.fixture
def devices(tmp_path):
    return KnownDevices(tmp_path / "state" / "devices.json")


def test_devices_paired_before_names_existed_are_still_listed(devices):
    assert devices.list(["pad-b", "pad-a"]) == [KnownDevice("pad-a"), KnownDevice("pad-b")]


def test_name_and_last_seen_survive_and_the_latest_comes_first(devices, monkeypatch):
    real = known_devices.datetime

    class Clock:
        tick = 0

        @classmethod
        def now(cls, tz):
            cls.tick += 1
            return real.fromtimestamp(cls.tick, tz)

    monkeypatch.setattr(known_devices, "datetime", Clock)
    paired = ["pad-a", "pad-b", "pad-c"]
    devices.seen("pad-a", "Tablet\n one", paired=paired)
    devices.seen("pad-b", "x" * 200, paired=paired)
    devices.seen("pad-a", "", paired=paired)  # no name this time: the old one stays
    first, second, third = devices.list(paired)
    assert (first.key_id, first.name) == ("pad-a", "Tablet one")
    assert first.last_seen > second.last_seen and len(second.name) == 64
    assert third == KnownDevice("pad-c")
    assert WINDOWS or stat.S_IMODE(devices.path.stat().st_mode) == 0o600


def test_devices_no_longer_paired_are_dropped(devices):
    devices.seen("pad-old", "Old", paired=["pad-old"])
    devices.seen("pad-new", "New", paired=["pad-new"])
    assert list(json.loads(devices.path.read_text())["devices"]) == ["pad-new"]


@pytest.mark.parametrize("text", ["", "[]", "{", '{"devices": 3}', '{"devices": {"pad-a": 1}}'])
def test_a_damaged_file_only_loses_names(devices, text):
    devices.path.parent.mkdir()
    devices.path.write_text(text)
    assert devices.list(["pad-a"]) == [KnownDevice("pad-a")]
    devices.seen("pad-a", "Tablet")
    assert devices.list(["pad-a"])[0].name == "Tablet"


def test_an_unwritable_place_is_not_an_error(tmp_path):
    (tmp_path / "file").write_text("")
    KnownDevices(tmp_path / "file" / "devices.json").seen("pad-a", "Tablet")
