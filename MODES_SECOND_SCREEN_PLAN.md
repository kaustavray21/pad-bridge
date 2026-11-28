# Plan: three modes, sound choice, a second screen, and a modern app

Branch: `feat/modes-second-screen` (from `feat/mirror-tablet-to-display` at `f65f58d`).
Status: **V1-V9 and V11 built 2026-11-28** (V11 moved earlier: "Open on the PC" links);
**V10 (tablet-paired mouse/keyboard, tablet as touchpad) not built yet**; device checks
partly done.

Previously: **approved 2026-11-28; in progress.** Spike results and the resulting changes are in
[exp-006](investigations/exp-006.md): the display server is scrcpy's server (v5.0.1, fetched
and checked by the host) rather than new code, and a tablet-paired mouse or keyboard reaches
the TV through the PadBridge app (S5 failed: OxygenOS blocks desktop mode for adb).

## 1. What you asked for

1. Apps opened on the tablet should show on the TV, including Netflix and Hotstar videos.
2. Besides mirroring, a mode where the TV is a **second screen of the tablet**: a separate
   Android desktop, controlled with a mouse and keyboard (the PC's, and ones paired to the
   tablet), with sound on Bluetooth speakers.
3. Choose where sound plays (TV, tablet, Bluetooth speakers) from the app.
4. A **modern app** whose home screen lets you pick what to do (extend the PC, mirror to
   the TV, or a second screen on the TV), and then the app does exactly that.

Your answers: only streaming and banking apps stayed black; mouse and keyboard from both
the PC and the tablet; the TV gets a separate Android desktop; speakers are paired
sometimes to the PC and sometimes to the tablet.

## 2. Findings that shape the plan

- **Netflix, Hotstar, Prime Video, and banking apps cannot be shown, in any mode.** They
  mark their windows secure (`FLAG_SECURE`) and play video into DRM-protected buffers.
  Android leaves both out of every capture: screen sharing, virtual displays, even
  `adb screenrecord`. This is not a PadBridge bug, and getting around it would mean
  breaking DRM, which this project will not do. Most of these apps also block capture of
  their sound. What works instead, and what the app will say when it matters:
  - the TV's own app, or the app's **Cast** button if the TV has Google TV or Chromecast;
  - the service's website in a browser on the PC, put on the TV (step V11 adds an
    "Open on the PC" shortcut for that).
- **Normal apps do show** (you confirmed): mirroring itself works.
- **Bug:** opening PadBridge from the launcher stacks a second copy of the app
  (`numActivities=2` in the task). Fixed in V1.
