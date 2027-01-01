import io
import sys
import xml.etree.ElementTree as ET
import zipfile

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

import hashlib

from padbridge.windows import driver


def archive(names):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name in names:
            z.writestr(name, "x")
    return data.getvalue()


def test_the_settings_offer_the_tablets_sizes_and_one_monitor():
    root = ET.fromstring(driver.settings_xml().encode())
    sizes = [(r.findtext("width"), r.findtext("height")) for r in root.iter("resolution")]
    assert ("1792", "1280") in sizes
    assert root.findtext("monitors/count") == "1"


def test_another_download_is_refused_and_leaves_nothing(tmp_path):
    with pytest.raises(driver.DriverError, match="checksum"):
        driver.unpack(archive(driver.FILES), tmp_path / "driver")
    assert not (tmp_path / "driver").exists()


def test_only_the_known_files_are_unpacked(tmp_path, monkeypatch):
    data = archive([*driver.FILES, "../evil.exe", "extra.dll"])
    monkeypatch.setattr(driver, "SHA256", hashlib.sha256(data).hexdigest())
    driver.unpack(data, tmp_path / "driver")
    found = {p.name for p in tmp_path.rglob("*") if p.is_file()}
    assert found == {*driver.FILES, "vdd_settings.xml"}


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """Everything that would change this PC is replaced."""
    done = []
    monkeypatch.setattr(driver, "folder", lambda: tmp_path / "driver")
    monkeypatch.setattr(driver, "devices", lambda: [])
    monkeypatch.setattr(driver, "download", lambda: b"")
    monkeypatch.setattr(driver, "make_restore_point", lambda: done.append("restore point"))
    monkeypatch.setattr(driver, "unpack", lambda data, target: done.append("unpack"))
    monkeypatch.setattr(driver, "create_device", lambda inf: done.append("device"))
    return done


def test_without_a_restore_point_nothing_is_installed(machine, monkeypatch):
    def refuse():
        raise driver.DriverError("off")

    monkeypatch.setattr(driver, "make_restore_point", refuse)
    with pytest.raises(driver.DriverError, match="off"):
        driver.install(lambda text: None)
    assert machine == []


def test_an_installed_driver_is_left_alone(machine, monkeypatch):
    monkeypatch.setattr(driver, "devices", lambda: [(r"ROOT\DISPLAY\0000", "oem1.inf")])
    with pytest.raises(driver.DriverError, match="already"):
        driver.install(lambda text: None)
    with pytest.raises(driver.DriverError, match="did not install"):
        driver.remove(lambda text: None)
    assert machine == []
