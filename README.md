# PadBridge

PadBridge is a planned Ubuntu GNOME/Wayland and Android application that turns a OnePlus Pad Go into a wired extended display with reliable touch input and optional TV relay output.

The project is currently in the Phase 1 walking-skeleton stage. The virtual
monitor, H.264 streaming, tablet playback, and direct touch work; end-to-end
verification (P1.10) is the remaining Phase 1 step. Implementation work
follows [CUSTOM_PAD_DISPLAY_TOUCH_TV_PLAN.md](CUSTOM_PAD_DISPLAY_TOUCH_TV_PLAN.md).

## Current scope

- ADB reverse transport over USB
- GNOME/Mutter virtual monitor
- PipeWire capture and H.264 streaming
- Calibrated touch, pointer, precision, keyboard, and clipboard input
- Optional HDMI TV relay
- Optional browser/WebRTC TV receiver

The current build is not production-ready: pointer and keyboard input, recovery
hardening, packaging, and TV relay remain planned milestones.

## Development

Requires Ubuntu packages `python3-gi` and `gir1.2-gst-plugins-base-1.0`, plus `uv` (or `python3-venv`).

```sh
make help     # list commands
make check    # format check, lint, unit tests, smoke tests, Android tests, git diff --check
make doctor   # report ADB, GStreamer, and VA-API prerequisites
make fmt      # apply formatting
```
