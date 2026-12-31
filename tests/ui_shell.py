"""Screen tests of the frame: rail, Stop, the look, menus, dialogs, where a program runs."""
CASES = {}


def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


@case
def starts_on_home():
    r"""same(atStart[0], "home"); must(/find your robot/i.test(atStart[1]), "first start: " + atStart[1]); must(!/Practice|Missions/.test(atStart[1]), "no practice on Home"); same(atStart[2], "robot", "mode at the start");"""


@case
def rail_and_stop_on_every_screen():
    r"""
    window.ALL = ["home", "program", "robot", "tools", "help", "settings"]; same($$("#rail button").map((b) => b.textContent.trim()), ["Search", "Home", "Program", "Robot", "Tools", "Help", "Settings"]);
    for (const s of ALL) { await showScreen(s); await sleep(60); same($$("#rail [aria-current=page]").map((b) => b.dataset.screen), [s]); same([getComputedStyle($("#bkStop")).display === "none", $("#bkStop").disabled], [!["program", "tools"].includes(s), true], "idle Stop on " + s); same(Object.values(SCREENS).filter(([q]) => !$(q).hidden).length, 1); must(s === "program" || s === "tools" || document.activeElement === $("h1", $(SCREENS[s][0])), "focus on the title of " + s); }
    await enterBlocks(); setMode("practice", true); await openText("Runs", "when the program starts\n    forever\n        turn left 20 degrees"); await runProgram(); await until(() => BK.running); let at = null;
    for (const s of [...ALL, "home", "program"]) { await showScreen(s); await sleep(60); const r = $("#bkStop").getBoundingClientRect(), p = [r.x, r.y, r.width, r.height]; at ||= p; same(p, at, "place on " + s); same(r.right, innerWidth - 16); must(!$("#bkStop").disabled, "Stop on " + s); must($("#bkStop").contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)), "free on " + s); must(BK.running, "still running on " + s); }
    same($("#runSays").textContent, "Runs is running"); await showScreen("home"); must($(".pg.is-running").textContent.includes("Running"), "card"); same($$(".pg .go:not(:disabled)").length, 0, "Run buttons off");
    """


@case
def stop_is_above_everything():
    r"""
    const top = () => { const r = $("#bkStop").getBoundingClientRect(); return $("#bkStop").contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }, run = async () => { await runProgram(); await until(() => BK.running); };
    must(BK.running, "from before"); const m = modal({ title: "A dialog" }); await sleep(50); must(top(), "above a dialog"); $("#bkStop").click(); await until(() => !BK.running, 3000, "click stops"); clickText("OK", $("#modalRoot")); await m;
    await showScreen("program"); await run(); openFinder(); await sleep(150); must(top(), "above the search"); document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "F5", shiftKey: true, bubbles: true })); await until(() => !BK.running, 3000, "Shift F5 in the search"); $("#modalRoot").innerHTML = "";
    await run(); programMenu($("#bkProgram")); await sleep(50); must(top(), "above a menu"); window.dispatchEvent(new KeyboardEvent("keydown", { key: "F5", shiftKey: true })); await until(() => !BK.running, 3000, "Shift F5 with a menu"); hideMenu();
    """


@case
def space_stops_the_robot_on_every_screen():
    r"""
    fakeRobot(); BK.inv.robot = defaultRobot("Robbie", null); await setMode("robot", true); S.ui.seen = { ["wheels:b1"]: 1 }; const sp = (el) => { const e = new KeyboardEvent("keydown", { key: " ", bubbles: true, cancelable: true }); el.dispatchEvent(e); return e.defaultPrevented; };
    await openText("Sp", "when the program starts\n    say \"a\"");
    for (const s of ["home", "robot", "help", "settings", "program"]) { await runProgram(); await until(() => R.on && BK.running); await showScreen(s); must(BK.running, "runs on " + s); must(sp(document.activeElement), "space on " + s); await until(() => !R.on, 1500, "stopped on " + s); }
    await runProgram(); await until(() => R.on); await showScreen("tools"); must(!sp(document.body), "not on Tools"); must(R.on, "still on"); $("#bkStop").click(); await until(() => !R.on, 1500, "Stop on Tools"); await enterBlocks(); S.connected = false; S.board = null; BK.inv = null; await setMode("practice", true);
    """


