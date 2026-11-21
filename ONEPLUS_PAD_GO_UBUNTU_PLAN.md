# OnePlus Pad Go as an Extended Ubuntu Display

## Current objective

Use the OnePlus Pad Go as a genuine second display for this Ubuntu computer over a USB cable, with the ability to move Ubuntu windows onto the tablet and use touch or typing for note-taking.

This is different from merely mirroring Android onto Ubuntu:

- **Extended display:** Ubuntu creates a second virtual monitor and windows can be dragged onto the tablet.
- **Mirror/control:** The tablet or Ubuntu screen is only shown in a window and is not a separate Ubuntu workspace.

The extended-display path is the target.

## Current machine assessment

Collected from the current system:

| Item | Result | Meaning |
|---|---|---|
| Operating system | Ubuntu 25.10 | Suitable for the modern GNOME path |
| Desktop | Ubuntu GNOME 49.0 | Supported by the recommended approach |
| Display protocol | Wayland (`wayland-0`) | Required for the preferred virtual-monitor backend |
| Graphics | Intel CometLake-U UHD Graphics | Suitable for testing hardware-accelerated encoding |
| PipeWire | Installed | Required for screen capture/streaming |
| GNOME desktop portal | Installed | Required by Wayland screen capture/input APIs |
| GStreamer VA-API | Installed | Gives the host an available hardware-encoding path |
| `adb` | Not installed | Must be installed only if ADB transport is chosen |
| `scrcpy` | Not installed | Not required for the extended-display solution |
| Tandem | Not installed | This is the primary software to install |
| OnePlus Pad Go over USB | Not detected during inspection | Cable/tethering test is still pending |

The system is an excellent match for Tandem's GNOME/Wayland backend. Tandem documents Ubuntu 22.04+ with GNOME Wayland, Android 8+, USB transport, virtual display creation, touch, and typing. The OnePlus Pad Go's official specifications list USB Type-C and OxygenOS 13.2, but do not advertise DisplayPort/video output. Therefore this plan uses USB networking or ADB transport rather than assuming that the tablet can accept direct USB-C display input.

References:

- [Tandem project](https://github.com/saharshbaiju/tandem)
- [OnePlus Pad Go specifications](https://www.oneplus.com/uk/oneplus-pad-go/specs)
- [scrcpy project](https://github.com/Genymobile/scrcpy)
- [Weylus project](https://github.com/H-M-H/Weylus)

## Recommended architecture

```text
Ubuntu 25.10 / GNOME 49 / Wayland
        |
        | GNOME virtual monitor + PipeWire + GStreamer H.264
        |
        | USB tethering or ADB reverse over a data-capable cable
        |
OnePlus Pad Go / Tandem Android app
        |
        +-- tablet screen shows the additional Ubuntu monitor
        +-- touch and tablet keyboard send input back to Ubuntu
```

## Implementation plan

### Phase 1: Prepare and identify the tablet

1. Confirm the OnePlus Pad Go is running Android/OxygenOS and has at least 2 GB of free storage.
2. Use a known-good USB-C data cable, not a charge-only cable.
3. Connect the tablet directly to the computer.
4. On the tablet, check whether **Settings → Hotspot & tethering → USB tethering** is available.
5. After connecting, verify that Ubuntu sees the tablet:

   ```bash
   lsusb
   nmcli device status
   ```

6. If the tablet does not appear, replace the cable and test another USB port before changing software.

### Phase 2: Install the host software

1. Download Tandem from its official GitHub release page or inspect its official installer before running it.
2. Install it as the normal desktop user, not with `sudo`.
3. Install `adb` only if the ADB transport is selected:

   ```bash
   sudo apt update
   sudo apt install adb
   ```

4. Do not install `scrcpy` as part of the first attempt. It mirrors and controls Android; it does not extend the Ubuntu desktop onto the tablet.

### Phase 3: Install and pair the Android app

1. Download the Tandem APK from the official release page onto the Pad Go.
2. Allow installation from the browser or file manager only when Android requests it.
3. Launch Tandem on Ubuntu and choose **Start Tandem**.
4. Install/open Tandem on the tablet.
5. Use the pairing QR code shown by the Ubuntu application.

### Phase 4: Establish the USB connection

Try transports in this order:

1. **USB tethering first:**
   - Enable USB tethering on the Pad Go.
   - Keep the cable connected.
   - Let Ubuntu obtain a USB network interface.
   - Connect Tandem using the displayed USB address.

2. **ADB reverse second:**
   - Enable Developer Options on the tablet.
   - Enable USB debugging.
   - Accept the computer-authorisation prompt.
   - Use Tandem's ADB transport.

USB tethering is preferred for the first test because it avoids leaving USB debugging enabled. ADB reverse is useful if tethering is unavailable or unreliable.

### Phase 5: Configure the extended monitor

Start with conservative settings:

- Position: right of the primary display
- Resolution: Fit to device or approximately 1600 pixels wide
- Frame rate: 30 FPS
- Touch: enabled
- Bitrate: moderate/default

Then open Ubuntu **Settings → Displays** and verify that the tablet is shown as an additional monitor. Move a browser or note-taking application onto it.

### Phase 6: Validate the required workflow

The first milestone is complete only when all of these work:

- The tablet appears as a separate Ubuntu display.
- A window can be dragged from the laptop display onto the tablet.
- Touch taps, scrolling, and dragging work on the tablet.
- Text can be entered using the tablet keyboard or the Ubuntu keyboard.
- A note-taking application can be opened and edited on the tablet.
- The connection works without Wi-Fi.
- Unplugging the cable does not permanently disturb the primary display.
- Reconnecting recreates the tablet display successfully.

Suggested test sequence:

1. Move a simple browser window to the tablet.
2. Open a blank document or notes application.
3. Type several lines.
4. Scroll, select text, and drag the window.
5. Lock and unlock Ubuntu.
6. Disconnect and reconnect the USB cable.
7. Repeat the note-taking test after reconnecting.

### Phase 7: Tune and make it convenient

Only after the basic workflow is stable:

1. Increase resolution toward the Pad Go's 2408 × 1720 panel resolution if performance allows.
2. Increase frame rate or bitrate only if text and pointer movement remain responsive.
3. Save the preferred monitor side, scale, and quality settings.
4. Create a desktop launcher or startup command for Tandem.
5. Document how to stop Tandem and remove the virtual monitor.
6. Keep the connection USB-only unless network access is intentionally required.

## Troubleshooting decision tree

### Tandem does not start the virtual monitor

Check that the session is still Wayland:

```bash
echo "$XDG_SESSION_TYPE"
echo "$WAYLAND_DISPLAY"
```

Expected values are `wayland` and a display such as `wayland-0`.

Then check Tandem's log and confirm the GNOME portal/PipeWire services are available.

### USB tethering does not create a network interface

Check:

```bash
nmcli device status
ip address
```

Try another cable/USB port, toggle USB tethering off and on, and confirm NetworkManager is managing the new USB interface.

### Touch works poorly but video works

Keep Tandem's touch mode enabled and test the tablet while it is unlocked. Check whether Ubuntu's GNOME RemoteDesktop permissions were granted. Reduce resolution and frame rate if input becomes delayed.

### Hardware encoding fails

The Intel GPU and GStreamer VA-API package are present, but the actual encoder still needs to be tested with the live desktop session. Use Tandem's software encoder fallback first; then investigate VA-API separately.

### The machine is changed to X11 later

Return to the Ubuntu Wayland session first. X11 alternatives such as Weylus require more manual virtual-display configuration and are not the primary plan.

### Only Android mirroring is needed

Use scrcpy over USB instead. It is a good solution for displaying and controlling Android, but it does not satisfy the genuine extended Ubuntu-display requirement.

## Security and recovery

- Download host software and APKs only from the project's official release pages.
- Do not run the display software as root.
- Prefer USB tethering over permanently enabled USB debugging.
- Pair only with the intended tablet.
- Do not expose the Tandem service to an untrusted network.
- Record the installed version and keep the uninstall instructions with this plan.

## Definition of done

The setup is considered finished when the OnePlus Pad Go behaves like a usable, wired second Ubuntu monitor: Ubuntu shows it as a separate display, windows can be moved there, and touch/typing can be used to write notes with acceptable latency and a reliable reconnect workflow.

## Immediate next action

Connect the OnePlus Pad Go with a data-capable USB-C cable, enable USB tethering, and run:

```bash
lsusb
nmcli device status
```

Once the tablet is visible, install Tandem and perform the Phase 3–6 proof of concept.
