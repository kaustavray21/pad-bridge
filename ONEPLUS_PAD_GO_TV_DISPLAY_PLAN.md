# OnePlus Pad Go to TV: Mirroring and Extended Display Plan

## Goal

Display the OnePlus Pad Go screen on a television, preferably without using USB-C video output.

There are two different outcomes:

- **Mirroring:** the TV shows the same Android screen as the Pad Go.
- **Extension:** the TV becomes an independent second Android display.

Mirroring is the realistic target for this tablet. A true extended Android desktop requires device, OS, and display-output support that the Pad Go does not clearly provide.

## Important hardware constraint

The Pad Go's official specifications list USB Type-C but do not advertise DisplayPort or HDMI output. Do not buy a passive USB-C-to-HDMI adapter expecting it to work.

The practical options are:

1. Use the TV's built-in Google Cast or Miracast receiver.
2. Plug a Google TV/Chromecast device or Miracast receiver into the TV's HDMI port.
3. Use a different tablet with confirmed USB-C DisplayPort Alt Mode and desktop-mode support if a true extended display is mandatory.

## Recommended decision tree

| TV capability | Recommended method | Expected result |
|---|---|---|
| Google Cast / Chromecast built in | Google Home or Android Cast | Full screen mirroring and app casting |
| Miracast / Wireless Display / Screen Mirroring | Pad Go Screencast | Full screen mirroring |
| HDMI only | Add Chromecast/Google TV or Miracast HDMI receiver | Wireless mirroring through the receiver |
| True independent second Android desktop required | Replace tablet or use a supported desktop-mode device | Possible extension, device-dependent |

## Plan A: Use Google Cast

Use this first if the TV is a Google TV, Android TV, Chromecast-enabled TV, or has a Chromecast plugged into HDMI.

1. Connect the Pad Go and TV/Chromecast to the same Wi-Fi network.
2. Install or update the Google Home app on the Pad Go.
3. Open Google Home and select the TV/Chromecast device.
4. Choose **Cast my screen** → **Cast screen** → **Start now**.
5. For supported apps such as YouTube, Netflix, or Google Photos, use the app's own Cast button instead. App casting usually gives better quality and battery life than full-screen mirroring.

Google requires the tablet and receiver to be on the same network; guest-network or AP-isolation settings can prevent discovery.

## Plan B: Use OnePlus Screencast/Miracast

Use this if the TV explicitly supports Miracast, Wireless Display, or Screen Mirroring.

1. Enable the TV's **Screen Mirroring/Miracast** receiver mode.
2. On the Pad Go, open:

   **Settings → Connection & sharing → Screencast**

3. Enable Screencast and search for displays.
4. Select the TV and accept the connection on the TV if prompted.

The menu name may appear as **Screencast**, **Cast**, or **Wireless display** depending on the OxygenOS build.

## Plan C: TV has HDMI but no casting

Buy a receiver rather than a cable:

- **Chromecast/Google TV device:** best for Google Cast and supported apps.
- **Miracast HDMI dongle:** best for direct Android screen mirroring when the TV supports Miracast-style receivers.

Connect the receiver to the TV's HDMI port, complete its initial setup, and then use Plan A or Plan B.

For Chromecast, the initial setup may require temporary internet access. Normal casting requires the Pad Go and receiver to be reachable on the same local Wi-Fi network.

## Extension feasibility

The Pad Go should be treated as a mirroring device, not as a guaranteed extended Android workstation. The current Android connected-display desktop experience is limited to supported devices and newer Android releases; the Pad Go's documented OxygenOS 13.2 feature set does not promise that mode.

If the user requirement is specifically “keep one app on the tablet and use a different Android workspace on the TV,” test for an explicit **Desktop mode**, **External display**, or **Use as second screen** option in the Pad Go settings. If no such option appears, software casting will only mirror the screen.

## Quality and reliability settings

- Prefer 5 GHz Wi-Fi.
- Keep the Pad Go and TV near the router.
- Avoid guest Wi-Fi or networks with client isolation.
- Disable battery saver while casting.
- Use app-level casting for video where available.
- For screen mirroring, lower the Pad Go display refresh rate if the image stutters.
- Keep the TV receiver and Pad Go on the same Wi-Fi band where possible.

## Acceptance tests

The mirroring setup is complete when:

- The TV appears in the Pad Go's Cast/Screencast list.
- The entire Pad Go screen appears on the TV.
- Audio follows the video when required.
- YouTube or another Cast-enabled app can cast directly.
- The connection remains stable for at least 15 minutes.
- Disconnecting the cast returns the Pad Go to normal operation.

## Troubleshooting

### TV does not appear

1. Confirm both devices use the same Wi-Fi network name.
2. Turn off VPN on the Pad Go.
3. Disable guest mode or AP/client isolation on the router.
4. Restart the TV receiver, router, and Pad Go.
5. Try the TV's native Miracast mode or the Google Home app instead of the quick-settings Cast button.

### TV appears but connection fails

1. Accept the pairing prompt on the TV.
2. Update Google Home, Google Play Services, and the TV firmware.
3. Disable battery saver.
4. Try app-level casting first.

### Video is delayed or poor quality

1. Use 5 GHz Wi-Fi.
2. Move the router or receiver closer.
3. Prefer direct app casting for videos.
4. Reduce the Pad Go's refresh rate temporarily.

## Recommended final route

1. Identify whether the TV has **Google Cast** or **Miracast**.
2. Try the corresponding built-in receiver.
3. If neither exists, add a Chromecast/Google TV or Miracast HDMI receiver.
4. Treat the result as screen mirroring.
5. Only pursue true extension by replacing the display device with hardware that explicitly supports external-display desktop mode.

References:

- [OnePlus Pad Go product information](https://www.oneplus.in/oneplus-pad-go)
- [OnePlus Pad Go specifications](https://www.oneplus.com/uk/oneplus-pad-go/specs)
- [Google: Cast your Android screen](https://support.google.com/chromecast/answer/6050397)
- [Google: Cast media to a TV or display](https://support.google.com/chromecast/answer/3006709)
- [Android connected-display documentation](https://developer.android.com/blog/posts/android-devices-extend-seamlessly-to-connected-displays)
