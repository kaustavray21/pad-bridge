<p align="center">
  <img src="docs/images/readme/hero.jpg" alt="Konkatter: an Android tablet as a screen for Ubuntu and Windows" width="100%">
</p>

<p align="center">
  <img alt="Ubuntu, GNOME on Wayland" src="https://img.shields.io/badge/Ubuntu-GNOME%20%C2%B7%20Wayland-E95420?logo=ubuntu&logoColor=white">
  <img alt="Windows 11" src="https://img.shields.io/badge/Windows-11-0078D4">
  <img alt="Android 12 or later" src="https://img.shields.io/badge/Android-12%2B-3DDC84?logo=android&logoColor=white">
  <img alt="Tests" src="https://github.com/kaustavray21/pad-bridge/actions/workflows/tests.yml/badge.svg?branch=main">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

<p align="center">
  <b>Turn an Android tablet into a touch screen for your PC, over USB or Wi-Fi.</b><br>
  One Android app for both systems, and a Konkatter app for Ubuntu and one for Windows.
</p>

> Konkatter was first called PadBridge. Its commands, folders, and some pictures still have that name.

<p align="center">
  <a href="#three-ways-to-use-it">What it does</a> ·
  <a href="#camera-keyboard-and-voice">Camera, keyboard, voice</a> ·
  <a href="#the-android-app">Android app</a> ·
  <a href="#konkatter-for-ubuntu">Ubuntu app</a> ·
  <a href="#konkatter-for-windows">Windows app</a> ·
  <a href="#get-started">Get started</a> ·
  <a href="#without-the-cable">Without the cable</a> ·
  <a href="#privacy">Privacy</a> ·
  <a href="#how-it-works">How it works</a>
</p>

---

## Three ways to use it

### 🖥️ Extend the PC

The tablet becomes one more monitor. Drag windows onto it and use them with your fingers.

<p align="center"><img src="docs/images/readme/extend.gif" alt="Drawing with a finger on a PC window shown on the tablet" width="588"></p>

### 📺 Mirror to a display

Everything on the tablet appears on a display of the PC, such as a TV on HDMI.

<p align="center"><img src="docs/images/readme/mirror.gif" alt="The tablet's screen shown on a PC display" width="600"></p>

### 🧩 Second screen

A PC display gets an Android desktop of its own, used with the PC's mouse and keyboard. The tablet
stays free for something else.

<p align="center"><img src="docs/images/readme/second-screen.gif" alt="Searching for an app and opening it with the mouse on the second screen" width="680"></p>

| | Extend | Mirror | Second screen |
|---|:---:|:---:|:---:|
| **Picture goes** | PC → tablet | tablet → PC display | tablet → PC display |
| **You control it with** | touch on the tablet | touch on the tablet | the PC's mouse and keyboard |
| **Sound** | PC sound on the tablet or a PC output | tablet sound on the tablet or a PC output | tablet sound on the tablet or a PC output |
| **USB cable** | ✅ | ✅ | ✅ |
| **Wi-Fi** | ✅ | ✅ | ✅ with Android's [Wireless debugging](#wireless-debugging) on |

---

## Why it is easier than paid second-screen apps