@case
def run_without_a_robot_asks_where():
    r"""
    await setMode("robot", true); await openText("Ask", "when the program starts\n    beep"); const real = window.fetch, runs = []; window.fetch = (u, o) => { if (/blocks\/run/.test(u)) runs.push(JSON.parse(o.body).mode); return real(u, o); };
    must(!$("#bkNoRobot").hidden && $("#bkMap").hidden, "side panel without a robot"); same($("#bkChipText").textContent, "No robot"); $("#bkRun").click(); await until(() => !$("#menu").hidden); must(/Where should it run/.test($("#menu").textContent) && /Add a robot/.test($("#menu").textContent), "the question"); same(runs, []);
    menuItem("Practice on the screen"); await until(() => runs.length); same(runs, ["practice"]); same(BK.mode, "practice"); await until(() => BK.running || /Finished/.test($("#bkLog").textContent)); await until(() => !BK.running, 5000); window.fetch = real;
    await post("/api/boards", { name: "Robbie", host: "127.0.0.1", port: 9, user: "odroid" }); await loadConfig(); await setMode("robot", true); $("#bkRun").click(); await until(() => /Robbie/.test($("#menu").textContent)); must(document.activeElement.textContent.includes("Connect and run"), "the last robot is marked"); document.activeElement.click(); await until(() => $("#menu input")); same(document.activeElement, $("#menu input")); $("#menu input").value = "x"; const s = BK.stops || 0; $("#menu form .btn").click(); await until(() => S.link?.state === "ask" && S.link.text, 12000, "it does not answer"); must(!BK.connecting && $("#bkStop").disabled, "nothing starts any more"); must($("#menu").textContent.includes(S.link.text.slice(0, 20)), "why: " + S.link.text); cancelLink(); hideMenu();
    """


@case
def practice_belongs_to_the_mission():
    r"""await setMode("robot", true); await startMission("star"); await sleep(200); same(BK.mode, "practice"); leaveMission(); await sleep(200); same(BK.mode, "robot"); await openText("Normal", "when the program starts\n    beep"); same(BK.mode, "robot"); await showScreen("home"); await enterBlocks(); same(BK.mode, "robot");"""


@case
def menus_have_roles_and_keys():
    r"""
    const key = (k) => document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })), b = $("#bkProgram"); b.focus(); b.click(); await sleep(30);
    same([$("#menu").getAttribute("role"), b.getAttribute("aria-expanded"), b.getAttribute("aria-haspopup")], ["menu", "true", "menu"]); same($$("#menu .mi .grow").map((x) => x.textContent), ["New program", "Open another", "Add another program to this one", "Rename", "Make a copy", "Tidy up the blocks", "Earlier versions", "Save as a file", "Saved measurements", "Move to the bin"]); must($$("#menu .mi").every((x) => /^menuitem/.test(x.getAttribute("role")) && $("svg", x)), "roles and icons");
    same(document.activeElement, $("#menu .mi")); key("ArrowDown"); must(/Open another/.test(document.activeElement.textContent), "down"); key("End"); must(/bin/.test(document.activeElement.textContent), "End"); key("ArrowDown"); must(/New program/.test(document.activeElement.textContent), "round"); key("t"); must(/Tidy/.test(document.activeElement.textContent), "first letter"); key("Escape"); must($("#menu").hidden, "closed"); same([document.activeElement, b.getAttribute("aria-expanded")], [b, "false"]);
    b.click(); b.dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); b.click(); must($("#menu").hidden, "a second click closes"); let got = null; menuFor(b, [{ label: "Switch…", on: false, action: (x) => { got = x; return x; } }, "-", false, "-"]); const w = $("#menu .mi"); same([w.getAttribute("role"), $("#menu .sep")], ["menuitemcheckbox", null]); w.click(); await sleep(20); same([got, w.getAttribute("aria-checked"), $("#menu").hidden, $(".grow", w).textContent], [true, "true", false, "Switch"]); hideMenu();
    """


