# PadBridge Android client

The Android client will decode the host stream, capture calibrated touch/stylus input, provide pointer and precision modes, and bridge text input and clipboard actions.

## Build

Requirements: a full JDK 17–23 (with `javac`; Ubuntu's `openjdk-*-jre` packages are not enough) and an Android SDK with `platforms;android-35` and `build-tools;35.0.0`. The SDK is found via `ANDROID_HOME` (the root Makefile defaults it to `~/Android/Sdk`) or a local, untracked `local.properties`.

The Makefile locates a suitable JDK with `tools/find-jdk.sh` (checks `JAVA_HOME`, `~/.jdks`, `/usr/lib/jvm`, Android Studio).

```sh
make android-test    # JVM unit tests
make android-build   # debug APK: android/app/build/outputs/apk/debug/
make android-install # install the debug APK on the connected tablet
```

| Setting | Value |
|---|---|
| Application ID | `local.padbridge.client` (`.debug` suffix for debug builds) |
| minSdk / targetSdk / compileSdk | 31 / 35 / 35 |
| Language | Kotlin 2.1, JVM target 17 |
| Build | Gradle 8.11.1 wrapper, Android Gradle Plugin 8.7.3 |
