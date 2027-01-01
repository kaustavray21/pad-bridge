"""Builds PadBridge for Windows: a folder with PadBridge.exe and its own Python.

    .venv\\Scripts\\python packaging\\windows\\build.py [--install]

--install puts it into this user's Programs folder and the Start menu.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "dist" / "PadBridge"
CAMERA = ROOT / "host/src/padbridge/windows/PadBridgeCamera.dll"  # also for the source copy
# Large parts that PadBridge never loads.
UNUSED = (
    "gstreamer_cli*", "gstreamer_gtk*", "PySide6/qml", "PySide6/translations", "PySide6/*.exe",
    "PySide6/Qt6Quick*", "PySide6/Qt6Qml*", "PySide6/Qt6Designer*", "PySide6/Qt6Pdf*",
    "PySide6/Qt6ShaderTools*", "pip*", "**/__pycache__",
)  # fmt: skip


def run(*command: object) -> None:
    subprocess.run([str(c) for c in command], check=True)


def make_icon(target: Path) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    _app = QGuiApplication([])
    picture = QImage(256, 256, QImage.Format.Format_ARGB32)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    QSvgRenderer(str(ROOT / "host/src/padbridge/windows/gui/icon.svg")).render(painter)
    painter.end()
    if not picture.save(str(target), "ICO"):
        raise SystemExit("could not write the icon")


def build_camera(target: Path) -> None:
    """The DLL that Windows' camera service loads. Needs `pip install ziglang`, a C++ compiler."""
    made = ROOT / "dist" / "camera" / target.name  # the compiler leaves more files beside it
    made.parent.mkdir(parents=True, exist_ok=True)
    run(
        sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu", "-shared", "-O2",
        "-s", "-fno-exceptions", "-fno-rtti", "-fno-threadsafe-statics", "-Wall",
        "-Wno-inconsistent-missing-override", "-Wno-dll-attribute-on-redeclaration", "-o", made,
        ROOT / "packaging/windows/camera/camera.cpp", "-lmfplat", "-lmfsensorgroup", "-lole32",
    )  # fmt: skip
    shutil.copy(made, target)


def build() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    python = DIST / "python"
    skip = shutil.ignore_patterns(
        "__pycache__", "test", "tcl", "tk*", "idlelib", "include", "*.pdb"
    )
    shutil.copytree(Path(os.path.realpath(sys.base_prefix)), python, ignore=skip)
    (python / "Lib/EXTERNALLY-MANAGED").unlink(missing_ok=True)
    exe = python / "python.exe"
    run(exe, "-I", "-m", "ensurepip", "--upgrade")
    wanted = f"{ROOT / 'host'}[windows]"
    run(exe, "-I", "-m", "pip", "install", "--quiet", "--no-warn-script-location", wanted)
    packages = python / "Lib/site-packages"
    for pattern in UNUSED:
        for path in list(packages.glob(pattern)):
            shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
    build_camera(CAMERA)
    shutil.copy(CAMERA, packages / "padbridge/windows")
    shutil.rmtree(python / "Scripts", ignore_errors=True)
    icon = DIST / "PadBridge.ico"
    make_icon(icon)
    compiler = Path(os.environ["SYSTEMROOT"], "Microsoft.NET/Framework64/v4.0.30319/csc.exe")
    run(
        compiler, "/nologo", "/target:winexe", f"/win32icon:{icon}",
        f"/out:{DIST / 'PadBridge.exe'}", "/r:System.Windows.Forms.dll",
        ROOT / "packaging/windows/launcher.cs",
    )  # fmt: skip
    run(exe, "-I", "-m", "compileall", "-q", "-j", "4", packages / "padbridge")
    shutil.copy(ROOT / "LICENSE", DIST)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--camera", action="store_true", help="build only the camera's DLL")
    parser.add_argument("--only-install", action="store_true", help="install the last build")
    args = parser.parse_args()
    if args.camera:
        build_camera(CAMERA)
        return
    if not args.only_install:
        build()
        size = sum(p.stat().st_size for p in DIST.rglob("*") if p.is_file())
        print(f"built {DIST} ({size // 2**20} MB)")
    if args.install or args.only_install:
        from padbridge.windows import installed

        print(f"installed {installed.install(DIST)}")


if __name__ == "__main__":
    main()
