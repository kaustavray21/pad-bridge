# PadBridge host

The PC program, for Ubuntu (GNOME on Wayland) and Windows 11. Most of this page is about Ubuntu; [Windows](#windows) is at the end.

## Layout

```text
host/
├── pyproject.toml
└── src/padbridge/
    ├── cli.py            # `padbridge` entry point
    ├── config.py         # Config dataclasses, TOML loading, validation
    ├── backends.py       # picks the Ubuntu or the Windows parts
    ├── linux/            # only Ubuntu: GTK window, Mutter monitors, IBus, service, camera setup
    ├── windows/          # only Windows: Qt window, monitors, touch, sound, camera
    ├── transport/        # adb, Wi-Fi, pairing, and the server for the tablet
    ├── camera_hub.py     # decides which camera an app gets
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
# name = "Living room" # what devices call this PC; default: its hostname
port = 27200
log_level = "info"      # debug | info | warning | error
log_format = "text"     # text | json
# adb_serial = "..."    # only needed with more than one device

[video]
width = 1792
height = 1280
fps = 30
bitrate_kbps = 16000
encoder = "auto"        # auto | vah264enc | x264enc | openh264enc
```

The PadBridge window changes `name`, the size, `fps`, and `bitrate_kbps` in this file and keeps everything else in it. The host reads the file when it starts, so the window offers a restart.

`bind_host` must be a loopback address; protocol v1 must never listen on a network interface. Pairing keys are never stored in this file.

## Pairing and running

```sh
make android-install            # build the app and install it on the tablet
.venv/bin/padbridge pair        # create a key and deliver it to the app over ADB
.venv/bin/padbridge run         # serve until Ctrl-C; manages `adb reverse tcp:27200`
```

- Keys are stored in `~/.local/state/padbridge/pairing-keys.json` (mode 0600). The key is passed to `adb shell am broadcast` once during pairing, so it is briefly visible in the host's process list.
- Without the cable, the second screen and the tablet's sound use Android's Wireless debugging (Android 11+). Switch it on in the tablet's Developer options; the PC must have been allowed for USB debugging once. PadBridge opens that connection when it is needed and closes it when the tablet disconnects.
- The pairing receiver requires `android.permission.DUMP`, which the ADB shell holds but ordinary apps cannot obtain.
- `run` only adds and removes its own `tcp:27200` reverse rule (never `--remove-all`) and re-adds it when the tablet is reconnected.
- If host port 27200 is taken, the host listens on an ephemeral port and maps device port 27200 to it.

## Status

```sh
.venv/bin/padbridge status          # exit 0 if the host is running, 3 if not
.venv/bin/padbridge status --json   # raw snapshot
```

While running, the host writes `~/.local/state/padbridge/status.json` (mode 0600; removed on exit) with transport, session (client app, model, Android API, RTT), and the display/capture/encoder/input components. The same components are sent to the tablet as protocol `status` messages and shown on its screen. Components not built yet report `unavailable` with the plan step that adds them.

## Video

`padbridge run` creates the virtual monitor and encodes it with the selected encoder (`video.encoder`, default `auto` = vah264enc > x264enc > openh264enc). `--source test` (or `video.source = "test"`) encodes a live test pattern instead and creates no monitor; `--no-display` disables video entirely.

GNOME only sends frames when the virtual monitor's content changes, so `padbridge status` shows the encoder as `idle` on an unchanged screen. That is normal; pipeline failures are reported as `failed`.

## Display arrangement

Arrange the tablet once in Settings > Displays. The host saves the arrangement (position,
scale, primary) for that set of displays in `~/.local/state/padbridge/layout.json` within
4 s and restores it whenever the monitor is recreated: replug, suspend, or host restart.
With a set of displays it has not seen, it uses the side you used last, centred on the
primary display. Delete the file to forget every arrangement.

## Tablet speakers

While the tablet is connected, GNOME's Settings > Sound lists an output called
**Pad Go speakers**. Pick it once; PipeWire remembers the choice and switches back to it
whenever the tablet reconnects, and to your previous output while it is away. The PC's
volume slider applies. Nothing is sent while the PC is silent. Needs `pw-record` (package
pipewire-bin) and tablet app protocol 1.1.

## PC volume from the tablet

While the tablet is connected, its volume keys change the volume of the PC's **current
output** (laptop speakers, Bluetooth, or Pad Go speakers) in 5 % steps, up to 100 %, and
show a slider with the output's name. Drag the slider, or tap the speaker icon to mute.
Changes made on the PC show on the tablet within half a second. When the app is not
connected, the keys control the tablet's own volume. Needs `wpctl` (package wireplumber)
and tablet app protocol 1.2.

## Recovery

A failed or stuck encoder, or a broken PipeWire capture, is restarted on its own. The
virtual monitor and the windows on it stay. The monitor is recreated only if GNOME removed
it or capture cannot be restarted after four attempts.

## Known desktop conflict

The GNOME extension `compiz-windows-effect@hermes83.github.com` (wobbly windows) makes a
window vanish from the virtual monitor while it is dragged. While it is active the host
reports `display degraded` with this fix, and clears the warning once it is off:

```sh
gnome-extensions disable compiz-windows-effect@hermes83.github.com
```

## Touch

When the virtual monitor is running, the host links a Mutter RemoteDesktop session to it and injects the tablet's direct-touch contacts (`padbridge status` shows `input ok`). Coordinates arrive normalized to the video frame and are scaled to the virtual monitor; touches that start in the letterbox are ignored on the tablet. `--log-level debug` logs every injected point. Pointer mode, precision mode, keyboard, and text input follow in later phases.

## Run automatically at login

```sh
.venv/bin/padbridge service install     # systemd user service, starts with the GNOME session
.venv/bin/padbridge service status
.venv/bin/padbridge service uninstall
journalctl --user -u padbridge -f        # logs
```

With the service installed there is nothing to run by hand: when the tablet is plugged in over USB the host sets up `adb reverse`, opens the PadBridge app on the tablet (`launch_tablet_app = true`, `android_package` in the config), creates the virtual monitor, and streams to it. The virtual monitor exists only while the tablet is plugged in; it is removed 10 s after unplugging (a quick replug keeps it). If GNOME removes the monitor on its own, the host recreates it.

## Mirror the tablet to a PC display

The tablet can also send its own screen the other way: from the app's menu (☰, bottom
left) choose a PC display, such as a TV on HDMI, and **Start mirroring**. After Android's
"Start now", the host opens a fullscreen "Pad Go mirror" window on that display and
removes the tablet's virtual monitor until the mirror ends (Stop in the app or the
notification, or the display or tablet disconnecting).

