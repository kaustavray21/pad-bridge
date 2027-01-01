import stat
import subprocess

import pytest
from padbridge.app import ReverseSupervisor
from padbridge.cli import pair
from padbridge.config import Config
from padbridge.pairing import KeyStore
from padbridge.platform import WINDOWS
from padbridge.transport.adb import Adb, AdbError


class FakeAdb:
    """Records adb invocations and answers like the real CLI."""

    def __init__(self, devices="List of devices attached\nSER1\tdevice\n", broadcast_result=-1):
        self.devices = devices
        self.rules: set[str] = set()
        self.calls: list[list[str]] = []
        self.broadcast_result = broadcast_result

    def __call__(self, cmd, **_kw):
        self.calls.append(cmd)
        args = cmd[3:] if cmd[1] == "-s" else cmd[1:]
        if cmd[1] == "-s" and f"{cmd[2]}\tdevice" not in self.devices:
            return subprocess.CompletedProcess(cmd, 1, "", f"error: device '{cmd[2]}' not found")
        out, code = "", 0
        if args[0] == "devices":
            out = self.devices
        elif args[:2] == ["reverse", "--list"]:
            out = "".join(f"UsbFfs {r}\n" for r in sorted(self.rules))
        elif args[:2] == ["reverse", "--remove"]:
            matches = {r for r in self.rules if r.startswith(args[2] + " ")}
            code = 0 if matches else 1
            self.rules -= matches
        elif args[0] == "reverse":
            self.rules.add(f"{args[1]} {args[2]}")
        elif args[:3] == ["shell", "am", "broadcast"]:
            out = (
                f"Broadcasting: Intent {{ }}\nBroadcast completed: result={self.broadcast_result}\n"
            )
        return subprocess.CompletedProcess(cmd, code, out, "error: not found" if code else "")


@pytest.mark.parametrize(
    ("listing", "message"),
    [
        ("List of devices attached\n", "no ADB device"),
        ("List of devices attached\nA\tunauthorized\n", "unauthorized"),
        ("List of devices attached\nA\tdevice\nB\tdevice\n", "more than one"),
    ],
)
def test_select_device_errors(listing, message):
    with pytest.raises(AdbError, match=message):
        Adb(runner=FakeAdb(listing)).select_device()


def test_select_device_uses_serial_flag_afterwards():
    fake = FakeAdb()
    adb = Adb("adb", runner=fake)
    assert adb.select_device() == "SER1"
    adb.reverse(27200, 40000)
    assert fake.calls[-1] == ["adb", "-s", "SER1", "reverse", "tcp:27200", "tcp:40000"]


def test_reverse_only_touches_own_rule_and_remove_is_idempotent():
    fake = FakeAdb()
    fake.rules.add("tcp:5000 tcp:5000")  # someone else's rule (e.g. Tandem)
    adb = Adb(runner=fake, serial="SER1")
    adb.reverse(27200, 27200)
    assert adb.has_reverse(27200, 27200)
    adb.remove_reverse(27200)
    adb.remove_reverse(27200)
    assert fake.rules == {"tcp:5000 tcp:5000"}
    assert not any("--remove-all" in c for c in fake.calls)


def test_missing_adb_binary():
    with pytest.raises(AdbError, match="not found"):
        Adb(adb="/nonexistent/adb").devices()


def test_supervisor_readds_rule_after_replug():
    fake = FakeAdb()
    sup = ReverseSupervisor(Adb(runner=fake), 27200, 41000)
    assert sup.check() == "ready"
    fake.rules.clear()  # adb drops reverse rules when the cable is unplugged
    fake.devices = "List of devices attached\n"
    assert sup.check() == "waiting"
    fake.devices = "List of devices attached\nSER1\tdevice\n"
    assert sup.check() == "ready"
    assert fake.rules == {"tcp:27200 tcp:41000"}


def test_keystore_round_trip_and_permissions(tmp_path):
    store = KeyStore(tmp_path / "state" / "keys.json")
    key_id, key = store.create()
    assert key_id.startswith("pad-") and len(key) == 32
    store.save(key_id, key)
    assert store.get(key_id) == key and store.get("other") is None
    assert WINDOWS or stat.S_IMODE(store.path.stat().st_mode) == 0o600
    assert WINDOWS or stat.S_IMODE(store.path.parent.stat().st_mode) == 0o700
    assert store.remove(key_id) and store.key_ids() == []