- **Second screen needs adb's privileges.** Android lets other apps open on a virtual
  display only if it is "trusted", which ordinary apps cannot create. The adb shell user
  can (scrcpy's `--new-display` uses this), and PadBridge's host already runs adb. So a
  small helper, the **display server**, runs on the tablet as the shell user, started by
  the host. The tablet reports `android.software.activities_on_secondary_displays`; its
  desktop-mode settings are unset today.
- **PC sound outputs today:** HDMI/DP 1-3 (one of them is the TV), the laptop speaker, the
  Bluetooth **boAt Rockerz 400** (the current default), and Pad Go speakers. Which HDMI
  output is the TV must be detected (spike S4).
- The installed scrcpy is 1.25, too old for `--new-display`; PadBridge will not depend on it.

## 3. The three modes

| Mode | The TV shows | The tablet shows | Mouse and keyboard | Sound choices |
|---|---|---|---|---|
| **Extend the PC** (today) | the PC as usual | a PC screen | tablet touch for the PC | PC sound: any PC output, or the tablet |
| **Mirror to the TV** (today) | exactly the tablet | itself | tablet touch | tablet sound: tablet, or a PC output |
| **Second screen on the TV** (new) | a separate Android desktop | itself, independently | the PC's mouse and keyboard on the TV; tablet-paired ones too (V10) | tablet sound: tablet, or a PC output |

"A PC output" means the TV's speakers over HDMI, a Bluetooth speaker paired to the PC, or
the laptop. A Bluetooth speaker paired to the **tablet** is simply "the tablet": Android
already plays there.

## 4. Architecture of the second screen

```text
Tablet                                              Ubuntu host
┌───────────────────────────────┐                   ┌──────────────────────────────────┐
│ PadBridge app (UI, connection)│──protocol 1.4────▶│ HostServer                        │
│                               │                   │   starts the display server (adb) │
│ display server (shell user)   │                   │                                   │
│  trusted VirtualDisplay       │──H.264, audio────▶│ relay ─▶ padbridge viewer on TV   │
│   + launcher, apps            │  adb forward,     │            │ mouse/keys in window │
│  MediaCodec, input injection  │◀─input events─────│◀───────────┘                      │
└───────────────────────────────┘  token-checked    └──────────────────────────────────┘
```

- **Display server:** a new Gradle module (`:display-server`), plain code with no UI,
  pushed by the host and started with
  `adb shell CLASSPATH=… app_process / local.padbridge.display.Main`. It does three things:
  - creates a trusted virtual display with system decorations, so Android's launcher and
    navigation appear on the TV;
  - encodes that display with the mirror's quality presets;
  - injects input into it.
- **Connection:** the server listens on an abstract socket that the host reaches with
  `adb forward`. Any app on the tablet could open that socket, so every start gets a
  **random token** that the host must present first.
- **Host:** reuses the mirror relay and `padbridge viewer`. The viewer also forwards mouse
  (motion, buttons, scroll) and keyboard events from its window to the server, which
  injects them as a real mouse (Android shows its pointer) and keys. Move the PC pointer
  onto the TV and you are using Android; move it off and you are back on the PC.
- **Fallback if the launcher does not appear on the TV under OxygenOS:** the app provides
  its own "TV launcher" (an app grid) that opens on the second screen.
- **Bluetooth mouse or keyboard paired to the tablet** (V10): Android sends them to a
  second display only in desktop mode (`force_desktop_mode_on_external_displays`,
  freeform windows). Spike S5 checks whether the shell user may turn that on under
  OxygenOS. If not, the app says so, and the PC's mouse and keyboard remain the way in.

## 5. Sound

- **PC sound** (all modes): the host lists PC outputs with friendly names and kinds (TV,
  Bluetooth, laptop, tablet) and sets the chosen one as the default with
  `wpctl set-default`. Choosing "tablet" picks Pad Go speakers. The list follows plugging
  and pairing.
- **Tablet sound** (mirror and second screen): the display server captures the tablet's
  playback and the host plays it on the chosen PC output with `pw-play`, in its own process
  like `pw-record`. The shell user's capture (scrcpy's method) **silences the tablet while
  sent to the TV**, which avoids double sound. Choosing "tablet" stops the capture, and
  Android plays on its own speaker or its Bluetooth speaker. Spike S3 confirms both on
  OxygenOS. Apps that block capture (most streaming apps) keep playing on the tablet.

## 6. The modern app

Built with **Jetpack Compose and Material 3**: Material You colours from the wallpaper, a
dark theme, edge to edge. These are the app's first third-party libraries (Google's
AndroidX), and they add about 3 MB.

- **Home:** three large mode cards (Extend the PC · Mirror to a display · Second screen on
  a display), each with a one-line description. Below them:
  - the display picker, as cards with each display's name and size;
  - a sound section: "PC sound plays on" and, for mirror and second screen, "Tablet sound
    plays on", as segmented buttons or a list with icons;
  - quality (Balanced, Smooth, Sharp);
  - one big **Start** button.

  A status chip shows the connection, and a "not paired" state guides pairing.
- **Running:**
  - *Extend the PC*: the PC fills the screen as today. A small handle at the screen edge
    opens a bottom sheet with switch mode, sound, PC volume, and disconnect. This replaces
    the ☰ button.
  - *Mirror* and *Second screen*: a "Now on TCL TV" page with live stats, Stop, Switch
    display, and sound. For the second screen it also has "Open an app on the TV". The
    notification keeps Stop and Disconnect.
- **Secure apps notice:** in mirror and second-screen modes, a short note that streaming
  and banking apps stay black, with what to do instead (§2).
- The app opens as a single instance (V1), so the launcher icon returns to the running
  mode.

