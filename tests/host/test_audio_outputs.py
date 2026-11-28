"""Choosing the PC's sound output from the tablet (PROTOCOL.md §7.6)."""

import json
from pathlib import Path

import pytest
from padbridge.audio_outputs import SoundOutput, outputs_message, parse_outputs
from padbridge.protocol.handshake import ClientHandshake
from padbridge.transport.server import HostServer

from tests.host.test_transport import KEY, KEYS, FakeTablet

ROOT = Path(__file__).resolve().parents[2]
HDMI1 = "alsa_output.pci.HiFi__HDMI1__sink"


def node(oid, name, desc, profile="", device=51, api="alsa"):
    props = {"media.class": "Audio/Sink", "node.name": name, "node.description": desc,
             "device.id": device, "device.api": api, "device.profile.name": profile}  # fmt: skip
    return {"id": oid, "type": "PipeWire:Interface:Node", "info": {"props": props}}


def route(name, available, product=""):
    info = [1, "port.type", "hdmi"] + (["device.product.name", product] if product else [])
    return {"direction": "Output", "name": f"[Out] {name}", "available": available, "info": info}


# Shape of pw-dump on the development laptop (2026-11-28).
DUMP = [
    {"id": 51, "type": "PipeWire:Interface:Device", "info": {"params": {"EnumRoute": [
        route("HDMI1", "yes", "RDA8503"), route("HDMI2", "no"), route("Speaker", "unknown"),
        route("Headphones", "no"),
    ]}}},
    node(61, HDMI1, "HDMI / DisplayPort 1 Output", "HiFi: HDMI1: sink"),
    node(60, "alsa_output.pci.HiFi__HDMI2__sink", "HDMI 2 Output", "HiFi: HDMI2: sink"),
    node(62, "alsa_output.pci.HiFi__Speaker__sink", "Cometlake Speaker", "HiFi: Speaker: sink"),
    node(105, "bluez_output.FC_58.1", "boAt Rockerz 400", device=106, api="bluez5"),
    node(116, "padbridge_speakers", "Pad Go speakers", device=None, api=None),
    {"id": 0, "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": "default"},
     "metadata": [{"key": "default.audio.sink", "value": {"name": "bluez_output.FC_58.1"}}]},
]  # fmt: skip


def test_outputs_are_named_for_people_and_unplugged_ports_hidden():
    outputs, default = parse_outputs(DUMP, {"RDA8503": 'TCL 42"'})
    assert [(o.name, o.kind, o.node) for o in outputs] == [
        ("Tablet speakers", "tablet", 116),
        ('TCL 42" (HDMI)', "hdmi", 61),
        ("boAt Rockerz 400", "bluetooth", 105),
        ("Laptop speakers", "builtin", 62),
    ]
    assert default == "bluez_output.FC_58.1"


def test_unknown_monitor_keeps_the_hdmi_description():
    outputs, _ = parse_outputs(DUMP)
    assert outputs[1].name == "HDMI / DisplayPort 1 Output"


def test_message_matches_schema():
    outputs, default = parse_outputs(DUMP, {"RDA8503": "TV"})
    msg = outputs_message(outputs, default)
    assert [o.get("default", False) for o in msg["outputs"]] == [False, False, True, False]
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((ROOT / "protocol/schemas/v1/messages.schema.json").read_text())
    assert jsonschema.Draft202012Validator(schema).is_valid(msg)


class FakeSound:
    available = True

    def __init__(self):
        self.outputs = [SoundOutput("padbridge_speakers", 116, "Tablet speakers", "tablet"),
                        SoundOutput(HDMI1, 61, "TV (HDMI)", "hdmi")]  # fmt: skip
        self.default = HDMI1
        self.chosen = []

    async def read(self, monitors=None):
        return self.outputs, self.default

    async def choose(self, output):
        self.chosen.append(output.node)
        self.default = output.id
        return True


async def tablet_with(port, caps):
    tablet = FakeTablet(port)
    await tablet.open()
    hs = ClientHandshake("pad-01", KEY, capabilities=caps, app_version="t", model="t",
                         android_sdk=34)  # fmt: skip
    await tablet.send(hs.receive_challenge(await tablet.recv()))
    return tablet, hs.receive_welcome(await tablet.recv())


async def test_tablet_chooses_the_pc_sound_output():
    sound = FakeSound()
    srv = HostServer(KEYS.get, port=0, heartbeat_ms=2000, sound=sound)
    await srv.start()
    try:
        tablet, session = await tablet_with(srv.port, ["video.h264", "audio.outputs"])
        assert "audio.outputs" in session.capabilities
        first = await tablet.recv_until("audio_outputs")
        assert [o.get("default", False) for o in first["outputs"]] == [False, True]
        await tablet.send({"type": "audio_output", "id": "padbridge_speakers"})
        update = await tablet.recv_until("audio_outputs")
        assert update["outputs"][0]["default"] is True
        assert sound.chosen == [116]
        await tablet.send({"type": "audio_output", "id": "nope"})
        assert (await tablet.recv_until("error"))["code"] == "invalid_message"
        tablet.close()
    finally:
        await srv.close()


async def test_only_https_links_open_on_the_pc():
    opened = []

    async def opener(url):
        opened.append(url)

    srv = HostServer(KEYS.get, port=0, heartbeat_ms=2000, open_url=opener)
    await srv.start()
    try:
        tablet, session = await tablet_with(srv.port, ["video.h264", "control.open_url"])
        assert "control.open_url" in session.capabilities
        for bad in ["file:///etc/passwd", "http://x", "https://a b", "https://x\n--y", 5]:
            await tablet.send({"type": "open_url", "url": bad})
            assert (await tablet.recv_until("error"))["code"] == "invalid_message"
        await tablet.send({"type": "open_url", "url": "https://www.netflix.com/browse"})
        await tablet.send({"type": "ping", "t_us": 1})
        await tablet.recv_until("pong")
        assert opened == ["https://www.netflix.com/browse"]
        tablet.close()
    finally:
        await srv.close()


async def test_capabilities_need_a_backend():
    srv = HostServer(KEYS.get, port=0, heartbeat_ms=2000)
    await srv.start()
    try:
        tablet, session = await tablet_with(srv.port, ["video.h264", "audio.outputs",
                                                       "control.open_url"])  # fmt: skip
        assert not {"audio.outputs", "control.open_url"} & session.capabilities
        tablet.close()
    finally:
        await srv.close()
