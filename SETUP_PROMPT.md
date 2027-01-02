# Set up Konkatter with a coding agent

Works with any coding agent that can run commands on your PC: ChatGPT (Codex), Claude Code, OpenCode,
a DeepSeek agent, and others. Open the agent in the folder where the project should go, and paste
everything in the box. A chat without access to your PC can only tell you the commands to run.

You need an Ubuntu (GNOME on Wayland) or Windows 11 PC, an Android 12+ tablet or phone, a USB cable
that carries data, and about 5 GB of free space for the Android tools.

````text
Set up Konkatter on this computer, from https://github.com/kaustavray21/pad-bridge (branch main).
It turns an Android tablet or phone into a touch screen, camera, microphone keyboard and speaker of
this PC. It has a PC program (Python, in host/) for Ubuntu and for Windows, and one Android app
(Kotlin, in android/). There are no downloads to install; everything is built here.

HOW TO WORK
- Find out which system this is and follow only its part. Read README.md and host/README.md after
  cloning; if they differ from this text, they are right.
- Do one step at a time, check its result, and do not go on after a failure. Show me the real error.
- Skip what is already installed. Use an existing clone if there is one; do not delete or reset it.
- You cannot touch my device. When a step needs me, say exactly what to tap, then wait for my answer.
- Ask before every command that needs sudo or administrator rights, before changing drivers or the
  firewall, and before a restart. If you cannot enter my password, give me the command to run.
- Never print, copy, or commit pairing keys, adb keys, or signing keys. Do not uninstall the
  Android app to fix a problem: that deletes its pairing.
- At the end, report what works, what does not, and what you did not test.

STEP 1 - THE PC

Ubuntu (developed on 25.10; it must be GNOME on Wayland: `echo $XDG_CURRENT_DESKTOP $XDG_SESSION_TYPE`)
1. sudo apt install git make adb python3-venv python3-gi python3-cryptography pipewire-bin \
     wireplumber gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-gst-plugins-base-1.0 gstreamer1.0-gtk4 \
     gstreamer1.0-pipewire gstreamer1.0-plugins-good gstreamer1.0-plugins-bad \
     gstreamer1.0-plugins-ugly gstreamer1.0-libav
2. git clone https://github.com/kaustavray21/pad-bridge.git && cd pad-bridge
3. make doctor            # says what is missing
4. make install           # adds Konkatter to the apps and starts it at login
5. make display-server    # once, for the Second screen mode
6. Check: .venv/bin/python -m padbridge status   -> "running"

Windows 11, 64-bit (PowerShell)
1. Git, Python 3.13 (the `py` launcher), and adb (Android SDK Platform-Tools) must be installed, for
   example with winget: Git.Git, Python.Python.3.13, Google.PlatformTools. Open a new PowerShell after.
2. git clone https://github.com/kaustavray21/pad-bridge.git ; cd pad-bridge
3. py -3.13 -m venv .venv
4. .venv\Scripts\python -m pip install -r requirements-dev.txt ziglang -e "host[windows]"
5. .venv\Scripts\python packaging\windows\build.py --install
6. I open Konkatter from the Start menu. In its Settings I install the extra monitor (needed for
   Extend) and "Camera of the device"; Windows asks for permission. Tell me to save my work first.

STEP 2 - CONNECT THE DEVICE BY USB (needed once)
Tell me to do this on the tablet or phone:
1. Settings > About device: tap "Build number" seven times, until it says I am a developer. (On some
   devices it is under "Version" or "Software information".)
2. Settings > System > Developer options: turn on "USB debugging".
3. Connect the cable, and answer "Allow USB debugging?" with "Always allow from this computer".
Check: `adb devices -l` shows one line that ends in "device".
- "unauthorized": I have to answer the question on the device.
- Nothing: try another cable (many only charge) or port, set the USB mode to "File transfer", and on
  Windows the maker's USB driver. On Ubuntu, `lsusb` shows whether the cable works at all.

