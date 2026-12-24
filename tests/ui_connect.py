"""Screen tests of connecting: password, another robot, a lost connection, Cancel and Stop. The robot is pretended inside the page."""
CASES = {}


def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


@case
def connecting_on_home():
    r"""
    await post("/api/boards", { name: "Arm", host: "10.9.9.2", port: 22, user: "odroid" }); await post("/api/boards", { name: "Robbie", host: "10.9.9.1", port: 22, user: "odroid" }); await loadConfig(); linkChanged();
    const real = window.fetch, L = window.LINK = { real, log: [], pw: "ok", slow: 0 }, ok = (x, status = 200) => new Response(JSON.stringify(x), { status }), none = { model: "N2", sources: {}, cameras: [], lidars: [], analog: [], displays: [], serial: [], servos: [], pads: [], topics: [], i2c: [], missing: [], ros: false, robot: null, pins: [] };
    window.fetch = L.fake = async (u, o = {}) => {
      const p = String(u).split("?")[0], b = typeof o.body === "string" ? JSON.parse(o.body) : null; if (["/api/connect", "/api/disconnect"].includes(p)) L.log.push(p.slice(4));
      if (p === "/api/connect") {
        if (L.slow) await sleep(L.slow); if (L.gone) return ok({ error: L.gone === true ? "No answer." : L.gone }, 502);
        if (b.password !== L.pw) return ok({ error: b.password ? "Wrong user or password." : "This robot needs a password.", need_password: true }, 401);
        const board = S.cfg.boards.find((x) => x.id === b.id); L.on = { connected: true, info: { host: board.host, user: "odroid", home: "/home/odroid", ros_distros: [], key_auth: false }, board, jobs: [] }; return ok(L.on);
      }
      if (p === "/api/disconnect") { L.on = null; return ok({ ok: true }); }
      if (p === "/api/blocks/run" && b.mode === "robot") { (L.runs ||= []).push(b.name); return ok({ ok: true }); } if (p === "/api/status") return ok(L.on || { connected: false, info: {}, board: null, jobs: [] });
      const fake = { "/api/fs/list": { path: "/home/odroid/ros2_ws", entries: [] }, "/api/ws/packages": { packages: [], root: "/home/odroid/ros2_ws" }, "/api/board/check": { checks: [] }, "/api/hardware": { devices: [], i2c: [], types: {}, removed: [] }, "/api/board/stats": { error: "no" }, "/api/blocks/inventory": none }[p];
      return L.on && fake ? ok(fake, fake.error ? 500 : 200) : real(u, o);
    };
    window.ALL = ["home", "program", "robot", "tools", "help", "settings"]; await setMode("practice", true); await showScreen("home"); const first = myRobot().name; same($("#hmRobot h1").textContent, first + " is not connected"); same($$("#home .btn.primary").length, 1, "one blue button");
    $("#hmRobot .btn.primary").click(); await until(() => $("#hmRobot form")); $("#hmRobot form input").value = "bad"; $("#hmRobot form .btn").click(); await until(() => /Wrong user/.test($("#hmRobot").textContent)); same(S.connected, false);
    $("#hmRobot form input").value = "ok"; $("#hmRobot form .btn").click(); await until(() => S.connected && !S.link, 4000, "connected"); same([screenNow(), BK.mode, $("#bkChipText").textContent], ["home", "robot", first]); await until(() => /is ready/.test($("#hmRobot h1").textContent));
    for (const s of [...ALL, "home"]) await showScreen(s); must(S.connected && !L.log.includes("/disconnect"), "going around keeps the connection"); await showScreen("tools"); must($("#toolsOff").hidden && !$("#workbench").hidden, "Tools"); same(terms.length, 1, "terminals");
    """


@case
def another_robot_from_the_menu():
    r"""
    const first = S.board.name; await showScreen("program"); runsOnMenu(); await sleep(30); must($("#menu .mi[aria-checked=true]").textContent.includes(first), "tick"); menuItem("Not connected");
    await until(() => $("#menu input"), 3000, "password in the menu"); same([S.connected, LINK.log.includes("/disconnect")], [true, false], "the first one stays until then"); $("#menu input").value = "ok"; $("#menu form .btn").click(); await until(() => S.connected && S.board.name !== first, 4000, "the other one"); must(LINK.log.includes("/disconnect"), "the first one is let go"); await until(() => $("#menu").hidden, 1000, "menu closed"); same(screenNow(), "program");
    """


