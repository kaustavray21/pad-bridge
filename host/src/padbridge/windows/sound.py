"""PC sound: outputs, volume, and playing it on the tablet.

Windows has no way to add a speaker without a driver. "Tablet speakers" is therefore a choice
that Konkatter remembers: the PC's own output is turned down very low, and what it plays is
captured, brought back to its real level (loopback.py), and sent to the tablet.
"""

from __future__ import annotations

import array
import asyncio
import contextlib
import itertools
import json
import logging
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from padbridge import audio, platform
from padbridge.audio_outputs import SoundOutput
from padbridge.volume import VolumeState

log = logging.getLogger("padbridge.audio")

TABLET = "padbridge_speakers"
TABLET_NAME = "Tablet speakers"
QUIET_DB = -40.0  # nearly silent, and the captured sound still has enough detail
HDMI, HEADPHONES, SPEAKERS = 9, (3, 5), 1  # EndpointFormFactor
FORM_FACTOR = "{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E} 0"
ENUMERATOR = "{A45C254E-DF1C-4EFD-8020-67D146A850E0} 24"


def _start_com() -> None:
    import comtypes

    comtypes.CoInitialize()


# Windows' sound objects belong to the thread that made them.
_com = ThreadPoolExecutor(1, "sound", initializer=_start_com)


async def _on_com(work: Callable[..., Any], *args: Any) -> Any:
    try:
        return await asyncio.wrap_future(_com.submit(work, *args))
    except Exception as exc:  # comtypes.COMError is no OSError; the device may just have gone
        log.warning("sound device error", extra={"fields": {"detail": str(exc)}})
        return None


def on_com_thread(work: Callable[[], Any]) -> Any:
    """Blocking. COM's own errors become OSError."""
    import comtypes

    try:
        return _com.submit(work).result(5)
    except (comtypes.COMError, TimeoutError) as exc:
        raise OSError(str(exc)) from exc


def _speaker(device_id: str | None = None) -> Any:
    from pycaw.pycaw import AudioUtilities

    if device_id is None:
        return AudioUtilities.GetSpeakers()
    return next((d for d in _endpoints() if d.id == device_id), None)


def _endpoints() -> list[Any]:
    from pycaw.constants import DEVICE_STATE, EDataFlow
    from pycaw.pycaw import AudioUtilities

    return AudioUtilities.GetAllDevices(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)


def describe(device: Any) -> tuple[str, str]:
    """(kind, name) the way a person would say it."""
    properties = {str(k).upper(): v for k, v in (device.properties or {}).items()}
    form = properties.get(FORM_FACTOR)
    name = device.FriendlyName or "Sound output"
    if str(properties.get(ENUMERATOR, "")).upper().startswith("BTH"):
        return "bluetooth", name
    if form == HDMI:
        return "hdmi", name
    if form in HEADPHONES:
        return "builtin", name
    return ("builtin" if form == SPEAKERS else "other"), name