## 7. Protocol 1.4 (additive)

| Message | Direction | Purpose |
|---|---|---|
| `audio_outputs` | host → client | PC outputs: `id`, `name`, `kind` (`hdmi`, `bluetooth`, `builtin`, `tablet`), `default`; resent on change |
| `audio_output` | client → host | make `id` the PC's default output |
| `second_screen_start` | client → host | `display` (PC monitor), `quality` |
| `second_screen_state` | host → client | `starting` / `showing` / `failed` / `stopped`, `detail` |
| `second_screen_stop` | either | end it |
| `tablet_audio` | client → host | `output`: `tablet` or a PC output `id` |

New capabilities: `audio.outputs`, `display.second_screen`, `audio.tablet_capture`. The
display server's own socket protocol (H.264 chunks as in §7.1, PCM as in §7.3, input
events as JSON) is documented in the same file.

## 8. Steps

Spikes first: no product code, results in `investigations/exp-006.md`. Each decides a
design point before anything depends on it.

| Spike | Question | If it fails |
|---|---|---|
| S1 | Can the shell user on OxygenOS 14 create a trusted virtual display that shows the launcher, and launch an app there? | App's own TV launcher; if no trusted display at all, second screen is dropped and you are told why |
| S2 | Does mouse injection into that display work, with a visible pointer? | Touch-style injection (no hover) |
| S3 | Shell-user playback capture: works, and silences the tablet? App-side capture as a fallback? | App-side capture (sound on both devices) |
| S4 | Which PipeWire HDMI sink is the TV (ELD monitor name, port availability)? | Name HDMI outputs by number |
| S5 | May the shell user turn on desktop mode for tablet-paired mouse and keyboard? | V10 dropped; app explains |

Then one commit each, with tests before each:

| Step | Commit |
|---|---|
| V1 | `fix(android): open as a single instance` |
| V2 | `feat(protocol): add sound outputs and the second screen (1.4)` |
| V3 | `feat(audio): list and choose the PC's sound output` |
| V4 | `feat(android): modern home screen with the three modes` (Compose, Material 3; extend and mirror wired; PC sound picker) |
| V5 | `feat(display-server): trusted second display with encoder and input` |
| V6 | `feat(mirror): run the display server and show the second screen` |
| V7 | `feat(viewer): send the PC's mouse and keyboard to the second screen` |
| V8 | `feat(android): second screen mode` |
| V9 | `feat(audio): play tablet sound on a PC output` |
| V10 | `feat(display-server): tablet-paired mouse and keyboard in desktop mode` (only if S5 passes) |
| V11 | `feat(android): explain secure apps and open services on the PC` |
| V12 | `test: verify the three modes on the device` + `docs: …` |

V1-V4 are useful on their own (new UI, PC sound choice) and come first.

## 9. Device checks (V12)

- From the home screen: each mode starts, does what its card says, and returns to Home
  when stopped.
- Second screen: launcher on the TV; open Chrome and YouTube there while the tablet runs
  another app; PC mouse and keyboard work on the TV; typing in Chrome works.
- PC sound: switch between TV, boAt Rockerz, laptop, and tablet while music plays.
- Tablet sound on TV: YouTube on the second screen plays on the TV and not on the tablet;
  "tablet" brings it back.
- Netflix on the second screen: black and silent on the TV, with the in-app note shown.
- Unplug HDMI, unplug USB, rotate: each mode ends or adapts cleanly.

## 10. Risks

| Risk | Mitigation |
|---|---|
| OxygenOS blocks shell features (it already blocks `settings put system`) | Spikes S1, S3, S5 before building; fallbacks listed |
| Hidden Android APIs used by the display server change between versions | Same approach as scrcpy; pinned to Android 14 behaviour, checked at start with a clear error |
| Abstract socket reachable by other tablet apps | Per-start random token; server exits when the host disconnects |
| Compose adds build time and APK size | Accepted for a modern UI; release build shrinking in Phase 7 |
| Keyboard layouts (PC keys to Android keys) | Map by key symbol, send text through key character maps; test English and Bengali/Hindi input separately |
