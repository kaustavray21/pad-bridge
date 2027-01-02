import subprocess
import sys
import threading

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from pathlib import Path

from padbridge.windows import installed


@pytest.fixture
def window(tmp_path, monkeypatch):
    """A process that holds the window's lock."""
    monkeypatch.setattr(installed.platform, "state_dir", lambda: tmp_path)
    python = Path(getattr(sys, "_base_executable", sys.executable)).resolve()
    process = subprocess.Popen([python, "-I", "-c", "input()"], stdin=subprocess.PIPE)
    (tmp_path / "window.lock").write_text(f"{process.pid}\nPadBridge\nPC\n")
    yield process, python.parent
    process.kill()
    process.wait()


def test_the_window_of_the_installed_copy_is_closed(window):
    process, folder = window
    installed.close_window(folder)
    assert process.wait(5) == 0


def test_another_program_with_that_number_is_left_alone(window, tmp_path):
    process, _ = window
    installed.close_window(tmp_path / "elsewhere")
    assert process.poll() is None


def test_something_else_in_the_folder_is_not_replaced(tmp_path):
    target = tmp_path / "PadBridge"
    target.mkdir()
    (target / "mine.txt").write_text("x")
    with pytest.raises(OSError, match="something else"):
        installed.install(tmp_path, target)
    assert (target / "mine.txt").exists()


def test_the_installed_app_gets_no_folders_of_the_python_that_installs_it():
    here = Path(sys.prefix)
    environment = {
        "PATH": rf"C:\Windows;{here}\Scripts;C:\Tools",
        "PYTHONPATH": here.as_posix() + "/Lib/site-packages",
        "GST_REGISTRY_1_0": r"C:\Temp\list.bin",
        "LOCALAPPDATA": r"C:\Local",
    }
    assert installed._without_this_python(environment) == {
        "PATH": r"C:\Windows;C:\Tools", "LOCALAPPDATA": r"C:\Local",
    }  # fmt: skip


def test_the_folder_is_moved_once_the_last_program_has_closed(tmp_path):
    folder, moved = tmp_path / "Konkatter", tmp_path / "PadBridge.old"
    folder.mkdir()
    used = (folder / "used").open("w")
    with pytest.raises(PermissionError):
        installed._move_when_free(folder, moved, 0.2)
    threading.Timer(0.3, used.close).start()
    installed._move_when_free(folder, moved, 5)
    assert moved.exists() and not folder.exists()


def test_start_at_login_survives_the_rename(tmp_path, monkeypatch):
    import winreg

    from padbridge.windows import service

    key = rf"Software\PadBridgeTest{tmp_path.name}"
    monkeypatch.setattr(service, "RUN_KEY", key)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as run:
        old = subprocess.list2cmdline([str(tmp_path / "PadBridge.exe"), "--hidden"])
        winreg.SetValueEx(run, service.UNIT_NAME, 0, winreg.REG_SZ, old)
    try:
        service.keep_at_login(tmp_path / "Konkatter.exe")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as run:
            command = winreg.QueryValueEx(run, service.UNIT_NAME)[0]
        assert command == subprocess.list2cmdline([str(tmp_path / "Konkatter.exe"), "--hidden"])
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
