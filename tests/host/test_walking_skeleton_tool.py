import importlib.util
import sys
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[2] / "tools" / "verify_walking_skeleton.py"
spec = importlib.util.spec_from_file_location("verify_walking_skeleton", PATH)
tool = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = tool  # dataclasses looks the module up
spec.loader.exec_module(tool)


def plug(at, port="1-1"):
    return [
        (at, f"usb {port}: new high-speed USB device number 4 using xhci_hcd"),
        (at + 0.1, f"usb {port}: Product: OPD2305"),
    ]


def unplug(at, port="1-1"):
    return [(at, f"usb {port}: USB disconnect, device number 4")]


def test_time_with_the_cable_out_is_not_reconnect_time():
    kernel = plug(0) + unplug(100) + plug(104.6)
    (found,) = tool.find_replugs(kernel, [(107, "session started")])
    assert found.reconnect_s == pytest.approx(2.4)
    assert found.passed and not found.long


def test_long_replug_must_remove_the_monitor():
    kernel = plug(0) + unplug(100) + plug(120)
    back = (122, "session started")
    assert not tool.find_replugs(kernel, [back])[0].passed
    assert tool.find_replugs(kernel, [(111, "video stopped"), back])[0].passed


def test_short_replug_must_keep_the_monitor_and_be_fast():
    kernel = plug(0) + unplug(100) + plug(104)
    assert not tool.find_replugs(kernel, [(103, "video stopped"), (106, "session started")])[
        0
    ].passed
    assert not tool.find_replugs(kernel, [(110, "session started")])[0].passed


def test_usb_mode_switch_counts_from_the_first_enumeration():
    kernel = plug(0) + unplug(100) + plug(104) + unplug(105) + plug(105.5)
    (found,) = tool.find_replugs(kernel, [(107, "session started")])
    assert found.reconnect_s == pytest.approx(3)


def test_other_usb_devices_are_ignored():
    kernel = plug(0) + unplug(50, "3-2") + [(60, "usb 3-2: Product: Mouse")]
    assert tool.find_replugs(kernel, []) == []
