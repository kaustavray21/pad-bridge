# Plan: wireless PadBridge, on any Android device, with controls that hide themselves

Branch: `feat/wireless` (from `main` at `63a9daa`, protocol 1.6).
Status (2026-12-31): **groups A, B, and C are done.** On the Pad Go: paired by code, extended
the PC with the cable unplugged, reconnected 1 s after a host restart and 3 s after Wi-Fi
came back, and moved to USB when it became available. The 2.4 GHz link carried 47.6 Mbit/s
with no wait over 100 ms (8 s test; the video target is 16).
**To watch:** once, with the C4 build and the cable out, the app did not reconnect after a
host restart. The cause was not found; the C5 build did not repeat it, but was only tried
with the cable in and its USB route removed.
Mirroring over Wi-Fi works (24 s, no dropped frames, with a 6 s dip under 5 fps).
Not yet tried: long sessions.
**Q1, Q2, and D1 are done** (`investigations/exp-007.md`). In real use without the cable, 5 GHz
is smooth; the home 2.4 GHz network freezes now and then, which the app cannot fix.
**E1 is done:** the second screen runs without the cable. The tablet already trusted the PC from
USB debugging, so no code was needed. A device that never had the cable is told to connect it
once; pairing with Android's own code is not built.
On the Pad Go over 2.4 GHz, with constant scrolling: up to 60 fps, but pauses, a round trip of up
to 0.3-0.4 s, and dropped frames, in Balanced as in Smooth. So D2 should cover the second screen too.
**E2 is done:** while Wireless debugging is off, the start button opens Android's setting for it.
A cable plugged in during a second screen waits until that ends (unit test only).
Next: D2, D3, then F, G.
Baseline on `main`: lint, 384 host tests,
11 smoke tests, and the Android unit tests pass.

## 1. Goal

1. The stats line in the bottom corner shows when the screen connects, then hides itself.
2. The controls button hides too, leaving a thin line at the edge to pull it back out.
3. No cable, including for first-time pairing.
4. Any Android device from Android 8.0 up, not only the OnePlus Pad Go.

USB keeps working and is preferred when plugged in: it is faster and steadier than Wi-Fi.

## 2. Where Blood fits

**Decision: use Blood for a link-measuring tool, not for the app, the encryption, or the
connection.** The product must build and run without it.

Checked on this PC with Blood 0.0.28:

| Check | Result |
|---|---|
| Runs here | Yes, but only with `BLOOD_CC` set to the Android NDK's clang; no system clang is installed |
| Builds for Android | Yes: a 90 KB arm64 program. Not yet run on the tablet |
| Android versions and CPUs | arm64 with Android 9+ only, so no 32-bit devices and no Android 8 |
| Encryption | Its own docs call its TLS "pre-alpha and unaudited. Do not use it in production" |
| Stability | "No backward compatibility before 1.0": any update may break our code |
| Android features | Screen, video decoder, and network discovery are Java APIs; Blood would need JNI glue for each |

The app is already Kotlin and the host Python. Rewriting either in Blood would lose devices
(goal 4) and weaken security (goal 3), and would not make Wi-Fi faster.

`tools/linkprobe/` suits it well: a small program with a PC side and a tablet side (pushed
over adb during development) that sends video-shaped bursts and reports throughput, delay,
and gaps. Its numbers decide the bitrate limits (Q1) and whether TCP is good enough (§9).
If Blood gets in the way, `iperf3` replaces it and nothing else changes.

## 3. What has to change

| Today | Problem without a cable |
|---|---|
| Host listens on `127.0.0.1` only; the app connects to `127.0.0.1` | Not reachable over Wi-Fi |
| Traffic is authenticated but **not encrypted** | Screen, sound, and typing would be readable on the network |
| `padbridge pair` sends the key over adb | Needs USB |
| The virtual monitor exists only while adb sees a tablet (`app.py`) | It would never start |
| Fixed 16 Mbit/s video | A weak link stalls instead of getting softer |
| Second screen and tablet sound run through adb | Need adb over Wi-Fi (§6) |
| `minSdk 31`; monitor fixed at 1792x1280 for the Pad Go | Android 8-11 excluded; phones get large black bars |

## 4. Design

```text
Tablet                                                   Ubuntu host
┌───────────────────────────┐   1. mDNS: who is there?   ┌───────────────────────────┐
│ PadBridge app             │◀───────────────────────────│ Avahi: _padbridge._tcp    │
│  USB:   127.0.0.1:27200   │──adb reverse, as today────▶│ 127.0.0.1:27200 plain     │
│  Wi-Fi: PC address:27201  │──2. TLS, pinned cert──────▶│ LAN address:27201 TLS     │
└───────────────────────────┘   3. same protocol inside  └───────────────────────────┘
```