| | With Konkatter |
|---|---|
| **Nothing to buy or sign up for** | No account, subscription, ads, or in-app purchases. Some paid apps use a [subscription](https://www.duetdisplay.com/inapp/android-pricing), and some a [separate hardware dongle](https://help.astropad.com/article/157-system-requirements) |
| **One app does it all** | Second monitor with touch, mirroring to a TV, a separate Android desktop, camera, keyboard, voice typing, and sound in both directions |
| **It connects by itself** | Pair once. After that, a paired tablet connects when you plug it in or open the app on the same Wi-Fi |
| **Pairing takes one step** | One click over USB, or compare six digits over Wi-Fi |
| **The camera follows you** | Move the meeting's window to the tablet, and the tablet's camera takes over |
| **The keyboard comes to you** | It opens next to the text box that you tapped, and the PC's keyboard keeps working |
| **The same on both systems** | One Android app for Ubuntu and Windows, and the same pages on both PCs |
| **Your network is enough** | It works over a cable or your own Wi-Fi, without a server in between |

---

## Privacy

**Konkatter shares your data with nobody.** Your screen, touches, typing, sound, and camera go directly
between your tablet and your PC, over your USB cable or your own network.

- **No cloud server.** The two devices talk to each other, not through a service.
- **No account.** There is nothing to sign in to.
- **No telemetry, analytics, or ads.** The code contains none, and no library for them.
- **Encrypted over Wi-Fi.** Konkatter's connection uses TLS, and the tablet checks the PC's certificate.
- **Only devices that you paired.** Each pairing has its own secret key, which stays on your two devices.
- **You control the camera.** It is off until you choose it. With Automatic, it runs only while an app on the PC
  uses it. Konkatter does not record it.
- **What you type is never logged.**
- **Wireless is your choice.** While it is on, the PC and the app announce their names on the local network, so
  that they can find each other.

**When something else is involved, you start it:**

- **Voice typing** uses the speech service that is set on your Android device, such as Google's. That service
  turns your speech into text, online or on the device, under its own privacy terms.
- **Two optional downloads** come from GitHub: scrcpy's server for Second screen, and the monitor driver on
  Windows. Both are checked by checksum. They fetch files and send none of yours.
- **Apps that you use through Konkatter,** such as a video call or a website, work with your data as they
  always do.

---

## Camera, keyboard, and voice

These work on Ubuntu and Windows, over USB and Wi-Fi.

### 📷 The tablet's camera in meetings

Google Meet and other apps on the PC can use the tablet's camera. The PC gets two cameras:

| Choose in the app | What it shows |
|---|---|
| **Konkatter Camera** | The tablet's camera while the app's window is on the tablet, and the PC's own camera otherwise. It changes within about two seconds of moving the window |
| **Konkatter Tablet** | Always the tablet's camera |

On the tablet, choose **Automatic** under "Camera for the PC", and its front camera turns on only while
an app uses it. **Front** and **Back** keep that camera on.

<p align="center"><img src="docs/images/readme/camera.png" alt="Camera for the PC: Off, Automatic, Front, Back" width="560"></p>

[Set it up once](#set-up-the-camera) on the PC, and keep Konkatter open on the tablet during the call.

### ⌨️ A keyboard for one hand

Tap a text box on the tablet, and a small keyboard opens next to it, not over it. Drag its top edge to
move it, and its top-left corner to resize it. The PC's own keyboard keeps working.

<p align="center"><img src="docs/images/readme/keyboard.gif" alt="Typing into a PC app with the small keyboard" width="620"></p>

### 🎙️ Voice typing

Tap the microphone on that keyboard and say a sentence. It is typed on the PC when you stop.
Android's own speech recognition does the work, in your tablet's language. See [Privacy](#privacy).

<p align="center"><img src="docs/images/readme/voice.png" alt="The small keyboard while it listens" width="620"></p>

---

## The Android app

Runs on tablets and phones with Android 12 or later. The same app works with Ubuntu and Windows.

<p align="center"><img src="docs/images/readme/android-app.gif" alt="Moving through the Android app and switching to the dark theme" width="588"></p>

**How it works for you**

1. **Home:** choose Extend, Mirror, or Second screen, and tap the button at the bottom.
2. **While the PC's picture shows:** tap the small line at the bottom left, then the button, for the
   controls. The volume keys change the PC's volume.
   There you also choose the [camera](#-the-tablets-camera-in-meetings), and turn the
   [small keyboard](#️-a-keyboard-for-one-hand) on or off.
3. **Devices:** your PCs, with Connect and Disconnect. Search looks for new ones for 30 seconds.
4. **Settings:** light, dark, or system theme, and the name that PCs show for this device.

<table>
  <tr>
    <td width="50%"><img src="docs/images/readme/android-devices.png" alt="Devices page with paired and nearby PCs"><br><b>Devices.</b> Paired PCs on top, new ones below.</td>
    <td width="50%"><img src="docs/images/readme/android-pairing.png" alt="Pairing dialog with a six-digit code"><br><b>Pairing over Wi-Fi.</b> Compare six digits on both screens.</td>
  </tr>
  <tr>
    <td><img src="docs/images/readme/android-second-screen.png" alt="Second screen options in the dark theme"><br><b>Second screen.</b> Choose the display, quality, and size.</td>
    <td><img src="docs/images/readme/android-home-dark.png" alt="Home in the dark theme"><br><b>Dark theme.</b> Follows Android, or your choice.</td>
  </tr>
</table>

On phones, the side panel becomes a drawer:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/android-phone-dark.png">
    <img src="docs/images/readme/android-phone-light.png" alt="Home, Second screen, and Devices on a phone" width="760">
  </picture>
</p>

### One chosen PC

The tablet can be paired with several PCs, but belongs to one: **the PC you chose on the tablet**. If
that PC restarts or sleeps, the tablet waits for it and never moves to another one. Tap Connect next
to another PC to change it. A PC can only ask; the answer is given on the tablet.

---

## Konkatter for Ubuntu

A GNOME app for the pages you need now and then. The work is done by a background service that starts
when you log in, so a paired tablet connects without opening anything.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/ubuntu-devices-dark.png">
    <img src="docs/images/readme/ubuntu-devices-light.png" alt="Konkatter for Ubuntu, Devices page" width="820">
  </picture>
</p>

<table>
  <tr>
    <td width="50%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/ubuntu-display-dark.png"><img src="docs/images/readme/ubuntu-display-light.png" alt="Display page"></picture><br><b>Display.</b> Size, movement, and quality of the tablet's picture.</td>
    <td width="50%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/ubuntu-sound-dark.png"><img src="docs/images/readme/ubuntu-sound-light.png" alt="Sound page"></picture><br><b>Sound.</b> Play the PC's sound on the tablet or on the PC.</td>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/ubuntu-settings-dark.png"><img src="docs/images/readme/ubuntu-settings-light.png" alt="Settings page"></picture><br><b>Settings.</b> Start at login, name, Wi-Fi, and installing the Android app.</td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/ubuntu-diagnostics-dark.png"><img src="docs/images/readme/ubuntu-diagnostics-light.png" alt="Diagnostics page"></picture><br><b>Diagnostics.</b> What runs now, and the log.</td>
  </tr>
</table>

**Behind it:** GNOME creates a virtual monitor, which you arrange under Settings > Displays like a real
one. PipeWire captures it, and the graphics chip encodes the video.

---

## Konkatter for Windows

The same pages in the style of Windows 11, with an icon in the notification area.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/windows-devices-dark.png">
    <img src="docs/images/windows-devices-light.png" alt="Konkatter for Windows, Devices page" width="820">
  </picture>
</p>

<table>
  <tr>
    <td width="50%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/windows-display-dark.png"><img src="docs/images/readme/windows-display-light.png" alt="Display page on Windows"></picture><br><b>Display.</b> Size, movement, and quality of the tablet's picture.</td>
    <td width="50%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/windows-sound-dark.png"><img src="docs/images/readme/windows-sound-light.png" alt="Sound page on Windows"></picture><br><b>Sound.</b> Play the PC's sound on the tablet or on the PC.</td>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/windows-settings-dark.png"><img src="docs/images/readme/windows-settings-light.png" alt="Settings page on Windows"></picture><br><b>Settings.</b> Start with Windows, name, Wi-Fi, the firewall, and the extra monitor.</td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/windows-diagnostics-dark.png"><img src="docs/images/readme/windows-diagnostics-light.png" alt="Diagnostics page on Windows"></picture><br><b>Diagnostics.</b> What runs now, and the log.</td>
  </tr>
</table>

**How it works for you**

1. **Open Konkatter** from the Start menu. Closing the window leaves it running next to the clock.
2. **Install the extra monitor** once under Settings, for Extend.
3. **Pair the tablet** on the Devices page, by cable or over Wi-Fi.
4. **Choose what to do on the tablet.** The large card on the Devices page shows what is going on, how
   the tablet is connected, and the delay.

<p align="center"><img src="docs/images/readme/windows-extend.gif" alt="Drawing in Paint on the tablet by touch" width="588"></p>

**Behind it:** Extend needs an extra monitor, which comes from the free
[Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver). Konkatter installs
it after asking you. Mirror and Second screen work without it.

---

## Get started

> **The easy way:** paste the prompt in **[SETUP_PROMPT.md](SETUP_PROMPT.md)** into a coding agent on your
> PC (ChatGPT, Claude, OpenCode, DeepSeek, or another). It sets up the PC and the Android app, and tells
> you what to tap. The steps below do the same by hand.

<details open>
<summary><b>Ubuntu</b> (developed on 25.10 with GNOME 49, Wayland)</summary>

```sh
sudo apt install adb python3-venv python3-gi python3-cryptography pipewire-bin wireplumber \
  gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-gst-plugins-base-1.0 gstreamer1.0-gtk4 gstreamer1.0-pipewire \
  gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav

git clone https://github.com/kaustavray21/pad-bridge.git && cd pad-bridge
make install          # adds Konkatter to your apps and starts it at login
make display-server   # once, for Second screen
```

</details>

<details>
<summary><b>Windows 11</b> (64-bit, with Python 3.13 and adb)</summary>

```powershell
git clone https://github.com/kaustavray21/pad-bridge.git
cd pad-bridge
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt ziglang -e "host[windows]"
.venv\Scripts\python packaging\windows\build.py --install
```

Then open Konkatter from the Start menu and install the extra monitor and the
camera under Settings. More in
[host/README.md](host/README.md#windows).

</details>

<details>
<summary><b>The Android app</b> (needs the Android SDK and JDK 21 on the PC)</summary>

On the tablet, tap Settings > About > **Build number** seven times. Then turn on **USB debugging** in
Developer options, connect the cable, and allow this PC. On Ubuntu, run:

```sh
make android-install
```

On Windows, in the `android` folder: `.\gradlew.bat assembleOptimised`, then Settings > Android app >
Install in Konkatter. To use the tablet with both PCs, build the app with the same signing key on both.

</details>

**Pair once per PC**

| Over USB | Over Wi-Fi |
|---|---|
| Connect the cable, and click **Pair over USB** in Konkatter on the PC. No code is needed. | Turn on **Wireless** in Konkatter on the PC. On the tablet, open Devices, tap **Search**, then **Pair**, and compare the code on both screens. |

### Set up the camera

- **Ubuntu:** run `.venv/bin/python -m padbridge camera-setup`, then the `sudo` command that it prints, and
  restart the PC once. It uses the kernel module `v4l2loopback`, and adds a small GNOME extension that only
  tells Konkatter which monitor an app's window is on. Browsers and GNOME's Camera app find both cameras.
- **Windows:** in Konkatter, open Settings and install **Camera of the device**. Windows asks for permission
  once.

### Without the cable

1. **Use the same Wi-Fi.** Check that both devices show the same network name.
2. **Turn on Wireless** in Konkatter's Settings on the PC. On Windows, also allow it in the firewall there.
3. **Pull out the cable.** A paired tablet connects by itself and says "Connected over Wi-Fi".

Extend, Mirror, the camera, the keyboard, and voice typing need nothing more.

#### Wireless debugging

Second screen, and the tablet's sound on the PC, run through adb. Without the cable they need Android's
Wireless debugging (Android 11 or later):

1. On the tablet, open Settings > Developer options, turn on **Wireless debugging**, and allow this network.
   Do this once for each network.
2. If you allowed this PC over USB once, that is all. Konkatter finds the tablet, and closes the
   connection when the tablet disconnects.

To use adb yourself, run `adb connect` with the address and port from that page. A PC that was never
connected by cable needs **Pair device with pairing code** and `adb pair` first. On shared
networks, turn Wireless debugging on only while you use it.

---

## How it works

```mermaid
flowchart LR
  subgraph PC["PC: Ubuntu or Windows"]
    M[Extra monitor] --> C[Capture] --> E[H.264 encoder]
    T[Touch input]
    S[Sound]
    V[Viewer on a display or TV]
  end
  subgraph TAB["Android tablet or phone"]
    D[Decoder] --> P[Picture]
    F[Fingers]
    A[Speakers]
    R[Own screen or second desktop]
  end
  E -- video --> D
  F -- touches --> T
  S <-- sound --> A
  R -- video --> V
```

- **One protocol for both systems.** It runs through the USB cable, or encrypted with TLS over Wi-Fi.
  See [PROTOCOL.md](protocol/PROTOCOL.md).
- **Only paired devices.** Each pairing has its own secret key, and both sides prove that they have it.
  Over Wi-Fi the tablet also checks the PC's certificate.
- **No cloud and no account.** The devices talk directly to each other. See [Privacy](#privacy).
- **Quiet on the network.** Searching starts with a button and ends after 30 seconds.

### Tested

On a OnePlus Pad Go:

| | Ubuntu 25.10 | Windows 11 |
|---|---|---|
| Extend | 30 pictures per second at 1792×1280 over USB, touch within 0.1 % of the target | 30 pictures per second at 1792×1280 over USB, touch within 0.1 % of the target; 21–27 over Wi-Fi |
| Camera | 1280×720, about 25 pictures per second in daylight, over USB and Wi-Fi; Google Meet, Chrome, and GNOME's Camera app | 1280×720, 26–30 pictures per second in daylight over USB, up to 28 over Wi-Fi; Chrome |
| Small keyboard | GTK 4 apps, over USB and Wi-Fi | Notepad, Chrome, Edge, VS Code, and the terminal, over USB |
| Voice typing | Over USB and Wi-Fi | Over USB |
| Second screen | 60 pictures per second while scrolling, over USB | 26 pictures per second while scrolling at the Balanced quality (30 at most) over USB; 14 over Wi-Fi |
| Mirror | Over USB | 58 pictures per second while swiping over USB, 63 over Wi-Fi |
| Sound | In both directions | From the PC to the tablet, with the volume keys |

GitHub runs the PC tests on Ubuntu and Windows after every push.

---

## Development

```sh
make check    # formatting, lint, PC tests, smoke tests, Android tests
make help     # all commands
```

| Folder | What is in it |
|---|---|
| [`android/`](android) | The Android app (Kotlin, Jetpack Compose) |
| [`host/`](host) | The PC program (Python), with the code that both systems share |
| [`host/…/linux/`](host/src/padbridge/linux) | Only Ubuntu: the GTK window, GNOME's monitors, the service, and the GNOME extension |
| [`host/…/windows/`](host/src/padbridge/windows) | Only Windows: the Qt window, monitors, touch, sound, and the camera |
| [`packaging/windows/`](packaging/windows) | The Windows installer, and the camera's DLL |
| [`protocol/`](protocol) | The protocol between them |
| [`tests/`](tests) | Tests for the PC program |

### More documentation

| | |
|---|---|
| [SETUP_PROMPT.md](SETUP_PROMPT.md) | Setup by a coding agent |
| [host/README.md](host/README.md) | The PC program: settings, commands, and logs, for Ubuntu and Windows |
| [android/README.md](android/README.md) | Building the Android app |
| [PROTOCOL.md](protocol/PROTOCOL.md) | What the two send each other |

## License

Konkatter is free to use, change, and share under the [MIT License](LICENSE). Copyright (c) 2026-2027
Kaustav Kumar Sinha Ray. The "K" in the icon is from the font
[Audiowide](https://fonts.google.com/specimen/Audiowide) (SIL Open Font License 1.1). The Material
icons in `android/app/src/main/kotlin/local/padbridge/client/ui/icons/MoreIcons.kt` and the Gradle wrapper are under the Apache License 2.0.
