"""Physical display listing for the mirror (PROTOCOL.md §7.5)."""

import json
from pathlib import Path

import pytest
from padbridge.display.outputs import Output, default_output, displays_message, parse_outputs

ROOT = Path(__file__).resolve().parents[2]


def mode(w, h, hz, current):
    return (f"{w}x{h}@{hz}", w, h, hz, 1.0, [1.0], {"is-current": current} if current else {})


# Shape of GetCurrentState on the development laptop (2026-11-28), with an extra HDMI-2 that
# is connected but turned off in Settings.
STATE = (
    7,
    [
        (("eDP-1", "AUO", "0xfea0", "0"), [mode(1920, 1080, 60.049, True)],
         {"is-builtin": True, "display-name": "Built-in display"}),
        (("HDMI-1", "TCL", "RDA8503", "SN"),
         [mode(3840, 2160, 30.0, False), mode(1920, 1080, 60.0, True)],
         {"is-builtin": False, "display-name": 'Technical Concepts Ltd 42"'}),
        (("Meta-0", "MetaVendor", "Virtual remote monitor", "0x2"), [mode(1792, 1280, 30.0, True)],
         {"display-name": "MetaVendor"}),
        (("HDMI-2", "ACME", "X", "1"), [mode(1280, 720, 60.0, False)], {}),
    ],
    [
        (1920, 0, 1.0, 0, True, [("eDP-1", "AUO", "0xfea0", "0")], {}),
        (0, 0, 1.0, 0, False, [("HDMI-1", "TCL", "RDA8503", "SN")], {}),
        (824, 1080, 1.0, 0, False, [("Meta-0", "MetaVendor", "Virtual remote monitor", "0x2")], {}),
    ],
    {},
)  # fmt: skip

TV = Output("HDMI-1", 'Technical Concepts Ltd 42"', 1920, 1080, 60.0, False, "RDA8503")
LAPTOP = Output("eDP-1", "Built-in display", 1920, 1080, 60.049, True, "0xfea0")


def test_lists_only_physical_displays_in_use_external_first():
    assert parse_outputs(STATE) == [TV, LAPTOP]


@pytest.mark.parametrize(("preferred", "expected"), [(None, TV), ("eDP-1", LAPTOP), ("HDMI-9", TV)])
def test_default_is_the_remembered_choice_else_external(preferred, expected):
    assert default_output([TV, LAPTOP], preferred) == expected


def test_no_displays():
    assert default_output([]) is None
    assert displays_message([]) == {"type": "displays", "displays": []}


def test_message_marks_one_default_and_matches_schema():
    msg = displays_message([TV, LAPTOP], "eDP-1")
    assert [d.get("default", False) for d in msg["displays"]] == [False, True]
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((ROOT / "protocol/schemas/v1/messages.schema.json").read_text())
    assert jsonschema.Draft202012Validator(schema).is_valid(msg)