- **Same protocol, wrapped in TLS.** Framing, handshake, and messages stay as they are.
- **Two listeners.** The plain one stays on loopback. The new one is TLS only, off until
  wireless is turned on, and bound to the chosen Wi-Fi/Ethernet interface, never to
  Tailscale or ZeroTier (both exist on this PC) unless chosen.
- **Host identity.** A self-signed certificate made once with `python3-cryptography`
  (already installed). The app pins its fingerprint while pairing.
- **Finding the PC.** Avahi on the PC, `NsdManager` on Android. If the router blocks
  discovery, the app tries the last address, then lets you type one.
- **Presence.** "A tablet is here" becomes "adb sees one **or** a session is active", so
  the monitor follows a wireless session. The existing 10 s grace covers short dropouts.
- **Choosing the route.** Try loopback first (it fails at once without USB), then Wi-Fi.
  A new connection with the same key already replaces the old one.

### Pairing without a cable

1. Click **Pair a device** on the PC. Pairing is open for 2 minutes only.
2. Choose the PC in the app. Both screens show the same 6-digit code.
3. Confirm on both. The PC sends the key inside that TLS connection, and the app saves the
   key and the certificate fingerprint.

The code is computed from the certificate and random values from both sides, with one side
committing to its value first. A device in the middle therefore gets one 1-in-a-million
guess per attempt. It needs no camera, so it works on every device, unlike a QR code.

## 5. Controls that hide

- **Stats line** ("PadBridge · rtt · fps …", bottom right): visible for 4 s after the first
  picture of each connection, then fades out. A "Show connection details" switch in the
  controls sheet keeps it on. Connection problems still show in full.
- **Controls button** (bottom left): visible for 4 s, then slides away to a thin line at the
  left edge. Tap or drag the line to bring it back; it hides again after 4 s unless the
  sheet is open.
- The line is about 4 dp wide with a 24 dp touch area, excluded from Android's Back swipe.
  With a screen reader on, the button stays.

## 6. What wireless can and cannot do

| Feature | Over Wi-Fi |
|---|---|
| Extend the PC, touch, PC sound, volume | Yes, on every supported device |
| Mirror the tablet to a PC display | Yes, on every supported device |
| Second screen; tablet sound on the PC | Only with Android's **Wireless debugging** (Android 11+), set up once in Developer options. Android 8-10 need USB |

The last row is an Android limit: only the adb shell may create a second display that runs
other apps, or capture sound while silencing the tablet. Android may switch Wireless
debugging off after a restart or network change; the app will then say what to turn on.

## 7. Steps and commits

One commit per row, with its tests, after `make check`. Each group leaves the app working.
Push after each group; one pull request to `main` at the end.

### Measure first (no product code; results in `investigations/exp-007.md`)

| Step | Commit | Done when |
|---|---|---|
| W0 | `docs(plan): plan wireless, any-device support, and hiding controls` | This file |
| Q1 | `feat(tools): add a Wi-Fi link probe in Blood` | It reports throughput, delay, and gaps between PC and tablet |
| Q2 | `docs: record the wireless spikes` | Today's app has run over adb Wi-Fi (no code needed), and the probe has run on 2.4 and 5 GHz |

### A. Hiding controls (independent; useful at once)

| Step | Commit | Done when |
|---|---|---|
| A1 | `feat(android): hide the stats line after connecting` | It hides after 4 s and returns on the next connection; timer unit-tested |
| A2 | `feat(android): collapse the controls into an edge line` | Tap and drag both open it; touches elsewhere still reach the PC |

### B. Host

| Step | Commit | Done when |
|---|---|---|
| B1 | `feat(protocol): add TLS transport and code pairing (1.7)` | Spec, schemas, examples, and shared test vectors for the code |
| B2 | `feat(host): create a TLS identity` | Certificate is stable across restarts, key file is 0600 |
| B3 | `feat(transport): listen on the LAN over TLS` | Plain connections refused; loopback unchanged; failed logins limited **per address**, so another device cannot lock yours out |
| B4 | `feat(host): run the monitor for a wireless session` | Starts and stops with a session when adb is absent |
| B5 | `feat(host): announce PadBridge with Avahi` | Visible only on the chosen interface, only while wireless is on |
| B6 | `feat(pairing): pair with a matching code` | Wrong, late, repeated, and altered attempts all fail in tests |
| B7 | `feat(gui): wireless switch and Pair a device` | Works from the window and as `padbridge pair --wireless` |

