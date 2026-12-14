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

HERE = Path(__file__).resolve().parent
VENV_PY = HERE / ".venv" / "bin" / "python"


def ensure_env(want_qt: bool):
    """Make sure we run inside ./.venv with the dependencies; set it up on first run."""
    def have(mod):
        try:
            __import__(mod)
            return True
        except ImportError:
            return False

    have_base = have("aiohttp") and have("asyncssh")
    if have_base and (not want_qt or have("PySide6.QtWebEngineWidgets")):
        return
    script, args = str(HERE / "studio.py"), sys.argv[1:]
    in_venv = Path(sys.prefix).resolve() == (HERE / ".venv").resolve()
    venv_ok = VENV_PY.exists() and subprocess.call([str(VENV_PY), "-c", "pass"]) == 0
    if not in_venv and venv_ok:  # e.g. started with the system python: let the venv try first
        os.execv(str(VENV_PY), [str(VENV_PY), script, *args])
    if os.environ.get("STUDIO_BOOTSTRAPPED"):  # we already installed once: don't loop
        if have_base:
            print("The desktop window is not available; opening in the browser instead.", flush=True)
            os.execv(str(VENV_PY), [str(VENV_PY), script, "--browser", *args])
        raise SystemExit("Could not install the dependencies (aiohttp, asyncssh). Run ./install.sh to see why.")
    if not venv_ok:
        print("First run: creating a private Python environment (.venv) ...", flush=True)
        subprocess.check_call([sys.executable, "-m", "venv", "--clear", str(HERE / ".venv")])
    os.environ["STUDIO_BOOTSTRAPPED"] = "1"
    print("Installing dependencies (one time; the desktop window is a ~400 MB download) ...", flush=True)
    subprocess.check_call([str(VENV_PY), "-m", "pip", "install", "--quiet", "-r", str(HERE / "requirements.txt")])
    if want_qt and subprocess.call([str(VENV_PY), "-m", "pip", "install", "--quiet", "-r",
                                    str(HERE / "requirements-desktop.txt")]) != 0:
        print("Could not install the desktop window; using the browser instead.", flush=True)
        args = ["--browser", *args]
    os.execv(str(VENV_PY), [str(VENV_PY), script, *args])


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

    t = threading.Thread(target=run, name="studio-server", daemon=True)
    t.start()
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
        threading.Event().wait()
    except KeyboardInterrupt:
        stop()


