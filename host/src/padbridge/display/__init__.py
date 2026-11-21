"""Display backends for PadBridge."""

from padbridge.display.consumer import ConsumerError, PipeWireConsumer
from padbridge.display.displayconfig import MonitorInfo, virtual_monitors
from padbridge.display.mutter import MutterUnavailable, MutterVirtualMonitor, VirtualMonitor

__all__ = [
    "ConsumerError",
    "MonitorInfo",
    "MutterUnavailable",
    "MutterVirtualMonitor",
    "PipeWireConsumer",
    "VirtualMonitor",
    "virtual_monitors",
]
