"""The main window: a sidebar of pages that folds away on small windows."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, GLib, Gtk

from padbridge.config import ConfigError, save_settings
from padbridge.gui.text import restart_needed
from padbridge.linux import service
from padbridge.linux.gui.devices import DevicesPage
from padbridge.linux.gui.display import DisplayPage
from padbridge.linux.gui.pages import DiagnosticsPage, SettingsPage
from padbridge.linux.gui.sound import SoundPage
from padbridge.linux.gui.source import HostState, Poller, in_background, read_state, run

PAGES = (
    ("Devices", "tablet-symbolic", DevicesPage),
    ("Display", "video-display-symbolic", DisplayPage),
    ("Sound", "audio-speakers-symbolic", SoundPage),
    ("Settings", "emblem-system-symbolic", SettingsPage),
    ("Diagnostics", "dialog-information-symbolic", DiagnosticsPage),
)


class Window(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, read: Callable[[], HostState] = read_state) -> None:
        super().__init__(
            application=app, title="Konkatter", default_width=860, default_height=600,
            width_request=360, height_request=300,
        )  # fmt: skip
        self._pages = [make(self) for _, _, make in PAGES]
        self._stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self._list = Gtk.ListBox(css_classes=["navigation-sidebar"])
        for (title, icon, _), page in zip(PAGES, self._pages, strict=True):
            self._stack.add_named(page, title)
            line = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6)
            line.append(Gtk.Image(icon_name=icon))
            line.append(Gtk.Label(label=title, xalign=0))
            self._list.append(line)
        self._list.connect("row-selected", self._on_selected)
        self._list.connect("row-activated", lambda *_: self._split.set_show_content(True))

        side = Adw.ToolbarView(content=self._list)
        side.add_top_bar(Adw.HeaderBar())
        self._toast = Adw.ToastOverlay(child=self._stack)
        content = Adw.ToolbarView(content=self._toast)
        content.add_top_bar(Adw.HeaderBar())
        self._banner = Adw.Banner()
        self._banner.connect("button-clicked", lambda *_: self._restart())
        content.add_top_bar(self._banner)
        self._content = Adw.NavigationPage(title="Devices", child=content)
        self._split = Adw.NavigationSplitView(
            sidebar=Adw.NavigationPage(title="Konkatter", child=side),
            content=self._content, min_sidebar_width=220, max_sidebar_width=260,
            show_content=True,
        )  # fmt: skip
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 620sp"))
        narrow.add_setter(self._split, "collapsed", True)
        self.add_breakpoint(narrow)
        self.set_content(self._split)
        self._list.select_row(self._list.get_row_at_index(0))

        self._poller = Poller(self._show, read)
        self._poller.start()
        self.connect("close-request", self._on_close)

    def show_page(self, title: str) -> None:
        self._list.select_row(self._list.get_row_at_index([p[0] for p in PAGES].index(title)))

    def _on_selected(self, _list: Gtk.ListBox, selected: Gtk.ListBoxRow | None) -> None:
        if selected is not None:
            title = PAGES[selected.get_index()][0]
            self._stack.set_visible_child_name(title)
            self._content.set_title(title)

    def save(self, changes: dict[str, str | int]) -> None:
        """Save settings, which the host reads when it starts."""
        try:
            save_settings(changes)
        except ConfigError as exc:
            self.notify_user(f"Not saved: {exc}")
        self.poll()

    def _restart(self) -> None:
        self._banner.set_revealed(False)
        self.background(
            lambda: run("systemctl", "--user", "restart", service.UNIT_NAME), "Konkatter restarted"
        )

    def _show_banner(self, state: HostState) -> None:
        if state.config_error:
            self._banner.set_title(GLib.markup_escape_text(f"Settings: {state.config_error}"))
            self._banner.set_button_label(None)
        else:
            self._banner.set_title("Restart Konkatter to use the new settings")
            # Started by hand, it can only be restarted by hand.
            self._banner.set_button_label("Restart" if state.active else None)
        needed = restart_needed(state.snapshot, state.config)
        self._banner.set_revealed(bool(state.config_error) or needed)

    def _show(self, state: HostState) -> None:
        self._show_banner(state)
        for page in self._pages:
            page.show_state(state)

    def poll(self) -> None:
        self._poller.poll()

    def background(
        self, work: Callable[[], str], done: str, then: Callable[[], object] = lambda: None
    ) -> None:
        """Run ``work``, which returns "" or what went wrong, and tell the user."""

        def finish(problem: str) -> None:
            then()
            self.notify_user(f"Failed: {problem}" if problem else done)

        in_background(work, finish)

    def notify_user(self, text: str) -> None:
        self._toast.add_toast(Adw.Toast(title=GLib.markup_escape_text(text[:160])))
        self.poll()

    def _on_close(self, *_args: object) -> bool:
        self._poller.stop()
        return False
