import pytest
from padbridge.input.typing import Typist, keysym_of


class Keys:
    def __init__(self):
        self.calls = []

    def type_key(self, keysym, pressed):
        self.calls.append((keysym, pressed))


def test_text_becomes_presses_and_releases():
    keys = Keys()
    Typist(keys).text("aB\n€")
    assert [k for k, down in keys.calls if down] == [0x61, 0x42, 0xFF0D, 0x10020AC]
    assert keys.calls[:2] == [(0x61, True), (0x61, False)]


@pytest.mark.parametrize("text", ["", None, 3, "a\x1b", "x" * 5000])
def test_bad_text_types_nothing(text):
    keys = Keys()
    with pytest.raises(ValueError):
        Typist(keys).text(text)
    assert keys.calls == []


def test_held_keys_are_released_on_disconnect():
    keys = Keys()
    typist = Typist(keys)
    typist.key(0xFF08, True)
    typist.key(0xFF0D, False)  # never pressed
    typist.release_all()
    assert keys.calls == [(0xFF08, True), (0xFF08, False)]


@pytest.mark.parametrize(("keysym", "pressed"), [("a", True), (0, True), (True, True), (97, 1)])
def test_bad_keys_are_refused(keysym, pressed):
    with pytest.raises(ValueError):
        Typist(Keys()).key(keysym, pressed)


def test_keysyms():
    assert [keysym_of(c) for c in "~é\t"] == [0x7E, 0xE9, 0xFF09]
