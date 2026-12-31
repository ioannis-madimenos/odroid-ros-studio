"""Uses the real app in an invisible window, like a person would.   python tests/ui_test.py [--wizard | --missions | --editor | --shell ...] [name ...]

Skips itself when Qt WebEngine is not installed. Nothing outside a temporary folder is touched.
"""
import importlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu --autoplay-policy=no-user-gesture-required --disable-audio-output")
try:
    from PySide6.QtCore import QEvent, QEventLoop, QPointF, Qt, QTimer, QUrl
    from PySide6.QtGui import QKeyEvent, QMouseEvent
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication
except ImportError:
    try:
        from PyQt6.QtCore import QEvent, QEventLoop, QPointF, Qt, QTimer, QUrl
        from PyQt6.QtGui import QKeyEvent, QMouseEvent
        from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        print("skipped: Qt WebEngine is not installed")
        sys.exit(0)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_cases  # noqa: E402

for _f in sorted(os.listdir(os.path.dirname(os.path.abspath(__file__)))):      # tests/ui_<group>.py: CASES = {name: code}
    if _f.startswith("ui_") and _f.endswith(".py") and _f not in ("ui_test.py", "ui_cases.py"):
        ui_cases.GROUPS.setdefault(_f[3:-3], {}).update(importlib.import_module(_f[:-3]).CASES)

HELP = r"""
window.sleep = (ms) => new Promise((r) => setTimeout(r, ms));
window.until = async (f, ms = 8000, what = f) => { const t = Date.now(); for (;;) { const x = await f(); if (x) return x; if (Date.now() - t > ms * 5) throw new Error("waited too long for " + what); await new Promise((r) => setTimeout(r, 40)); } };      // five times longer than it should take: a busy computer is not a fault
window.must = (x, what) => { if (!x) throw new Error("not true: " + what); };
window.same = (a, b, what = "") => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(what + " expected " + JSON.stringify(b) + " but got " + JSON.stringify(a)); };
window.openText = async (name, text) => { loadProgram(name, LangProgram(text)); await sleep(80); await saveProgram(); await sleep(150); };
window.typesNow = () => BK.ws.getAllBlocks(false).filter((b) => !b.isShadow()).map((b) => b.type);
window.modalText = () => document.querySelector("#modalRoot")?.textContent || "";
window.clickText = (t, root = document) => { const b = [...root.querySelectorAll("button, #menu .mi")].find((x) => x.offsetParent && x.textContent.trim().startsWith(t)); if (!b) throw new Error("no button " + t); b.click(); return b; };
window.menuItem = (t) => { const b = [...document.querySelectorAll("#menu .mi")].find((x) => x.textContent.includes(t)); if (!b) throw new Error("no menu entry " + t); b.click(); };
window.qt = async (...a) => { const n = window.__qt = (window.__qt || 0) + 1; console.log("@qt " + JSON.stringify(a)); await until(() => window.__qtDone === n, 4000, "the window: " + a[0]); await sleep(30); };      // really in the window: ["size", w, h], ["key", "Tab", shift], ["mouse", "press" | "move" | "release", x, y]
window.server = async (n) => JSON.stringify(await api("/api/blocks/program?" + qs({ name: n })));
"""

CASES = {}


def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


@case
def edit_save_reload_undo():
    r"""
    await openText("T1", "when the program starts\n    say \"hi\"");
    addNode(newBlock("beep")); await until(() => BK.saveTimer); await until(() => !BK.saveTimer && $("#bkSaved").textContent === "saved");
    must((await server("T1")).includes('"beep"'), "saved"); must(!$("#bkUndo").disabled, "undo is offered");
    $("#bkUndo").click(); await sleep(200); must(!typesNow().includes("beep"), "undo"); $("#bkRedo").click(); await sleep(200); must(typesNow().includes("beep"), "redo");
    """