@case
def dialogs_keep_the_focus():
    r"""
    $("#bkProgram").focus(); const p = modal({ title: "One & two", body: "<input>", actions: [{ label: "A", value: 1 }, { label: "B", primary: true, value: 2 }] }); await sleep(60); const d = $("#modalRoot .modal"); same([d.getAttribute("role"), d.getAttribute("aria-modal"), document.getElementById(d.getAttribute("aria-labelledby")).textContent], ["dialog", "true", "One & two"]);
    const tab = (shiftKey) => document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey, bubbles: true, cancelable: true })); same(document.activeElement, $("input", d)); tab(true); same(document.activeElement.textContent, "B"); tab(false); same(document.activeElement, $("input", d)); document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); same(await p, null); same(document.activeElement, $("#bkProgram"));
    """


@case
def name_in_place():
    r"""
    await openText("Old name", "when the program starts\n    beep"); const el = $("#bkName"), names = async () => (await api("/api/blocks/programs")).programs.map((p) => p.name), type = (t) => { el.focus(); el.value = t; el.oninput(); }, key = (k) => el.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })); same(el.value, "Old name");
    type("New name"); key("Enter"); await until(() => BK.name === "New name"); const l = await names(); must(l.includes("New name") && !l.includes("Old name"), "renamed"); type("Nothing"); key("Escape"); same([el.value, BK.name], ["New name", "New name"]); await post("/api/blocks/program", { name: "Normal", data: bkSave() }); type("Normal"); key("Enter"); await until(() => $("#bkNameWhy")); must(/already have/.test($("#bkNameWhy").textContent)); same(BK.name, "New name"); must((await names()).includes("Normal")); key("Escape"); must(!$("#bkNameWhy"), "message gone");
    """


@case
def cards_do_what_the_menu_does():
    r"""
    await setMode("practice", true); await openText("Open one", "when the program starts\n    beep"); await post("/api/blocks/program", { name: "Card", data: LangProgram("when the program starts\n    forever\n        turn left 20 degrees") }); await showScreen("home"); await until(() => $("[data-program=Card] .pic .blocklyPath"), 6000, "a picture"); must($$(".pg .b-start").length, "Start blocks"); const names = async () => (await api("/api/blocks/programs")).programs.map((p) => p.name);
    $("[data-program=Card] .icon-btn").click(); await sleep(20); same($$("#menu .mi .grow").map((x) => x.textContent), ["Open", "Run on the screen", "Rename", "Make a copy", "Save as a file", "Move to the bin"]); menuItem("Make a copy"); await until(async () => (await names()).includes("Card copy")); same([BK.name, screenNow()], ["Open one", "home"]);
    $("#toasts").innerHTML = ""; await deleteProgram("Card copy"); must(!(await names()).includes("Card copy"), "in the bin"); same(BK.name, "Open one"); clickText("Undo", $("#toasts")); await until(async () => (await names()).includes("Card copy"));
    $("[data-program=Card] .go").click(); await until(() => BK.running); same([screenNow(), BK.name], ["home", "Card"]); await until(() => $("[data-program=Card].is-running")); $("#bkStop").click(); await until(() => !BK.running);
    $("[data-program=Card]").click(); await until(() => screenNow() === "program"); const w = BK.ws.getTopBlocks(true)[0].getHeightWidth().width; await openProgram("Card"); must(w > 100 && Math.abs(BK.ws.getTopBlocks(true)[0].getHeightWidth().width - w) < 1, "measured right while hidden " + w);
    """


@case
def the_look():
    r"""
    await setLook("light"); same(document.documentElement.dataset.theme, "light"); same((await api("/api/config")).ui.look, "light"); same(getComputedStyle(document.body).backgroundColor, "rgb(246, 246, 244)"); await monacoReady; await setLook("dark"); same(document.documentElement.dataset.theme, "dark"); await post("/api/ui", { look: "pink", autoConnect: "no", moreBlocks: 1, faces: [] }); const u = (await api("/api/config")).ui; same([u.look, u.autoConnect, u.moreBlocks, u.faces], ["dark", undefined, undefined, undefined]);
    """


