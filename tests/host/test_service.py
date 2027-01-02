import subprocess

import pytest
from padbridge.linux import service


class FakeSystemctl:
    def __init__(self, fail_on=None):
        self.calls, self.fail_on = [], fail_on

    def __call__(self, cmd, **_kw):
        self.calls.append(cmd[2:])
        code = 1 if self.fail_on and self.fail_on in cmd else 0
        return subprocess.CompletedProcess(cmd, code, "", "boom" if code else "")


def test_unit_runs_host_with_session_and_restarts_on_failure():
    text = service.unit_text("/venv/bin/python")
    assert "ExecStart=/venv/bin/python -m padbridge --log-format json run" in text
    assert "WantedBy=graphical-session.target" in text and "PartOf=graphical-session.target" in text
    assert "Restart=on-failure" in text


def test_install_and_uninstall(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    fake = FakeSystemctl()
    path = service.install(fake, python="/venv/bin/python")
    assert path == tmp_path / "systemd/user/padbridge.service" and path.exists()
    assert fake.calls == [["daemon-reload"], ["enable", "--now", "padbridge.service"]]
    assert service.uninstall(fake) and not path.exists()
    assert ["disable", "--now", "padbridge.service"] in fake.calls
    assert not service.uninstall(fake)


def test_install_reports_systemctl_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with pytest.raises(RuntimeError, match="boom"):
        service.install(FakeSystemctl(fail_on="enable"), python="/p")


def test_start_at_login_leaves_the_running_host_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    fake = FakeSystemctl()
    service.set_at_login(True, fake)  # never installed: writes the unit, but does not start it
    service.set_at_login(False, fake)
    assert (tmp_path / "systemd/user/padbridge.service").exists()
    assert fake.calls == [
        ["daemon-reload"], ["enable", "padbridge.service"], ["disable", "padbridge.service"],
    ]  # fmt: skip


def test_start_at_login_reports_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with pytest.raises(RuntimeError, match="boom"):
        service.set_at_login(True, FakeSystemctl(fail_on="enable"))