class TabletChoice:
    """Whether PC sound plays on the tablet. A file, because the window and the host share it.

    ``here`` is written by the host while a tablet can play. ``quieted`` keeps the PC output's
    own level, so that it comes back even after a crash."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or platform.state_dir() / "tablet-speakers.json"

    def read(self) -> dict[str, Any]:
        data: Any = None
        with contextlib.suppress(OSError, ValueError):
            data = json.loads(self.path.read_text())
        state = {"on": False, "here": False, "level": 1.0, "muted": False, "quieted": {}}
        return state | (data if isinstance(data, dict) else {})

    def change(self, **changes: Any) -> dict[str, Any]:
        state = self.read() | changes
        if state != self.read():
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}")
            temporary.write_text(json.dumps(state))
            platform.replace(temporary, self.path)
        return state

    @property
    def playing(self) -> bool:
        state = self.read()
        return bool(state["on"] and state["here"])


def _quiet(choice: TabletChoice) -> None:
    """On the sound thread: turn the current PC output down, once."""
    device = _speaker()
    quieted = choice.read()["quieted"]
    if device is None or device.id in quieted:
        return
    volume = device.EndpointVolume
    before = {"db": volume.GetMasterVolumeLevel(), "muted": bool(volume.GetMute())}
    choice.change(quieted=quieted | {device.id: before})  # first, in case of a crash
    low = max(QUIET_DB, volume.GetVolumeRange()[0])
    volume.SetMasterVolumeLevel(min(low, before["db"]), None)
    volume.SetMute(0, None)  # nothing can be captured from a muted output


def _restore(choice: TabletChoice) -> None:
    quieted = choice.read()["quieted"]
    if not quieted:
        return
    left = {}
    for device_id, before in quieted.items():
        device = _speaker(device_id)
        if device is None:
            left[device_id] = before  # unplugged; restored when it is back
            continue
        device.EndpointVolume.SetMasterVolumeLevel(before["db"], None)
        device.EndpointVolume.SetMute(int(before["muted"]), None)
    choice.change(quieted=left)


class SoundOutputs:
    available = True

    def __init__(self, choice: TabletChoice | None = None) -> None:
        self._choice = choice or TabletChoice()

    async def read(
        self, monitors: dict[str, str] | None = None
    ) -> tuple[list[SoundOutput], str | None]:
        return await _on_com(self._read) or ([], None)

    def _read(self) -> tuple[list[SoundOutput], str | None]:
        state = self._choice.read()
        found = [SoundOutput(d.id, 0, *reversed(describe(d))) for d in _endpoints()]
        order = {"hdmi": 1, "bluetooth": 2, "builtin": 3, "other": 4}
        found.sort(key=lambda o: (order[o.kind], o.name))
        if state["here"]:
            found.insert(0, SoundOutput(TABLET, 0, TABLET_NAME, "tablet"))
        if state["here"] and state["on"]:
            return found, TABLET
        default = _speaker()
        return found, default.id if default is not None else None

    async def choose(self, output: SoundOutput) -> bool:
        return bool(await _on_com(self._choose, output.id))

    def _choose(self, output_id: str) -> bool:
        from pycaw.constants import ERole
        from pycaw.pycaw import AudioUtilities

        if output_id == TABLET:
            self._choice.change(on=True)  # AudioOutput, in the host, does the rest
            return True
        self._choice.change(on=False)
        if not self._choice.read()["here"]:
            _restore(self._choice)
        AudioUtilities.SetDefaultDevice(output_id, [ERole.eConsole, ERole.eMultimedia])
        return True


class SystemVolume:
    """The level of what plays now: the PC's default output, or the tablet's speakers."""

    available = True

    def __init__(self, choice: TabletChoice | None = None) -> None:
        self._choice = choice or TabletChoice()

    async def read(self) -> VolumeState | None:
        return await _on_com(self._apply, None, None)

    async def apply(self, level: float | None, muted: bool | None) -> VolumeState | None:
        return await _on_com(self._apply, level, muted)

    def _apply(self, level: float | None, muted: bool | None) -> VolumeState | None:
        if self._choice.playing:
            changes = {"level": level, "muted": muted}
            state = self._choice.change(**{k: v for k, v in changes.items() if v is not None})
            return VolumeState(state["level"], state["muted"], TABLET_NAME)
        device = _speaker()
        if device is None:
            return None
        volume = device.EndpointVolume
        if level is not None:
            volume.SetMasterVolumeLevelScalar(level, None)
        if muted is not None:
            volume.SetMute(int(muted), None)
        return VolumeState(
            volume.GetMasterVolumeLevelScalar(), bool(volume.GetMute()), device.FriendlyName or ""
        )


def scale(chunk: bytes, level: float, muted: bool) -> bytes:
    if muted or level <= 0:
        return bytes(len(chunk))
    if level >= 1:
        return chunk
    factor = level**3  # equal steps sound equal, as with the volume on Linux
    return array.array("h", [int(s * factor) for s in array.array("h", chunk)]).tobytes()


class AudioOutput:
    """Sends PC sound to the tablet while one is here and it is chosen. The host calls
    ``start`` again on every poll."""

    def __init__(
        self,
        on_chunk: Callable[[bytes], None],
        *,
        choice: TabletChoice | None = None,
        command: list[str] | None = None,
    ) -> None:
        self._choice = choice or TabletChoice()
        self._send = on_chunk
        self._level: tuple[float, bool] = (1.0, False)
        self._inner = audio.AudioOutput(
            lambda chunk: self._send(scale(chunk, *self._level)),
            command=command or platform.self_command("loopback"),
        )
        self._here = False
        self._task: asyncio.Task[None] | None = None
        self._choice.change(here=False)  # left over from a crash
        _com.submit(_restore, self._choice)

    @property
    def running(self) -> bool:
        return self._here

    def start(self) -> None:
        if not self._here:
            self._here = True
            self._choice.change(here=True)
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._follow())

    async def _follow(self) -> None:
        """The volume and the choice can change at any time, also from the window."""
        for turn in itertools.count():
            state = self._choice.read()
            self._level = (float(state["level"]), bool(state["muted"]))
            if state["on"]:
                if turn % 5 == 0 or not state["quieted"]:  # the default output may be another
                    await _on_com(_quiet, self._choice)
                self._inner.start()
            elif self._inner.running or state["quieted"]:
                await self._inner.stop()
                await _on_com(_restore, self._choice)
            await asyncio.sleep(0.2)

    async def stop(self) -> None:
        self._here = False
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await self._inner.stop()
        self._choice.change(here=False)
        await _on_com(_restore, self._choice)


def play_command(_target: str | None = None) -> list[str]:
    return platform.self_command("play")