@case
def a_lost_connection():
    r"""
    const lost = () => { LINK.on = null; (evHandlers.status || []).forEach((f) => f({ type: "status", connected: false, info: {}, board: null, jobs: [], lost: { host: "x" } })); }, name = S.board.name; LINK.gone = true; lost();
    same([BK.mode, S.retrying, $("#bkChipText").textContent], ["robot", true, "Reconnecting"]); must(!$("#bkNoRobot").hidden && $("#bkMap").hidden, "side panel"); await showScreen("tools"); must(!$("#banner").hidden && !$("#workbench").hidden, "files stay"); await showScreen("home"); must(/Reconnecting to/.test($("#hmRobot").textContent), "on Home");
    LINK.gone = false; await until(() => S.connected, 14000, "it comes back by itself"); same([S.board.name, screenNow()], [name, "home"]);
    LINK.gone = true; lost(); clickText("Stop trying", $("#hmRobot")); await until(() => !S.retrying && /not connected/.test($("#hmRobot").textContent)); await sleep(3400); same(S.connected, false, "really stopped"); LINK.gone = false;
    """


@case
def cancel_while_connecting():
    r"""const n = LINK.log.length; LINK.slow = 500; const c = connectRobot(savedRobots()[0].id, "ok"); await sleep(100); must(/Connecting/.test($("#hmRobot").textContent), "says so"); clickText("Cancel", $("#hmRobot")); same(await c, false); same([S.connected, LINK.log.slice(n)], [false, ["/connect", "/disconnect"]], "cancelled"); LINK.slow = 0; await sleep(1600);"""


@case
def stop_while_connecting_cancels_the_run():
    r"""
    $("#toasts").innerHTML = ""; await enterBlocks(); await setMode("robot", true); await openText("Late", "when the program starts\n    beep"); LINK.slow = 500; $("#bkRun").click(); await sleep(50); document.activeElement.click(); await until(() => $("#menu input")); $("#menu input").value = "ok"; $("#menu form .btn").click(); await sleep(100);
    must(!$("#bkStop").disabled, "Stop is red while it connects"); $("#bkStop").click(); await until(() => S.connected, 4000); await sleep(500); same([BK.running, !!BK.launching, !!BK.starting, $("#bkStop").disabled], [false, false, false, true], "no run"); LINK.slow = 0;
    await disconnect(true); same([S.connected, screenNow()], [false, "program"]); await showScreen("tools"); must(!$("#toolsOff").hidden && $("#workbench").hidden, "Tools without a robot"); await enterBlocks(); await setMode("practice", true); window.fetch = LINK.real;
    """


@case
def the_password_field_has_the_cursor_and_cancel():
    r"""
    window.fetch = LINK.fake; await setMode("robot", true); const id = savedRobots()[0].id, field = `[data-keep="pw-${id}"]`, box = { home: "#hmRobot", program: "#bkNoRobot", robot: "#rpHead", tools: "#toolsOff" };
    for (const [s, q] of Object.entries(box)) {
      await showScreen(s); document.activeElement.blur(); connectRobot(id); await sleep(30); must(document.activeElement === $(field, $(q)), "cursor on " + s); document.activeElement.value = "bad"; $("form", $(q)).requestSubmit(); await until(() => /Wrong user/.test($(q).textContent)); must(document.activeElement === $(field, $(q)), "again on " + s);
      document.activeElement.blur(); linkChanged(); must(document.activeElement === document.body, "it does not take the cursor later"); same($$("button", $(q)).filter((x) => x.textContent === "Cancel").length, 1, "Cancel on " + s); clickText("Cancel", $(q)); same([S.link, !!$(field, $(q))], [null, false]);
    }
    """


