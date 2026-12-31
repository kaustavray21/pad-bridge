"""PadBridge control window (GTK4 + libadwaita): status, start/stop, pairing, app install.

Run with `padbridge gui`; `padbridge desktop install` adds it to the app grid.
"""

from __future__ import annotations

import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from padbridge import __version__
from padbridge.app import default_status_path
from padbridge.diagnostics.status import COMPONENTS, StatusFile

APP_ID = "local.padbridge.Host"
REPO = Path(__file__).resolve().parents[3]
APK = REPO / "android/app/build/outputs/apk/debug/app-debug.apk"
DESKTOP_FILE = Path.home() / ".local/share/applications/padbridge.desktop"


def desktop_entry(python: str = sys.executable) -> str:
    return f"""[Desktop Entry]
Type=Application
Name=PadBridge
Comment=Use an Android device as a touch display
Exec={python} -m padbridge gui
Icon=video-display
Terminal=false
Categories=Utility;Settings;
"""


def install_desktop_entry() -> Path:
    DESKTOP_FILE.parent.mkdir(parents=True, exist_ok=True)
    DESKTOP_FILE.write_text(desktop_entry())
    return DESKTOP_FILE


def _run(*cmd: str) -> tuple[bool, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    out = (proc.stdout + proc.stderr).strip()
    return proc.returncode == 0, out.splitlines()[-1] if out else ""


def summary(snapshot: dict | None, service_active: bool) -> list[tuple[str, str, str]]:
    """(label, state, detail) rows for the window; pure so it can be unit-tested."""
    if snapshot is None:
        state = "starting" if service_active else "stopped"
        return [("Host", state, "Start PadBridge to use the tablet")]
    rows = [("Host", "running", f"pid {snapshot.get('pid')}")]
    session = snapshot.get("session")
    if session:
        client = session.get("client") or {}
        name = client.get("name") or client.get("model", "?")
        rtt = session.get("rtt_ms")
        rtt_text = f" · {rtt:.1f} ms" if isinstance(rtt, (int, float)) else ""
        rows.append(
            (
                "Tablet",
                "connected",
                f"{name} · {session.get('route', 'usb')}{rtt_text}",
            )
        )
    else:
        rows.append(("Tablet", "waiting", "Plug it in over USB, or connect wirelessly"))
    for key in COMPONENTS:
        comp = (snapshot.get("components") or {}).get(key, {})
        rows.append((key.capitalize(), comp.get("state", "?"), comp.get("detail", "")))
    return rows


def wireless_subtitle(snapshot: dict | None, on: bool, port: int) -> str:
    """What the wireless switch says about itself; pure so it can be unit-tested."""
    if not on:
        return "Let paired devices connect over your local network"
    state = ((snapshot or {}).get("wireless") or {}) if snapshot else {}
    detail = state.get("detail", "")
    if state.get("state") == "ready":
        return f"On at {detail}. If a firewall is active, allow TCP port {port}"
    if state.get("state") == "failed":
        return f"Not working: {detail}"
    return detail or "On once PadBridge is running"


def main() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    from padbridge import service
    from padbridge.config import DEFAULT_WIRELESS_PORT, ConfigError, load_config
    from padbridge.control import PairingClient
    from padbridge.transport.lan import WirelessSwitch

    try:
        wireless_port = load_config().wireless_port
    except ConfigError:
        wireless_port = DEFAULT_WIRELESS_PORT

    class PairDialog(Adw.Dialog):
        """Compares the 6-digit code with a device (PROTOCOL.md §5.5)."""

        def __init__(self, notify: Callable[[str], object]) -> None:
            super().__init__(title="Pair a device", content_width=420, content_height=480)
            self.report = notify
            self.client: PairingClient | None = None
            self.finished = False
            self.page = Adw.StatusPage(
                icon_name="phone-symbolic",
                title="Waiting for a device",
                description="Open PadBridge on the device, tap Connect wirelessly, "
                "and choose this PC. Both must be on the same network.",
            )
            self.reject = Gtk.Button(label="Different", css_classes=["pill"])
            self.accept = Gtk.Button(label="Same code", css_classes=["pill", "suggested-action"])
            self.reject.connect("clicked", lambda *_: self.answer(False))
            self.accept.connect("clicked", lambda *_: self.answer(True))
            self.buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, visible=False)
            self.buttons.append(self.reject)
            self.buttons.append(self.accept)
            self.page.set_child(self.buttons)
            view = Adw.ToolbarView(content=self.page)
            view.add_top_bar(Adw.HeaderBar())
            self.set_child(view)
            self.connect("closed", self.on_closed)
            threading.Thread(target=self.listen, daemon=True).start()

        def listen(self) -> None:
            try:
                client = PairingClient()
            except OSError as exc:
                GLib.idle_add(self.on_event, {"event": "closed", "detail": str(exc)})
                return
            self.client = client
            if self.finished:
                client.close()
                return
            for event in client.events():
                GLib.idle_add(self.on_event, event)

        def answer(self, accept: bool) -> None:
            self.buttons.set_visible(False)
            self.page.set_description("Now confirm on the device." if accept else "")
            if self.client is not None:
                self.client.answer(accept)

        def on_event(self, event: dict) -> bool:
            kind, detail = event.get("event"), str(event.get("detail", ""))
            if self.finished:
                return False
            if kind == "code":
                code, device = event["code"], event.get("device") or "the device"
                self.page.set_title(f"{code[:3]} {code[3:]}")
                self.page.set_description(
                    GLib.markup_escape_text(f"Does {device} show the same code?")
                )
                self.buttons.set_visible(True)
            elif kind == "failed":
                self.buttons.set_visible(False)
                self.page.set_title("That did not work")
                self.page.set_description(
                    GLib.markup_escape_text(f"{detail}. Try again on the device.")
                )
            elif kind == "paired":
                self.finished = True
                self.report(f"{event.get('device') or 'Device'} paired")
                self.close()
            elif kind == "closed":
                self.buttons.set_visible(False)
                self.page.set_title("Pairing is closed")
                self.page.set_description(GLib.markup_escape_text(detail))
            return False

        def on_closed(self, *_args: object) -> None:
            self.finished = True
            if self.client is not None:
                self.client.close()

    class Window(Adw.ApplicationWindow):
        def __init__(self, app: Adw.Application) -> None:
            super().__init__(application=app, title="PadBridge", default_width=560)
            self.status_file = StatusFile(default_status_path())
            toolbar = Adw.ToolbarView()
            toolbar.add_top_bar(Adw.HeaderBar())
            self.toast = Adw.ToastOverlay()
            page = Adw.PreferencesPage()
            self.status_group = Adw.PreferencesGroup(title="Status")
            self.rows: list[Adw.ActionRow] = []
            page.add(self.status_group)

            actions = Adw.PreferencesGroup(title="Control")
            self.start_btn = self._button("Start", self.on_start_stop)
            actions.add(self._row("PadBridge host", "Runs in the background", self.start_btn))
            self.login = Gtk.Switch(valign=Gtk.Align.CENTER, active=service.is_enabled())
            self.login.connect("notify::active", self.on_login)
            actions.add(self._row("Start at login", "Connect automatically when you log in",
                                  self.login))  # fmt: skip
            self.switch_file = WirelessSwitch()
            self.wireless = Gtk.Switch(valign=Gtk.Align.CENTER, active=self.switch_file.on)
            self.wireless.connect("notify::active", self.on_wireless)
            self.wireless_row = self._row("Wireless", "", self.wireless)
            actions.add(self.wireless_row)
            actions.add(self._row("Pair a device", "Without a cable, by comparing a code",
                                  self._button("Pair", self.on_pair_wireless)))  # fmt: skip
            actions.add(self._row("Pair over USB", "Send a new pairing key through the cable",
                                  self._button("Pair", self.on_pair)))  # fmt: skip
            apk_note = "Install or update the app over USB" if APK.exists() else "Build it first"
            install = self._button("Install", self.on_install)
            install.set_sensitive(APK.exists())
            actions.add(self._row("Tablet app", apk_note, install))
            actions.add(self._row("Logs", "Recent host messages",
                                  self._button("View", self.on_logs)))  # fmt: skip
            page.add(actions)
            self.toast.set_child(page)
            toolbar.set_content(self.toast)
            self.set_content(toolbar)
            self.refresh()
            GLib.timeout_add_seconds(2, self.refresh)

        def _button(self, label: str, handler: Callable) -> Gtk.Button:
            button = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda *_: handler())
            return button

        def _row(self, title: str, subtitle: str, widget: Gtk.Widget) -> Adw.ActionRow:
            row = Adw.ActionRow(title=title, subtitle=subtitle)
            row.add_suffix(widget)
            return row

        def refresh(self) -> bool:
            active = service.is_active()
            snapshot = self.status_file.read() if active else None
            for row in self.rows:
                self.status_group.remove(row)
            self.rows = []
            for label, state, detail in summary(snapshot, active):
                row = Adw.ActionRow(
                    title=f"{label}: {state}", subtitle=GLib.markup_escape_text(detail)
                )
                self.status_group.add(row)
                self.rows.append(row)
            self.start_btn.set_label("Stop" if active else "Start")
            on = self.switch_file.on
            self.wireless.set_active(on)
            self.wireless_row.set_subtitle(
                GLib.markup_escape_text(wireless_subtitle(snapshot, on, wireless_port))
            )
            return True

        def background(self, work: Callable[[], tuple[bool, str]], done: str) -> None:
            def runner() -> None:
                ok, message = work()
                GLib.idle_add(self.notify, done if ok else f"Failed: {message}")

            threading.Thread(target=runner, daemon=True).start()

        def notify(self, text: str) -> bool:
            self.toast.add_toast(Adw.Toast(title=GLib.markup_escape_text(text[:120])))
            self.refresh()
            return False

        def on_start_stop(self) -> None:
            verb = "stop" if service.is_active() else "start"
            if (
                verb == "start"
                and not service.is_enabled()
                and not service.unit_dir().joinpath(service.UNIT_NAME).exists()
            ):
                self.background(lambda: (bool(service.install()), ""), "PadBridge started")
                return
            self.background(lambda: _run("systemctl", "--user", verb, service.UNIT_NAME),
                            f"PadBridge {verb}ed".replace("stoped", "stopped"))  # fmt: skip

        def on_login(self, switch: Gtk.Switch, _param: object) -> None:
            if switch.get_active() == service.is_enabled():
                return
            if switch.get_active():
                self.background(lambda: (bool(service.install()), ""), "Starts at login")
            else:
                self.background(lambda: (service.uninstall() or True, ""), "Login start removed")

        def on_wireless(self, switch: Gtk.Switch, _param: object) -> None:
            if switch.get_active() != self.switch_file.on:
                self.switch_file.set(switch.get_active())
                self.refresh()

        def on_pair_wireless(self) -> None:
            self.wireless.set_active(True)
            PairDialog(self.notify).present(self)

        def on_pair(self) -> None:
            self.background(
                lambda: _run(sys.executable, "-m", "padbridge", "pair"), "Tablet paired"
            )

        def on_install(self) -> None:
            self.background(lambda: _run("adb", "install", "-r", str(APK)), "Tablet app installed")

        def on_logs(self) -> None:
            text = subprocess.run(
                ["journalctl", "--user", "-u", service.UNIT_NAME, "-n", "40", "-o", "cat"],
                capture_output=True, text=True, check=False,
            ).stdout or "No logs yet."  # fmt: skip
            view = Gtk.TextView(editable=False, monospace=True)
            view.get_buffer().set_text(text)
            scroller = Gtk.ScrolledWindow(child=view, min_content_height=400, min_content_width=760)
            dialog = Adw.Window(title="PadBridge logs", transient_for=self, modal=True)
            box = Adw.ToolbarView()
            box.add_top_bar(Adw.HeaderBar())
            box.set_content(scroller)
            dialog.set_content(box)
            dialog.present()

    app = Adw.Application(application_id=APP_ID)
    app.connect("activate", lambda a: Window(a).present())
    return app.run([sys.argv[0]])


__all__ = [
    "__version__",
    "desktop_entry",
    "install_desktop_entry",
    "main",
    "summary",
    "wireless_subtitle",
]