def run_desktop():
    if "--no-gpu" in sys.argv or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        # safe mode for broken GPU drivers (and required for headless runs)
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "") + " --disable-gpu").strip()
    from PySide6.QtCore import QUrl, Qt, QStandardPaths
    from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox

    QApplication.setApplicationName("odroid-ros-studio")
    QApplication.setApplicationDisplayName("ODROID ROS Studio")
    QApplication.setDesktopFileName("odroid-ros-studio")
    app = QApplication(sys.argv)
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        icon.addFile(str(HERE / "static" / "icons" / f"odroid-ros-studio-{size}.png"))
    if icon.isNull():
        icon = QIcon(str(HERE / "static" / "icon.svg"))
    app.setWindowIcon(icon)

    url, stop = start_server()

    class Page(QWebEnginePage):
        def acceptNavigationRequest(self, qurl, nav_type, is_main):
            # external links (docs etc.) open in the normal browser
            if qurl.host() not in ("127.0.0.1", "localhost") and qurl.scheme() in ("http", "https"):
                QDesktopServices.openUrl(qurl)
                return False
            return super().acceptNavigationRequest(qurl, nav_type, is_main)

        def createWindow(self, _type):
            helper = QWebEnginePage(self.profile(), self)

            def go(u):
                if u.host() in ("127.0.0.1", "localhost"):
                    self.setUrl(u)
                else:
                    QDesktopServices.openUrl(u)
                helper.deleteLater()
            helper.urlChanged.connect(go)
            return helper

        def javaScriptConsoleMessage(self, level, message, line, source):
            if os.environ.get("STUDIO_DEBUG"):
                print(f"[js] {message} ({source}:{line})", flush=True)

    data_dir = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or
                    Path.home() / ".local/share/odroid-ros-studio")
    profile = QWebEngineProfile("odroid-ros-studio")
    profile.setPersistentStoragePath(str(data_dir / "web"))
    profile.setCachePath(str(data_dir / "cache"))
    s = profile.settings()
    s.setAttribute(QWebEngineSettings.JavascriptCanAccessClipboard, True)
    s.setAttribute(QWebEngineSettings.JavascriptCanPaste, True)
    s.setAttribute(QWebEngineSettings.LocalStorageEnabled, True)
    s.setAttribute(QWebEngineSettings.FullScreenSupportEnabled, True)
    profile.downloadRequested.connect(lambda item: item.accept())

    class Window(QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("ODROID ROS Studio")
            self.setWindowIcon(icon)
            self.resize(1480, 920)
            self.view = QWebEngineView(self)
            self.page = Page(profile, self.view)
            self.view.setPage(self.page)
            self.view.setContextMenuPolicy(Qt.NoContextMenu)
            self.setCentralWidget(self.view)
            if os.environ.get("STUDIO_DEBUG"):
                self.view.loadFinished.connect(lambda ok: print(f"[studio] page loaded: {ok}", flush=True))
            self.view.load(QUrl(url))
            self._closing_ok = False
            QShortcut(QKeySequence("F11"), self, activated=self.toggle_full)
            QShortcut(QKeySequence("Ctrl+="), self, activated=lambda: self.view.setZoomFactor(self.view.zoomFactor() + 0.1))
            QShortcut(QKeySequence("Ctrl+-"), self, activated=lambda: self.view.setZoomFactor(max(0.5, self.view.zoomFactor() - 0.1)))
            QShortcut(QKeySequence("Ctrl+0"), self, activated=lambda: self.view.setZoomFactor(1.0))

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
                        parts.append(f"{running} job(s) are still running on the board and will be stopped")
                    ans = QMessageBox.question(self, "Quit ODROID ROS Studio?", ".\n".join(parts) + ".\n\nQuit anyway?",
                                               QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                    if ans != QMessageBox.Yes:
                        return
                self._closing_ok = True
                self.close()
            self.page.runJavaScript("window.studioQuitInfo ? window.studioQuitInfo() : [0, 0]", 0, decide)

    win = Window()
    win.show()

    # quit cleanly on Ctrl+C / SIGTERM (Qt's loop must hand control back to Python now and then)
    import signal
    from PySide6.QtCore import QTimer

    def on_signal(*_):
        if os.environ.get("STUDIO_DEBUG"):
            print("[studio] signal received, quitting", flush=True)
        win._closing_ok = True
        app.quit()
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    if os.environ.get("STUDIO_AUTOCLOSE"):  # for automated tests
        QTimer.singleShot(int(os.environ["STUDIO_AUTOCLOSE"]) * 1000, win.close)
    tick = QTimer()
    tick.timeout.connect(lambda: None)
    tick.start(300)

    code = app.exec()
    if os.environ.get("STUDIO_DEBUG"):
        print("[studio] event loop ended", flush=True)
    # Qt WebEngine aborts if the profile is destroyed before its page: tear down in order.
    from PySide6.QtCore import QCoreApplication, QEvent
    win.view.setPage(QWebEnginePage(win.view))  # detach our page from the view
    win.page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    stop()
    sys.stdout.flush()
    os._exit(code)


def main():
    browser = "--browser" in sys.argv
    ensure_env(want_qt=not browser)
    if browser:
        run_browser()
        return
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
    except ImportError:
        print("Qt WebEngine not available; opening in the browser instead.", flush=True)
        run_browser()
        return
    run_desktop()


if __name__ == "__main__":
    main()
