# Plan: PadBridge for Windows

Status (2027-01-01): **W1-W9 work on one Windows 11 laptop (AMD + RTX 3050) with the Pad Go; W10
is an app folder that installs itself for one user, not yet one setup file.** Branch:
`feat/windows`. What differs between the systems is in `host/src/padbridge/platform.py`, and the
Windows parts are in `host/src/padbridge/windows/`; `backends.py` picks them. Setup is described
in `host/README.md`. §10 lists what is not tested.

## 1. Goal

The tablet works with a Windows laptop as it does with the Linux one: Extend with touch, PC
sound, Mirror, and Second screen, over USB or Wi-Fi, with the same pairing. One code base: Linux
keeps working, and the Android app and the protocol stay as they are. The app already keeps
several PCs, so the tablet can be paired with both laptops.

Target: Windows 11, and Windows 10 from version 2004; 64-bit Intel or AMD; Python 3.13.

## 2. What can be reused

| Part | On Windows |
|---|---|
| Protocol, handshake, pairing, framing, server, bitrate control, known devices | As it is |
| adb, scrcpy (Second screen), its mouse and keyboard mapping | As it is, with adb for Windows |
| Encoder and decoder pipelines (GStreamer) | Same design, other elements |
| Display texts and setting choices of the window | As they are |
| Virtual monitor, capture, touch, sound, search, autostart, the window itself | **New** |

## 3. How each Linux part is replaced

| Linux today | Windows | See |
|---|---|---|
| Mutter virtual monitor | [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver): MIT, signed, controlled over a named pipe. Installing needs administrator rights once | S2 |
| PipeWire capture | `d3d11screencapturesrc`, picked by monitor handle, not by index | S3 |
| VA-API encoder | First that works: `nvh264enc`, `qsvh264enc`, `amfh264enc`, `mfh264enc`, `openh264enc` | S3 |
| Mutter touch | `InjectTouchInput`, in coordinates of the whole desktop | S4 |
| PipeWire sink for PC sound | `wasapi2src loopback=true`. The laptop must go quiet meanwhile | S5 |
| `wpctl` volume and outputs | Windows Core Audio through `pycaw` | |
| Avahi | `zeroconf` (Python) | |
| GTK window and mirror viewer | Qt (`PySide6`), with the same pages; viewer with a Direct3D video sink | §9 |
| systemd user service | Starts at login in the user's session. Not a Windows service: those cannot capture the desktop | |
| Control socket (`AF_UNIX`), `fcntl` lock | Loopback port with a random token in a user-only file; `msvcrt` lock | |
| `~/.local/state`, `~/.config`, mode 0600 | `%LOCALAPPDATA%\PadBridge`, readable only by the user | |
| `xdg-open`, signal handlers | `os.startfile`, Ctrl-C handling (asyncio has no signal handlers on Windows) | |

GStreamer comes from PyPI (`gstreamer-bundle`, `gstreamer-python`; a Windows wheel exists for
Python 3.13).

## 4. The risky parts, tried on the Windows laptop

| Step | Question | Result |
|---|---|---|
| S1 | Do GStreamer's Python packages and a hardware encoder run? | **Yes.** AMD, NVIDIA, Media Foundation, x264, and OpenH264 are found; AMD is chosen |
| S2 | Can the driver add and remove a 1792x1280 monitor on demand, without administrator rights each time? | **Yes**, 10 times in a row in 0.1-0.6 s, and the laptop display stayed in place. The driver keeps one monitor installed; PadBridge adds it to the desktop and takes it out. Windows may show it as a duplicate at first, so PadBridge ends that before it extends |
| S3 | Is capture of that monitor steady? | **Yes.** 5 minutes over Wi-Fi with a moving picture: 29.8 fps on average, 2 of 60 samples at 24-26, no disconnect. An idle desktop also stays at 30. Not tried after the lock screen |
| S4 | Does touch arrive in the right place, with two fingers and display scaling? | **Yes**, within 1 px at 100% and 150%; tap, drag, and two fingers. Done with `InjectTouchInput` |
| S5 | Can the PC's sound go to the tablet while the laptop is silent? | **Nearly.** Muted output gives no sound to capture, so the laptop is turned down to -40 dB and the captured sound is raised again. Very quiet sounds lose some detail |

If S2 fails: try another driver, and only then think about writing one (it would need its own
Microsoft signing). Without a virtual monitor, Mirror and Second screen are still possible.

## 5. Steps and commits

One commit per row with tests, after all checks pass. W1 is done on Linux, the rest on Windows.