@case
def a_newer_program_is_never_damaged():
    r"""
    const p = LangProgram("when the program starts\n    wait 1 seconds\n    stop driving"); p.blocks.blocks[0].inputs.DO.block.next.block = { type: "future_block", next: { block: p.blocks.blocks[0].inputs.DO.block.next.block } };
    await post("/api/blocks/program", { name: "Newer", data: p }); const before = await server("Newer");
    await openProgram("Newer"); await sleep(300); same(BK.name, "Newer (copy)"); same(typesNow().includes("stop"), true, "the rest is there");
    addNode(newBlock("beep")); await sleep(1200); same(await server("Newer"), before, "the original"); must((await server("Newer (copy)")).includes("beep"), "copy saved");
    """


@case
def words_and_earlier_versions():
    r"""
    await openText("W1", "when the program starts\n    drive forward 40 cm\n    turn left 90 degrees\n    beep");
    blocksTab("words"); $("#bkWords").value = "when the program starts\n    say \"new\""; $("#bkWords").oninput(); $("#bkToBlocks").click(); await until(() => typesNow().includes("say"));
    await until(() => !BK.saveTimer); await sleep(200);
    const v = (await api("/api/blocks/history?" + qs({ name: "W1" }))).versions; must(v.length >= 1, "a version is kept");
    must(JSON.stringify(await api("/api/blocks/version?" + qs({ name: "W1", id: v[0].id }))).includes("drive_cm"), "the old state");
    $("#bkUndo").click(); await sleep(200); must(typesNow().includes("drive_cm"), "undo brings the old blocks back");
    showHistory(); await until(() => $("#modalRoot").children.length); await until(() => /blocks/.test(modalText())); $("#modalRoot").innerHTML = "";
    """


@case
def import_never_runs():
    r"""
    const f = new File([toExchange("Shared", LangProgram("when the program starts\n    drive forward 10 cm"), "3.2.0")].map((x) => typeof x === "string" ? x : JSON.stringify(x)), "Shared.robot");
    importFile(f); await until(() => $("#modalRoot").children.length); must(/drive forward 10/.test(modalText()), "shows the words"); clickText("Open it", $("#modalRoot"));
    await until(() => BK.name.startsWith("Shared")); await sleep(500); same([BK.running, BK.mode], [false, "practice"]);
    """


@case
def practice_run_and_ending():
    r"""
    await openText("R1", "when the program starts\n    drive forward 40 cm at 60 %\n    turn left 90 degrees"); await runProgram(); await until(() => BK.running); must(!$("#bkStop").disabled, "Stop works");
    await until(() => !BK.running, 12000); must(/Finished: all steps are done/.test($("#bkLog").textContent), "ending line: " + $("#bkLog").textContent);
    must(Math.abs(BK.robot.th - Math.PI / 2) < 0.02, "exact turn " + BK.robot.th);
    await openText("R2", "when the program starts\n    forever\n        turn left 20 degrees"); await runProgram(); await until(() => BK.running); await sleep(500); $("#bkStop").click(); await until(() => !BK.running); must(/Stopped by you/.test($("#bkLog").textContent), "stopped by you");
    """


@case
def brakes_before_the_wall_and_says_so():
    r"""
    await openText("Wall", "when the program starts\n    drive forward at 100 %"); await runProgram(); await until(() => /I braked: something is \d+ cm in front/.test($("#bkLog").textContent), 14000, "the brake"); await sleep(400);
    must(!/Bump/.test($("#bkLog").textContent), "no bump"); const x = BK.robot.x; await sleep(400); must(Math.abs(BK.robot.x - x) < 1, "stands still"); $("#bkStop").click(); await until(() => !BK.running);
    """


@case
def pretend_values_stay():
    r"""
    await openText("F1", "when the program starts\n    forever\n        show temperature as \"t\"\n        wait 0.2 seconds"); setMode("practice"); blocksTab("live"); await sleep(300);
    const l = $("[data-fake=temperature]"), i = $("input", l); must(!i.disabled, "usable before Run"); i.value = 50; i.oninput(); await runProgram(); await until(() => BK.values.get("temperature")?.v === 50, 6000, "50 degrees");
    await runProgram(); await sleep(1500); await until(() => BK.values.get("temperature")?.v === 50, 6000, "50 after Restart"); same(Math.round($("[data-fake=temperature] input").value), 50, "the knob"); await stopProgram(); await until(() => !BK.running);
    """