@pytest.mark.skipif(WINDOWS, reason="no mode bits")
def test_keystore_refuses_group_readable_file(tmp_path):
    store = KeyStore(tmp_path / "keys.json")
    store.save(*store.create())
    store.path.chmod(0o644)
    with pytest.raises(PermissionError):
        store.get("x")


def test_pair_saves_key_only_when_app_accepts(tmp_path, monkeypatch, capsys):
    store = KeyStore(tmp_path / "keys.json")
    for result, expected in ((0, 1), (-1, 0)):
        fake = FakeAdb(broadcast_result=result)
        monkeypatch.setattr("padbridge.cli.Adb", lambda serial=None, f=fake: Adb(runner=f))
        assert pair(Config(), "local.padbridge.client.debug", store) == expected
    assert len(store.key_ids()) == 1
    call = fake.calls[-1]
    assert call[call.index("-n") + 1] == (
        "local.padbridge.client.debug/local.padbridge.client.PairingReceiver"
    )
    assert "paired pad-" in capsys.readouterr().out


def test_repairing_same_tablet_revokes_old_key(tmp_path):
    store = KeyStore(tmp_path / "keys.json")
    first_id, first = store.create()
    store.save(first_id, first, device="SER1")
    other_id, other = store.create()
    store.save(other_id, other, device="SER2")
    second_id, second = store.create()
    store.save(second_id, second, device="SER1")
    assert store.get(first_id) is None
    assert store.get(second_id) == second and store.get(other_id) == other
    assert store.remove(second_id) and store.key_ids() == [other_id]


def test_keystore_reads_files_without_device_map(tmp_path):
    path = tmp_path / "keys.json"
    path.write_text('{"version": 1, "keys": {"pad-old": "AAAA"}}')
    path.chmod(0o600)
    assert KeyStore(path).key_ids() == ["pad-old"]


def test_pair_records_device_serial(tmp_path, monkeypatch):
    store = KeyStore(tmp_path / "keys.json")
    fake = FakeAdb()
    monkeypatch.setattr("padbridge.cli.Adb", lambda serial=None: Adb(runner=fake))
    assert pair(Config(), "pkg", store) == 0
    first = store.key_ids()
    assert pair(Config(), "pkg", store) == 0
    assert len(store.key_ids()) == 1 and store.key_ids() != first


def test_start_activity_opens_the_app():
    fake = FakeAdb()
    adb = Adb(runner=fake, serial="SER1")
    adb.start_activity("pkg/local.padbridge.client.MainActivity")
    assert fake.calls[-1][-4:] == ["am", "start", "-n", "pkg/local.padbridge.client.MainActivity"]


SERIAL = "FAKESERIAL123"
KEY = "ZmFrZS1wYWlyaW5nLWtleQ=="


def test_timeout_error_hides_the_pairing_key():
    def run(cmd, **_kw):
        raise subprocess.TimeoutExpired(cmd, 10)

    with pytest.raises(AdbError) as caught:
        Adb(serial=SERIAL, runner=run).broadcast("app/.Receiver", [("key", KEY)])
    assert KEY not in str(caught.value) and SERIAL not in str(caught.value)


@pytest.mark.parametrize("code", [0, 1])
def test_adb_output_in_errors_hides_key_and_serial(code):
    def run(cmd, **_kw):
        text = f"device '{SERIAL}' rejected --es key {KEY}"
        return subprocess.CompletedProcess(cmd, code, text, text)

    with pytest.raises(AdbError) as caught:
        Adb(serial=SERIAL, runner=run).broadcast("app/.Receiver", [("key", KEY)])
    assert KEY not in str(caught.value) and SERIAL not in str(caught.value)


def test_supervisor_status_hides_the_serial():
    supervisor = ReverseSupervisor(Adb(serial=SERIAL, runner=FakeAdb(devices="")), 27200, 27200)
    supervisor.state = "ready"  # skips select_device, as when the cable is pulled
    assert supervisor.check() == "waiting"
    assert "not found" in supervisor.detail and SERIAL not in supervisor.detail
