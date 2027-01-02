# Plan: a polished interface, nearby devices, and automatic connection

Status (2027-01-01): **in progress.** Built: A1-A6, B1-B3, C1-C5. Checked on one Wi-Fi network:
finding the tablet, pairing from the PC with the code, and disconnecting and connecting from the
PC. Checked over USB with the new pages: Extend, Mirror, and Second screen.
Late frames on the Pad Go, 12 page or mode changes: 16-21 before the transitions, 22-26 with them.
Opening a page costs most of that. Without debug mode it was 15-16, and precompiled the slowest
frames fell from about 130 to under 50 ms.
C5: the app is 5 MB instead of 57, with the same id and signing key as the debug build, so it
installs over it and keeps the pairing (checked on the Pad Go, with all three modes over USB).
Late frames now: 18-19, the slowest 1% at 46-48 ms instead of 121-150. So opening a page still
costs about one late frame; the goal of none is not met.

## 1. Goal

1. Both apps look professional and move smoothly.
2. Both apps list the PadBridge devices on the same network, with a proper search view.
3. Devices that were paired once connect by themselves from then on.

## 2. Today, and what is missing

| Area | Today | Missing |
|---|---|---|
| Tablet finds PCs | Yes, but only on the "Connect wirelessly" page | A list on Home, with known PCs first |
| PC finds tablets | **No.** The app never announces itself | Announcing in the app, searching in the PC window |
| Tablet remembers | **One PC.** Pairing another replaces it | A list of PCs |
| PC remembers | Only secret keys: no name, no last-seen time | Name, model, last seen |
| Automatic connection | To the one paired PC, while the app runs | Choosing among several PCs, and an off switch per PC |
| Android look | Material 3, but plain; pages change without movement | §5 |
| Linux look | One settings page with technical rows ("pid 329224") | §6 |
| Smoothness | Only the **debug** build is installed; Compose runs clearly slower in it | An optimised build |

## 3. Which devices are listed

**Only devices running PadBridge**, not every phone, TV, or printer on the Wi-Fi. Nothing
can be done with the others, and Android does not let apps read the network's device list.

| State | Meaning | Action |
|---|---|---|
| Connected | In use now, with route (USB / Wi-Fi) and delay | Disconnect |
| Available | Paired and seen on the network | Connect |
| New | Seen, never paired | Pair |
| Offline | Paired, not seen; shows "last seen" | Forget |

A tablet is visible only while its app is running. That is an Android limit.

## 4. How it works

- **The app announces itself** as `_padbridge-app._tcp` with a name (the model, editable)
  and a random ID. It opens no port: the tablet always makes the connection, as today.
- **The PC window searches** through Avahi, for 30 seconds after Search is clicked ([ONE_PC_PLAN.md](ONE_PC_PLAN.md) §4).
- **Pairing can start on either side.** From the PC: click Pair next to a tablet; the PC opens
  its 2-minute pairing window and announces a short-lived `_padbridge-ask._tcp` service with that
  tablet's ID (Android reports new services reliably, but not changes to known ones); the tablet
  then asks "Pair with *desk*?". The 6-digit code and all security checks stay as they are.
- **Automatic connection**, only to the one PC chosen on the tablet: USB first, then Wi-Fi. If it
  is away the tablet waits for it ([ONE_PC_PLAN.md](ONE_PC_PLAN.md) §3, which replaced the
  "Connect automatically" switches). "Disconnect" stops it until you connect again or reopen the app.
- **Protocol 1.8.** The PC's first message gains its ID, so that a tablet with several PCs
  picks the right key at once. Older versions keep working.
- **Existing pairings are kept** on both sides; nobody has to pair again.

## 5. Android

```text
Home                                               Devices
┌───────────────────────────────────────────┐     ┌───────────────────────────────────────┐
│ PadBridge                    ● desk  ⌄   │     │ ← Devices                    ⟳ Searching │
│                                           │     │ Your PCs                              │
│ ┌────────────┐┌────────────┐┌────────────┐│     │ ┌───────────────────────────────────┐ │
│ │  Extend    ││  Mirror    ││  Second    ││     │ │ ▣ desk      Connected · Wi-Fi 9 ms│ │
│ │            ││            ││  screen    ││     │ │ ▣ laptop    Last seen yesterday   │ │
│ └────────────┘└────────────┘└────────────┘│     │ └───────────────────────────────────┘ │
│  Sound: Tablet ▾           [ Show the PC ]│     │ Nearby                                │
│                                           │     │ │ ▣ office-pc               [ Pair ]│ │
└───────────────────────────────────────────┘     │ Not listed? Enter an address          │
                                                  └───────────────────────────────────────┘
```

- **One look:** shared spacing, type sizes, corners, and colours, light and dark. The video
  page stays black.
- **Theme setting:** System, Light, or Dark. The default is System, and the choice is
  remembered. The video page is black in all three.
- **Side panel** for moving around: Home, Devices, Settings (theme, device name), and
  Disconnect, which is there only while connected. Always visible on tablets, a drawer that
  slides in on phones, and hidden over the video page.