@case
def search_opens_on_every_screen():
    r"""for (const s of ALL) { await showScreen(s); await sleep(50); const a = document.activeElement; a.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true, bubbles: true, cancelable: true })); await until(() => $(".qp-item")); must(/Programs/.test($(".qp").textContent) && /New program/.test($(".qp").textContent), s); document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); same($$(".qp").length, 0); same(document.activeElement, a, "focus on " + s); } await enterBlocks();"""


@case
def look_again_starts_nothing_by_itself():
    r"""
    fakeRobot(); const f = window.fetch, inv = BK.inv; window.LOG = []; window.INV = { ...inv, robot: defaultRobot("Robbie", null) }; window.fetch = async (u, o = {}) => { if (o.body) LOG.push([u, JSON.parse(o.body)]); if (u === "/api/blocks/inventory") { await sleep(400); return new Response(JSON.stringify(INV)); } return f(u, o); }; window.robbie = () => { S.connected = true; S.board = { id: "b1", name: "Robbie" }; BK.inv = INV; }; window.sent = (p) => LOG.filter(([u]) => u === p).map(([, b]) => b); window.keyOn = (key, o = {}) => { const e = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...o }); (document.activeElement || document.body).dispatchEvent(e); return e.defaultPrevented; };
    await openText("Loop B", "when the program starts\n    beep"); await openText("Sens", "when the program starts\n    show distance as \"d\""); BK.inv = INV; await setMode("robot", true); const look = async () => { runProgram(); await until(() => /isn't connected/.test(modalText())); clickText("Look again", $("#modalRoot")); await sleep(80); };
    await look(); same([$("#bkStop").disabled, $("#bkRun").disabled], [false, true], "Stop works while it looks"); keyOn("F5", { shiftKey: true }); await sleep(30); same($("#bkStop").disabled, true, "free at once"); await sleep(600); same([R.runs.length, modalText()], [0, ""], "not after Stop");
    await look(); await showScreen("home"); await openFromHome("Loop B"); await sleep(600); same([R.runs.length, BK.name, modalText()], [0, "Loop B", ""], "not another program"); await openProgram("Sens"); await sleep(60); INV = { ...INV, sources: { distance: [{ id: "a", label: "HC-SR04" }] } }; BK.inv = { ...INV, sources: {} }; await look(); await until(() => R.on, 2000, "with the sensor it runs"); same(R.runs.at(-1).name, "Sens"); R.end(true);
    """


@case
def stop_while_it_is_starting():
    r"""
    robbie(); await setMode("robot", true); await openText("Quick", "when the program starts\n    beep"); R.slow = 300; let n = R.stops; runProgram(); await until(() => BK.launching); must(!BK.running && keyOn(" "), "the space bar"); same(R.stops, n + 1); await until(() => R.on && !BK.launching); R.end(false);
    n = R.runs.length; for (let i = 0; i < 4; i++) must(keyOn("F5", { repeat: true }), "the page is not loaded again"); await sleep(500); same(R.runs.length, n, "a held F5"); R.slow = 0;
    const f = window.fetch; window.fetch = async (u, o) => { if (u === "/api/blocks/run") { await sleep(300); return new Response("{}"); } return f(u, o); };      // Stop came first: the server starts nothing and says nothing
    BK.inv = { ...INV, robot: null }; robotWizard({ step: "wheels" }); await until(() => W$("lifted")); W$("lifted").click(); await sleep(40); must(!$("#bkStop").disabled && !BK.running, "Stop is red before a wheel turns"); $("#bkStop").click(); await until(() => !BK.launching); await sleep(30); must(!WZ.test && $("#bkStop").disabled, "the test is over"); WZ.ctl.close(null); await until(() => !w$(".wz")); window.fetch = f;
    """


@case
def a_program_of_the_app_does_not_choose_the_place():
    r"""
    robbie(); await setMode("practice", true); await showScreen("robot"); R.runs.push({ name: TRY_NAME }); R.on = true; R.ev({ t: "run", mode: "robot", name: TRY_NAME }); await showScreen("program"); same([BK.running, BK.mode], [true, "practice"]); must(!$("#bkStop").disabled); $("#bkStop").click(); await until(() => !BK.running); same(BK.mode, "practice"); await setMode("robot", true);
    """