### C. Android

| Step | Commit | Done when |
|---|---|---|
| C1 | `refactor(android): read the socket on its own thread` | No behaviour change. Today's loop uses 50 ms read timeouts, which are risky in the middle of a TLS record |
| C2 | `feat(android): connect over TLS with a pinned certificate` | Wrong certificate refused; USB still preferred |
| C3 | `feat(android): find PCs on the network` | Discovery, last address, and typed address all work |
| C4 | `feat(android): pair with a matching code` | A fresh install pairs with no cable |
| C5 | `feat(android): recover from Wi-Fi changes` | Reconnects when Wi-Fi returns, retries less often while the PC is away, holds a low-latency Wi-Fi lock only while streaming |

**After C5 the main goal works: extend and mirror with no cable.**

### D. Quality on Wi-Fi

| Step | Commit | Done when |
|---|---|---|
| D1 | `feat(capture): adapt the bitrate to the link` | Drops under delay, recovers slowly. All three encoders accept live changes (checked). Small send buffer, so old frames do not pile up |
| D2 | `feat(android): adapt the mirror bitrate` | Same for tablet → PC |
| D3 | `feat(android): size the audio buffer for Wi-Fi` | No dropouts in 10 minutes of music |

### E. Second screen and tablet sound without a cable

| Step | Commit | Done when |
|---|---|---|
| E1 | `feat(adb): use Wireless debugging` | Pairs once and reconnects by itself; one tablet on both USB and Wi-Fi counts as one; a different device is never used |
| E2 | `feat(android): explain Wireless debugging when needed` | Those modes show what to turn on instead of failing |

### F. Any Android device

| Step | Commit | Done when |
|---|---|---|
| F1 | `feat(android): support Android 8.0 and later` | `minSdk 26`; newer calls guarded (service types, system bars, notification settings and permission, decoder low latency); Android lint added to `make check` |
| F2 | `feat(display): match the monitor to the device` | Size follows the screen's shape and the decoder's limits, keeping widths a multiple of 128 for the Intel encoder |
| F3 | `feat(android): fit phones and small screens` | Every page usable at 360 dp wide; "Pad Go" wording replaced by the device's name |
| F4 | `test: verify the device matrix` | §8 recorded in `investigations/exp-008.md` |

### G. Finish

| Step | Commit |
|---|---|
| G1 | `docs: describe wireless setup and supported devices` |

Order: A → B → C → Q → D → F → E → G. E comes late because it helps the fewest devices.

## 8. Checks on real devices

- **Devices:** the Pad Go (Android 14), one phone, and emulators for Android 8, 10, and the
  newest. Emulator images are not installed yet. Emulators cannot judge Wi-Fi or speed.
- **No cable:** fresh install, pair, extend, and mirror without USB.
- **Dropouts:** Wi-Fi off and on, PC sleep, router restart, moving to another room, plugging
  USB in and out while streaming.
- **Security:** a packet capture shows no readable content; an unpaired device and a
  changed certificate are both refused.
- **Targets**, to confirm after Q2: 30 fps on 5 GHz, added delay under 30 ms typical, and a
  30-minute run without a disconnect.

## 9. Risks

| Risk | Answer |
|---|---|
| **2.4 GHz Wi-Fi.** This PC is on 2.4 GHz (channel 4), and its last scan listed only 2.4 GHz networks | Use 5 GHz if the router has it. The PC's Wi-Fi card supports it, so a PC hotspot is another option to try in Q2 |
| TCP stalls when Wi-Fi loses packets | D1 first. Only if Q2 or D1 still shows stalls over 100 ms, plan UDP video as a separate protocol change |
| The firewall (`ufw`) is active here | You add one rule for port 27201 from the local network; the app names the exact command |
| Guest or office Wi-Fi isolates devices | Cannot be fixed in the app: hotspot or USB |
| Opening a port on the network | Off by default, TLS only, pinned certificate, pairing only while its window is open |
| Android 17 adds a local-network permission for apps that target it | The app targets 35 today; handle it when raising the target |

## 10. Decisions, with the default I will use

| # | Question | Default |
|---|---|---|
| D-1 | Which "frame option" should hide? | The stats line with fps and frame count, bottom right |
| D-2 | Oldest Android version | 8.0. Going lower means replacing several basics for very few devices |
| D-3 | Keep USB? | Yes, preferred when plugged in |
| D-4 | Blood's role | Link probe only (§2) |