@case
def tab_goes_from_the_password_to_its_buttons():
    r"""
    await enterBlocks(); $("#bkRun").focus(); $("#bkRun").click(); await sleep(30); $("#menu .mi").click(); await until(() => $("#menu input")); const i = $("#menu input"); i.value = "robotx"; await qt("key", "Tab"); same([$("#menu").hidden, document.activeElement.textContent, i.value], [false, "Connect", "robotx"]); await qt("key", "Tab"); same(document.activeElement.textContent, "Cancel");
    document.activeElement.click(); await sleep(20); must(!$("#menu").hidden && !$("#menu input") && $("#menu .mi"), "the row is back"); $("#menu .mi").click(); await until(() => $("#menu input")); await qt("key", "Tab", true); must($("#menu").hidden, "out of the form closes it"); cancelLink();
    """


@case
def why_it_does_not_answer():
    r"""
    const b = savedRobots()[0], words = "Something answers at this address, but it is still starting."; b.key_auth = true; LINK.gone = words + " (Connect call failed ('127.0.0.1', 2298), [Errno 1] x)"; await showScreen("home"); await connectRobot(b.id); const t = $("#hmRobot").innerText; must(t.includes(words) && !/Errno|same network/.test(t), "one reason, plain: " + t); must($("#hmRobot [title]").title.includes("Errno"), "the rest as title");
    await enterBlocks(); $("#bkRun").click(); await sleep(30); const r = $("#menu .mi"); must(/Does not answer/.test(r.textContent) && r.title.includes("Errno") && r.offsetHeight < 70, "short in the menu"); hideMenu(); cancelLink(); LINK.gone = false; b.key_auth = false;
    """


@case
def cancel_frees_the_run_buttons():
    r"""
    const L = LINK, go = () => $("[data-program=Late] .go"), state = () => [programBusy(), $("#bkStop").disabled, go().disabled], free = [false, true, false], ask = async () => { go().click(); await until(() => !$("#menu").hidden); if (!$("#menu input")) $("#menu .mi").click(); await until(() => $("#menu input")); $("#menu input").value = "ok"; $("#menu form").requestSubmit(); await sleep(40); };
    await setMode("robot", true); await showScreen("home"); await until(go); L.runs = []; L.slow = 400; await ask(); same(state(), [true, false, true], "it connects to run"); hideMenu(); clickText("Cancel", $("#hmRobot")); same(state(), free, "after Cancel");
    L.slow = 900; await ask(); await sleep(500); same(state(), [true, false, true], "the old attempt does not end the new one"); $("#bkStop").click(); same(state(), free, "after Stop"); await until(() => S.connected, 4000); await sleep(100); same(L.runs, [], "nothing runs"); await disconnect(true);
    L.slow = 100; L.gone = true; await ask(); await until(() => S.link?.state === "ask" && S.link.text); await sleep(30); same(state(), free, "after a failure"); hideMenu(); cancelLink(); L.gone = false; L.slow = 0;
    """


@case
def practice_chosen_meanwhile_stays():
    r"""
    window.fetch = LINK.fake; const L = LINK; L.runs = []; L.slow = 500; await setMode("robot", true); await showScreen("home"); await until(() => $("[data-program=Late] .go")); $("[data-program=Late] .go").click(); await sleep(30); $("#menu .mi").click(); await until(() => $("#menu input")); $("#menu input").value = "ok"; $("#menu form").requestSubmit(); await sleep(50); menuItem("Practice on the screen"); await until(() => S.connected, 3000); await sleep(150); same([BK.mode, BK.wantMode, L.runs], ["practice", "practice", []]); await disconnect(true);
    await until(() => !BK.running); const c = connectRobot(savedRobots()[0].id, "ok"); await sleep(50); await setMode("practice", true); await c; same(BK.mode, "practice", "also when it was Practice before"); await disconnect(true); await connectRobot(savedRobots()[0].id, "ok"); same(BK.mode, "robot", "choosing a robot ends Practice"); await disconnect(true); L.slow = 0;
    """


@case
def the_connected_robot_in_the_question_runs():
    r"""
    window.fetch = LINK.fake; const L = LINK; L.runs = []; L.slow = 400; await setMode("robot", true); await showScreen("home"); await until(() => $("[data-program=Late] .go")); connectRobot(savedRobots()[0].id, "ok", { quiet: true }); await sleep(30); $("[data-program=Late] .go").click(); await until(() => /Where should it run/.test($("#menu").textContent)); await until(() => S.connected && !S.link, 3000); must(/Connected/.test($("#menu .mi").textContent), "row"); $("#menu .mi").click(); await until(() => L.runs.length, 4000, "it runs"); same(L.runs, ["Late"]); await disconnect(true); L.slow = 0;
    """


