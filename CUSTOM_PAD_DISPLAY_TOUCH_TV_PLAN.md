# Custom Pad Display, Touch, and TV Relay Application

## Executive recommendation

Build a custom application for the OnePlus Pad Go, but do not begin by rewriting the entire display stack.

The first version should keep the parts that already work:

- Ubuntu GNOME on Wayland
- GNOME/Mutter virtual monitor creation
- PipeWire screen capture
- Android hardware video decoding
- USB ADB transport using `adb reverse`

The application should replace or improve the parts that are currently unreliable:

- Touch accuracy and touch interaction modes
- Input latency and event backpressure
- Orientation, scaling, letterboxing, and display-coordinate calibration
- PipeWire/encoder failure recovery
- Optional TV output
- Connection diagnostics and recovery UI

Proposed working name: **PadBridge**.

## Current environment and evidence

The target computer currently has:

| Component | Current result |
|---|---|
| Operating system | Ubuntu 25.10 |
| Desktop | GNOME 49.0 |
| Display protocol | Wayland (`wayland-0`) |
| GPU | Intel CometLake-U UHD Graphics |
| PipeWire | Installed |
| GNOME desktop portal | Installed |
| ADB | Installed and authorized for the Pad Go |
| Tablet USB identity | OnePlus `OPD2305` |
| Tandem host | 0.9.1 installed |
| Android app | Tandem 0.9.1 installed |

The tablet is connected successfully through ADB without USB tethering, so the computer's internet connection is preserved.

## What the current Tandem analysis shows

### Video path

Tandem successfully creates a GNOME virtual monitor and reports:

```text
touch input: ready (Mutter RemoteDesktop touch on the virtual monitor)
keyboard input: ready
pointer input: ready
virtual monitor appeared as Meta-0
client paired
client started on keyframe
```

However, the current Ubuntu session also produced repeated errors:

```text
pipewiresrc: error set output format: -22 (Invalid argument)
streaming stopped, reason not-negotiated (-4)
encoder keeps failing; stopping
```

The installed GStreamer environment did not expose `vah264enc`, so Tandem fell back to CPU encoders such as `x264enc` and `openh264enc`. Lowering the stream to 1280×720 at 30 FPS and 8 Mbps helps load, but it does not fix PipeWire format renegotiation.

The custom application must treat capture and encoding as recoverable services. A temporary encoder or PipeWire failure must not destroy the virtual monitor or disconnect the tablet.

### Touch path

The existing touch architecture is fundamentally sound but too rigid for reliable daily use:

1. Android receives touch events from a video `SurfaceView`.
2. The app converts coordinates to normalized 0–1 values.
3. Touch events travel over the same secure connection as the video stream.
4. Ubuntu maps normalized coordinates to the GNOME virtual monitor.
5. GNOME receives `NotifyTouchDown`, `NotifyTouchMotion`, and `NotifyTouchUp` through Mutter RemoteDesktop.

The current implementation already supports touch, keyboard input, pointer mode, multiple fingers, orientation changes, and move-event coalescing. The main limitations to investigate are:

- Touch and video share transport and can compete under load.
- Input events are queued and D-Bus motion calls are limited in flight.
- Fixed 1280×720 output has a different aspect ratio from the Pad Go's 2408×1720 screen.
- Letterboxing, surface insets, Android edge gestures, orientation, and desktop scale can make taps feel offset or inefficient.
- Pointer mode is useful for window chrome and selection, but it is not the same as a natural touchscreen.
- Repeated monitor/capture recreation can invalidate the touch target while the app still appears connected.
- The log contains a `_DBusWorker.run` callback `TypeError` during teardown/recovery; this must be fixed before relying on automatic recovery.

The custom app should therefore make input a first-class subsystem instead of treating it as a side effect of video playback.

## Product modes

### Mode 1: Wired extended display

The computer creates a virtual monitor. Ubuntu windows move onto the Pad Go, and the Pad Go acts as a touch-enabled monitor.

Transport priority:

1. ADB reverse over the existing USB data connection.
2. USB tethering as an optional mode when internet-route changes are acceptable.
3. Wi-Fi only as a convenience fallback.

### Mode 2: Touch-optimized remote workspace

The user can choose how tablet input behaves:

- **Direct touch:** tap and drag exactly as on a touchscreen monitor.
- **Pointer mode:** tablet acts as a mouse with click, drag, right-click, and two-finger scroll gestures.
- **Precision mode:** magnified cursor or touch loupe for small controls and text selection.
- **Stylus mode:** pressure/tilt protocol reserved for later hardware and application support.
- **Keyboard mode:** Android IME text commits and special keys are sent separately from pointer input.

The user should be able to switch modes from an always-available side sheet without disconnecting the display.

### Mode 3: TV relay

The TV feature must be defined by how the TV is connected:

#### TV connected to the Ubuntu computer by HDMI/DisplayPort

This is the most reliable no-dongle route. PadBridge can:

- show the tablet display on the TV using a fullscreen relay window;
- put that relay window on the physical TV output; or
- mirror the virtual monitor content to the TV output.

The TV does not need to be an Android TV in this mode.

#### TV reachable over the local network

PadBridge can provide a browser-based WebRTC receiver page. The TV must have a browser capable of WebRTC and be able to reach the Ubuntu host. Pairing should use a short-lived QR code or one-time PIN.

This mode is optional because television browsers vary widely in codec, WebRTC, input, and fullscreen support.

#### TV with built-in Miracast or Google Cast

PadBridge may integrate with an operating-system casting backend later, but this should not be the first implementation. The computer-to-TV HDMI route and browser receiver are more controllable.

#### TV with HDMI only and no cable/receiver

No software-only solution can make a non-networked HDMI television receive the tablet screen. A physical connection or receiver remains necessary.

## Proposed architecture

```text
                         ┌─────────────────────────┐
                         │ PadBridge Linux host     │
                         │                         │
                         │ GNOME virtual monitor   │
                         │ Mutter DisplayConfig    │
                         │ Mutter ScreenCast      │
                         │ PipeWire capture        │
                         │ H.264 encoder           │
                         │                         │
                         │ Input router            │
                         │ Calibration engine      │
                         │ Recovery supervisor     │
                         │ TV relay/WebRTC server  │
                         └───────────┬─────────────┘
                                     │
                           ADB reverse over USB
                                     │
                         ┌───────────▼─────────────┐
                         │ PadBridge Android app   │
                         │                         │
                         │ H.264 decoder           │
                         │ Touch/stylus capture    │
                         │ Input mode controller   │
                         │ IME/text bridge         │
                         │ Orientation/calibration │
                         └───────────┬─────────────┘
                                     │ optional
                         ┌───────────▼─────────────┐
                         │ TV output                │
                         │ HDMI relay or WebRTC     │
                         │ browser receiver         │
                         └─────────────────────────┘
```

## Technical design

### 1. Host display backend

Use the existing GNOME approach for the first version:

- Create the virtual monitor through Mutter's ScreenCast virtual-monitor API.
- Use GNOME DisplayConfig to place it beside the physical monitor.
- Capture the monitor with PipeWire.
- Negotiate the actual PipeWire format instead of assuming a fixed format.
- Start the encoder only after the stream format is known.
- Keep the virtual monitor alive across encoder restarts.
- Recreate the PipeWire consumer without recreating the display unless the mode itself changes.

The host must support an encoder fallback chain:

1. Intel VA-API H.264 when available and verified.
2. `x264enc` for compatibility.
3. OpenH264 for a lower-load fallback.

Each encoder attempt must be independently health-checked. A failed encoder must not make the application report that the tablet disconnected.

### 2. Transport protocol

Use ADB reverse for the initial wired transport:

```text
tablet app → 127.0.0.1:PORT → adb reverse → Ubuntu host
```

Use separate logical channels even if they share one TLS connection initially:

- **Video channel:** H.264 access units, keyframe recovery, bounded queue.
- **Input channel:** touch, pointer, keyboard, stylus, and acknowledgements.
- **Control channel:** capabilities, mode changes, orientation, calibration, and health.

The input channel must never wait behind a large video frame. A later implementation may use separate TCP sockets or QUIC streams, but the MVP should at least use independent queues and priority scheduling.

Every input event should include:

- protocol version;
- device orientation;
- display content rectangle;
- pointer/finger ID;
- action: down, move, up, cancel;
- normalized coordinates;
- monotonic timestamp;
- sequence number.

The host returns input acknowledgements and error state so the tablet can show whether touch is accepted, delayed, or unavailable.

### 3. Touch coordinate and calibration system

Do not assume that the Android view rectangle equals the video rectangle.

The protocol should explicitly negotiate:

