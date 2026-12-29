#!/usr/bin/env python3
"""ODROID ROS Studio - desktop app.

Starts the backend inside this process (on a random localhost port) and shows the UI in a
native window (Qt WebEngine). If Qt is not installed it falls back to your web browser.

    python3 studio.py            # desktop window
    python3 studio.py --browser  # use the web browser instead
    python3 studio.py --no-gpu   # if the window stays blank or crashes (GPU driver problems)
"""
from __future__ import annotations

import asyncio
import os
import secrets
import subprocess
import sys
import threading
from pathlib import Path

import computer
from computer import WINDOWS

HERE = Path(__file__).resolve().parent
VENV_PY = computer.venv_python(HERE / ".venv")
# a per-user environment with a modern Qt, for systems whose own Qt WebEngine is too old (Ubuntu 22.04)
USER_VENV = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "odroid-ros-studio" / "venv"
QT_PACKAGES = ["PySide6-Essentials>=6.6", "PySide6-WebEngine>=6.12"]


QT_BINDINGS = ("PySide6", "PyQt6", "PyQt5")


def have(mod):
    try:
        __import__(mod)
        return True
    except ImportError:
        return False


def have_qt():
    return any(have(f"{b}.QtWebEngineWidgets") for b in QT_BINDINGS)


def ensure_env(want_qt: bool):
    """Make sure the dependencies are importable.

    Installed from the .deb (marker file `.packaged`): use the system's Python packages.
    Run from a source checkout: use ./.venv, creating it on first run.
    """
    have_base = have("aiohttp") and have("asyncssh")
    if (HERE / ".packaged").exists():
        if WINDOWS:                          # the installer brings everything
            try:
                import aiohttp, asyncssh  # noqa: E401, F401
                if want_qt:
                    import PySide6.QtWebEngineWidgets  # noqa: F401
            except ImportError as exc:
                raise SystemExit(f"Some files of the app are missing. Please install ODROID ROS Studio again.\n\n({exc})")
            return
        if not have_base:
            raise SystemExit("Missing Python packages. Install them with:\n"
                             "  sudo apt install python3-aiohttp python3-asyncssh")
        return  # without Qt, main() falls back to the browser
    if WINDOWS and "WindowsApps" in sys.base_prefix:
        raise SystemExit("Python from the Microsoft Store hides the files that programs write. Please install Python from\n"
                         "https://www.python.org/downloads/ (or: winget install Python.Python.3.13) and delete the folder .venv, if there is one.")
    if have_base and (not want_qt or have_qt()):
        return
    script, args = str(HERE / "studio.py"), sys.argv[1:]
    in_venv = Path(sys.prefix).resolve() == (HERE / ".venv").resolve()
    venv_ok = VENV_PY.exists() and subprocess.call([str(VENV_PY), "-c", "pass"], **computer.QUIET) == 0
    if not in_venv and venv_ok:  # e.g. started with the system python: let the venv try first
        computer.restart([VENV_PY, script, *args])
    if os.environ.get("STUDIO_BOOTSTRAPPED"):  # we already installed once: don't loop
        if have_base:
            print("The desktop window is not available; opening in the browser instead.", flush=True)
            os.environ.update({"STUDIO_HINT": "no_window"} if WINDOWS else {})
            computer.restart([VENV_PY, script, "--browser", *args])
        raise SystemExit(f"Could not install the dependencies (aiohttp, asyncssh). Run {'install.ps1' if WINDOWS else './install.sh'} to see why.")
    if not venv_ok:
        print("First run: creating a private Python environment (.venv) ...", flush=True)
        subprocess.check_call([sys.executable, "-m", "venv", "--clear", str(HERE / ".venv")], **(computer.QUIET if computer.WINDOWLESS else {}))
    quiet = computer.QUIET if computer.WINDOWLESS else {}
    os.environ["STUDIO_BOOTSTRAPPED"] = "1"
    print("Installing dependencies (one time; the desktop window is a ~400 MB download) ...", flush=True)
    subprocess.check_call([str(VENV_PY), "-m", "pip", "install", "--quiet", "-r", str(HERE / "requirements.txt")], **quiet)
    if want_qt and subprocess.call([str(VENV_PY), "-m", "pip", "install", "--quiet", "-r",
                                    str(HERE / "requirements-desktop.txt")], **quiet) != 0:
        print("Could not install the desktop window; using the browser instead.", flush=True)
        args = ["--browser", *args]
        os.environ.update({"STUDIO_HINT": "no_window"} if WINDOWS else {})
    computer.restart([VENV_PY, script, *args])


