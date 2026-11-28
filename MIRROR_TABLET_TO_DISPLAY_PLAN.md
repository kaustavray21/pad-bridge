# Plan: mirror the tablet's own screen to a PC display

Branch: `feat/mirror-tablet-to-display` (from `main` at `bcdd565`, protocol 1.2).
Status: **built 2026-11-28** with the recommended decisions (D1 remove the virtual monitor,
D2 sound later, D3 Balanced 1080p30, D4 no install needed: `gstreamer1.0-gtk4` and VA-API
decoding were already present). Device results: [exp-005](investigations/exp-005.md).

Deviations from the plan below:

- Display changes are polled every 2 s by the host loop instead of watching
  `MonitorsChanged`.
- The Android work landed as four commits (mirror messages, MediaProjection capture, the
  menu, a menu fix) rather than M5-M7 exactly; M5 (foreground service) is as planned.
- Added during testing: the tablet replays its current GOP when a keyframe is requested on
  a still screen, because the Pad Go's encoder never repeats frames.
- Still to check by hand: rotation, HDMI and USB unplug during a mirror, latency, a
  30-minute run. D2 (tablet sound on the TV) is open as M10.

## 1. Goal

Add a second mode to PadBridge, chosen from a new menu in the Android app:

| Mode | Picture flows | What the tablet shows | Tablet touch goes to |
|---|---|---|---|
| **Extended display** (today) | PC → tablet | The PC's virtual monitor (Meta-0) | The PC |
| **Mirror to display** (new) | tablet → PC | Its own Android home screen and apps | The tablet itself |

In mirror mode the PC shows the tablet's live screen fullscreen on a physical display that
you choose, by default the third display: **HDMI-1, TCL TV, 1920x1080@60**. Today's other
displays are eDP-1 (laptop) and Meta-0 (tablet virtual monitor).

This is different from the original plan's Phase 5 ("TV relay"), which mirrors the PC
workspace to the TV. The PC viewer window built here is reused for that later.

## 2. Facts that shape the design

- **Tablet runs Android 14 (SDK 34).** Screen capture uses the MediaProjection API. Android
  asks the user for consent **every session** (a saved token cannot be reused), and capture
  must run in a **foreground service** of type `mediaProjection` with a visible
  notification. Android 14 also lets the user pick "entire screen" or "a single app" in that
  dialog; both must work.
- **The app's connection lives in the activity** and stops in `onStop()`. Mirroring means
  leaving the app to use other apps, so the connection must move into a foreground service
  first. This also fixes the known issue "tablet audio stops in the background".
- **PC decoding:** `avdec_h264` (CPU) is installed. `vah264dec` (VA-API decode) is not
  available, and `gtk4paintablesink` (package `gstreamer1.0-gtk4`) is not installed.
  1080p30 CPU decoding on this i5/i7 CometLake is affordable (roughly 10-20 % of one core).
  The viewer prefers VA-API decode when it is present.
- **Choosing the monitor on GNOME Wayland:** an app cannot place a window by coordinates.
  GTK4's `Gtk.Window.fullscreen_on_monitor()` is the supported way and works on Wayland.
  PyGObject with GTK 4.20 is installed.
- **Protected content** (Netflix, banking apps, anything with `FLAG_SECURE`) shows black. That
  is Android policy and cannot be worked around.
- **USB bandwidth is ample.** A 1080p H.264 stream at 6-10 Mbit/s is a fraction of what the
  adb link carries today in the other direction.

## 3. Architecture

```text
Android (foreground service)                         Ubuntu host
┌──────────────────────────────┐                     ┌─────────────────────────────────┐
│ MediaProjection              │                     │ HostServer                      │
│   └▶ VirtualDisplay          │                     │   mirror channel 4 ─▶ MirrorRelay│
│        └▶ MediaCodec H.264   │── channel 4 ──────▶ │        (bounded queue, epochs)  │
│             (Surface input)  │   (adb reverse,     │            │ stdin (Annex-B)    │
│ Mode menu / notification     │    same socket)     │            ▼                    │
│   control: mirror_start/stop │◀─ mirror_state ─────│ padbridge-viewer (own process)  │
│   displays list / target     │◀─ displays ─────────│   GStreamer decode → GTK4 window│
└──────────────────────────────┘                     │   fullscreen_on_monitor(HDMI-1) │
                                                     └─────────────────────────────────┘
```

- **One connection, a new direction.** Mirror video goes from tablet to host on a new
  channel 4, with the same chunk format as the video channel (PROTOCOL.md §7.1). No second
  socket, no new pairing, the same authentication.