- video width and height;
- Android content rectangle after letterboxing;
- rotation transform;
- horizontal/vertical crop;
- desktop scale;
- virtual monitor logical size;
- physical monitor pixel size;
- safe-area/edge-inset values.

Represent the mapping as a 3×3 transform matrix or equivalent affine transform:

```text
Android touch point
  → remove surface insets
  → undo letterbox/crop
  → apply orientation
  → normalize to virtual monitor
  → apply desktop scale
  → Mutter touch coordinates
```

Add an optional calibration screen showing four targets. The user taps each target, and PadBridge records any systematic offset or scale error. Save calibration per device, orientation, and resolution.

### 4. Input modes

The Android app should offer these modes:

#### Direct touch

- Preserve all DOWN, MOVE, UP, and CANCEL transitions.
- Keep finger IDs stable.
- Batch MOVE events but never coalesce DOWN or UP away.
- Limit event queue size and discard stale MOVE events only.
- Send a CANCEL when the stream, surface, or orientation changes.

#### Pointer mode

- Convert the finger into a mouse pointer.
- Provide configurable tap, double-tap, long-press/right-click, drag, and two-finger scroll.
- Show a visible pointer indicator when the remote pointer is active.

#### Precision mode

- Show a movable zoom/loupe around the touch point.
- Add a temporary cursor crosshair.
- Allow a configurable “touch-to-click” delay.

#### Text mode

- Use Android IME text commit events instead of guessing keycodes for every character.
- Preserve special keys such as Ctrl, Alt, Tab, Esc, arrows, and Backspace.
- Provide clipboard transfer as a separate explicit action.

### 5. Input injection on Ubuntu

On GNOME Wayland, use Mutter RemoteDesktop touch notifications for direct touch because this avoids root and uinput setup.

Implement a clear input state machine:

- session created;
- virtual monitor attached;
- input target ready;
- fingers active;
- monitor/capture restarting;
- cancel all active fingers;
- input target replaced;
- session closed.

Fix the current asynchronous D-Bus worker callback contract and add tests for:

- one-finger tap;
- drag;
- two-finger scroll;
- five-finger limit;
- disconnect while a finger is down;
- capture restart while a finger is down;
- orientation change while a finger is down.

### 6. TV output

Build TV support in two stages.

#### Stage 1: HDMI relay window

- Add a Linux relay window that receives the same decoded/encoded frame source.
- Let the user select a physical monitor by connector name.
- Open borderless fullscreen on that monitor.
- Provide mirror or independent-TV-output mode.
- Keep tablet touch input directed at the virtual monitor, not the TV relay.

This works with an ordinary TV connected to the Ubuntu computer by HDMI/DisplayPort.

#### Stage 2: browser/WebRTC receiver

- Host a local HTTPS/WebRTC receiver page.
- Pair the TV with a one-time code.
- Stream the current virtual monitor to the TV browser.
- Use bounded queues and keyframe requests.
- Show receiver compatibility and latency status.

This only works when the TV browser supports the required APIs. It cannot replace an HDMI cable or receiver for a TV with no network/browser capability.

## Proposed project layout

```text
padbridge/
├── host/
│   ├── app/                 # GTK control panel and tray UI
│   ├── display/             # Mutter virtual monitor and DisplayConfig
│   ├── capture/             # PipeWire negotiation and frame capture
│   ├── encode/              # encoder selection and health supervision
│   ├── input/               # protocol, calibration, touch state machine
│   ├── transport/           # ADB reverse, TLS, pairing, channels
│   ├── tv/                  # HDMI relay and WebRTC receiver
│   └── diagnostics/         # logs, latency, event counters
├── android/
│   ├── app/                 # decoder, display surface, pairing UI
│   ├── input/               # touch, pointer, stylus, IME bridge
│   ├── protocol/            # framing and capabilities
│   └── calibration/         # touch calibration UI
├── protocol/
│   ├── PROTOCOL.md
│   └── schemas/
├── tests/
│   ├── protocol/
│   ├── input-mapping/
│   ├── recovery/
│   └── performance/
└── docs/
```

Recommended implementation languages:

- **Android:** Kotlin.
- **Initial Linux host:** Python with PyGObject and GStreamer, because the current Tandem/GNOME integration already uses these APIs.
- **Later hardening:** Rust may replace the transport, capture supervisor, or input worker if Python scheduling becomes a bottleneck.

## Phased implementation plan

### Phase 0: Lock requirements and baseline measurements

Deliverables:

- Confirm TV connection possibilities: HDMI from computer, Miracast, Google Cast, or browser.
- Measure current Tandem touch behavior at 1280×720 and 1920×1080.
- Record tap error, drag smoothness, touch latency, reconnect time, and CPU usage.
- Capture current Tandem logs during a normal session and a failed session.
- Decide whether the first TV mode is HDMI relay or browser receiver.

Exit criteria:

- A reproducible list of touch defects exists.
- TV output target is known.
- No implementation decision depends on guessing the TV model.

### Phase 1: Walking skeleton

Build a host and Android app that:

- pair over ADB reverse;
- create one GNOME virtual monitor;
- stream a test pattern;
- accept one touch tap;
- show host/app connection state.

Verification:

- The app can connect after unplug/replug.
- A test tap reaches the host and is logged with the expected coordinates.
- The monitor is removed cleanly when the host stops.

### Phase 2: Stable display streaming

Implement:

- PipeWire format negotiation;
- encoder fallback and health supervision;
- keyframe requests;
- bounded video queue;
- capture restart without disconnecting the tablet;
- explicit error states.

Verification:

- Run for 30 minutes at 1280×720, 30 FPS.
- Force encoder restart and recover without re-pairing.
- Disconnect/reconnect ADB and recover within 5 seconds.
- Confirm the host never reports “tablet disconnected” for an encoder-only failure.

### Phase 3: Touch v2

Implement:

- separate input queue/channel;
- coordinate transform negotiation;
- calibration screen;
- direct touch mode;
- pointer mode;
- precision mode;
- robust CANCEL behavior;
- touch diagnostics overlay.

Verification:

- 100 calibration taps remain within the defined error threshold.
- One-finger dragging does not jump or lag behind excessively.
- Two-finger scrolling works in a browser and document editor.
- Window title bars and text selection work in pointer mode.
- Stream restart never leaves a stuck touch or mouse button.

### Phase 4: Text and tablet ergonomics

Implement:

- Android IME text commit bridge;
- special-key bar;
- clipboard actions;
- screen rotation and orientation persistence;
- edge-gesture handling;
- brightness/keep-awake controls;
- touch-mode shortcut.

Verification:

- Type English and non-English text.
- Use Ctrl, Alt, Tab, Esc, arrows, and Backspace.
- Edit a note for 15 minutes using only the tablet touch surface.

### Phase 5: TV relay

Implement HDMI relay first:

- detect physical outputs;
- choose a TV output;
- open the relay fullscreen;
- mirror the tablet workspace to the TV;
- keep touch directed to the virtual monitor.

Verification:

- TV receives the same workspace continuously for 30 minutes.
- Changing the tablet resolution updates the TV relay correctly.
- TV relay failure does not disconnect the tablet.
- Disconnecting the TV does not remove the Pad Go virtual monitor.

### Phase 6: Optional browser receiver

Implement only if the TV has a suitable browser:

- local HTTPS/WebRTC server;
- QR pairing;
- receiver compatibility check;
- fullscreen mode;
- latency and connection status.

Verification:

- Pair a TV browser without exposing the service to the wider internet.
- Reject unknown receivers.
- Recover from TV browser refresh and network interruption.

### Phase 7: Packaging and daily-use hardening

Implement:

- Ubuntu package or AppImage;
- signed Android APK;
- one-command start/stop;
- autostart option;
- clean uninstall;
- structured logs and diagnostic bundle;
- version compatibility checks between host and app.

Verification:

- Fresh installation on Ubuntu 25.10.
- Fresh APK installation on the Pad Go.
- Upgrade from the previous version without losing calibration.
- Recovery after suspend, lock/unlock, monitor hotplug, and cable reconnect.

## Definition of done

PadBridge is complete when:

1. The Pad Go appears as a genuine Ubuntu extended display.
2. Direct touch is accurate and usable for normal desktop interaction.
3. Pointer and precision modes handle applications that do not behave well with touch.
4. Text input and clipboard transfer work reliably.
5. PipeWire or encoder restarts do not require re-pairing.
6. A TV connected to the Ubuntu computer can show the tablet workspace through the built-in relay mode.
7. The optional browser receiver works only when the TV supports it and clearly reports when it does not.
8. The system never claims that an HDMI-only TV can receive video without a physical or network receiver.

## Scope boundaries

Do not include these in the first MVP:

