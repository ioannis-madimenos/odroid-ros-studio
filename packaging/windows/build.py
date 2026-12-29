#!/usr/bin/env python3
"""Builds dist/odroid-ros-studio_<version>_windows_x64_setup.exe, the installer for Windows 10 and 11.

Runs on Linux and on Windows (GitHub Actions does it on Ubuntu for every release). Needs Python 3.10+ with pip and pefile,
NSIS (Ubuntu: sudo apt install nsis) and the internet: Python comes from nuget.org, the libraries from pypi.org.

    python packaging/windows/build.py            version from the VERSION file
    python packaging/windows/build.py v2.1.0     explicit version (a leading "v" is dropped)
    python packaging/windows/build.py --stage    only the folder that would be installed: build/windows
    python packaging/windows/build.py --fast     for trying it out: quick to build, but a bigger file

What the installer brings: python\\ (Python with the libraries, the usual relocatable package), app\\ (this app) and licenses\\.
"""
import hashlib
import io
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STAGE, DIST = ROOT / "build" / "windows", ROOT / "dist"
APP_FILES = ("studio.py", "server.py", "computer.py", "examples.py", "hardware.py", "blocks_api.py", "blocks_runtime.py")
PYTHON, PYTHON_SHA256 = "3.13.17", "dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5"
UNUSED_LIB = ("ensurepip", "idlelib", "turtledemo", "tkinter", "test", "site-packages")
QT_MODULES = {"QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtPrintSupport", "QtWebChannel", "QtWebEngineCore", "QtWebEngineWidgets"}
QT_PLUGINS = {"platforms", "styles", "imageformats", "iconengines", "tls", "networkinformation"}


def get_python(target: Path):
    url = f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg"
    cache = DIST / ".cache" / url.rsplit("/", 1)[1]
    if not cache.exists():
        print(f"Downloading Python {PYTHON} for Windows ...", flush=True)
        with urllib.request.urlopen(url, timeout=120) as r:
            data = r.read()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
    data = cache.read_bytes()
    if hashlib.sha256(data).hexdigest() != PYTHON_SHA256:
        cache.unlink()
        raise SystemExit(f"The Python package from {url} is not the expected one.")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            parts = Path(name).parts
            if parts[0] != "tools" or name.endswith("/") or parts[1] in ("include", "libs") or parts[1] == "Lib" and parts[2] in UNUSED_LIB:
                continue
            out = target.joinpath(*parts[1:])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(z.read(name))


def get_libraries(target: Path):
    print("Downloading the libraries for Windows ...", flush=True)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--target", str(target),
                           "--platform", "win_amd64", "--python-version", PYTHON.rsplit(".", 1)[0], "--only-binary=:all:",
                           "-r", str(ROOT / "requirements.txt"), "-r", str(ROOT / "requirements-desktop.txt")])
    shutil.rmtree(target / "bin", ignore_errors=True)