- **A separate viewer process** (`padbridge viewer`), like `pw-record` for audio. A GTK or
  GStreamer stall or crash cannot freeze the host's asyncio loop. The host restarts the
  viewer and asks the tablet for a keyframe.
- **While mirroring, the PC → tablet stream pauses** (no encoding for nobody). See decision D1
  for the virtual monitor.

## 4. Protocol 1.3 (additive, minor version)

New capability **`video.mirror`**: the client can send its own screen; the host can show it.

| Type / channel | Direction | Purpose |
|---|---|---|
| `displays` (control) | host → client | Physical outputs the host can show the mirror on: `id` (connector, e.g. `HDMI-1`), `name` (`TCL TV`), `width`, `height`, `refresh`, `default` |
| `mirror_start` (control) | client → host | Start a mirror: `display` id, `width`, `height`, `fps`, `codec:"h264"`, `stream_epoch` |
| `mirror_stop` (control) | either | End the mirror, with `reason` |
| `mirror_state` (control) | host → client | `starting` / `showing` / `failed` / `stopped`, `display`, `detail` |
| `mirror_keyframe_request` (control) | host → client | The viewer (re)started or lost frames |
| channel **4** mirror video | client → host | H.264 chunks, §7.1 format, at most 64 KiB, only after `mirror_state: starting` |

Rules:
- **Scheduling** on the tablet: input > control > mirror video. Bounded queue: past 15 access
  units, drop to the next keyframe, as the host does today.
- **Rotation or a resized single-app capture** produces a new `mirror_start` with a new
  `stream_epoch`. The host restarts the decoder without closing the window.
- **Display list updates.** `displays` is resent whenever monitors change (HDMI plugged or
  unplugged). If the target display disappears, the host sends
  `mirror_state: failed, detail: "display disconnected"` and the tablet stops capture.
- A 1.2 client never sees any of this, because the host grants `video.mirror` only to clients
  that ask.

## 5. Android app changes

1. **`PadBridgeService` (foreground service).** It owns `HostConnection`, `AudioPlayer`, and
   the mirror encoder. Types: `connectedDevice` (always) and `mediaProjection` (only while
   mirroring, upgraded after consent). `MainActivity` binds to it for video and state. The
   notification shows the state ("Connected", "Mirroring to TCL TV") with a **Stop
   mirroring** action.
2. **Mode menu (the new GUI).** A small translucent PadBridge button in a screen corner. It
   is consumed by the app, so it never reaches the PC, like the volume slider. It opens a
   panel with:
   - **Extended display**: PC on the tablet (current behaviour).
   - **Mirror to …** with a display picker filled from `displays`. The default is the
     remembered choice, else the host's default (HDMI-1 / TCL TV).
   - Quality: *Balanced 1080p30* (default) / *Smooth 1080p60* / *Sharp, native 30 fps*.
   - Also there: the PC volume slider and the connection details that today only show in
     the text overlay.
3. **Starting a mirror:** tap Mirror → Android consent dialog → the service upgrades to
   `mediaProjection` → VirtualDisplay → MediaCodec (H.264 High, CBR, I-frame every 2 s,
   low-latency flag where supported) → channel 4 → the app moves itself to the background so
   you see your home screen.
4. **Mirroring screen:** opening PadBridge while mirroring shows a simple page: "Mirroring
   to TCL TV · 1080p30 · 58 fps sent" with **Stop** and **Switch display**, instead of the PC
   desktop.
5. **Stopping:** from the notification, the app page, Android's own "stop sharing" chip, or
   when the host reports failure. The app returns to Extended display (or idle, see D1).
6. **Rotation:** the VirtualDisplay resizes, the encoder restarts at the new size, and a new
   `mirror_start` epoch is sent. The TV letterboxes; it never stretches.

## 6. Host changes

1. **`display/outputs.py`:** list physical outputs from Mutter `DisplayConfig`. Skip
   PadBridge's own virtual monitor. The default is a non-built-in output, else the laptop
   panel. Watch `MonitorsChanged` and resend `displays`.
2. **`mirror/relay.py`:** per-connection mirror state machine (idle → starting → showing →
   failed / stopped). It reassembles channel 4 access units into a bounded queue, feeds the
   viewer, restarts the viewer at most 3 times per minute, and reports `mirror_state`.
3. **`mirror/viewer.py` (`padbridge viewer --monitor HDMI-1`):** reads Annex-B from stdin.
   GStreamer pipeline: `appsrc ! h264parse ! (vah264dec | avdec_h264) ! videoconvert !` a
   sink in a GTK4 window shown with `fullscreen_on_monitor()`. Sink choice:
   - `gtk4paintablesink` if `gstreamer1.0-gtk4` is installed (recommended, a one-time
     `sudo apt install`);
   - otherwise `appsink`, with frames shown as a `Gdk.MemoryTexture` (works today, more CPU).

   Black background, no cursor, letterboxed. The window title is "Pad Go mirror" so it is
   easy to find.