- Direct USB-C video output from the Pad Go.
- Android desktop extension on the TV.
- Full remote control of the TV.
- Audio routing to multiple devices.
- Stylus pressure/tilt before basic touch is reliable.
- Automatic support for every TV casting protocol.

## First implementation decision

Start with **PadBridge MVP: ADB reverse + GNOME virtual monitor + direct touch calibration + pointer mode**.

Add the HDMI TV relay only after touch is reliable. The TV relay is a separate output consumer; it should not be allowed to destabilize the tablet display path.

## Git and commit plan

The repository currently has no commits on `main`; the existing plan documents are uncommitted. No code should be added until the baseline documentation is committed deliberately.

### Branch policy

- `main`: stable, reviewable milestones only.
- `feature/padbridge-mvp`: primary development branch for the first MVP.
- `feature/padbridge-touch-v2`: optional isolated branch if touch work must proceed independently.
- `feature/padbridge-tv-relay`: TV work begins only after the touch milestone passes.
- `fix/<short-description>`: focused bug fixes that can be reviewed independently.

Do not develop directly on `main`. Merge only commits that pass the verification listed for their phase.

### Commit rules

Every commit must have one coherent purpose. A commit may contain several files, but it must represent one independently understandable change.

Good commit boundaries:

- protocol schema change;
- one transport feature;
- one host backend capability;
- one Android input mode;
- one recovery behavior;
- one test group;
- one packaging change;
- one documentation change.

Avoid these boundaries:

- mixing host, Android, TV, and unrelated cleanup in one commit;
- mixing a refactor with a behavior change unless the refactor is required by that change;
- committing generated APKs, build directories, logs, or local Tandem state;
- committing code that has not passed its stated verification;
- making a large “finish MVP” commit.

### Commit message format

Use Conventional Commit-style messages:

```text
<type>(<area>): <imperative summary>
```

Allowed types:

- `feat`: new user-visible or protocol behavior;
- `fix`: correction of existing behavior;
- `test`: tests only;
- `refactor`: behavior-preserving restructuring;
- `perf`: measurable performance improvement;
- `docs`: plans, protocol notes, and user documentation;
- `chore`: tooling, packaging, dependency, or repository maintenance.

Examples:

```text
docs(plan): define PadBridge architecture and milestones
feat(protocol): add versioned display handshake
feat(host): create GNOME virtual monitor
feat(android): render negotiated H264 stream
feat(input): forward calibrated touch contacts
fix(capture): restart PipeWire consumer after renegotiation
test(input): cover touch cancel and reconnect paths
feat(tv): add fullscreen HDMI relay window
```

Each commit body should state:

```text
Why: the user-visible problem or architectural need.
What: the focused change made.
Verify: the exact test or command run.
```

### Required pre-commit check

Before every commit:

```bash
git status --short
git diff --check
git diff --cached --stat
```

Then run the smallest relevant test set plus the full smoke test when practical. A commit should not contain unrelated working-tree changes. Use selective staging (`git add <files>` or `git add -p`) rather than staging the entire repository by habit.

After every commit:

```bash
git status --short
git log -1 --oneline
```

Update the change ledger below with the commit hash, verification result, and any known limitation.

## Commit-by-commit implementation sequence

The following is the planned commit sequence. If a task reveals a new design decision, add a small decision/documentation commit before changing implementation code. Do not silently rewrite an earlier commit once it has been shared.

### Repository and contract setup

| ID | Planned commit | Scope | Verification |
|---|---|---|---|
| G01 | `docs(plan): define PadBridge architecture and milestones` | This plan and its acceptance criteria | Markdown review; links checked |
| G02 | `chore(repo): initialize PadBridge project layout` | Empty host, Android, protocol, tests, and docs directories; README; ignore rules | Tree check; no generated files tracked |
| G03 | `chore(tooling): add formatting and smoke-test commands` | Makefile/task runner, host lint/test command, Android test command | Commands run successfully on a clean checkout |
| G04 | `docs(protocol): define PadBridge protocol v1` | Version, frame types, capabilities, coordinate units, errors, compatibility rules | Schema examples validate |

### Phase 1: walking skeleton