@case
def opening_another_program_says_what_it_stopped():
    r"""robbie(); await openText("Loop A", "when the program starts\n    beep"); await runProgram(); await until(() => BK.running); $("#toasts").innerHTML = ""; await showScreen("home"); await openFromHome("Loop B"); same([BK.running, BK.name], [false, "Loop B"]); must(/Loop A was stopped/.test($("#toasts").textContent), "told"); $("#toasts").innerHTML = ""; await openFromHome("Loop A"); same($("#toasts").textContent, "", "nothing ran");"""


@case
def jobs_that_move_the_robot_have_stop():
    r"""
    robbie(); const job = (id, kind) => { S.jobs.set(id, { id, kind, title: "Job " + id, status: "running", started: 1 }); updateStop(); }, stops = () => LOG.map(([u]) => u).filter((u) => /jobs/.test(u)); job(91, "build"); await showScreen("home"); must($("#bkStop").disabled, "a build does not move"); job(92, "custom"); job(93, "pub");
    for (const s of ["home", "robot", "program"]) { await showScreen(s); must(!$("#bkStop").disabled && getComputedStyle($("#bkStop")).display !== "none", "Stop on " + s); } must(doList().some((x) => x.label === "Stop Job 92"), "in the search"); keyOn("F5", { shiftKey: true }); await sleep(50); same(stops(), ["/api/jobs/92/stop", "/api/jobs/93/stop"], "only these"); S.jobs.clear(); updateStop();
    """


@case
def stop_works_while_a_job_starts():
    r"""
    robbie(); if (!ideInit) { initIDE(); ideInit = true; } const inner = window.fetch; let go; window.fetch = async (u, o) => { if (u === "/api/jobs" || /restart$/.test(u)) { await new Promise((r) => { go = r; }); return new Response(JSON.stringify({ id: 70, kind: "custom" })); } return inner(u, o); };
    try { await showScreen("tools"); must($("#bkStop").disabled); const p = startJob({ kind: "custom", command: "x" }); await until(() => go); must(!$("#bkStop").disabled, "a job that is starting"); go(); await p; must($("#bkStop").disabled, "over"); S.jobs.set(70, { id: 70, kind: "custom", title: "x", status: "exited" }); S.selJob = 70; go = null; renderJobs(); $("#jobRestart").click(); await until(() => go); must(!$("#bkStop").disabled, "Restart too"); go(); await until(() => $("#bkStop").disabled); } finally { window.fetch = inner; S.selJob = null; S.jobs.clear(); renderJobs(); updateStop(); }
    """


@case
def no_password_stops_the_job():
    r"""
    robbie(); const inner = window.fetch, out = "[sudo] password for odroid: ", stops = []; let text = out; window.fetch = async (u, o) => { if (u === "/api/jobs/71/output") return new Response(JSON.stringify({ job: { id: 71, status: "running" }, end: 1, data: btoa(text) })); if (u === "/api/jobs/71/stop") { stops.push(1); return new Response("{}"); } return inner(u, o); };
    const say = (t, m) => (evHandlers[t] || []).forEach((f) => f({ type: t, ...m })), asks = async () => { say("out", { job: 71, data: btoa(out), end: 1 }); await until(() => /Password needed/.test(modalText())); }, cancel = async () => { clickText("Cancel", $("#modalRoot")); await sleep(80); };
    try { await showScreen("home"); $("#toasts").innerHTML = ""; say("start", { job: { id: 71, kind: "fix", title: "Fix the robot setup", status: "running" } }); await asks(); text = out + "\r\nUnpacking\r\n"; await cancel(); same(stops.length, 0, "another window has typed it: it goes on"); text = out + "\r\n"; await asks(); await cancel(); same(stops.length, 0, "typed just now"); text = out; await asks(); await cancel();
      same(stops.length, 1, "it does not wait for ever"); must(/Fix the robot setup was stopped/.test($("#toasts").textContent), "told"); say("out", { job: 71, data: btoa(out), end: 2 }); await sleep(50); same([stops.length, modalText()], [2, ""], "the next step is not asked either"); say("exit", { job: 71, code: 1, summary: { status: "exited", code: 1 } }); await sleep(80); must(!/didn’t work/.test($("#toasts").textContent), "told once"); same(installBusy(), false, "the next one can start");
      S.jobs.set(71, { id: 71, kind: "fix", title: "Fix", status: "running" }); emit("connected", S.board); await until(() => /Password needed/.test(modalText()), 2000, "a page that is loaded again asks too"); await cancel(); } finally { window.fetch = inner; S.jobs.clear(); RP.job = null; $("#toasts").innerHTML = ""; $("#modalRoot").innerHTML = ""; renderJobs(); linkChanged(); }
    """