- **Connection button** at the top shows the PC and its state, and opens Devices. It replaces
  "Connect wirelessly" and "Disconnect".
- **Movement:** 200-300 ms transitions between pages, list items that fade and slide in,
  state colours that blend. Off when Android's "Remove animations" is on.
- **Every state designed:** searching, nothing found (with what to check), no Wi-Fi, connecting,
  wrong code, connection lost.
- **Fits phones** from 360 dp wide, so step F3 of WIRELESS_PLAN.md is done here.

## 6. Linux

```text
┌──────────────┬────────────────────────────────────────────┐
│ PadBridge    │ Devices                          ⟳ Searching │
│              │ Your devices                               │
│ ▸ Devices    │  ▭ OnePlus Pad Go   Connected · Wi-Fi · 9 ms │
│   Display    │  ▭ Pixel 8          Last seen yesterday    ⋮ │
│   Sound      │ Nearby                                     │
│   Settings   │  ▭ Galaxy Tab S9                    [ Pair ] │
│   Diagnostics│                                            │
│              │ Nothing here? Open PadBridge on the tablet.  │
└──────────────┴────────────────────────────────────────────┘
```

- GTK 4 and libadwaita 1.8, as installed: a sidebar that folds on small windows, following
  GNOME's light/dark and accent colours.
- **Devices** opens first. **Display** shows picture size, frame rate, and quality in plain
  words. **Settings** has start at login, wireless, and the PC's name. **Diagnostics** keeps
  today's technical rows and the logs.
- Pairing is a dialog with a large code. A slow or missing host never freezes the window.

## 7. Steps and commits

One commit per row, with its tests, after `make check`.

| Step | Commit | Done when |
|---|---|---|
| P0 | `docs(plan): plan the interface and nearby devices` | You approve this file |
| **A. Devices** | | |
| A1 | `feat(host): remember device names and when they were last seen` | Old key file still loads; no key is ever shown or logged |
| A2 | `feat(protocol): name the host in the challenge (1.8)` | Spec, schemas, examples; a 1.7 app still connects |
| A3 | `feat(android): remember several PCs` | Today's pairing is moved over; pairing a second PC keeps the first |
| A4 | `feat(android): connect to known PCs automatically` | §4 order unit-tested; switches PC only when the current one is gone |
| A5 | `feat(android): announce the app on the network` | Seen with `avahi-browse`; gone when the app closes |
| A6 | `feat(host): find devices and start pairing from the PC` | A new tablet pairs starting from either side; another tablet is not asked |
| **B. Linux app** | | |
| B1 | `refactor(gui): split the window into pages` | Nothing lost; pure logic unit-tested |
| B2 | `feat(gui): devices page with search` | All four states of §3 and every action work |
| B3 | `feat(gui): display, sound, settings, and diagnostics pages` | Usable by keyboard, at 360 px wide, in light and dark |
| **C. Android app** | | |
| C1 | `feat(android): shared design and theme setting` | Home, controls, and TV launcher use it; System, Light, and Dark work and are remembered; the video page stays black |
| C2 | `feat(android): devices page, connection button, and side panel` | All states of §3 and §5; the panel is fixed on tablets, a drawer on phones, and absent over the video |
| C3 | `feat(android): new home and controls` | Works at 360 dp, landscape, and with large text |
| C4 | `feat(android): page transitions` | No dropped frames in normal use on the Pad Go |
| C5 | `build(android): optimised build` | Same features as debug; keeps the current pairing or says it will not |
| **D. Finish** | | |
| D1 | `docs: show the new interface` | Screenshots of both apps |

Order: A → B → C → D. After A and B2 you can already search and connect from the PC. I will
show you screenshots after B2 and C2, before the rest follows that style.

## 8. Risks

| Risk | Answer |
|---|---|
| Guest or office Wi-Fi blocks discovery | Last address and typed address keep working, and the page says so |
| The app's announcement is readable by anyone on the network | Name and random ID only; never the key, the serial, or the certificate |
| Someone on the network sends pairing requests | The tablet asks only while the app is open, and nothing pairs without matching codes on both screens |
| Android stops the app in the background | Its connection service keeps running while connected; otherwise it connects when opened |
| A new build is signed differently, so Android removes the old app and its pairing | C5 uses the same signing key as today's build |

## 9. Decisions, with the default I will use

| # | Question | Default |
|---|---|---|
| D-1 | List only PadBridge devices? | Yes (§3) |
| D-2 | Automatic connection when the app is closed? | No: it connects when the app opens, and only to the chosen PC ([ONE_PC_PLAN.md](ONE_PC_PLAN.md)). Always-on would cost battery and show a permanent notification |
| D-3 | Colours | The tablet's wallpaper colours and GNOME's accent. The alternative is one fixed PadBridge colour on both |
| D-4 | Light mode on the tablet? | Yes: a setting with System (default), Light, and Dark. Today it is always dark |
| D-5 | Second screen without a cable (E1) | After this plan |
| D-6 | How to move between pages on the tablet | A side panel (§5): fixed from 840 dp wide, a drawer below that |
