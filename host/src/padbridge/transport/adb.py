"""Thin wrapper around the adb CLI. Only ever touches PadBridge's own reverse rule."""

from __future__ import annotations

import contextlib
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from padbridge import platform

Runner = Callable[..., subprocess.CompletedProcess[str]]


class AdbError(RuntimeError):
    pass


@dataclass(frozen=True)
class Device:
    serial: str
    state: str


def over_network(serial: str) -> bool:
    """True for adb over Wi-Fi: "address:port", or the name adb's own search gives it."""
    return ":" in serial or "._adb" in serial


class Adb:
    def __init__(
        self, adb: str | None = None, serial: str | None = None, runner: Runner = subprocess.run
    ) -> None:
        self._adb = adb or platform.find_adb()
        self.serial = serial
        self._runner = runner

    def _redact(self, text: str, secrets: Sequence[str] = ()) -> str:
        """Error text reaches logs, status.json, and the terminal: no serial, no key."""
        for secret in secrets:
            if secret:
                text = text.replace(secret, "[redacted]")
        return text.replace(self.serial, "<tablet>") if self.serial else text

    def _run(
        self, *args: str, device: bool = True, timeout: float = 10, secrets: Sequence[str] = ()
    ) -> str:
        cmd: list[str] = [self._adb]
        if device and self.serial:
            cmd += ["-s", self.serial]
        cmd += list(args)
        try:
            proc = self._runner(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, check=False, creationflags=platform.NO_WINDOW,
            )  # fmt: skip
        except FileNotFoundError:
            raise AdbError(f"{self._adb} not found; install Android's platform tools") from None
        except subprocess.TimeoutExpired:
            raise AdbError(self._redact(f"timed out: {' '.join(args)}", secrets)) from None
        if proc.returncode != 0:
            error = (proc.stderr or proc.stdout).strip() or f"adb exited {proc.returncode}"
            raise AdbError(self._redact(error, secrets))
        return proc.stdout

    def devices(self) -> list[Device]:
        out = self._run("devices", device=False)
        found = []
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2:
                found.append(Device(parts[0], parts[1]))
        return found

    def is_connected(self) -> bool:
        return Device(self.serial or "", "device") in self.devices()

    def select_device(self) -> str:
        """Pick the configured serial, or the only authorised device on a cable. Sets
        self.serial. Devices over Wi-Fi do not count: they have a route of their own."""
        devices = self.devices()
        if self.serial:
            match = [d for d in devices if d.serial == self.serial]
            if not match:
                raise AdbError("configured tablet is not connected")
            if match[0].state != "device":
                raise AdbError(f"tablet state is {match[0].state!r}; authorise USB debugging")
            return self.serial
        devices = [d for d in devices if not over_network(d.serial)]
        ready = [d for d in devices if d.state == "device"]
        if not ready:
            if any(d.state == "unauthorized" for d in devices):
                raise AdbError("tablet is unauthorized; accept the USB debugging prompt")
            raise AdbError("no ADB device connected")
        if len(ready) > 1:
            raise AdbError("more than one ADB device; set adb_serial or pass --serial")
        self.serial = ready[0].serial
        return self.serial

    def connect(self, address: str, timeout: float) -> bool:
        """Open adb over Wi-Fi and use it from now on; False when it was open already."""
        self.serial = address
        out = self._run("connect", address, device=False, timeout=timeout)
        if "connected to" not in out:  # adb reports failures with exit code 0
            raise AdbError(self._redact(out.strip() or "no answer"))
        return "already" not in out

    def disconnect(self) -> None:
        if self.serial:
            with contextlib.suppress(AdbError):  # it may have left on its own
                self._run("disconnect", self.serial, device=False)

    def reverse(self, device_port: int, host_port: int) -> None:
        self._run("reverse", f"tcp:{device_port}", f"tcp:{host_port}")

    def remove_reverse(self, device_port: int) -> None:
        # The rule may already be gone (device unplugged or never added).
        with contextlib.suppress(AdbError):
            self._run("reverse", "--remove", f"tcp:{device_port}")

    def reverse_rules(self) -> list[str]:
        return [
            line.strip() for line in self._run("reverse", "--list").splitlines() if line.strip()
        ]

    def has_reverse(self, device_port: int, host_port: int) -> bool:
        want = f"tcp:{device_port} tcp:{host_port}"
        return any(rule.endswith(want) for rule in self.reverse_rules())

    def push(self, local: str, remote: str) -> None:
        self._run("push", local, remote, timeout=30)

    def forward(self, local_port: int, remote: str) -> None:
        self._run("forward", f"tcp:{local_port}", remote)

    def remove_forward(self, local_port: int) -> None:
        # Only PadBridge's own rule; the rule may already be gone (device unplugged).
        with contextlib.suppress(AdbError):
            self._run("forward", "--remove", f"tcp:{local_port}")

    def command(self, *args: str) -> list[str]:
        """The argv for a long-running adb command (for asyncio subprocesses)."""
        return [self._adb, *(["-s", self.serial] if self.serial else []), *args]

    def start_activity(
        self, component: str, display: int | None = None, extras: Sequence[tuple[str, str]] = ()
    ) -> None:
        """Open an activity on the tablet (``am start``); raises AdbError on failure."""
        args = ["shell", "am", "start"] + (
            ["--display", str(display)] if display is not None else []
        )
        for key, value in extras:
            args += ["--es", key, value]
        out = self._run(*args, "-n", component)
        if "Error" in out:
            raise AdbError(self._redact(out.strip().splitlines()[-1]))

    def broadcast(self, component: str, extras: Sequence[tuple[str, str]]) -> int:
        """Send an explicit broadcast; returns the receiver's result code."""
        args = ["shell", "am", "broadcast", "-n", component]
        for key, value in extras:
            args += ["--es", key, value]
        secrets = [value for _key, value in extras]
        out = self._run(*args, secrets=secrets)
        for token in out.split():
            if token.startswith("result="):
                return int(token.split("=", 1)[1])
        raise AdbError(self._redact(f"unexpected am broadcast output: {out.strip()}", secrets))