4. **Server:** grant `video.mirror` when a viewer can run. Handle the new messages. Pause the
   PC → tablet stream while mirroring and resume it with a keyframe afterwards.
5. **Status:** a new `mirror` component in `padbridge status`, the control window, and the
   status file.
6. **`padbridge doctor`:** report the decoder (VA-API or CPU), whether the GTK4 sink is
   available, and the outputs it can see.

## 7. Delivery steps (one commit each, tests before each)

| Step | Commit | Done when |
|---|---|---|
| M0 | `docs(plan): plan mirroring the tablet to a PC display` | This file approved |
| M1 | `feat(protocol): add video.mirror, mirror messages, and channel 4 (1.3)` | Schema, examples, test vectors, both sides' framing and version tests |
| M2 | `feat(display): list physical outputs and watch for changes` | Lists eDP-1 and HDMI-1, skips Meta-0; unit tests over recorded DisplayConfig replies |
| M3 | `feat(mirror): show an H.264 stream fullscreen on a chosen monitor` | `padbridge viewer --monitor HDMI-1 < sample.h264` fills the TV (manual check) |
| M4 | `feat(mirror): relay the tablet's mirror stream to the viewer` | Fake-tablet integration test: frames in → viewer stdin; viewer crash → restart + keyframe request |
| M5 | `refactor(android): run the connection in a foreground service` | Existing behaviour unchanged; audio keeps playing with the app in the background |
| M6 | `feat(android): add the mode menu` | Corner button, panel, display picker, volume slider moved in |
| M7 | `feat(android): mirror the screen with MediaProjection` | Consent → capture → encode → channel 4; rotation; stop from the notification |
| M8 | `test(mirror): verify mirroring on the device` | Device checks below pass; `investigations/exp-005.md` written |
| M9 | `docs: describe mirror mode` | READMEs, PROTOCOL.md, PROJECT_CONTEXT.json |

M2-M4 (host) and M5-M6 (Android) are independent and can be built in either order. M7
needs both.

## 8. Verification on the real devices

- Mirror the home screen to HDMI-1: the picture appears within 3 s of consent.
- Glass-to-glass latency under 150 ms at 1080p30. Measured with a stopwatch app on the
  tablet, filmed with the TV in the same shot.
- 30 minutes of continuous mirroring with a video app: no freeze, host CPU noted.
- Rotate the tablet: the TV follows within 1 s, no stretching.
- Unplug the HDMI TV: the tablet shows "display disconnected" and stops. Plug it back: the
  display reappears in the picker.
- Unplug USB while mirroring: the host closes the viewer within 5 s. Replug: back to
  Extended display, no stuck capture notification.
- Kill the viewer process: the picture is back within 2 s.
- Switch Mirror → Extended → Mirror five times: no leaked encoder or projection.
- A `FLAG_SECURE` app shows black and nothing crashes.

## 9. Decisions needed before building

- **D1: the PC's tablet virtual monitor while mirroring.**
  *Recommended:* **remove it**, and restore it when you switch back. Otherwise the mouse and
  new windows can wander onto an invisible screen. The cost is that windows on it move to
  other displays and do not move back yet (a known issue). *Alternative:* keep it with the
  stream paused, for an instant switch back.
- **D2: tablet sound on the TV.** *Recommended:* **later, as step M10.** Android 10+ can
  capture other apps' audio (only apps that allow it), and the PC would play it on the TV's
  HDMI audio. *Alternative:* include it in this branch.
- **D3: default quality.** *Recommended:* **1080p30 Balanced** (fits the TV, light on both
  CPUs). *Alternative:* 1080p60, smoother but heavier.
- **D4: install `gstreamer1.0-gtk4`** (needs your `sudo apt install`). *Recommended:* yes,
  so the viewer is GPU-friendly. The appsink fallback is built either way.

## 10. Risks

| Risk | Mitigation |
|---|---|
| Android 14 consent dialog every time | Unavoidable; one tap. The mode menu makes it the only extra step |
| OEM (OxygenOS) kills the foreground service | Battery-optimisation exemption prompt; verified in the 30-minute run |
| CPU decode heavier than expected | Fall back to 720p or 30 fps; document VA-API decode packages |
| `fullscreen_on_monitor` misplaces the window on GNOME 49 | Checked first in M3, before any Android work depends on it |
| Mirror traffic competing with touch | Input is scheduled first, and the mirror queue drops to keyframes |