@case
def the_second_robot_fails_after_a_cancel():
    r"""
    const [a, b] = savedRobots(), info = { host: "x", user: "odroid", home: "/home/odroid", ros_distros: [] }; LINK.gone = true; LINK.slow = 200; const c = connectRobot(b.id, "ok"); await sleep(50); evHandlers.status.forEach((f) => f({ connected: true, info, board: a, jobs: [] })); same(S.connected, true, "the cancelled one came through"); await c; same([S.connected, S.board, S.link.state], [false, null, "ask"]); cancelLink(); LINK.gone = false; LINK.slow = 0;
    """


@case
def the_second_attempt_fails_after_two_cancels():
    r"""
    const [a, b] = savedRobots(), info = { host: "x", user: "odroid", home: "/home/odroid", ros_distros: [] }; await showScreen("home"); LINK.gone = true; LINK.slow = 200; const c = connectRobot(b.id, "ok"); await sleep(50); cancelLink(); evHandlers.status.forEach((f) => f({ connected: true, info, board: a, jobs: [] })); same(S.connected, true, "the first one came through");
    await c; same([S.connected, S.board, S.link], [false, null, null]); must(/is not connected/.test($("#hmRobot h1").textContent) && $("#hmRobot .btn.primary"), "Home: " + $("#hmRobot").textContent); LINK.gone = false; LINK.slow = 0;
    """


@case
def loaded_again_while_connecting():
    r"""
    let n = 0; const count = () => n++; document.addEventListener("studio:connected", count); const board = savedRobots()[0], st = LINK.on = { connected: true, info: { host: board.host, user: "odroid", home: "/home/odroid", ros_distros: [] }, board, jobs: [] }; await sleep(1600); evHandlers.status.forEach((f) => f(st)); same([S.connected, n], [true, 1], "the page sets itself up"); evHandlers.status.forEach((f) => f(st)); same(n, 1, "once");
    await disconnect(true); await sleep(1600); await connectRobot(board.id, "ok"); same(n, 2, "a normal connection too"); document.removeEventListener("studio:connected", count);
    """


@case
def another_window_disconnects():
    r"""
    window.fetch = LINK.fake; LINK.slow = 0; const off = (more = {}) => { LINK.on = null; evHandlers.status.forEach((f) => f({ connected: false, info: {}, board: null, jobs: [], ...more })); }, id = savedRobots()[0].id; if (!S.connected) await connectRobot(id, "ok"); await sleep(1600); await showScreen("home"); const n = LINK.log.length;
    off(); same([S.connected, S.retrying, S.board, $("#banner").hidden], [false, false, null, true]); must(/is not connected/.test($("#hmRobot h1").textContent), "Home says so"); await sleep(3300); same([S.connected, LINK.log.slice(n).includes("/connect")], [false, false], "it stays so");
    await connectRobot(id, "ok"); await sleep(1600); S.files.set("/a.py", { path: "/a.py", dirty: true, model: { dispose() {} } }); off(); same([S.files.size, S.retrying, S.board.id], [1, false, id], "unsaved files stay"); await showScreen("tools"); must(!$("#banner").hidden && /disconnected in another window/.test($("#banner").textContent), "and it says why"); S.files.clear();
    await connectRobot(id, "ok"); await sleep(1600); off({ lost: { host: "x" } }); same(S.retrying, true, "a lost one comes back"); off(); same(S.retrying, false, "until somebody ends that"); await sleep(3300); same(S.connected, false); await showScreen("home");
    """


