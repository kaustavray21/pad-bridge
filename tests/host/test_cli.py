import json
import subprocess
import sys

from padbridge import __version__
from padbridge.cli import main


def test_version_command(capsys):
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip() == f"padbridge {__version__} (protocol 1.0)"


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


def test_run_logs_startup_and_exits_cleanly(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "PATH": ""}
    proc = subprocess.run(
        [sys.executable, "-m", "padbridge", "--log-format", "json", "run", "--fps", "60"],
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    first = json.loads(proc.stderr.splitlines()[0])
    assert first["msg"] == "host starting"
    assert first["version"] == __version__
    assert first["bind"] == "127.0.0.1:27200"
    assert first["video"] == "1280x720@60"


def test_shared_options_work_after_subcommand(tmp_path, capsys):
    path = tmp_path / "c.toml"
    path.write_text("port = 28500\n")
    assert main(["config", "--config", str(path), "--log-level", "debug"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert (data["port"], data["log_level"]) == (28500, "debug")


def test_option_before_subcommand_is_not_overwritten(capsys):
    assert main(["--log-format", "json", "config"]) == 0
    assert json.loads(capsys.readouterr().out)["log_format"] == "json"
