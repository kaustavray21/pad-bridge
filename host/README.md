# PadBridge host

The Linux host will contain the GNOME virtual-monitor backend, PipeWire capture, encoder supervision, ADB transport, input injection, diagnostics, and TV output.

## Layout

```text
host/
├── pyproject.toml
└── src/padbridge/
    ├── cli.py            # `padbridge` entry point
    ├── config.py         # Config dataclasses, TOML loading, validation
    └── logging_setup.py  # text/JSON structured logging with secret redaction
```

## Usage

`make venv` installs the package in editable mode into `.venv`.

```sh
.venv/bin/padbridge --version
.venv/bin/padbridge config            # effective configuration as JSON
.venv/bin/padbridge run --log-format json
```

## Configuration

The optional config file is `~/.config/padbridge/config.toml` (or pass `--config`):

```toml
port = 27200
log_level = "info"      # debug | info | warning | error
log_format = "text"     # text | json
# adb_serial = "..."    # only needed with more than one device

[video]
width = 1280
height = 720
fps = 30
bitrate_kbps = 8000
encoder = "auto"        # auto | vah264enc | x264enc | openh264enc
```

`bind_host` must be a loopback address; protocol v1 must never listen on a network interface. Pairing keys are never stored in this file.
