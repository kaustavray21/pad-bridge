"""Smoke checks: the checkout is complete and the host Python runtime is usable."""

import json
import sys

import pytest

pytestmark = pytest.mark.smoke

REQUIRED_PATHS = [
    "README.md",
    "PROJECT_CONTEXT.json",
    "CUSTOM_PAD_DISPLAY_TOUCH_TV_PLAN.md",
    "host",
    "android",
    "protocol/PROTOCOL.md",
    "tests",
]


@pytest.mark.parametrize("relpath", REQUIRED_PATHS)
def test_repository_layout(repo_root, relpath):
    assert (repo_root / relpath).exists(), f"missing {relpath}"


def test_project_context_is_valid_json(repo_root):
    data = json.loads((repo_root / "PROJECT_CONTEXT.json").read_text())
    assert data["project"]["name"] == "PadBridge"


def test_python_version():
    assert sys.version_info >= (3, 12)


def test_gstreamer_initialises():
    gi = pytest.importorskip("gi", reason="PyGObject not installed (apt: python3-gi)")
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst

    Gst.init(None)
    assert Gst.version()[0] == 1


def test_host_package_imports_and_reports_version():
    import padbridge
    from padbridge.cli import version_string

    assert version_string().startswith(f"padbridge {padbridge.__version__}")