@case
def check_finds_and_fixes():
    r"""
    await openText("C1", "when the program starts\n    drive forward\n    turn left 90 degrees"); await until(() => /1 thing to fix/.test($("#bkCheck").textContent), 3000, "1 thing to fix, not " + $("#bkCheck").textContent);
    $("#bkCheck").click(); await sleep(50); const b = $("#bkNotes .btn.primary"); must(b, "a fix is offered"); b.click(); await until(() => /Looks good/.test($("#bkCheck").textContent)); must(typesNow().includes("drive_for"), "fixed");
    $("#bkUndo").click(); await sleep(400); must(!typesNow().includes("drive_for"), "undo takes the fix back");
    """


@case
def pin_conflict_asks_on_the_robot_only():
    r"""
    await openText("P1", "when the program starts\n    drive forward 20 cm\nwhen the button on pin 16 is pressed\n    beep"); must(typesNow().includes("when_pinbutton"), "button block");
    const real = S.connected; BK.inv = { sources: {}, cameras: [], lidars: [], analog: [], displays: [], serial: [], servos: [], pads: [], topics: [], missing: [], ros: false, pins: N2_PINS.map((n) => ({ n, used: "", note: "" })), robot: { v: 1, name: "R", drive: { kind: "pins", left: [11, 13, 12], right: [15, 16, 18], top_cm_s: 40, top_deg_s: 103 }, front: "auto", ultra: null, parts: [], brake_cm: 15 } };
    S.connected = true; BK.mode = "robot"; must(checkNow().some((n) => n.level === "danger"), "conflict seen"); const r = runProgram(); await until(() => /pin 16/i.test(modalText())); clickText("Cancel", $("#modalRoot")); await r; same(BK.running, false);
    S.connected = real; BK.inv = null; setMode("practice"); must(!checkNow().some((n) => n.level === "danger" && /right motor/.test(n.text)), "not in Practice");
    """


@case
def sentences():
    r"""
    await openText("S1", "when the program starts"); const inp = $("#bkSay"), type = (t) => { inp.value = t; inp.oninput(); }, enter = () => inp.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })), n = () => typesNow().length;
    let c = n(); type("play a song"); enter(); await sleep(100); same(n(), c, "unsure adds nothing"); type("turn right 45"); enter(); await sleep(150); must(/turn right 45 degrees/.test(toWords(bkSave())), "turn right 45");
    type("don't hit anything"); enter(); await sleep(150); must(typesNow().includes("explore") && !typesNow().includes("call"), "avoid"); c = n(); type("trun left"); enter(); await sleep(100); same(n(), c, "a typo asks first"); must(/turn left/.test($("#bkIdeas").textContent), "and shows how it was read"); type("");
    """


@case
def rooms_and_dragging():
    r"""
    await openText("M1", "when the program starts\n    beep"); setMode("practice"); blocksTab("live"); await sleep(300); const c = $("#bkMap"), r = c.getBoundingClientRect(), s = r.width / (currentWorld().w), st = currentWorld().start; must(r.width > 100, "map visible"); must($("#bkRooms").textContent.length > 3 || $("#bkRooms select"), "room list");
    const ev = (t, x, y) => c.dispatchEvent(new PointerEvent(t, { clientX: r.left + x * s, clientY: r.top + y * s, pointerId: 1, bubbles: true, button: 0, buttons: 1 })); c.setPointerCapture = () => {}; c.hasPointerCapture = () => true;
    ev("pointerdown", st[0], st[1]); ev("pointermove", st[0] + 20, st[1] + 10); ev("pointermove", st[0] + 40, st[1] + 20); ev("pointerup", st[0] + 40, st[1] + 20); await sleep(100); must(Math.hypot(currentWorld().start[0] - st[0] - 40, currentWorld().start[1] - st[1] - 20) < 6, "robot moved: " + currentWorld().start);
    await saveProgram(); await openProgram("M1"); await sleep(200); must(Math.abs(currentWorld().start[0] - st[0] - 40) < 6, "kept with the program");
    """


