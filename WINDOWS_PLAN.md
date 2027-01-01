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
