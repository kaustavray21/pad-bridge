import pytest
from padbridge.input.touch import TouchInjector


class FakeBackend:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def touch_down(self, slot, x, y):
        if self.fail:
            raise RuntimeError("Session not started")
        self.calls.append(("down", slot, x, y))

    def touch_motion(self, slot, x, y):
        self.calls.append(("motion", slot, x, y))

    def touch_up(self, slot):
        self.calls.append(("up", slot))


@pytest.mark.parametrize(
    ("x", "y", "expected"),
    [
        (0.0, 0.0, (0.0, 0.0)),
        (0.5, 0.5, (640.0, 360.0)),
        (0.25, 0.75, (320.0, 540.0)),
        (1.0, 1.0, (1279.5, 719.5)),  # stays inside the monitor
        (-0.2, 1.7, (0.0, 719.5)),  # clamped
    ],
)
def test_normalized_coordinates_map_to_monitor_pixels(x, y, expected):
    assert TouchInjector(FakeBackend(), 1280, 720).to_monitor(x, y) == expected


def test_tap_and_drag_sequence():
    backend = FakeBackend()
    inj = TouchInjector(backend, 1280, 720)
    inj.apply([{"id": 0, "action": "down", "x": 0.5, "y": 0.5}])
    inj.apply([{"id": 0, "action": "move", "x": 0.6, "y": 0.5}])
    inj.apply([{"id": 0, "action": "up", "x": 0.6, "y": 0.5}])
    assert backend.calls == [("down", 0, 640.0, 360.0), ("motion", 0, 768.0, 360.0), ("up", 0)]
    assert inj.active == set()


def test_multi_touch_and_release_all_on_disconnect():
    backend = FakeBackend()
    inj = TouchInjector(backend, 1280, 720)
    inj.apply([{"id": 0, "action": "down", "x": 0.1, "y": 0.1},
               {"id": 1, "action": "down", "x": 0.9, "y": 0.9}])  # fmt: skip
    inj.release_all()
    assert backend.calls[-2:] == [("up", 0), ("up", 1)]
    assert inj.active == set()


def test_orphan_move_and_up_are_ignored_and_repeated_down_restarts_contact():
    backend = FakeBackend()
    inj = TouchInjector(backend, 1280, 720)
    assert inj.apply([{"id": 3, "action": "move", "x": 0.5, "y": 0.5},
                      {"id": 3, "action": "up", "x": 0.5, "y": 0.5}]) == 0  # fmt: skip
    inj.apply([{"id": 0, "action": "down", "x": 0, "y": 0}])
    inj.apply([{"id": 0, "action": "down", "x": 0, "y": 0}])
    assert [c[0] for c in backend.calls] == ["down", "up", "down"]


@pytest.mark.parametrize(
    "contact",
    [{"id": 40, "action": "down", "x": 0, "y": 0}, {"id": 0, "action": "press", "x": 0, "y": 0},
     {"id": "a", "action": "down", "x": 0, "y": 0}],
)  # fmt: skip
def test_malformed_contacts_raise_value_error(contact):
    with pytest.raises(ValueError):
        TouchInjector(FakeBackend(), 1280, 720).apply([contact])


def test_prime_touches_far_outside_every_monitor_and_lifts():
    from padbridge.input.touch import MAX_SLOT, PRIME_AT, TouchInjector

    calls = []

    class Backend:
        def touch_down(self, slot, x, y):
            calls.append(("down", slot, x, y))

        def touch_up(self, slot):
            calls.append(("up", slot))

    TouchInjector(Backend(), 1792, 1280).prime()
    assert calls == [("down", MAX_SLOT, PRIME_AT, PRIME_AT), ("up", MAX_SLOT)]
    assert PRIME_AT < -50_000