STEP 3 - BUILD AND INSTALL THE ANDROID APP
1. It needs a full JDK 17-23 (21 is best; Ubuntu: openjdk-21-jdk) and the Android SDK with
   "platform-tools", "platforms;android-35" and "build-tools;35.0.0". Use an existing Android Studio
   SDK, or Google's command-line tools with sdkmanager. I accept the licences myself. The SDK is
   expected in ~/Android/Sdk (Ubuntu), or set ANDROID_HOME.
2. Ubuntu: make android-install
   Windows: cd android ; .\gradlew.bat assembleOptimised
            adb install -r app\build\outputs\apk\optimised\app-optimised.apk
3. "INSTALL_FAILED_UPDATE_INCOMPATIBLE" means that the installed app was built on another PC with
   another signing key. Do not uninstall it. Tell me, and explain my choices.

STEP 4 - PAIR
Over USB: in Konkatter on the PC, Devices > "Pair over USB". On Ubuntu also:
.venv/bin/python -m padbridge pair . I then open Konkatter on the device; it says "Connected over USB".

STEP 5 - WITHOUT THE CABLE
Konkatter itself does not need adb for this. Extend, Mirror, camera, keyboard, and voice use Wi-Fi.
1. PC and device must be on the SAME Wi-Fi: compare the network's NAME on both, not the addresses. Two
   routers often give out the same 192.168.1.x. Guest networks often keep devices apart.
2. Turn on Wireless in Konkatter's Settings on the PC (Ubuntu also:
   .venv/bin/python -m padbridge wireless on). On Windows allow Konkatter in the firewall there.
3. Pull out the cable. A paired device connects by itself. A new one: on the device, Devices > Search >
   Pair, and I compare the six digits on both screens.

STEP 6 - WIRELESS DEBUGGING (adb over Wi-Fi)
Needed for the Second screen mode and the device's sound on the PC without the cable, and for your own
adb commands. Android 11 or later. Tell me to do this on the device:
1. Developer options > "Wireless debugging": on, and "Allow" for this network. Android asks again for
   each new network, and may turn it off when the Wi-Fi changes.
2. If this PC was allowed over USB in step 2, it is enough: Konkatter finds the device by itself. For
   your own adb: `adb connect ADDRESS:PORT`, as the Wireless debugging page shows it.
3. If the PC was never connected by USB: tap "Pair device with pairing code", leave it open, and run
   `adb pair ADDRESS:PAIRING_PORT`; I tell you the code. Then `adb connect ADDRESS:PORT`. The two ports
   are different, and both change.
Check: `adb devices -l` lists the address as "device". Some devices do not let adb turn this setting on;
then only I can. Advise me to turn it off when I do not need it, above all on shared networks.

STEP 7 - CAMERA, KEYBOARD, VOICE
- Camera on Ubuntu: needs the kernel module v4l2loopback (check `modinfo v4l2loopback`; if it is missing,
  install v4l2loopback-dkms). Run .venv/bin/python -m padbridge camera-setup, give me the sudo command
  it prints, and ask me to restart the PC. Windows: done in step 1.
- On the device: Home > "Camera for the PC" > Automatic, and allow the camera.
- In a meeting app, "Konkatter Camera" follows the app's window: the device's camera while the window is on
  the device, else the PC's own. "Konkatter Tablet" is always the device's camera.
- Keyboard: in Extend, I tap a text box on the device. Its microphone key types what I say.

STEP 8 - CHECK IT WITH ME
1. `padbridge status` says "connected", and display, capture, encoder and input are "ok".
2. Home > Extend shows a PC desktop on the device; I can drag a window there and touch it.
3. A tapped text box opens the small keyboard, and a letter arrives.
4. The camera shows a moving picture in a browser or camera app.
5. With the cable out, it says "Connected over Wi-Fi", and 2 to 4 still work.
Logs: Ubuntu `journalctl --user -u padbridge`; Windows %LOCALAPPDATA%\PadBridge\host.log.
````
