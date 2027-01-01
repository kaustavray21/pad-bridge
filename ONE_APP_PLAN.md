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

## 2. Windows: open

On the Windows PC: `git fetch`, `git switch feat/one-app`, install PadBridge, and build or copy the
app with the same signing key. Then, with the tablet on USB and once over Wi-Fi:

1. The app updates over the old one and keeps its pairings.
2. Extend: picture, frame rate, touch in all corners.
3. Second screen: start, search, open an app, type, Home, scroll, stop.
4. Mirror: start, move, stop.
5. Sound in both directions, and the volume keys.
6. The open checks of `ONE_PC_PLAN.md` §6 with both PCs on.

Fixes for Windows go into `feat/one-app`. A change in `android/` or in shared code needs the checks
of §1 on Ubuntu again.

## 3. README: pictures still needed from Windows

Sample names only: no real PC name, address, Wi-Fi name, or notification. Save them in
`docs/images/readme/`, then replace the `WINDOWS-PICTURES` comment in `README.md`, and fill in the
Windows column under "Tested".

- `windows-display-light.png`, `-dark.png`, and the same for `sound`, `settings`, `diagnostics`
- `windows-extend.gif`: a PC window on the tablet, used by touch, about 6 s, under 3 MB
- New `windows-devices-*.png` only if that page changes