def install_window():
    """odroid-ros-studio --install-window: put a modern Qt WebEngine into USER_VENV (about 400 MB)."""
    if WINDOWS:
        raise SystemExit("This is only for Linux. On Windows the desktop window comes with the installer, or with install.ps1.")
    print(f"Installing the desktop window into {USER_VENV} (one-time download, about 400 MB) ...", flush=True)
    if subprocess.call([sys.executable, "-m", "venv", "--system-site-packages", str(USER_VENV)]) != 0:
        raise SystemExit("Could not create the environment. On Ubuntu install python3-venv first:\n"
                         "  sudo apt install python3-venv")
    py = str(USER_VENV / "bin" / "python")
    subprocess.check_call([py, "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    subprocess.check_call([py, "-m", "pip", "install", "--quiet", *QT_PACKAGES])
    print("Done. Start ODROID ROS Studio from the menu as usual.", flush=True)


def load_qt():
    """The Qt classes we need, from whichever binding is installed (PySide6, PyQt6 or PyQt5)."""
    import importlib
    from types import SimpleNamespace
    for b in QT_BINDINGS:
        try:
            mod = lambda m: importlib.import_module(f"{b}.{m}")  # noqa: E731
            core, gui, widgets, webw = mod("QtCore"), mod("QtGui"), mod("QtWidgets"), mod("QtWebEngineWidgets")
            webc = webw if b == "PyQt5" else mod("QtWebEngineCore")
        except ImportError:
            continue
        return SimpleNamespace(
            binding=b, core=core, QUrl=core.QUrl, Qt=core.Qt, QStandardPaths=core.QStandardPaths,
            QTimer=core.QTimer, QCoreApplication=core.QCoreApplication, QEvent=core.QEvent,
            QDesktopServices=gui.QDesktopServices, QIcon=gui.QIcon, QKeySequence=gui.QKeySequence,
            QShortcut=getattr(gui, "QShortcut", None) or widgets.QShortcut,
            QApplication=widgets.QApplication, QMainWindow=widgets.QMainWindow, QMessageBox=widgets.QMessageBox,
            QWebEngineView=webw.QWebEngineView, QWebEnginePage=webc.QWebEnginePage,
            QWebEngineProfile=webc.QWebEngineProfile, QWebEngineSettings=webc.QWebEngineSettings)
    return None


def qt_platform_ok() -> bool:
    """Qt 6 on X11 aborts at start without libxcb-cursor; on Wayland prefer the native backend."""
    import ctypes.util
    if WINDOWS:
        return True
    if os.environ.get("QT_QPA_PLATFORM"):
        return True
    if os.environ.get("WAYLAND_DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "wayland;xcb"
        return True
    return ctypes.util.find_library("xcb-cursor") is not None


def qenum(cls, scope, name):
    """Qt enum value that works with scoped (Qt6) and unscoped (Qt5) enums."""
    try:
        return getattr(getattr(cls, scope), name)
    except AttributeError:
        return getattr(cls, name)


def start_server():
    """Start the backend on its own thread; returns (url, stop)."""
    import server
    token = secrets.token_urlsafe(24)
    sock = server.bind_socket(0)
    ready = threading.Event()
    holder = {}

    def run():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        holder["loop"], holder["stop"] = loop, asyncio.Event()
        loop.run_until_complete(server.serve(sock, token, ready, holder["stop"]))

    if WINDOWS:
        threading.stack_size(8 * 1024 * 1024)        # as on Linux: long programs are nested deeply
    t = threading.Thread(target=run, name="studio-server", daemon=True)
    t.start()
    threading.stack_size(0)
    if not ready.wait(15):
        raise SystemExit("The backend did not start.")

    def stop():
        if "loop" in holder:
            holder["loop"].call_soon_threadsafe(holder["stop"].set)
            t.join(6)

    return f"http://127.0.0.1:{sock.getsockname()[1]}/?token={token}", stop


def run_browser():
    import webbrowser
    url, stop = start_server()
    print(f"\n  ODROID ROS Studio\n  Open: {url}\n  (Ctrl+C to quit)\n", flush=True)
    webbrowser.open(url)
    try:
        while not threading.Event().wait(0.5):       # Windows notices Ctrl+C only between two waits
            pass
    except KeyboardInterrupt:
        stop()


def run_desktop(qt):
    if "--no-gpu" in sys.argv or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        # safe mode for broken GPU drivers (and required for headless runs)
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "") + " --disable-gpu").strip()
    Q = qt
    WA = lambda n: qenum(Q.QWebEngineSettings, "WebAttribute", n)  # noqa: E731
    MB = lambda n: qenum(Q.QMessageBox, "StandardButton", n)  # noqa: E731
    debug = bool(os.environ.get("STUDIO_DEBUG"))
    if WINDOWS:                                      # else the taskbar takes us for Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(computer.WINDOWS_APP_ID + (".safe-mode" if "--no-gpu" in sys.argv else "")))
    if debug:
        print(f"[studio] Qt binding: {Q.binding}", flush=True)

    # Qt WebEngine (required on Qt 5) needs shared OpenGL contexts, set before the application exists
    try:
        Q.QCoreApplication.setAttribute(qenum(Q.Qt, "ApplicationAttribute", "AA_ShareOpenGLContexts"))
    except AttributeError:
        pass
    Q.QApplication.setApplicationName("odroid-ros-studio")
    Q.QApplication.setApplicationDisplayName("ODROID ROS Studio")
    Q.QApplication.setDesktopFileName("odroid-ros-studio")
    app = Q.QApplication(sys.argv)
    icon = Q.QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        f = HERE / "static" / "icons" / f"odroid-ros-studio-{size}.png"
        if f.exists():
            icon.addFile(str(f))
    if icon.isNull():
        icon = Q.QIcon(str(HERE / "static" / "icon.svg"))
    app.setWindowIcon(icon)

    url, stop = start_server()

    class Page(Q.QWebEnginePage):
        def acceptNavigationRequest(self, qurl, nav_type, is_main):
            # external links (docs etc.) open in the normal browser
            if qurl.host() not in ("127.0.0.1", "localhost") and qurl.scheme() in ("http", "https"):
                Q.QDesktopServices.openUrl(qurl)
                return False
            return super().acceptNavigationRequest(qurl, nav_type, is_main)

        def createWindow(self, _type):
            helper = Q.QWebEnginePage(self.profile(), self)

            def go(u):
                if u.host() in ("127.0.0.1", "localhost"):
                    self.setUrl(u)
                else:
                    Q.QDesktopServices.openUrl(u)
                helper.deleteLater()
            helper.urlChanged.connect(go)
            return helper

        def javaScriptConsoleMessage(self, level, message, line, source):
            if debug:
                print(f"[js] {message} ({source}:{line})", flush=True)

    loc = qenum(Q.QStandardPaths, "StandardLocation", "AppLocalDataLocation")      # the same folder as AppDataLocation, except on Windows
    data_dir = Path(Q.QStandardPaths.writableLocation(loc) or Path.home() / ".local/share/odroid-ros-studio")
    profile = Q.QWebEngineProfile("odroid-ros-studio")
    profile.setPersistentStoragePath(str(data_dir / "web"))
    profile.setCachePath(str(data_dir / "cache"))
    s = profile.settings()
    for attr in ("JavascriptCanAccessClipboard", "JavascriptCanPaste", "LocalStorageEnabled", "FullScreenSupportEnabled"):
        try:
            s.setAttribute(WA(attr), True)
        except AttributeError:
            pass
    profile.downloadRequested.connect(lambda item: item.accept())

    class Window(Q.QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("ODROID ROS Studio")
            self.setWindowIcon(icon)
            self.resize(1480, 920)
            screen, self.small_screen = app.primaryScreen(), False
            if WINDOWS and screen:                   # Windows does not make a window fit by itself
                room = screen.availableGeometry()
                self.small_screen = room.width() < 1500 or room.height() < 960
                self.resize(min(1480, room.width() - 40), min(920, room.height() - 60))
            self.view = Q.QWebEngineView(self)
            self.page = Page(profile, self.view)
            self.view.setPage(self.page)
            self.view.setContextMenuPolicy(qenum(Q.Qt, "ContextMenuPolicy", "NoContextMenu"))
            self.setCentralWidget(self.view)
            if debug:
                self.view.loadFinished.connect(lambda ok: print(f"[studio] page loaded: {ok}", flush=True))
            self.view.load(Q.QUrl(url))
            self._closing_ok = False
            zoom = self.view.setZoomFactor
            for keys, fn in (("F11", self.toggle_full), ("Ctrl+=", lambda: zoom(self.view.zoomFactor() + 0.1)),
                             ("Ctrl+-", lambda: zoom(max(0.5, self.view.zoomFactor() - 0.1))), ("Ctrl+0", lambda: zoom(1.0))):
                sc = Q.QShortcut(Q.QKeySequence(keys), self)
                sc.activated.connect(fn)

        def toggle_full(self):
            self.showNormal() if self.isFullScreen() else self.showFullScreen()

        def closeEvent(self, event):
            if self._closing_ok:
                event.accept()
                return
            event.ignore()

            def decide(result):
                unsaved, running = (result or [0, 0]) if isinstance(result, list) else (0, 0)
                if unsaved or running:
                    parts = []
                    if unsaved:
                        parts.append(f"{unsaved} file(s) have unsaved changes")
                    if running:
                        parts.append(f"{running} job(s) are still running on the robot and will be stopped")
                    ans = Q.QMessageBox.question(self, "Quit ODROID ROS Studio?", ".\n".join(parts) + ".\n\nQuit anyway?",
                                                 MB("Yes") | MB("No"), MB("No"))
                    if ans != MB("Yes"):
                        return
                self._closing_ok = True
                self.close()
            self.page.runJavaScript("window.studioQuitInfo ? window.studioQuitInfo() : [0, 0]", 0, decide)

    win = Window()
    win.showMaximized() if win.small_screen else win.show()

    # quit cleanly on Ctrl+C / SIGTERM (Qt's loop must hand control back to Python now and then)
    import signal

    def on_signal(*_):
        win._closing_ok = True
        app.quit()
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    if os.environ.get("STUDIO_AUTOCLOSE"):  # for automated tests
        Q.QTimer.singleShot(int(os.environ["STUDIO_AUTOCLOSE"]) * 1000, win.close)
    tick = Q.QTimer()
    tick.timeout.connect(lambda: None)
    tick.start(300)

    code = (getattr(app, "exec", None) or app.exec_)()
    if debug:
        print("[studio] event loop ended", flush=True)
    # Qt WebEngine aborts if the profile is destroyed before its page: tear down in order.
    try:
        win.view.setPage(Q.QWebEnginePage(win.view))  # detach our page from the view
        win.page.deleteLater()
        Q.QCoreApplication.sendPostedEvents(None, qenum(Q.QEvent, "Type", "DeferredDelete"))
        app.processEvents()
    except Exception:
        pass
    stop()
    if sys.stdout:
        sys.stdout.flush()
    os._exit(code)


def main():
    browser = "--browser" in sys.argv
    ensure_env(want_qt=not browser)
    if browser:
        run_browser()
        return
    if "--install-window" in sys.argv:
        install_window()
        return
    qt = load_qt()
    if WINDOWS and qt is None:
        os.environ["STUDIO_HINT"] = "no_window"
        print("The desktop window is not installed (install.ps1 adds it); opening in the browser instead.", flush=True)
        run_browser()
        return
    if qt is None or qt.binding == "PyQt5":
        # Qt 5's WebEngine (Chromium 87) can't run the editor: prefer the per-user modern Qt, else the browser
        upy = USER_VENV / "bin" / "python"
        if upy.exists() and not os.environ.get("STUDIO_USER_VENV"):
            os.environ["STUDIO_USER_VENV"] = "1"
            os.execv(str(upy), [str(upy), str(HERE / "studio.py"), *sys.argv[1:]])
        os.environ["STUDIO_HINT"] = "old_qt"
        print("This system's Qt WebEngine is missing or too old for the editor; opening in the browser.\n"
              "For the desktop window run once:  odroid-ros-studio --install-window", flush=True)
        run_browser()
        return
    if qt is not None and qt.binding != "PyQt5" and not qt_platform_ok():
        os.environ["STUDIO_HINT"] = "xcb_cursor"
        print("The desktop window needs libxcb-cursor0: sudo apt install libxcb-cursor0\n"
              "Opening in the browser for now.", flush=True)
        run_browser()
        return
    if qt is None:
        print("Qt WebEngine is not installed; opening in the browser instead.\n"
              "(Ubuntu: sudo apt install python3-pyqt6.qtwebengine  or  python3-pyqt5.qtwebengine)", flush=True)
        run_browser()
        return
    run_desktop(qt)


def main_windows():
    """Started from the menu there is no console: what goes wrong goes into a log file, and why the app can't start into a small window."""
    if sys.stdout and sys.stderr:
        return main()
    try:
        computer.log_file().parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(computer.log_file(), "w", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        pass                                         # print() is silent then
    try:
        main()
    except Exception as exc:                         # noqa: BLE001
        import traceback
        traceback.print_exc()
        why = f"{type(exc).__name__}: {exc}\n\nMore about it is in {computer.log_file()}"
    except SystemExit as exc:
        if not isinstance(exc.code, str):
            raise
        print(exc.code, flush=True)
        why = exc.code
    else:
        return
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, why, "ODROID ROS Studio", 0x10)
    sys.exit(1)


if __name__ == "__main__":
    main_windows() if WINDOWS else main()