| ID | Planned commit | Scope | Verification |
|---|---|---|---|
| P1.1 | `chore(host): add Python host package scaffold` | Host entry point, configuration object, structured logging | Host starts and prints version |
| P1.2 | `chore(android): add Kotlin app scaffold` | Android project, minimum SDK, debug build configuration | Debug APK builds |
| P1.3 | `feat(protocol): add framed control messages` | Length-prefix framing and protocol version handshake only | Host/app framing unit tests |
| P1.4 | `feat(transport): add ADB reverse connection` | ADB reverse setup, port discovery, connection lifecycle | Authorized Pad Go connects and disconnects cleanly |
| P1.5 | `feat(diagnostics): add host and tablet status` | Version, transport, encoder, monitor, and input status | Status page reports each state accurately |
| P1.6 | `feat(display): create GNOME virtual monitor` | Mutter ScreenCast/DisplayConfig lifecycle | Virtual monitor appears and is removed cleanly |
| P1.7 | `feat(capture): stream a host test pattern` | PipeWire capture with a synthetic source | Test pattern reaches the host pipeline |
| P1.8 | `feat(android): decode and display H264 test stream` | Android decoder and SurfaceView only | Stable 10-minute test-pattern playback |
| P1.9 | `feat(input): forward one calibrated tap` | One DOWN/UP pair and host logging | Tap coordinates match a known target |
| P1.10 | `test(integration): verify walking skeleton` | End-to-end test script and manual checklist | Pair, display, tap, stop, and reconnect pass |

### Phase 2: stable display streaming

| ID | Planned commit | Scope | Verification |
|---|---|---|---|
| P2.1 | `feat(capture): negotiate PipeWire format` | Discover accepted width, height, pixel format, and rate | No hard-coded invalid caps on Ubuntu 25.10 |
| P2.2 | `feat(encode): add encoder selection` | VA-API, x264, and OpenH264 capability probing | Missing encoder falls back with a clear status |
| P2.3 | `perf(video): bound video queues` | Drop stale frames while preserving keyframes | Memory remains bounded during a slow client |
| P2.4 | `feat(video): add keyframe recovery` | Client keyframe request and server replay | Client recovers without re-pairing |
| P2.5 | `fix(capture): supervise encoder restarts` | Restart the consumer without deleting the virtual monitor | Forced encoder failure recovers within the target time |
| P2.6 | `fix(transport): reconnect ADB without stale state` | Clear sessions, fingers, keys, and queues on reconnect | Cable unplug/replug recovers within 5 seconds |
| P2.7 | `test(recovery): cover capture and transport failures` | Automated failure simulations and log assertions | Encoder failure is not reported as tablet disconnect |

### Phase 3: touch v2

| ID | Planned commit | Scope | Verification |
|---|---|---|---|
| P3.1 | `feat(input): separate input scheduling from video` | Priority input queue or separate logical channel | Touch latency is stable while video is busy |
| P3.2 | `feat(input): negotiate display geometry` | Resolution, content rectangle, orientation, scale, and insets | Host and Android report identical geometry |
| P3.3 | `feat(input): add host coordinate transform` | Affine transform from tablet pixels to Mutter pixels | Calibration grid has no systematic offset |
| P3.4 | `feat(android): add touch calibration screen` | Four-point calibration, saved per device/orientation/mode | Calibration survives reconnect and app restart |
| P3.5 | `feat(input): implement direct touch state machine` | Stable finger IDs, DOWN/MOVE/UP/CANCEL, bounded coalescing | Taps, drags, multi-touch, and cancel pass |
| P3.6 | `feat(android): add pointer mode` | Mouse-like gestures for window chrome and selection | Drag title bars and select text reliably |
| P3.7 | `feat(android): add precision mode` | Loupe/crosshair and configurable click behavior | Small controls can be selected accurately |
| P3.8 | `fix(input): repair Mutter D-Bus worker lifecycle` | Correct async callback signatures and teardown ordering | No `_DBusWorker.run` errors during restart |
| P3.9 | `test(input): add touch regression suite` | Mapping, rotation, disconnect, restart, and gesture tests | All touch tests pass on the Pad Go |

### Phase 4: text and ergonomics

| ID | Planned commit | Scope | Verification |
|---|---|---|---|
| P4.1 | `feat(text): add Android IME commit bridge` | Unicode text input without keycode guessing | English and non-English text works |
| P4.2 | `feat(text): add special-key bar` | Ctrl, Alt, Tab, Esc, arrows, Backspace, Super | Special keys reach the focused Ubuntu app |
| P4.3 | `feat(clipboard): add explicit clipboard actions` | User-confirmed host↔tablet clipboard transfer | Copy/paste works without silent data leakage |
| P4.4 | `feat(display): persist orientation and scale` | Rotation negotiation and saved layout | Rotation does not offset touch coordinates |
| P4.5 | `feat(android): add keep-awake and touch controls` | Brightness, keep-awake, mode switch, status overlay | 15-minute note-taking session is comfortable |