- The window is `padbridge viewer` in its own process, using VA-API decoding when it works
  and the CPU otherwise. Run it by hand with `padbridge viewer --monitor HDMI-1` and
  length-prefixed H.264 units on stdin.
- `padbridge status --json` shows the mirror under `mirror`; the last display chosen is
  kept in `~/.local/state/padbridge/mirror.json`.
- Needs GTK 4 and GStreamer for Python (`gir1.2-gtk-4.0`, `gstreamer1.0-gtk4` recommended).
  Apps that block screen capture, such as most streaming apps, show black.

## Second screen and sound choices

- **Second screen**: the TV (or any PC display) gets its own Android desktop from the
  tablet, while the tablet does something else. Run `make display-server` once: it
  downloads scrcpy's server (v5.0.1, checksum-verified) to `~/.local/share/padbridge`.
  Use it with the PC's mouse and keyboard: move the pointer onto the TV and click once.
  Apps can also be opened there from the tablet app.
- **PC sound plays on** (all modes): the tablet app lists the PC's outputs (TV over HDMI,
  Bluetooth speakers, laptop, tablet) and sets the chosen one as the default.
- **Tablet sound plays on** (mirror, second screen): the tablet, or a PC output. On a PC
  output the tablet goes quiet; apps that block capture keep playing on the tablet.
- Streaming apps (Netflix, Hotstar, Prime Video) block screen capture in every mode; the
  app offers to open them in the PC's browser instead.

## Camera on Ubuntu

```sh
.venv/bin/python -m padbridge camera-setup   # the GNOME extension, and a sudo command to run once
```

Restart the PC after the first setup. The command makes two `v4l2loopback` devices, `/dev/video10`
("PadBridge Camera") and `/dev/video11` ("PadBridge Tablet"); if the module is missing, install
`v4l2loopback-dkms`. The host also offers them in PipeWire, for GNOME's Camera app. The pictures of the
tablet are only decoded while an app reads them.

## Windows

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/images/windows-devices-dark.png">
  <img src="../docs/images/windows-devices-light.png" alt="PadBridge on Windows, with a tablet as a screen of the PC">
</picture>

Needs Windows 11, 64-bit, Python 3.13, and adb (Android platform-tools, or Android Studio's).

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt ziglang -e "host[windows]"
.venv\Scripts\python -m padbridge gui                                # run from the source
.venv\Scripts\python packaging\windows\build.py --install            # or install it as an app
```

The app has its own Python and appears in the Start menu. Windows' Settings, Apps removes it.

1. **Extra monitor.** In PadBridge, Settings, install the driver. This is the
   [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver) (MIT), one
   pinned release checked by SHA-256. Windows asks for permission, and a restore point is made
   first if System Restore is on. Mirror and Second screen work without it.
2. **Camera.** In Settings, install "Camera of the device" to use the tablet's camera in meeting
   apps. Windows asks for permission once. "PadBridge Tablet" is always the tablet's camera;
   "PadBridge Camera" shows it while the app's window is on the tablet, and the PC's own camera
   otherwise. On the tablet, choose Automatic under "Camera for the PC".
3. **Pair** over USB, or over Wi-Fi with the code.
4. **Wi-Fi.** Turn on Wireless in Settings, and allow PadBridge in Windows Firewall there.
5. **New devices** appear after a click on Search, which ends after 30 seconds. Paired devices
   connect without it.

Keys, choices, and `host.log` are in `%LOCALAPPDATA%\PadBridge`, the configuration in
`%APPDATA%\PadBridge\config.toml`.

If the screen stays black after the driver was installed or updated, start Windows in Safe Mode
and remove "Virtual Display Driver" under Display adapters in Device Manager.

While the tablet plays the PC's sound, the PC's own output is turned down to -40 dB, not muted:
Windows gives a program no sound from a muted output. The level returns afterwards.