@case
def the_reconnect_button_and_the_apps_own_attempt():
    r"""
    window.fetch = LINK.fake; const L = LINK, id = savedRobots()[0].id; L.slow = 0; if (!S.connected) await connectRobot(id, "ok"); await sleep(1600);
    const lose = () => { L.on = null; evHandlers.status.forEach((f) => f({ connected: false, info: {}, board: null, jobs: [], lost: { host: "x" } })); }, tries = (n) => L.log.slice(n).filter((x) => x === "/connect").length; L.slow = 1000;
    let n = L.log.length; lose(); await sleep(2500); $("#bnRe").click(); await sleep(2400); same([S.connected, L.log.slice(n)], [true, ["/connect"]], "pressed before the app tries: one attempt");
    n = L.log.length; lose(); await until(() => tries(n), 5000); await sleep(200); $("#bnRe").click(); await sleep(2400); same([S.connected, !!L.on, L.log.slice(n)], [true, true, ["/connect", "/connect"]], "pressed while the app tries: nobody disconnects");
    n = L.log.length; L.slow = 0; L.gone = true; lose(); $("#bnRe").click(); await until(() => /Could not reconnect/.test($("#toasts").textContent)); same(S.retrying, true, "it did not work"); L.gone = false; await until(() => S.connected, 8000, "the app goes on trying"); $("#toasts").innerHTML = "";
    """


@case
def reconnect_after_ros_was_installed():
    r"""
    await monacoReady; const L = LINK, id = savedRobots()[0].id; if (!S.connected) await connectRobot(id, "ok"); await sleep(1600); S.files.set("/b.py", { path: "/b.py", dirty: false, board: S.board.id, model: { uri: monacoRef.Uri.file("/b.py"), dispose() {} } }); const n = L.log.length, own = window.fetch;
    window.fetch = async (u, o) => { const r = await own(u, o); if (u === "/api/disconnect") evHandlers.status.forEach((f) => f({ connected: false, info: {}, board: null, jobs: [] })); return r; };      // the server tells every window
    try { S.jobs.set(990, { id: 990, kind: "install_ros", title: "Install ROS 2", status: "running", started: Date.now() / 1000 }); evHandlers.exit.forEach((f) => f({ job: 990, code: 0, summary: { status: "exited", code: 0 } })); await until(() => /ROS 2 is installed/.test($("#toasts").textContent)); clickText("Reconnect now", $("#toasts"));
      await until(() => S.connected && L.log.length === n + 2, 4000, "connected again"); same([modalText(), S.password, S.files.size, terms.length], ["", "ok", 1, 1], "no question, and everything stays open"); } finally { window.fetch = own; S.files.clear(); S.jobs.delete(990); $("#toasts").innerHTML = ""; $("#modalRoot").innerHTML = ""; await sleep(1600); }
    """


@case
def the_code_editor_has_its_helper():
    r"""
    await monacoReady; const box = document.createElement("div"); box.style = "position:fixed;left:0;top:0;width:600px;height:300px"; document.body.append(box); const m = (t) => monacoRef.editor.createModel(t, "python"), d = monacoRef.editor.createDiffEditor(box), a = m("one\ntwo"), b = m("one\nthree");
    try { d.setModel({ original: a, modified: b }); await until(() => d.getLineChanges()?.length === 1, 8000, "an answer of the helper"); } finally { d.dispose(); a.dispose(); b.dispose(); box.remove(); }
    """


@case
def files_of_another_robot_are_never_written_to_this_one():
    r"""
    const L = LINK, [a, b] = savedRobots(), writes = [], own = window.fetch, status = (board) => evHandlers.status.forEach((f) => f({ connected: !!board, info: board ? { host: board.host, user: "odroid", home: "/home/odroid", ros_distros: [] } : {}, board, jobs: [] })), names = () => [...S.files.keys()], file = (path, dirty) => S.files.set(path, { path, dirty, board: a.id, mtime: 1, saved: "", model: monacoRef.editor.createModel("mine", "python", monacoRef.Uri.file(path)) });
    window.fetch = async (u, o) => { if (u === "/api/fs/write") { writes.push(JSON.parse(o.body).path); return new Response('{"ok":true,"mtime":2}'); } if (u === "/api/fs/op") return new Response('{"ok":true}'); return own(u, o); };
    try { if (S.board?.id !== a.id || !S.connected) await connectRobot(a.id, "ok"); await sleep(1600); await monacoReady; file("/a.py", true); file("/c.py", false); L.on = null; status(null); same(names(), ["/a.py", "/c.py"]);
      L.on = { connected: true, info: { host: b.host, user: "odroid", home: "/home/odroid", ros_distros: [] }, board: b, jobs: [] }; status(b); same([S.board.id, names()], [b.id, ["/a.py"]], "another window went to the other robot: only the unsaved file stays"); must(!$("#banner").hidden && $("#banner").textContent.includes(`belong to ${robotLabel(a)}`), "and it says why");
      const f = S.files.get("/a.py"); same([await saveFile(f), await saveAll(true), writes, f.dirty], [false, 0, [], true], "not written"); must($("#toasts").textContent.includes(`belongs to ${robotLabel(a)}`), "told"); $("#toasts").innerHTML = "";
      const gone = deleteEntry("/a.py", false); await until(() => /Delete a.py/.test(modalText()), 2000, "a question"); clickText("Delete", $("#modalRoot")); await gone; same(names(), ["/a.py"], "deleting the same path on this robot leaves the unsaved file of the other one alone"); $("#toasts").innerHTML = "";
      must(await connectRobot(a.id, "ok"), "back to its robot, without a question"); same([names(), $("#banner").hidden], [["/a.py"], true]); same([await saveFile(f, false, true), writes], [true, ["/a.py"]], "now it is saved"); } finally { window.fetch = own; $("#modalRoot").innerHTML = ""; await sleep(1600); closeAllTabs(true); }
    """