### Phase 5: HDMI TV relay

| ID | Planned commit | Scope | Verification |
|---|---|---|---|
| P5.1 | `feat(tv): detect physical display outputs` | Enumerate GNOME monitor connectors and modes | TV appears with a stable identifier |
| P5.2 | `feat(tv): add relay renderer` | Render the selected tablet workspace to a host window | Relay shows the same frame as the tablet |
| P5.3 | `feat(tv): add fullscreen output mode` | Place borderless relay window on the TV | TV stays fullscreen for 30 minutes |
| P5.4 | `fix(tv): isolate relay failures` | TV close/hotplug cannot stop tablet monitor | Tablet survives TV disconnect |
| P5.5 | `test(tv): verify HDMI relay workflow` | Manual and automated output tests | Mirror, reconnect, resolution, and hotplug pass |

### Phase 6: optional browser receiver

| ID | Planned commit | Scope | Verification |
|---|---|---|---|
| P6.1 | `feat(tv-web): add local WebRTC receiver` | Local receiver page and stream endpoint | Compatible browser displays the workspace |
| P6.2 | `feat(tv-web): add one-time pairing` | QR/PIN pairing, TLS, receiver authorization | Unknown receivers are rejected |
| P6.3 | `fix(tv-web): recover browser refresh and network loss` | Keyframe recovery and session cleanup | Refresh/reconnect does not affect the tablet |

### Phase 7: packaging and release

| ID | Planned commit | Scope | Verification |
|---|---|---|---|
| P7.1 | `chore(package): add Ubuntu install/uninstall flow` | AppImage or Debian package, dependencies, uninstall | Fresh install and clean uninstall pass |
| P7.2 | `chore(android): add signed release APK workflow` | Reproducible release build and signing instructions | APK installs and version matches host |
| P7.3 | `feat(app): add start/stop and autostart controls` | Desktop launcher, tray/startup behavior | Start/stop does not leave virtual monitors behind |
| P7.4 | `feat(diagnostics): add support bundle` | Redacted logs, versions, capabilities, no secrets | Bundle contains enough data to reproduce failures |
| P7.5 | `docs(release): document daily operation and recovery` | User guide, troubleshooting, compatibility matrix | A fresh user can complete setup from the guide |

## Change ledger

Every implementation change must be recorded here during development:

| Commit | Plan ID | Files/area | User-visible result | Verification | Status |
|---|---|---|---|---|---|
| TBD | TBD | TBD | TBD | TBD | Planned |

For a small bug discovered during a phase, add a new ledger row and a focused `fix(...)` commit. Do not hide the fix inside the next feature commit.

## Commit completion checklist

Before declaring a phase complete:

1. Every planned commit has either landed or has an explicit reason for being deferred.
2. Each commit is small enough to revert without removing unrelated work.
3. Host, Android, protocol, and TV changes are separately identifiable in history.
4. Tests and manual hardware checks are recorded against commit hashes.
5. `git diff --check` is clean.
6. No passwords, pairing keys, certificates, APK signing keys, device logs with secrets, or local configuration files are committed.
7. The phase summary names known limitations and the next commit group.

## Initial Git action before code

The first real development action should be:

1. Review this plan and the two supporting plan documents.
2. Create the `feature/padbridge-mvp` branch.
3. Commit the plan as `docs(plan): define PadBridge architecture and milestones`.
4. Add the empty project layout in a separate `chore(repo): initialize PadBridge project layout` commit.
5. Do not mix the first host or Android implementation into either documentation commit.

## References

- [Tandem source and current architecture](https://github.com/saharshbaiju/tandem)
- [Tandem platform notes](https://github.com/saharshbaiju/tandem/blob/main/docs/PLATFORMS.md)
- [OnePlus Pad Go specifications](https://www.oneplus.com/uk/oneplus-pad-go/specs)
- [OnePlus Pad Go product information](https://www.oneplus.in/oneplus-pad-go)
- [Android connected-display documentation](https://developer.android.com/blog/posts/android-devices-extend-seamlessly-to-connected-displays)
- [Google Cast screen-casting guidance](https://support.google.com/chromecast/answer/6050397)
