from padbridge.linux.display.layout import LayoutMemory, read_screen
from padbridge.platform import WINDOWS

LAPTOP = ("eDP-1", "AUO", "panel", "0")
TV = ("HDMI-1", "TCL", "tv", "1")


class Desktop:
    """DisplayConfig stand-in: each new virtual monitor gets a new serial, placed at the right."""

    def __init__(self, *physical):
        self.serial = 0
        self.applies = 0
        self.plug(*(physical or (LAPTOP,)))

    def plug(self, *physical):
        self.serial += 1
        self.specs = [*physical, ("Meta-0", "MetaVendor", "Virtual", f"0x{self.serial:06x}")]
        self.placed = {}
        x = 0
        for i, spec in enumerate(self.specs):
            self.placed[spec[0]] = (x, 0, 1.0, 0, i == 0)
            x += 1920

    def move(self, connector, x, y, scale=1.0):
        self.placed[connector] = (x, y, scale, *self.placed[connector][3:])

    def state(self):
        monitors, logical = [], []
        for spec in self.specs:
            w, h = (1792, 1280) if spec[0] == "Meta-0" else (1920, 1080)
            mode = (f"{w}x{h}", w, h, 60.0, 1.0, [1.0, 2.0], {"is-current": True})
            monitors.append((spec, [mode], {}))
            logical.append((*self.placed[spec[0]], [spec], {}))
        return (self.serial, monitors, logical, {"layout-mode": 1})

    def apply(self, screen, monitors):
        self.applies += 1
        for m in monitors:
            self.placed[screen.connectors[m.id]] = (m.x, m.y, m.scale, m.transform, m.primary)

    def memory(self, path):
        memory = LayoutMemory(path / "layout.json", get_state=self.state, apply=self.apply)
        memory.attach("Meta-0")
        return memory


def test_first_use_leaves_gnomes_placement_and_learns_nothing(tmp_path):
    desk = Desktop()
    desk.memory(tmp_path).poll()
    assert desk.applies == 0 and not (tmp_path / "layout.json").exists()


def test_arrangement_survives_a_new_serial_and_a_host_restart(tmp_path):
    desk = Desktop()
    memory = desk.memory(tmp_path)
    desk.move("Meta-0", 100, 1080)
    memory.poll()
    memory.poll()
    desk.plug(LAPTOP)
    memory.attach("Meta-0")
    assert desk.placed["Meta-0"][:2] == (100, 1080)
    desk.plug(LAPTOP)
    desk.memory(tmp_path)
    assert desk.placed["Meta-0"][:2] == (100, 1080)
    assert WINDOWS or (tmp_path / "layout.json").stat().st_mode & 0o777 == 0o600


def test_each_set_of_displays_has_its_own_arrangement(tmp_path):
    desk = Desktop()
    memory = desk.memory(tmp_path)
    desk.move("Meta-0", 100, 1080)
    memory.poll()
    memory.poll()

    desk.plug(LAPTOP, TV)  # unseen set: the side used last, centred on the primary
    memory.poll()
    assert desk.placed["Meta-0"][:2] == (64, 1080)
    desk.move("HDMI-1", 0, 0)
    desk.move("eDP-1", 1920, 0)
    desk.move("Meta-0", 824, 1080)
    memory.poll()
    memory.poll()

    desk.plug(LAPTOP)
    memory.poll()
    assert desk.placed["Meta-0"][:2] == (100, 1080)
    desk.plug(LAPTOP, TV)
    memory.poll()
    assert [desk.placed[c][0] for c in ("HDMI-1", "eDP-1", "Meta-0")] == [0, 1920, 824]


def test_gnomes_reset_is_not_learned(tmp_path):
    desk = Desktop()
    memory = desk.memory(tmp_path)
    desk.move("Meta-0", 100, 1080)
    memory.poll()
    memory.poll()
    saved = (tmp_path / "layout.json").read_text()
    desk.plug(LAPTOP, TV)
    memory.poll()
    memory.poll()
    assert (tmp_path / "layout.json").read_text() == saved


def test_tablet_left_of_the_desktop_is_normalized_to_the_origin(tmp_path):
    desk = Desktop()
    memory = desk.memory(tmp_path)
    desk.move("Meta-0", 0, 0)
    desk.move("eDP-1", 1792, 0)
    memory.poll()
    memory.poll()
    desk.plug(LAPTOP, TV)
    memory.poll()
    assert min(p[0] for p in desk.placed.values()) == 0
    assert desk.placed["Meta-0"][0] + 1792 == desk.placed["eDP-1"][0]
    assert min(p[1] for p in desk.placed.values()) == 0


def test_scale_is_restored_and_reported_for_touch(tmp_path):
    desk = Desktop()
    memory = desk.memory(tmp_path)
    desk.move("Meta-0", 512, 1080, scale=2.0)
    memory.poll()
    memory.poll()
    assert memory.scale == 2.0
    desk.plug(LAPTOP)
    memory.attach("Meta-0")
    assert desk.placed["Meta-0"][2] == 2.0 and memory.scale == 2.0


def test_mirroring_and_a_lone_tablet_are_left_alone():
    desk = Desktop()
    serial, monitors, logical, props = desk.state()
    mirrored = [(0, 0, 1.0, 0, True, [spec for spec, *_ in monitors], {})]
    assert read_screen((serial, monitors, mirrored, props), "Meta-0") is None
    assert read_screen((serial, monitors[1:], logical[1:], props), "Meta-0") is None


def test_broken_file_and_refused_apply_never_raise(tmp_path):
    (tmp_path / "layout.json").write_text("not json")
    desk = Desktop()
    memory = desk.memory(tmp_path)
    desk.move("Meta-0", 100, 1080)
    memory.poll()
    memory.poll()

    def refuse(screen, monitors):
        raise RuntimeError("refused")

    desk.plug(LAPTOP)
    again = LayoutMemory(tmp_path / "layout.json", get_state=desk.state, apply=refuse)
    again.attach("Meta-0")
    again.poll()


def test_a_change_is_learned_only_once_it_holds_still(tmp_path):
    desk = Desktop()
    memory = LayoutMemory(tmp_path / "layout.json", get_state=desk.state, apply=desk.apply)
    memory.attach("Meta-0")
    desk.move("Meta-0", 100, 1080)
    memory.poll()  # first sight of the change: Settings may still be mid-update
    assert not (tmp_path / "layout.json").exists()
    memory.poll()
    assert (tmp_path / "layout.json").exists()


def test_a_saved_layout_with_two_primaries_is_repaired(tmp_path):
    """Seen on the real desktop (2026-11-23): GNOME refused it, and the tablet stayed right."""
    desk = Desktop()
    memory = desk.memory(tmp_path)
    desk.move("Meta-0", 0, 0)
    desk.move("eDP-1", 1792, 0)
    desk.placed["Meta-0"] = (*desk.placed["Meta-0"][:4], True)  # transient double primary
    memory.poll()
    memory.poll()

    def strict(screen, monitors):
        assert sum(m.primary for m in monitors) == 1, "GNOME: multiple primary monitors"
        desk.apply(screen, monitors)

    desk.plug(LAPTOP)
    again = LayoutMemory(tmp_path / "layout.json", get_state=desk.state, apply=strict)
    again.attach("Meta-0")
    assert desk.placed["Meta-0"][:2] == (0, 0) and desk.placed["eDP-1"][:2] == (1792, 0)
    assert desk.placed["eDP-1"][4] and not desk.placed["Meta-0"][4]