def slim_qt(qt: Path):
    """PySide6 has everything of Qt. Keep what the window needs: the modules, the DLLs these ask for, and what Qt loads by itself."""
    import pefile

    def dlls(f: Path) -> set:
        pe = pefile.PE(str(f), fast_load=True)
        pe.parse_data_directories([pefile.DIRECTORY_ENTRY[f"IMAGE_DIRECTORY_ENTRY_{x}"] for x in ("IMPORT", "DELAY_IMPORT")])
        found = {e.dll.decode().lower() for kind in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT") for e in getattr(pe, kind, [])}
        pe.close()
        return found

    for d in list(qt.iterdir()):
        if d.is_dir() and d.name not in ("plugins", "resources", "translations"):
            shutil.rmtree(d)
        elif d.suffix == ".pyi" or d.suffix == ".pyd" and d.stem.split(".")[0] not in QT_MODULES or d.suffix == ".exe" and d.stem != "QtWebEngineProcess":
            d.unlink()
    for d in (qt / "plugins").iterdir():
        if d.name not in QT_PLUGINS:
            shutil.rmtree(d)
    for f in [*(qt / "translations").glob("*.qm"), *(qt / "resources").glob("*.debug.*")]:
        f.unlink()
    have = {f.name.lower(): f for f in qt.glob("*.dll")}
    todo, need = [*qt.glob("*.pyd"), *qt.glob("*.exe"), *(qt / "plugins").rglob("*.dll")], set()
    while todo:
        for name in dlls(todo.pop()) & have.keys() - need:
            need.add(name)
            todo.append(have[name])
    for name, f in have.items():
        # others (opengl32sw, d3dcompiler ...) are loaded by name when they are needed
        if name not in need and re.match(r"qt6|pyside6|avcodec|avformat|avutil|swresample|swscale", name):
            f.unlink()


def build_stage(version: str):
    shutil.rmtree(STAGE, ignore_errors=True)
    app, python = STAGE / "app", STAGE / "python"
    app.mkdir(parents=True)
    get_python(python)
    get_libraries(python / "Lib" / "site-packages")
    slim_qt(python / "Lib" / "site-packages" / "PySide6")
    for f in APP_FILES:
        shutil.copy(ROOT / f, app)
    shutil.copytree(ROOT / "static", app / "static")
    shutil.copy(ROOT / "README.md", app)
    (app / "VERSION").write_text(version + "\n")
    (app / ".packaged").touch()              # tells studio.py that everything is there; the installer knows its own folder by it
    shutil.copytree(Path(__file__).with_name("licenses"), STAGE / "licenses")
    (STAGE / "licenses" / "README.txt").write_text(LICENSES, encoding="utf-8")
    size = sum(f.stat().st_size for f in STAGE.rglob("*") if f.is_file())
    longest = max(len(str(f.relative_to(STAGE))) for f in STAGE.rglob("*"))
    print(f"{STAGE}: {size / 1e6:.0f} MB, longest path {longest}", flush=True)
    if longest > 150:                        # with C:\Users\<name>\AppData\Local\Programs\ODROID ROS Studio it must stay below 260
        raise SystemExit("A file name in there is too long for Windows.")
    return size


LICENSES = """ODROID ROS Studio brings these programs along, with their licenses:

Python (PSF License)                               python\\LICENSE.txt
Qt 6 with Qt WebEngine, PySide6 (LGPL 3)           licenses\\LGPL-3.txt and GPL-3.txt. Source: https://code.qt.io
  Qt WebEngine contains Chromium (BSD)             licenses\\Chromium.txt
    with FFmpeg (LGPL 2.1)                         licenses\\LGPL-2.1.txt. Source: https://ffmpeg.org
    and other libraries                            https://doc.qt.io/qt-6/qtwebengine-licensing.html
  opengl32sw.dll is Mesa (MIT)                     licenses\\Mesa.txt
aiohttp, asyncssh, cryptography and others         python\\Lib\\site-packages\\*.dist-info
Monaco Editor, xterm.js (MIT), Blockly (Apache 2)  app\\static\\vendor\\*\\LICENSE

You may replace the Qt files in python\\Lib\\site-packages\\PySide6 by a version of your own.
"""


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    version = (args[0] if args else (ROOT / "VERSION").read_text()).strip().removeprefix("v")
    size = build_stage(version)
    if "--stage" in sys.argv:
        return
    makensis = shutil.which("makensis") or r"C:\Program Files (x86)\NSIS\makensis.exe"
    out = DIST / f"odroid-ros-studio_{version}_windows_x64_setup.exe"
    DIST.mkdir(exist_ok=True)
    numbers = ".".join((re.findall(r"\d+", version) + ["0"] * 4)[:4])
    subprocess.check_call([makensis, "-V2", *(["-DFAST"] if "--fast" in sys.argv else []), f"-DVERSION={version}", f"-DVERSION4={numbers}", f"-DSIZE_KB={size // 1024}", f"-DSTAGE={STAGE}",
                           f"-DICON={ROOT / 'static' / 'icons' / 'odroid-ros-studio.ico'}", f"-DOUT={out}", str(Path(__file__).with_name("installer.nsi"))])
    print(f"Built {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