@case
def the_program_that_started_with_the_robot():
    r"""
    INV = { ...INV, autostart: "Loop A", autostart_running: "Loop A" }; robbie(); S.check = null; await showScreen("home"); await loadInventory(); const says = /Loop A is running. It started with Robbie/; must(says.test($("#hmRobot").textContent), "Home: " + $("#hmRobot").textContent); same($("#hmRobot h1").textContent, "Robbie is busy"); must($("[data-program='Loop A'].is-running"), "its card"); must(says.test($("#runSays").textContent), "for screen readers");
    for (const s of ALL) { await showScreen(s); must(!$("#bkStop").disabled, "Stop on " + s); } await showScreen("robot"); must(says.test($("#rpHead").textContent), "Robot page"); must(doList().some((x) => x.label === "Stop Loop A"), "in the search"); LOG.length = 0;
    await setMode("practice", true); await openProgram("Loop B"); await setMode("robot", true); await stopProgram(); must(sent("/api/blocks/stop").length && sent("/api/blocks/stop").every((b) => !b.all) && autoRuns(), "only the user ends it");
    await showScreen("home"); LOG.length = 0; must(keyOn(" "), "space bar"); await until(() => $("#bkStop").disabled); same(sent("/api/blocks/stop"), [{ all: true }]); must(!says.test($("#hmRobot").textContent), "Home knows"); same(sent("/api/blocks/autostart"), [], "it starts again with the robot"); setAuto("Loop A"); $("#bkStop").click(); await until(() => !autoRuns()); same(sent("/api/blocks/stop").length, 2);
    const old = autoNo; setAuto("Loop A"); setAuto("", old); same(autoRuns(), "Loop A", "a late answer does not count"); BK.inv = INV; await enterBlocks(); await openProgram("Loop B"); await runProgram(); await until(() => BK.running); same(autoRuns(), "", "running another one has ended it"); R.end(true); S.connected = false; S.board = null; BK.inv = null; linkChanged(); await setMode("practice", true); window.fetch = __fetch;
    """


@case
def another_window_starts_a_program():
    r"""
    const real = window.fetch, st = { programs: [], running: false, mode: "robot", name: "", starting: "" }; window.fetch = async (u, o) => (u === "/api/blocks/programs" ? new Response(JSON.stringify(st)) : real(u, o)); const say = (m) => evHandlers.blk.forEach((f) => f(m)), state = () => [$("#bkStop").disabled, $("#bkRun").disabled];
    try { await showScreen("program"); same(state(), [true, false]); st.starting = "Far"; say({ t: "starting", name: "Far", mode: "robot" }); same([state(), runningName()], [[false, true], "Far"], "Stop works, Run does not"); st.starting = ""; await until(() => $("#bkStop").disabled, 2000, "it was cancelled"); same(state(), [true, false]);
      BK.launching = 1; say({ t: "starting", name: "Mine", mode: "robot" }); same(BK.launching, 1, "its own start counts once"); BK.launching = 0; runButton(); } finally { window.fetch = real; }
    """


@case
def before_the_page_loads_again():
    r"""await setMode("practice", true); await openText("Other one", "when the program starts\n    beep"); await openText("Goes on", "when the program starts\n    forever\n        turn left 20 degrees"); await runProgram(); await until(() => BK.running); store.set("bkLast", "Other one");"""


@case
def reload_finds_the_running_program():
    r"""same(atStart[0], "home"); await until(() => BK.running, 4000, "it still runs"); same([BK.name, BK.runName, BK.mode, $("#bkStop").disabled], ["Goes on", "Goes on", "practice", false]); must((await api("/api/blocks/programs")).running, "opening it did not stop it"); $("#bkStop").click(); await until(() => !BK.running, 3000);"""