@case
def mission():
    r"""
    const m = MISSIONS[1]; await startMission(m.id); await until(() => missionActive()?.id === m.id); must(!$("#bkMission").hidden && $("#bkMission").textContent.length > 10, "card"); must(BK.ws.getToolbox().getToolboxItems().length < 12, "fewer groups");
    Blockly.serialization.workspaces.load(LangProgram(m.solution), BK.ws); await sleep(200); await runProgram(); await until(() => /Done/.test($("#bkMission").textContent), 25000, "done: " + $("#bkMission").textContent); await until(() => !BK.running, 6000);
    must((S.ui.missions || {})[m.id] >= 1, "progress"); await sleep(300); must((await api("/api/config")).ui.missions[m.id] >= 1, "progress is stored"); leaveMission(); await sleep(200); must(BK.ws.getToolbox().getToolboxItems().length >= 12, "all groups back");
    """


@case
def dialogs_open():
    r"""
    for (const [name, f] of [["missions", missionsDialog], ["about", showAbout], ["bin", showBin], ["python", showPython]]) { f(); await until(() => $("#modalRoot").children.length, 4000, name); must(modalText().length > 20, name); $("#modalRoot").innerHTML = ""; await sleep(60); }
    $("#bkProgram").click(); await until(() => !$("#menu").hidden); for (const t of ["Rename", "Earlier versions", "Save as a file", "Move to the bin"]) must($("#menu").textContent.includes(t), "menu: " + t); hideMenu();
    await showScreen("home"); $("#hmMore").click(); for (const t of ["Bin", "Open a file"]) must($("#menu").textContent.includes(t), "Home menu: " + t); hideMenu(); showScreen("help"); must($("#helpPage").textContent.includes("Missions"), "Missions are under Help"); await enterBlocks();
    """


@case
def starts_after_reload():
    r"""
    must(BK.ws && BK.name, "a program is open"); must($("#blocks") && !$("#blocks").hidden, "blocks screen");
    """


SETTLE = r"""
window.__open = 0; { const own = window.fetch; window.fetch = async (...a) => { window.__open++; try { return await own(...a); } finally { window.__open--; } }; }
window.settle = async (ms) => { const wait = (n) => new Promise((r) => setTimeout(r, n)); await wait(ms); for (let i = 0; i < 300 && window.__open > 0; i++) { await wait(10); if (!window.__open) await wait(10); } await Promise.race([new Promise((r) => requestAnimationFrame(r)), wait(300)]); await wait(5); };
"""


