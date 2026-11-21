#!/bin/sh
# Print the home of a JDK 17-23 that includes javac (Gradle 8.11 + AGP 8.7 need a full JDK).
# Ubuntu's openjdk-*-jre packages lack javac, so also look at IDE-managed JDKs in ~/.jdks.
set -eu
for home in \
    "${JAVA_HOME:-}" \
    "$HOME"/.jdks/jbr-21* "$HOME"/.jdks/*-21* "$HOME"/.jdks/*-17* \
    /usr/lib/jvm/java-21-openjdk-* /usr/lib/jvm/java-17-openjdk-* \
    "$HOME"/android-studio/jbr /opt/android-studio/jbr; do
    [ -n "$home" ] && [ -x "$home/bin/javac" ] || continue
    major=$("$home/bin/javac" -version 2>&1 | sed -E 's/^javac ([0-9]+).*/\1/')
    if [ "$major" -ge 17 ] && [ "$major" -le 23 ]; then
        echo "$home"
        exit 0
    fi
done
echo "no JDK 17-23 with javac found; install openjdk-21-jdk or set JAVA_HOME" >&2
exit 1
