# Plan: one PadBridge for Ubuntu and Windows

Branch `feat/one-app`, made on 2027-01-01 from `feat/windows`, which already contained all of
`feat/one-pc`. It goes into `main` only after the checks in §2 pass and the owner says so.

## 1. Ubuntu, with the tablet on USB: done

| Check | Result |
|---|---|
| Tests | `make check` passes; GitHub's tests pass on Linux and Windows |
| Android app | Same code for both PCs. Installed over the old one, pairings kept |
| Host | Starts with the merged code; the tablet was back in 1 s |
| Extend | 30 fps at 1792x1280; four taps landed within 0.001 of the target |
| Second screen | Starts in about 1 s, 60 fps while scrolling, 0 dropped; mouse, keyboard, search, and the bar with Back, Home, and Recent apps work; stops cleanly |
| Mirror | Works, 0 dropped; 23 pictures were dropped once, around changing where the sound plays |
| Sound | PC to tablet: the tablet's player started. Tablet to PC: the player ran on the PC. Nobody listened to it |
| Fixed | The second screen's launcher kept its search text, so it came back nearly empty. The Ubuntu window cut its name to "PadBrid…" |

Not tested here: a TV (none was connected; the laptop's own display was used), and Mirror and
Second screen over Wi-Fi after the merge.

Seen and left alone: a black line of 4 pixels above and below the second screen, as the tablet's
encoder rounds 1080 lines to 1072 and the viewer does not stretch. OnePlus' Calculator draws itself
cut off on that screen; Clock and Settings do not.

## 2. Windows, with the tablet on USB and over Wi-Fi: done

Checked on 2027-01-01 with the installed app, except where a row says otherwise.

| Check | Result |
|---|---|
| Android app | The tablet already had the newest app, installed from Ubuntu with its pairings kept. Not installed from Windows: the signing key is not there |
| Extend | USB: 30 fps at 1792x1280. Wi-Fi: 21 to 27 fps with a test window that redraws about 30 times a second. Touch within 1.2 pixels on both, drag works. See the edges below |
| Second screen | USB: window after 2.4 s, picture after 3.5 s. Search, opening an app, typing, Home, scrolling (26 fps, 0 dropped, Balanced), and stopping (0.2 s) work. Wi-Fi: works, 14 fps, 123 dropped |
| Mirror | USB: 58 fps while swiping, 0 dropped. Wi-Fi: 63 fps, 20 dropped at the start and none while swiping. The picture comes about 6 s after allowing it |
| Sound | PC to tablet: the tablet's player started. The volume keys change the PC's volume. Tablet to PC: the player started and stopped; no sound was played through it. Nobody listened |
| Tests | All pass on Windows |

Checks of `ONE_PC_PLAN.md` §6, with this PC and the Ubuntu PC on:

| Check | Result |
|---|---|
| This PC chosen, PadBridge restarted here | 30 or more restarts in several rounds: the tablet came back here every time, 1 to 9 s after the start |
| Ubuntu PC chosen, cable in the Windows PC, PadBridge restarted here | 3 times: nothing came here, the tablet stayed with the Ubuntu PC |
| Connect clicked here while the Ubuntu PC is chosen | The question appears after 4 to 6 s. No keeps the Ubuntu PC; Yes brings the tablet here in under 7 s |
| Search in the Windows app | Finds the tablet after 6 to 8 s, stops after 30 s |
| Not checked | Restarting the tablet, logging in again, a PC that is off for 5 minutes, a new address, the 5-minute network recording |

Connect and Search were run through the app's own code, not by clicking in the window.

Fixed here:

- PadBridge took 17 to 31 s to start, because GStreamer's plugin list was built anew. It has a list of
  its own now, and starts in under a second.
- The second screen's window shows at once, before the picture.
- **Shared code:** a slow start of the second screen was taken for a silent tablet, and the host ended
  a healthy connection (`server.py`, `session.py`).
- **Shared code:** the host now removes the cable's route before it says goodbye (`app.py`). The tablet
  tried the cable while nobody listened, took it for broken, and stayed on Wi-Fi for 10 minutes.

Not fixed here:

- OxygenOS ignores taps that start within about 54 pixels (24 dp) of the right and bottom edge. They
  never reach the app. Touches sent straight into Windows work there. Tried with test taps, not with a
  finger.
- `HostConnection.kt` counted a cable as broken when the PC's program crashed instead of stopping. Fixed
  from Ubuntu since then, see §4.

**Open for Ubuntu:** the checks of §1 again, because `app.py`, `server.py`, `session.py`, `platform.py`,
and `cli.py` changed.

## 3. README pictures from Windows: done

In `docs/images/readme/`, with sample names: `windows-display`, `-sound`, `-settings`, and
`-diagnostics`, each light and dark, and `windows-extend.gif`. The GIF shows Paint on the extra
monitor, drawn on through the tablet by touch. It was recorded on the PC, as the tablet's own screen
recorder crashes, and the tablet's frame was added. The Devices page did not change.

## 4. The small keyboard (protocol 1.9)

After a tap in a text box while extending, the host sends where the box is and the app shows its
keyboard there. Ubuntu asks IBus, Windows asks UI Automation.

Ubuntu, tablet on USB, 2027-01-01, in a GTK 4 test window:

| Check | Result |
|---|---|
| Opens below an entry, a password box, and a text area; closes after a tap elsewhere | Works |
| Letters, shift, caps lock, symbols, backspace, held backspace | Right |
| Keys from a second keyboard in between | Both arrive, in order |
| Move, resize, close, Back | Work; the size is remembered |
| Chrome and the terminal | Work in a GNOME session without a screen, not tried on the tablet |
| Once, 6 s after a restart of the host, a key went to the PC's window under the keyboard | Not explained. It did not come back in 10 later rounds, 4 of them right after a restart |

Windows, with the tablet on USB, 2027-01-02. The keys were tapped by a script, not by a finger:

| Check | Result |
|---|---|
| Notepad: letters, shift, caps lock, symbols, backspace, held backspace, Enter | Right |
| Place of the keyboard | Never over the tapped line in 7 places, at 100 % and 150 %. Once, in the first try, it was over it; not explained, and it did not come back |
| Chrome and Edge: text, password, text area, rich text; in Edge also search and list with suggestions | Work. No keyboard for a button, checkbox, select, or read-only field |
| Number and date fields | **Fixed here:** they got no keyboard. In a date, tap the day, month, or year itself |
| Address bar of Chrome and Edge | Works |
| VS Code | **Fixed here:** its text box tells Windows no size, so taps seemed to miss it. A tap on the tab bar opens nothing |
| Windows Terminal and the old console | Work; a command typed on the tablet ran |
| Word | Not tested: it has no licence on this PC and shows a dialog in front of the document |
| PC's keyboard at the same time | 16 keys on the tablet and 9 on the PC: all arrived, each in order |
| A tap on the desktop, the cross, Back | Close it; the tap on the desktop within 3 s |
| First start after an installation | **Fixed here:** the log said "text boxes unknown", because the first answer takes longer |

Not tested on Windows: the keyboard over Wi-Fi, moving and resizing it, and a program that runs as
administrator while PadBridge does not (User Account Control is off on this PC).

The app now counts a cable as broken only if the PC answered on it (§2, "Not fixed here").
With the tablet on USB, PadBridge was ended by force on Windows
twice: it started again by itself, and the tablet was back on the cable after 2.6 s.

## 5. Voice typing and the camera (protocol 1.10)

Ubuntu, tablet on USB, 2027-01-02:

| Check | Result |
|---|---|
| Voice typing | One spoken sentence was typed in a test window |
| Front camera in Chrome | Listed as "PadBridge Camera", 1280x720, upright, **about 17 frames per second** instead of 30, none dropped on the way; see below |
| GNOME's Camera app | **Did not list it**; see below |
| Moving a window to the tablet | Does not change its camera: each app chooses its own |
| Back camera, turning the tablet, Wi-Fi, long calls | Not tested |

The Ubuntu PC needs v4l2loopback once, with `video_nr=10 card_label="PadBridge Camera"
exclusive_caps=1`. **Windows** has its own camera: see
"The camera on Windows" below.

**Switching cameras (Ubuntu).** `padbridge camera-setup` installs the GNOME extension and prints
the command for two cameras: "PadBridge Camera" follows the window, "PadBridge Tablet" is always
the tablet's. Tested: the extension with two monitors in a GNOME session without a screen; the
switching with a test picture and the laptop's own camera; the rest with a stand-in camera.

Ubuntu, after the restart, tablet on USB, 2027-01-02:

| Check | Result |
|---|---|
| A test window moved to the tablet and back | The camera followed in 1.2 s and 0.6 s; the tablet's turned on and off by itself |
| Chrome | Lists both cameras, also while the tablet's is off |
| Google Meet | Works, reported by the user |
| Over Wi-Fi | An app on the tablet's screen got the tablet's camera at about 21 pictures per second, read once over 5 s |
| The laptop's camera is in use by another app or tab | "PadBridge Camera" is black on the laptop's side |

**The frame rate.** It is the light. The tablet's automatic exposure ignores the 30-30 range that the
app asks for: read in a dim room, it exposed each picture for 100 ms at ISO 4979, which gives 10
pictures per second. The encoder, the cable, Wi-Fi and the PC lose none of them. The laptop's own camera
gave about 9 in the same room. A fixed 33 ms is possible on the front camera, but only up to ISO 3200: about a
fifth of the light. Not checked yet: whether a bright room gives 30.

**The back camera.** Changing from Front or Automatic to Back closed it again after 0.1 s: the PC's
answer to the old camera's `camera_stop` was taken for the new one. Both messages now say which
camera they are about (`stream_epoch`), and one camera is closed before the next is opened. On the
tablet, in Google Meet: Back stayed on for 43 s, until Front was chosen. Meet mirrors its user's own
preview, so text looks reversed there; PadBridge only turns pictures and never mirrors them.

**GNOME's Camera app.** PipeWire looks at the devices once, at login, before PadBridge writes to them,
and so does not take them for cameras. `padbridge camera` now adds them itself. Tested on Ubuntu
with "PadBridge Camera": listed, pictures arrive, and the app that reads it is found, so it can follow
the window. The Camera app itself works, reported by
the user.

Open: long calls over Wi-Fi, and turning the tablet.

**Final check before the merge**, Ubuntu, 2027-01-02, by USB and then over Wi-Fi without the cable:

| Check | USB | Wi-Fi |
|---|---|---|
| "PadBridge Camera" follows a window to the tablet and back | Within 2 s, live pictures at once | The same |
| Pictures per second in daylight | About 25 new ones, each exposed for 40 ms | About 25 to 30 |
| Front, then Back | Back stayed on; about 30 per second reached the PC | Not repeated |
| A spoken sentence | Typed | Typed |
| Small keyboard: letters, shift, numbers, backspace, held backspace, Enter, moving | Right | Right |
| Resizing the keyboard | Not tried | Works, and the size is kept |
| Opens after a tap | Every time | 31 of 31, also with another window in front. Once before it did not, while the laptop was in use |
| Wireless debugging (adb) | | Found by PadBridge's own search. It has to be allowed again on each network |

A computer voice was not recognised as speech, as on Windows. The tablet does not let adb turn on
Wireless debugging. PC and tablet on two Wi-Fi networks that both use 192.168.1.x look like one network
and never find each other.

The code only for Ubuntu is now in `padbridge/linux/`, next to `padbridge/windows/`.

### The camera on Windows

Windows 11 lets a program add cameras (`MFCreateVirtualCamera`). Windows' camera service then loads
a DLL of that program: `packaging/windows/camera/camera.cpp`, 95 KB, built with the C++ compiler
from the Python package `ziglang`. It only shows the pictures that `padbridge camera` sends through
a pipe, which only this user and the camera service may open. The pipe is open exactly while an app
uses the camera, so PadBridge knows without asking. The DLL has to be registered once, as
administrator: Settings, "Camera of the device", or `padbridge camera-setup`. The cameras exist
only while PadBridge runs.

For the switching, Windows reports which program uses each camera (`IMFSensorActivityMonitor`).
PadBridge looks for its window, also in the programs that started it, because browsers read the
camera in a helper. Of several windows, the one used last counts.

Windows 11, 2027-01-02:

| Check | Result |
|---|---|
| A test video through "PadBridge Tablet", read by another program | 1280x720, right colours, 30 pictures per second |
| Chrome | Lists both cameras, also while the tablet's is off |
| The window of Chrome moved to the tablet and back, over Wi-Fi | PadBridge changed the camera within 0.5 to 1 s; the tablet's went on and off by itself; up to 28 pictures per second in a dim room |
| The same with the tablet on USB | The tablet's pictures after about 1 s, then 26 to 30 per second in daylight |
| Voice typing | A sentence spoken in the room was typed in a text box in Chrome, on USB. A computer voice from the laptop's speakers was not heard by the tablet |
| The laptop's own camera | Opens only while it is shown, and needs about 4 s, as it does without PadBridge |
| `padbridge camera` killed | The cameras disappear at once; an app that used one gets no more pictures |
| Two apps use the same PadBridge camera | Only the first gets pictures |
| The app on the tablet is not open | "PadBridge Camera" is black while the window is on the tablet |

**Fixed on both PCs:** the camera first repeated its first picture for all the time without pictures:
5 s frozen after a minute, and the whole test when PadBridge had run for longer before the first
use. `videorate` made up for what was missing; now it starts with the first picture, and leaves out
pauses of more than half a second.

**Fixed on Windows:** PadBridge could not be updated while `adb` ran, because `adb` keeps the folder
that it was started in. PadBridge now starts in its data folder, and the installer waits up to 10 s
for its programs to close.

Not tested on Windows: the back camera, turning the tablet, a real meeting, long calls, voice typing
over Wi-Fi, and a PC where PadBridge is not administrator.

**Locking the PC (Windows).** If the tablet left while the PC was locked, Windows refused to remove
the extra monitor, and it stayed on the desktop unseen until the tablet came back. PadBridge now
tries again until Windows allows it, and when it starts. Tested with a stand-in, not with a really
locked PC. While the PC is locked, the tablet gets no picture; it comes back after unlocking.