def main():
    only, helpers = [a for a in sys.argv[1:] if not a.startswith("-")], HELP
    for g in ui_cases.GROUPS:
        if "--" + g in sys.argv:
            CASES.clear(), CASES.update(ui_cases.GROUPS[g])
            helpers += ui_cases.HELP
    home = tempfile.mkdtemp(prefix="studio-ui-")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "HOME": home, "USERPROFILE": home, "XDG_CONFIG_HOME": home + "/.config", "STUDIO_TOKEN": "uitest", "STUDIO_NO_SCAN": "1"}
    srv = subprocess.Popen([sys.executable, ROOT + "/server.py", "--port", str(port), "--no-browser"], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, cwd=home)
    url, bad, errors, asked = f"http://127.0.0.1:{port}/?token=uitest", 0, [], []
    app = QApplication(sys.argv[:1])

    class Page(QWebEnginePage):
        def javaScriptConsoleMessage(self, level, message, line, source):
            if message.startswith("@qt "):
                return asked.append(json.loads(message[4:]))
            if "rror" in str(level) or "arning" in str(level) or "Uncaught" in message:
                errors.append(f"{message} ({source.rsplit('/', 1)[-1]}:{line})")

    view, profile = QWebEngineView(), QWebEngineProfile()
    page = Page(profile, view)
    view.setPage(page)
    view.resize(1400, 900)
    view.show()

    def in_the_window(what, *a):
        """What a person does with the window, the keyboard and the mouse. The page asks for it with qt()."""
        to = view.focusProxy() or view
        if what == "size":
            view.resize(*a)
        elif what == "key":
            view.activateWindow()
            to.setFocus()
            for t in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                app.sendEvent(to, QKeyEvent(t, getattr(Qt.Key, "Key_" + a[0]), Qt.KeyboardModifier.ShiftModifier if a[1:] and a[1] else Qt.KeyboardModifier.NoModifier))
        elif what == "mouse":
            kind, p = a[0], QPointF(*a[1:])
            t = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove, "release": QEvent.Type.MouseButtonRelease}[kind]
            left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
            app.sendEvent(to, QMouseEvent(t, p, to.mapToGlobal(p), none if kind == "move" else left, none if kind == "release" else left, Qt.KeyboardModifier.NoModifier))
        page.runJavaScript("window.__qtDone = (window.__qtDone || 0) + 1; 0")

    def spin(seconds):
        """A real event loop, as in the app. With pauses in between, the engine of Ubuntu 24.04 needs 12 seconds for a page."""
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()
        while asked:
            in_the_window(*asked.pop(0))

    def js(code, limit=240):
        """Runs an async function body in the page and waits for it. Its sleep() also waits until the server has answered and the page is drawn."""
        code = "const sleep = window.settle || ((ms) => new Promise((r) => setTimeout(r, ms))); " + code
        page.runJavaScript(f"window.__r = null; (async () => {{ {code} }})().then((x) => window.__r = {{ ok: 1, x }}, (e) => window.__r = {{ err: String(e.message || e) + ' ' + String(e.stack || '').split('\\n').slice(0, 3).join(' | ') }}); 0")
        box, end = [], time.monotonic() + limit
        while time.monotonic() < end:
            page.runJavaScript("JSON.stringify(window.__r ?? null)", lambda v: box.append(v)) if QApplicationIsPySide else page.runJavaScript("JSON.stringify(window.__r ?? null)", box.append)
            spin(0.05)
            if box and box[-1] not in (None, "", "null"):
                r = json.loads(box[-1])
                if "err" in r:
                    raise AssertionError(r["err"])
                return r.get("x")
        raise AssertionError("no answer from the page")

    def load():
        done = []
        page.loadFinished.connect(done.append)
        page.load(QUrl(url))
        end = time.monotonic() + 20
        while not done and time.monotonic() < end:
            spin(0.02)
        js("const t = Date.now(); while (typeof enterBlocks !== 'function' || typeof robotWizard !== 'function') { if (Date.now() - t > 8000) throw new Error('scripts missing'); await new Promise((r) => setTimeout(r, 50)); }")
        js(SETTLE + helpers + "await until(() => S.ready && screenNow()); window.atStart = [screenNow(), document.getElementById('home').innerText, BK.mode]; await enterBlocks(); setMode('practice', true); await until(() => BK.ws && BK.name); await sleep(700); document.getElementById('modalRoot').innerHTML = '';")

    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1)
                break
            except urllib.error.HTTPError:
                break
            except OSError:
                time.sleep(0.1)
        load()
        for name, code in CASES.items():
            if only and name not in only:
                continue
            errors.clear()
            try:
                if "reload" in name and name != "edit_save_reload_undo":
                    load()
                js(code)
                if errors:
                    raise AssertionError("errors in the console: " + "; ".join(errors[:3]))
                print("ok   ", name, flush=True)
            except AssertionError as e:
                bad += 1
                print("FAIL ", name, "\n      ", e, flush=True)
                if "no answer" in str(e):
                    load()            # it may still go on and would disturb the next ones
                try:
                    js("document.getElementById('modalRoot').innerHTML = ''; hideMenu(); await stopProgram(); S.connected = false; BK.inv = null; setMode('practice');", 10)
                except AssertionError:
                    pass
            if "--shots" in sys.argv:
                view.grab().save(os.path.join(os.environ.get("SHOTS", "."), name + ".png"))
    finally:
        srv.terminate()
        srv.wait(8)
        shutil.rmtree(home, ignore_errors=True)
    print(f"{bad} failed" if bad else "all screen tests pass", flush=True)
    os._exit(1 if bad else 0)


QApplicationIsPySide = "PySide6" in sys.modules

if __name__ == "__main__":
    main()
