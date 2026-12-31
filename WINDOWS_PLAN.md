# Plan: PadBridge for Windows, with one Android app for both systems

Branch: `feat/windows-host` (from `main` at `593f4d3`, protocol 1.8).
Status (2027-01-01): **proposed; nothing built.** Facts marked *(spike)* are not proven yet.

## 1. Goal

1. A Windows 11 app with the features of the Ubuntu one: extend, touch, mirror, second screen,
   sound, volume, USB and Wi-Fi, pairing, and a window to control it.
2. One Android app that works with Ubuntu and Windows PCs, and remembers both.
3. Ubuntu keeps working exactly as it does today.

## 2. Main decisions

| Question | Decision | Why |
|---|---|---|
| New program or shared code? | Same Python host, with a Windows version of each system-specific part | Protocol, security, pairing, adb, and scrcpy code is already written and tested |
| Blood? | **Not for the product.** `tools/linkprobe` stays | Its README says "early pre-alpha" with no compatibility before 1.0, and Windows is "experimental". It would mean rewriting working code, and does not help with the display driver. Same conclusion as WIRELESS_PLAN.md §2 |
| Extra monitor | [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver) 26.12.3: signed, MIT | Windows needs a driver for this; Python or Blood cannot do it. Writing and signing our own is a separate project |
| Capture and encoding | GStreamer 1.28 from PyPI, Python 3.13 | Same library as on Ubuntu. Its current Windows Python binding is built for 3.13 |
| Window and mirror viewer | PySide6 (Qt) | libadwaita is made for GNOME. The non-visual GUI code is shared |

## 3. What changes on Windows

| Feature | Ubuntu today | Windows |
|---|---|---|
| Virtual monitor | Mutter | Virtual Display Driver, controlled through its named pipe and settings file *(spike)* |
| Capture | PipeWire | `d3d11screencapturesrc` |
| H.264 encoder | VA-API, x264, OpenH264 | NVIDIA, AMD, or Media Foundation, then x264/OpenH264 |
| Touch | Mutter RemoteDesktop | Windows touch injection (`InjectTouchInput`) |
| Display list and arrangement | Mutter D-Bus | Win32 display APIs |
| PC sound to tablet | PipeWire sink "Pad Go speakers" | WASAPI loopback *(spike: §7)* |
| Volume, choosing the output | `wpctl` | Core Audio. Changing the default output uses an undocumented interface |
| Tablet sound on PC | `pw-play` | GStreamer `wasapi2sink` |
| Finding devices | Avahi | `zeroconf` library |
| Network addresses | `ip` command | Windows IP Helper API |
| Window-to-host control | Unix socket | Named pipe open to this user only |
| Start at login | systemd | Task Scheduler, in the user's session (a service cannot capture the desktop) |
| Secret files | Mode 0600 | User-only ACL. Today's mode check would refuse every key file on Windows |
| Single instance, stop signals, links | `fcntl`, loop signal handlers, `xdg-open` | Named mutex, stop event, `os.startfile` |

Mostly unchanged: `protocol/`, `transport/server.py`, `pairing_desk.py`, `adb.py`,
`second_screen/` (except sound playback), `capture/feed.py`, `bitrate.py`, `known_devices.py`.

## 4. Structure

```text
host/src/padbridge/
├── protocol/ transport/ second_screen/ ...   shared
├── platform/
│   ├── __init__.py    picks the implementation; the only place that asks "which system?"
│   ├── linux/         today's Mutter, PipeWire, Avahi, wpctl, systemd code, moved
│   └── windows/       display, capture, touch, audio, discovery, startup
└── gui/
    ├── text.py, choices.py   shared
    ├── gtk/                  today's window
    └── qt/                   Windows window
```

## 5. Android app

The app has almost no Linux-specific code: the same build should already talk to a Windows host.

- **Protocol 1.9:** `welcome` gains an optional `host.platform` (`linux` or `windows`). An old app
  ignores it; a missing value means unknown.
- **Unavailable modes:** Home shows "Update the PC" whenever a mode is not offered. That would be
  wrong for a Windows feature that is off or not set up, so the host sends the reason.
- **Devices page:** a Windows or Linux label on each PC. Both stay paired, each with its own key.
- **Help text:** firewall and setup hints that fit the connected system.
- **Checks:** the same APK against both hosts, and an old 1.8 app against the new host.

### The build on the tablet

- The tablet (OPD2305, Android 14) has `0.1.0-dev-debug`, installed 2027-01-01 00:53.
- GitHub has no releases or APKs, so a newer app has to be built from `main`.
- **Signing:** that build was signed on your Ubuntu PC. An APK built here has another key, so Android
  would refuse the update, and uninstalling first would delete the tablet's pairings. Copy
  `~/.android/debug.keystore` from the Ubuntu PC before the first install from this laptop.
