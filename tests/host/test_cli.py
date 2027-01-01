import json
import os
import subprocess
import sys
import time

from padbridge import __version__
from padbridge.cli import main


def test_version_command(capsys):
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip() == f"padbridge {__version__} (protocol 1.10)"


def test_no_command_prints_version(capsys):
    assert main([]) == 0
    assert __version__ in capsys.readouterr().out


def test_config_command_prints_effective_json(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert main(["config"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["port"] == 27200 and data["video"]["encoder"] == "auto"


def test_bad_config_exits_2(tmp_path, capsys):
    path = tmp_path / "c.toml"
    path.write_text('bind_host = "0.0.0.0"\n')
    assert main(["--config", str(path), "config"]) == 2
    assert "loopback" in capsys.readouterr().err


def test_run_serves_until_stopped_then_exits_cleanly(tmp_path):
    import signal
    import socket

    with socket.socket() as probe:  # pick a free port for this run
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {"XDG_CONFIG_HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path), "PATH": ""}
    env |= {
        k: os.environ[k] for k in ("SYSTEMROOT", "LOCALAPPDATA", "USERPROFILE") if k in os.environ
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "padbridge", "--log-format", "json", "run",
         "--no-adb", "--no-display", "--port", str(port), "--fps", "60"],
        stderr=subprocess.PIPE, text=True, env=env,
    )  # fmt: skip
    lines = []
    try:
        for line in proc.stderr:
            if not line.startswith("{"):
                continue  # GStreamer's own, when it looks through its plugins for the first time
            lines.append(json.loads(line))
            if lines[-1]["msg"] == "listening":
                break
        if sys.platform == "win32":  # where a signal would end it at once
            from padbridge.control import run_command

            deadline = time.monotonic() + 5
            path = tmp_path / "padbridge" / "control.sock"
            while run_command("stop", "", path) and time.monotonic() < deadline:
                time.sleep(0.05)
        else:
            proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=10) == 0
    finally:
        proc.kill()
    lines += [json.loads(line) for line in proc.stderr.read().splitlines()]
    first = lines[0]
    assert first["msg"] == "host starting"
    assert first["version"] == __version__
    assert first["video"] == "1792x1280@60"
    assert {"msg": "listening", "bind": f"127.0.0.1:{port}"}.items() <= next(
        r for r in lines if r["msg"] == "listening"
    ).items()
    assert any(r["msg"] == "no paired tablets; run `padbridge pair` first" for r in lines)
    assert lines[-1]["msg"] == "host stopping"


def test_shared_options_work_after_subcommand(tmp_path, capsys):
    path = tmp_path / "c.toml"
    path.write_text("port = 28500\n")
    assert main(["config", "--config", str(path), "--log-level", "debug"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert (data["port"], data["log_level"]) == (28500, "debug")


def test_option_before_subcommand_is_not_overwritten(capsys):
    assert main(["--log-format", "json", "config"]) == 0
    assert json.loads(capsys.readouterr().out)["log_format"] == "json"
