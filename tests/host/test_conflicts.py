import pytest
from padbridge.linux.display.conflicts import WOBBLY_WINDOWS, desktop_warning


@pytest.mark.parametrize(
    ("info", "warns"), [({"state": 1.0}, True), ({"state": 2.0}, False), ({}, False)]
)
def test_warns_only_while_wobbly_windows_is_active(info, warns):
    warning = desktop_warning(lambda uuid: info)
    assert (WOBBLY_WINDOWS in warning) is warns
    assert bool(warning) is warns


def test_unreachable_shell_is_not_a_warning():
    def fail(uuid):
        raise RuntimeError("no shell")

    assert desktop_warning(fail) == ""
