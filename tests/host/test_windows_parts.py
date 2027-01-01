import array
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from padbridge import platform
from padbridge.windows import loopback, service, setup, sound, touch
from padbridge.windows.capture import virtual_descriptions


@pytest.fixture
def fingers():
    frames = []
    made = touch.WindowsTouch(
        lambda: (1920, 100), inject=frames.append, initialize=lambda: None, repeat=0.01
    )
    yield made, frames
    made.close()


def test_every_call_names_every_finger_at_its_place_on_the_desktop(fingers):
    made, frames = fingers
    made.touch_down(0, 10.7, 20)
    made.touch_down(1, 30, 40)
    down = touch.IN_RANGE | touch.IN_CONTACT | touch.DOWN
    hold = touch.IN_RANGE | touch.IN_CONTACT | touch.UPDATE
    assert [(0, hold, 1930, 120), (1, down, 1950, 140)] in frames


def test_a_resting_finger_is_repeated_until_it_lifts(fingers):
    made, frames = fingers
    made.touch_down(0, 1, 1)
    deadline = time.monotonic() + 2
    while len(frames) < 4 and time.monotonic() < deadline:
        time.sleep(0.01)
    made.touch_up(0)
    assert frames[-1][0][1] == touch.UP
    count = len(frames)
    assert count >= 5
    time.sleep(0.05)
    assert len(frames) == count


def test_a_refused_touch_ends_all_fingers():
    def refuse(_frame):
        raise OSError("access denied")

    made = touch.WindowsTouch(lambda: (0, 0), inject=refuse, initialize=lambda: None)
    made.touch_down(0, 1, 1)
    made.touch_motion(0, 2, 2)
    made.touch_up(0)
    made.close()


def peak(data):
    return max(array.array("h", data), default=0) / 32767


def test_the_turned_down_level_is_brought_back():
    quiet = array.array("f", [0.005, -0.005] * 50)
    assert peak(loopback.Leveler().convert(quiet, -40.0, 0.5)) == pytest.approx(0.5, abs=0.01)


def test_sound_captured_before_the_volume_is_not_made_louder():
    full = array.array("f", [0.5, -0.5] * 50)
    made = peak(loopback.Leveler().convert(full, -40.0, 0.5))
    assert made <= 0.5 * loopback.HEADROOM + 0.01


def test_noise_stays_silent():
    assert peak(loopback.Leveler().convert(array.array("f", [0.3] * 9), -40.0, 0.0)) == 0


def test_the_tablets_own_volume():
    chunk = array.array("h", [1000, -1000]).tobytes()
    assert sound.scale(chunk, 1.0, False) == chunk
    assert sound.scale(chunk, 0.5, True) == bytes(4)
    assert array.array("h", sound.scale(chunk, 0.5, False)).tolist() == [125, -125]


def test_the_choice_of_the_tablet_survives_and_needs_a_tablet(tmp_path):
    choice = sound.TabletChoice(tmp_path / "c.json")
    choice.change(on=True)
    assert not choice.playing
    choice.change(here=True)
    assert sound.TabletChoice(tmp_path / "c.json").playing


@pytest.mark.parametrize("encoder", ["amfh264enc", "nvautogpuh264enc", "mfh264enc", "x264enc"])
def test_the_capture_asks_for_the_size_and_the_bitrate(encoder):
    text = virtual_descriptions("D8", encoder, 1792, 1280, 30, 8000).describe(77)
    assert "monitor-handle=77" in text and "width=1792,height=1280" in text
    assert f"{encoder} name=enc" in text and "bitrate=8000" in text


def test_stopping_waits_for_a_host_that_is_still_starting(monkeypatch):
    answers = ["the PadBridge host is not running", ""]
    running = [True, True, True, False]
    monkeypatch.setattr(service, "is_active", lambda: running.pop(0))
    monkeypatch.setattr(service, "run_command", lambda *_: answers.pop(0))
    service.stop()
    assert answers == [] and running == []


def test_children_do_not_inherit_gstreamers_paths():
    environment = {"GST_PLUGIN_PATH_1_0": "x", "GST_DEBUG": "1", "PATH": "p"}
    platform.drop_gstreamer_paths(environment)
    assert environment == {"GST_DEBUG": "1", "PATH": "p"}


ALLOW = r"v2.10|Action=Allow|Active=TRUE|Dir=In|Protocol=6|Profile=Public|App=C:\py.exe|Name=py|"


@pytest.mark.parametrize(
    ("rules", "networks", "allowed"),
    [
        ([ALLOW], {"Public"}, True),
        ([ALLOW], {"Private"}, False),
        ([ALLOW], {"Public", "Private"}, False),
        ([ALLOW.replace("Profile=Public|", "")], {"Private"}, True),
        ([ALLOW.replace("TRUE", "FALSE")], {"Public"}, False),
        ([ALLOW.replace("Protocol=6", "Protocol=17")], {"Public"}, False),
        ([ALLOW, ALLOW.replace("Allow", "Block")], {"Public"}, False),
        ([ALLOW.replace("py.exe", "other.exe")], {"Public"}, False),
        ([], {"Public"}, False),
    ],
)
def test_the_firewall_must_allow_the_network_in_use(rules, networks, allowed):
    assert setup.rules_allow(rules, r"c:\PY.exe", networks) is allowed


def test_the_installed_window_and_host_are_one_program_for_the_firewall(tmp_path, monkeypatch):
    python = tmp_path / "python" / "pythonw.exe"
    python.parent.mkdir()
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setattr(sys, "_base_executable", str(python))
    assert platform.self_command("run")[0].endswith("python.exe")  # from the source
    (tmp_path / "PadBridge.exe").touch()
    assert platform.self_command("run")[0] == str(python)
    assert setup.firewall_program().lower() == str(python.resolve()).lower()