| Step | Commit | Done when |
|---|---|---|
| W1 | `refactor(host): put Linux behind a platform layer` | No behaviour change on Linux; GitHub runs the shared tests on Linux **and Windows**; git ignores keystores |
| W2 | `feat(windows): run the host` | Pairs and connects over USB, shows a test picture on the tablet, stops cleanly |
| W3 | `feat(windows): extend the desktop` | The tablet is another monitor; it goes when the tablet leaves; windows return to where they were |
| W4 | `feat(windows): touch` | S4's results in real use |
| W5 | `feat(windows): connect over Wi-Fi` | Found, paired by code, reconnects by itself. Firewall opened for private networks only |
| W6 | `feat(windows): PC sound and volume` | S5's result in real use |
| W7 | `feat(windows): mirror the tablet` | Full screen on a chosen display, 0 dropped frames over USB for 1 minute |
| W8 | `feat(windows): second screen and tablet sound` | As on Linux, with mouse and keyboard |
| W9 | `feat(windows): window, tray icon, start at login` | All pages of the Linux window |
| W10 | `build(windows): installer` | Installs on a clean PC, driver included, and uninstalls without leftovers |

**First useful version: W4**, Extend with touch over USB.

## 6. Limits to expect

- The Windows lock screen and administrator prompts cannot be shown or touched.
- Touch will probably not work in programs run as administrator, unless PadBridge is too.
- Netflix and similar stay black in Mirror, as on Linux.
- Without a paid certificate, Windows warns when the installer starts (SmartScreen).

## 7. Risks

| Risk | Answer |
|---|---|
| The driver changes or disappears | Pin one version with its checksum; keep it behind the platform layer |
| Two GPUs: the picture is made on one and encoded on the other | S3 on the real laptop; choose the driver's GPU to match |
| Linux breaks while Windows is added | W1 first, and both are tested on every push |
| A tablet needs a USB driver for adb | Use Google's or the maker's driver; Wi-Fi needs none for Extend and Mirror |

## 8. Setting up the Windows laptop

Python 3.13, Git, adb (Android platform-tools), and the repository on branch `feat/windows`. Android Studio
and the signing key are needed only to build the app there, not for the PC program. The tablet
asks once to allow USB debugging from the new PC, and is paired with it separately.

## 9. Decisions, with the default I will use

1. **Window toolkit:** Qt. GTK on Windows is hard to install and looks foreign there.
2. **Driver:** installed by PadBridge's installer after asking, and removed with it.
3. **Windows 10:** supported if nothing in S1-S5 needs Windows 11.

## 10. Not done or not tested

