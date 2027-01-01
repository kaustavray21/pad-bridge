# Plan: PadBridge for Windows

Status (2027-01-01): **W1 is partly done; S1-S5 come next, on the Windows laptop.** Branch:
`feat/windows`. GitHub runs the host tests on Linux and Windows at every push, and both pass. The
protocol, handshake, pairing, TLS, control port, and host lock run on Windows. What differs is in
`host/src/padbridge/platform.py`.

Still open in W1: an interface for the monitor, capture, touch, sound, and network search, best
shaped after S1-S5 show what Windows needs. Skipped on Windows: the tests that start the whole
host (W2), and those for Linux file modes and `wpctl`. Only the tests have run on Windows; no
tablet has been connected to it.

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

| Linux today | Windows | Known or to check |
|---|---|---|
| Mutter virtual monitor | [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver): MIT, signed, controlled over a named pipe. Installing needs administrator rights once | Check S2 |
| PipeWire capture | `d3d11screencapturesrc`, picked by monitor handle, not by index | Check S3 |
| VA-API encoder | First that works: `nvh264enc`, `qsvh264enc`, `amfh264enc`, `mfh264enc`, `openh264enc` | Check S3 |
| Mutter touch | `InjectSyntheticPointerInput` (Windows 10 1809+), in coordinates of the whole desktop | Check S4 |
| PipeWire sink for PC sound | `wasapi2src loopback=true`. The laptop must go quiet meanwhile | Check S5 |
| `wpctl` volume and outputs | Windows Core Audio through `pycaw` | |
| Avahi | `zeroconf` (Python) | |
| GTK window and mirror viewer | Qt (`PySide6`), with the same pages; viewer with a Direct3D video sink | Decision 1 |
| systemd user service | Starts at login in the user's session. Not a Windows service: those cannot capture the desktop | |
| Control socket (`AF_UNIX`), `fcntl` lock | Loopback port with a random token in a user-only file; `msvcrt` lock | |
| `~/.local/state`, `~/.config`, mode 0600 | `%LOCALAPPDATA%\PadBridge`, readable only by the user | |
| `xdg-open`, signal handlers | `os.startfile`, Ctrl-C handling (asyncio has no signal handlers on Windows) | |

GStreamer comes from PyPI (`gstreamer-bundle`, `gstreamer-python`; a Windows wheel exists for
Python 3.13).

## 4. Try the risky parts first (on the Windows laptop)

Each is a small script in `investigations/windows/`, with its result written down. Nothing else
is built until S1-S4 pass.

| Step | Question | Passes when |
|---|---|---|
| S1 | Do GStreamer's Python packages and a hardware encoder run? | A test picture becomes H.264 at 1792x1280, 30 fps |
| S2 | Can the driver add and remove a 1792x1280 monitor on demand, without administrator rights each time? | It appears in 5 s, goes again, and the other displays keep their places; 10 times in a row |
| S3 | Is capture of that monitor steady? | 30 fps for 5 minutes while a window moves, also with two GPUs, and after the lock screen |
| S4 | Does touch arrive in the right place, with two fingers and display scaling? | Tap, drag, and pinch land within 2 px. Record what happens in programs run as administrator |
| S5 | Can the PC's sound go to the tablet while the laptop is silent? | Yes, or write down the best that is possible |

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
