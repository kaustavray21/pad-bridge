# PadBridge

PadBridge is a planned Ubuntu GNOME/Wayland and Android application that turns a OnePlus Pad Go into a wired extended display with reliable touch input and optional TV relay output.

Phase 1 (walking skeleton) is complete: the virtual monitor, H.264 streaming,
tablet playback, and direct touch work end to end. Phase 2 (stable streaming)
is next. Implementation work
follows [CUSTOM_PAD_DISPLAY_TOUCH_TV_PLAN.md](CUSTOM_PAD_DISPLAY_TOUCH_TV_PLAN.md).

## Current scope

- ADB reverse transport over USB
- GNOME/Mutter virtual monitor
- PipeWire capture and H.264 streaming
- Calibrated touch, pointer, precision, keyboard, and clipboard input
- Mirror the tablet's own screen to a PC display, such as a TV on HDMI (protocol 1.3)
- PC volume from the tablet's volume keys
- Optional HDMI TV relay
- Optional browser/WebRTC TV receiver

The current build is not production-ready: pointer and keyboard input, recovery
hardening, packaging, and TV relay remain planned milestones.

## Windows

The same Android app also works with a Windows 11 PC: extend with touch, mirror, second screen,
sound, USB, and Wi-Fi. See [host/README.md](host/README.md#windows) for the setup and
[WINDOWS_PLAN.md](WINDOWS_PLAN.md) for results and limits.

## One chosen PC

The tablet can be paired with several PCs, but belongs to one: the PC chosen on the tablet. If
that PC restarts, sleeps, or is away, the tablet waits for it and never goes to another one.

- **Change it:** in the app, open Devices and tap Connect next to the other PC. Pairing with a code
  chooses the new PC too. Connect clicked on another PC only asks on the tablet.
- **Search:** nothing searches all the time. Tap or click Search on the Devices page, in the app or
  on the PC; it ends after 30 seconds. Paired devices can be connected without a search.

Details: [ONE_PC_PLAN.md](ONE_PC_PLAN.md).

## Development

Requires Ubuntu packages `python3-gi` and `gir1.2-gst-plugins-base-1.0`, plus `uv` (or `python3-venv`).

```sh
make help     # list commands
make check    # format check, lint, unit tests, smoke tests, Android tests, git diff --check
make doctor   # report ADB, GStreamer, and VA-API prerequisites
make fmt      # apply formatting
```

## License

Copyright (c) 2026-2027 Kaustav Kumar Sinha Ray. All rights reserved; see [LICENSE](LICENSE). The Material icons in `android/app/src/main/kotlin/local/padbridge/client/ui/icons/MoreIcons.kt` and the Gradle wrapper are under the Apache License 2.0.
