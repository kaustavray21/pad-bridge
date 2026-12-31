"""The picture settings in plain words. No GTK, so tested without a display."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Choice:
    label: str
    detail: str
    value: tuple[int, ...]


# Widths are multiples of 128, which the Intel encoder needs (see config.VideoConfig).
SIZES = (
    Choice("Large text", "1280 x 912. Easy to read and light on the network", (1280, 912)),
    Choice("Balanced", "1792 x 1280. Recommended for a tablet", (1792, 1280)),
    Choice("More room", "2304 x 1648. Small text; needs a fast connection", (2304, 1648)),
    Choice("Widescreen", "1920 x 1080. For phones and 16:9 tablets", (1920, 1080)),
)
RATES = (
    Choice("Normal", "30 frames per second. Recommended", (30,)),
    Choice("Smooth", "60 frames per second. Uses more power on both sides", (60,)),
)
QUALITIES = (
    Choice("Light", "Up to 8 Mbit/s. For slow or busy Wi-Fi", (8000,)),
    Choice("High", "Up to 16 Mbit/s. Recommended", (16000,)),
    Choice("Best", "Up to 30 Mbit/s. For USB and fast Wi-Fi", (30000,)),
)


def with_current(choices: tuple[Choice, ...], value: tuple[int, ...]) -> tuple[Choice, ...]:
    """Adds a value that was set by hand, so that the window never hides or changes it."""
    if any(c.value == value for c in choices):
        return choices
    numbers = " x ".join(map(str, value))
    return (*choices, Choice("Custom", f"{numbers}, from the configuration file", value))


def position(choices: tuple[Choice, ...], value: tuple[int, ...]) -> int:
    return next(i for i, c in enumerate(choices) if c.value == value)