- Before each step: `git fetch`, and merge `main` into this branch if it moved.

## 6. Steps

One commit per row, with tests. Each group leaves both systems working.

### S. Spikes (no product code; results in `investigations/exp-008.md`)

| Step | Question | If it fails |
|---|---|---|
| S1 | Can we add and remove one 1792x1280 monitor on demand, without an admin prompt each time? | Keep the monitor installed and switch it on and off with display settings, or try another driver |
| S2 | Capture and encode it at 30 fps with this laptop's AMD + RTX 3050 pair? Does an idle screen still send frames? | Choose the driver's GPU; repeat frames as on Ubuntu; CPU encoding |
| S3 | Does injected multi-touch land correctly on that monitor at 100-200% scaling? | Mouse-style input for one finger |
| S4 | Can the tablet play PC sound while the PC is silent? | Sound on both, or an optional virtual audio driver |
| S5 | Do the PyPI GStreamer packages contain every element we need? | The official GStreamer installer |

### A. Make the host portable

| Step | Commit | Done when |
|---|---|---|
| A1 | `refactor(host): move Linux code behind a platform layer` | No behaviour change; `make check` passes on Ubuntu |
| A2 | `feat(host): run the core on Windows` | Shared tests pass on both; keys, lock, control pipe, and stopping work |
| A3 | `ci: test on Ubuntu and Windows` | GitHub Actions runs both, plus the Android tests |

### B. Extend the PC over USB

| Step | Commit | Done when |
|---|---|---|
| B1 | `feat(windows): connect over USB` | The current tablet app pairs and shows the test pattern |
| B2 | `feat(windows): virtual monitor` | Appears with the tablet, goes 10 s after unplugging, never left after a crash |
| B3 | `feat(windows): capture and encode` | 30 fps, recovers from an encoder failure |
| B4 | `feat(windows): touch` | Tap, drag, pinch; no stuck touches after unplugging |

**After B4 the tablet is a touch screen for Windows.**

### C. Wireless, sound, and the window

| Step | Commit | Done when |
|---|---|---|
| C1 | `feat(windows): wireless and discovery` | Found from both sides; pairs with the code; reconnects |
| C2 | `feat(windows): PC sound and volume` | Volume keys, output choice, sound on the tablet |
| C3 | `feat(windows): PadBridge window` | Devices, Display, Sound, Settings, Diagnostics; tray icon; start at login |

### D. Tablet on a PC display

| Step | Commit | Done when |
|---|---|---|
| D1 | `feat(windows): mirror viewer` | Fullscreen on the chosen display |
| D2 | `feat(windows): second screen` | Mouse and keyboard work; tablet sound plays on the PC |

### E. Android

| Step | Commit | Done when |
|---|---|---|
| E1 | `feat(protocol): name the host's platform (1.9)` | Spec, schema, examples, both hosts |
| E2 | `feat(android): support Windows and Linux PCs` | §5 |

E can start any time after B1.

### F. Finish

| Step | Commit | Done when |
|---|---|---|
| F1 | `build(windows): installer` | Installs app, driver, and firewall rule with one admin prompt; uninstalls cleanly |
| F2 | `docs: describe Windows setup` | Setup and feature differences written down |

## 7. Limits and risks

| Risk | Answer |
|---|---|
| The driver is third-party, and its own guide covers a black screen after an update | Pin one version, check its hash, make a restore point first, document Safe Mode removal |
| Touch cannot control apps running as administrator, or admin prompts | A Windows rule. Lifting it needs a signed app in Program Files; not in this plan |
| Windows warns about an unsigned installer | Accept for personal use; a certificate costs money |
| This laptop's Wi-Fi networks are set to **Public**, where Windows blocks more | Allow only TCP 27201 and discovery, from the local subnet |
| Moving the Linux code breaks Ubuntu | A1 changes no behaviour, and must be run on your Ubuntu PC before merging |
| Netflix and similar stay black in mirror and second screen | Same as Ubuntu: protected content |

## 8. Needed on this laptop

Python 3.13 (3.10 is installed), JDK 21 (24 is too new for this Gradle), Android SDK 35 with build tools
35.0.0, and the display driver (admin prompt). Already here: adb, the authorized tablet, 108 GB free.

## 9. Your decisions, with the default I will use

| # | Question | Default |
|---|---|---|
| D-1 | Install the third-party display driver on this laptop? | Yes, but I ask right before doing it |
| D-2 | Oldest Windows version | Windows 11 |
| D-3 | Can you copy the Ubuntu PC's `debug.keystore`? | Keep the app now on the tablet until you do |
| D-4 | Do without Blood? | Yes (§2) |