- Lock screen, and programs run as administrator, with the touch of a PadBridge that is not
  (the test session was an administrator's).
- A real second display: the viewer was tested on the virtual monitor and the laptop's own.
- A second computer, Windows 10, and Intel graphics.
- One setup file for a clean PC (W10).
- Linux after the merge: GitHub's tests have to pass, and the host has to run once on the Ubuntu PC.
- Second screen over Wi-Fi alone, which needs the tablet's Wireless debugging.
- The window's questions about Wireless and the firewall, clicked through by a person.
- Mirror with fast content over Wi-Fi: 4.9 pictures a second were measured while the tablet
  showed a page that hardly moved, so the real rate is unknown (A2).

## 11. Next: from a working app to a finished one

In this order: first what gets in the way every day, then what other PCs need. One commit per
row, with tests.

| Step | What | Done when |
|---|---|---|
| A1 | **Wi-Fi that connects by itself.** The window says why a tablet is not connected: Wireless off, firewall closed, or no answer. Connecting is tried again after sleep and a change of network | 10 of 10 reconnects after a restart, sleep, and a network change, with no other PC on; each of the three causes shows its own text |
| A2 | **Mirror over Wi-Fi.** Measure USB against Wi-Fi with a video that really moves, then fix what is slow | The rate is known for both; over Wi-Fi at least 30 pictures a second at 1080p, or the limit is explained in the window |
| A3 | **Sound.** Listen to music and speech on the tablet for 10 minutes; offer "keep the PC audible" for those who want no levelling | No jumps or noise by ear; the PC's volume always returns, also after a crash |
| A4 | **First start.** A short guide: cable or Wi-Fi, pair, install the monitor driver, try it | A person who never saw PadBridge gets a picture without help |
| A5 | **One setup file** (W10). Inno Setup around today's app folder, for one user; the driver stays a separate question, as it alone needs an administrator | Installs, updates, and uninstalls on a clean Windows 11 without leftovers; the folder is smaller than today's 478 MB |
| A6 | **Real-world tests.** A TV or second monitor, lock screen, sleep, administrator programs, Intel graphics, Windows 10 | Each has a result in §10 or a fix |
| A7 | **Releases.** GitHub builds the setup file and the Android app for each version; the window says when a newer one exists | A tag gives both files; needs the Android signing key as a GitHub secret |

**Two PCs (A1).** Decided on 2027-01-01: the tablet stays with the PC chosen on the tablet, and
never moves by itself. The change is in the Android app and the shared host code, planned in
`ONE_PC_PLAN.md` on the branch `feat/one-pc`.

**Decisions for the owner**

1. A paid signing certificate, so that Windows does not warn at setup. Default: no.
2. Windows 10: default is to test it in A6 and support it only if nothing has to change.

## 12. Search only when asked, and a modern window

Status (2027-01-01): **M1-M8 are built and installed on the laptop. The checks with the tablet and
both PCs are not done**: the tablet was not connected to this laptop.

This comes before A2-A7. The Ubuntu session works on `feat/one-pc` (Android app, shared host code,
Ubuntu window); this branch changes only `host/src/padbridge/windows/` and its tests, and merges
`feat/one-pc`. So neither session edits the other's files.

### Search

Today `DevicesPage.showEvent` starts the search whenever the page is visible, and it is the first
page, so it searches as long as the window is open.

- **Search** button beside "Nearby", with the shared `Search` from `feat/one-pc` (its step O5): 30 s,
  then it stops and says "Search again". The results stay until the page is left. Hiding,
  minimising, or closing the window ends the search; connecting and pairing too.
- The spinner is shown only while it searches.
- Paired devices have Connect without a search. If the tablet uses another PC, the window says that
  the question is on the tablet.

### Look

What makes today's window look plain: flat grey areas with outlines everywhere, small text, a
title bar that does not belong to the page, a scroll bar that is always there, the same status
card on two pages, and nothing that moves.

| Step | Commit | Done when |
|---|---|---|
| M1 | `feat(windows): a window that looks like Windows 11` | Mica behind the side bar and title bar, dark title bar in dark mode, rounded corners; the same plain colours as now where Windows has no Mica or transparency is off |
| M2 | `feat(windows): colours, type, and spacing` | One scale for text (28/20/14/12) and for spacing (4, 8, 12, 16, 24); Windows' own accent colour with enough contrast in both modes (4.5:1 for text); cards set apart by tone, not by outlines |
| M3 | `feat(windows): new navigation` | An accent bar that slides to the open page, filled icon for the open page, connection status with the device's name at the bottom |
| M4 | `feat(windows): a Devices page worth opening` | One large card for the connected device: a drawing of the tablet, its name, USB or Wi-Fi, delay and frame rate as small labels, Disconnect. Without one: what to do next, with one main button. The card is no longer repeated on Display |
| M5 | `feat(windows): search only when asked` | See above |
| M6 | `feat(windows): motion` | Pages fade in, switches and choices glide, 120-200 ms; nothing moves when Windows' animation effects are off |
| M7 | `feat(windows): details` | Thin scroll bar that shows on use, pairing and question dialogs in the same style, tray menu, empty pages, tooltips |
| M8 | `docs: show the Windows window` | Screenshots in light and dark in `host/README.md` |

Every step is checked at 100% and 150% scaling, 500 px wide, light and dark, by keyboard only, and
with Narrator's names intact. Before and after pictures of M4 go to the owner before M6.
The window must still open in under 2 s, and use no noticeable processor time when idle.

**Risk:** Mica needs a see-through Qt window, which can flicker or turn black on some graphics
drivers. It is tried for a short time in M1; if it is not reliable, the plain colours stay.

### Results

| What | Result |
|---|---|
| Mica | Works here, with the title bar, in light and dark. Not used before Windows 11 22H2, without transparency effects, or in high contrast |
| Contrast | At least 4.5:1 for all text, tested with five accent colours, among them yellow, nearly black, and nearly white |
| Start | The window shows after 1.3-1.8 s, run from the source. It was 2.2-2.7 s: every page was kept up to date, and the firewall rules were read every 2 s. Now only the open page works |
| At rest | 0-0.6% of one core with the window open; it was 2-7% |
| Search | No network port for searching before the click, two during it, none afterwards (real search, shortened to 8 s). The installed window used none in 20 s. The click takes 43 ms |
| Sizes | 100%, 150%, and 500 px wide; the page opened scrolled down at 150% at first, which is fixed |
| Keyboard | Every button is reached and scrolled into view (test) |

Different from the plan: the open page's icon is in the accent colour, not filled, as Windows' icon
font has no filled form of each. Disconnect is only on the large card, no longer in the list too.

### Not done or not tested

- From `ONE_PC_PLAN.md` §6 (§9 there has the results of the Ubuntu PC): restarting PadBridge here
  while this laptop is chosen, and while the other PC is. The new Android app did connect to the
  new version here over Wi-Fi, twice, for about 2 minutes each.
- A search that finds the real tablet: the one
  real search found nothing, and it is not known whether the app was open then.
- Narrator: the names are set and partly tested, but nobody listened to it.
- The 5-minute measurement of search traffic; it was 20 s here.
- GitHub's tests skip those of the window (`test_windows_gui.py`), as PySide6 is not installed there.

### Done when

1. The checks in `ONE_PC_PLAN.md` §6 pass with this laptop as A and as B.
2. With the window open for 5 minutes, no search traffic after the 30 s.
3. All tests pass on Windows and Ubuntu.