@case
def files_of_a_forgotten_robot_can_be_saved():
    r"""
    await monacoReady; const a = savedRobots()[0], writes = [], own = window.fetch, file = (path) => S.files.set(path, { path, dirty: true, board: "forgotten", mtime: 1, saved: "", model: monacoRef.editor.createModel("mine", "python", monacoRef.Uri.file(path)) });
    window.fetch = async (u, o) => { if (u === "/api/fs/write") { writes.push(JSON.parse(o.body)); return new Response('{"ok":true,"mtime":2}'); } return own(u, o); };
    try { if (S.board?.id !== a.id || !S.connected) await connectRobot(a.id, "ok"); await sleep(1600); $("#modalRoot").innerHTML = ""; file("/a.py"); file("/b.py"); keepForeign(); must(/no longer in your list/.test($("#banner").textContent), "the bar"); same([await saveAll(true), writes.length], [0, 0], "never without a question");
      let s = saveFile(S.files.get("/a.py")); await until(() => /Does a.py belong to/.test(modalText()), 2000, "a question"); clickText("Cancel", $("#modalRoot")); same([await s, writes.length], [false, 0]);
      s = saveFile(S.files.get("/a.py")); await until(() => modalText()); clickText("Yes", $("#modalRoot")); same([await s, writes.map((x) => [x.path, x.expected_mtime, x.force]), $("#banner").hidden], [true, [["/a.py", 1, false]], true], "saved, with the usual check for a newer file"); same(await saveFile(S.files.get("/b.py"), false, true), true, "one question for all files of that robot");
    } finally { window.fetch = own; $("#modalRoot").innerHTML = ""; $("#toasts").innerHTML = ""; await sleep(1600); closeAllTabs(true); }
    """


@case
def unsaved_files_stay_with_their_robot():
    r"""
    window.fetch = LINK.fake; LINK.slow = 0; const lose = () => { LINK.on = null; LINK.gone = true; evHandlers.status.forEach((f) => f({ connected: false, info: {}, board: null, jobs: [], lost: { host: "x" } })); LINK.gone = false; }; if (!S.connected) await connectRobot(savedRobots()[0].id, "ok"); const other = savedRobots().find((b) => b.id !== S.board.id).id, mine = S.board.id; S.files.set("/a.py", { path: "/a.py", dirty: true, model: { dispose() {} } }); lose(); await showScreen("home");
    clickText("Stop trying", $("#hmRobot")); await until(() => /unsaved/.test(modalText()), 2000, "a question"); clickText("Cancel", $("#modalRoot")); await sleep(50); same([S.files.size, S.retrying], [1, true], "nothing lost, it goes on");
    const c = connectRobot(other, "ok"); await until(() => /unsaved/.test(modalText()), 2000, "a question before the other robot"); clickText("Cancel", $("#modalRoot")); same([await c, S.files.size, S.connected], [false, 1, false]); must(await connectRobot(mine, "ok"), "the same robot"); same(S.files.size, 1, "keeps the files");
    S.files.clear(); await disconnect(true); await setMode("practice", true); await enterBlocks(); window.fetch = LINK.real;
    """
