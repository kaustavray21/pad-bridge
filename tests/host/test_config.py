from pathlib import Path

import pytest
from padbridge.config import (
    DEFAULT_PORT,
    Config,
    ConfigError,
    load_config,
    save_settings,
    with_overrides,
)


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(text)
    return path


def test_defaults_are_valid_and_loopback():
    config = Config().validate()
    assert config.bind_host == "127.0.0.1"
    assert config.port == DEFAULT_PORT == 27200


def test_missing_default_file_gives_defaults(tmp_path):
    assert load_config(tmp_path / "absent.toml") == Config()


def test_missing_explicit_file_is_an_error(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "absent.toml", required=True)


def test_file_values_load(tmp_path):
    path = write(tmp_path, 'port = 28000\nlog_format = "json"\n[video]\nfps = 60\n')
    config = load_config(path)
    assert (config.port, config.log_format, config.video.fps) == (28000, "json", 60)
    assert config.video.width == 1792


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "localhost-ish", "::"])
def test_non_loopback_bind_is_rejected(tmp_path, host):
    with pytest.raises(ConfigError, match="loopback"):
        load_config(write(tmp_path, f'bind_host = "{host}"\n'))


def test_ipv6_loopback_is_allowed(tmp_path):
    assert load_config(write(tmp_path, 'bind_host = "::1"\n')).bind_host == "::1"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("prot = 1\n", "unknown top-level key"),
        ("[video]\nfsp = 1\n", "unknown video key"),
        ('port = "27200"\n', "port must be int"),
        ("port = true\n", "port must be int"),
        ("port = 80\n", "1024-65535"),
        ("[video]\nwidth = 1281\n", "even number"),
        ('[video]\nencoder = "nvenc"\n', "video.encoder"),
        ('log_level = "loud"\n', "log_level"),
        ("video = 3\n", "must be a table"),
        ("port = \n", "config.toml"),
    ],
)
def test_invalid_files_are_rejected(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, text))


def test_overrides_apply_and_none_is_ignored():
    config = with_overrides(Config(), port=28001, log_level=None, video_fps=60, video_width=None)
    assert (config.port, config.log_level, config.video.fps, config.video.width) == (
        28001,
        "info",
        60,
        1792,
    )


def test_overrides_are_validated():
    with pytest.raises(ConfigError):
        with_overrides(Config(), video_fps=0)


def test_saving_creates_the_file_and_what_was_saved_loads(tmp_path):
    path = tmp_path / "new" / "config.toml"
    save_settings({"name": 'Kid\'s "PC" é', "video.width": 1280, "video.height": 912}, path)
    save_settings({"video.fps": 60}, path)
    config = load_config(path)
    assert config.name == 'Kid\'s "PC" é'
    assert (config.video.width, config.video.height, config.video.fps) == (1280, 912, 60)
    assert [f.name for f in path.parent.iterdir()] == ["config.toml"]


def test_saving_keeps_comments_and_other_settings(tmp_path):
    path = write(
        tmp_path, '# mine\nport = 28000\n\n[video]  # picture\nfps = 30\ncursor = "hidden"\n'
    )
    save_settings({"video.fps": 60, "name": "desk"}, path)
    assert path.read_text() == (
        'name = "desk"\n# mine\nport = 28000\n\n[video]  # picture\nfps = 60\ncursor = "hidden"\n'
    )


@pytest.mark.parametrize(
    ("text", "changes"),
    [
        ("port = 28000\n", {"video.fps": 0}),  # not a valid value
        ("port = 28000\n", {"name": "x" * 64}),
        ("port = 28000\n", {"name": "a\nb"}),
        ("video = {fps = 30}\n", {"video.fps": 60}),  # valid TOML, but no line to change
        ("video.fps = 30\n", {"video.fps": 60}),
        ("port = \n", {"video.fps": 60}),
    ],
)
def test_saving_what_cannot_work_changes_nothing(tmp_path, text, changes):
    path = write(tmp_path, text)
    with pytest.raises(ConfigError):
        save_settings(changes, path)
    assert path.read_text() == text


def test_default_port_matches_protocol_spec():
    import re

    spec = (Path(__file__).resolve().parents[2] / "protocol/PROTOCOL.md").read_text()
    assert re.search(r"default port is \*\*(\d+)\*\*", spec).group(1) == str(DEFAULT_PORT)
