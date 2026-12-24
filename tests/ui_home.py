"""Screen tests of Home: the first start, the robot card in every state, the program cards. Robots and answers of the server are pretended inside the page."""
CASES = {}


def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


@case
def first_start_finds_a_robot():
    r"""
    const F = window.F = { fetch: window.fetch, real: (u, o) => F.fetch.call(window, u, o), progs: null, boards: [], posts: [], connect: null, run: null }, ok = (x, status = 200) => new Response(JSON.stringify(x), { status });
    window.fetch = async (u, o = {}) => {
      const p = String(u).split("?")[0], b = typeof o.body === "string" ? JSON.parse(o.body) : null; if (b || o.method) F.posts.push([p, b]);
      if (p === "/api/scan" || p === "/api/disconnect") return ok({ ok: true }); if (p === "/api/connect" && F.connect) return F.connect(b, ok);
      if (p === "/api/blocks/programs" && F.progs) return ok({ programs: F.progs, running: BK.running, mode: BK.runMode, name: BK.runName });
      if (p === "/api/config" && F.boards) { const c = await (await F.real(u, o)).json(); return ok({ ...c, boards: F.boards, last: F.boards[0]?.id || "" }); }
      if (p === "/api/blocks/program" && F.bad && new URLSearchParams(String(u).split("?")[1]).get("name") === F.bad) return ok({ error: "This program file is damaged." }, 400);
      return F.real(u, o); };
    window.emitEv = (type, m = {}) => (evHandlers[type] || []).forEach((f) => f({ type, ...m })); window.blk = (m) => emitEv("blk", m); window.blue = () => $$("#home .btn.primary").filter((x) => x.getClientRects().length); window.noPractice = (what) => must(!/Practice|Missions/i.test($("#home").innerText), "no practice on Home: " + what); window.links = () => $$("#home .ways button").map((x) => x.textContent);
    await setMode("robot"); F.progs = []; await loadConfig(); HM.scan = "on"; await showScreen("home"); must(/find your robot/.test($("#home h1").textContent), "looking"); same(links(), ["Type its address", "Start without a robot"]); same(blue().length, 0); noPractice("first start");
    emitEv("scan_host", { host: { ip: "10.9.9.7", name: "printer.local", odroid: false } }); same(links(), ["Type its address", "Start without a robot"], "other devices are not shown"); must(!/printer/.test($("#home").textContent), "no printer");
    emitEv("scan_host", { host: { ip: "10.9.9.5", name: "ODROID-N2.local", odroid: true } }); same($("#home h1").textContent, "Found your robot"); same(blue().map((x) => x.textContent), ["Connect"]); must(/ODROID-N2\s*10\.9\.9\.5/.test($("#home .found").innerText.replace(/\n/g, " ")), "name without .local"); must(/Still looking for others/.test($("#home").textContent));
    const b = blue()[0]; emitEv("scan_host", { host: { ip: "10.9.9.8", name: "tv", odroid: false } }); must(b.isConnected, "nothing is drawn again when nothing new is shown"); clickText("My robot is not in the list", $("#home")); must(/Other devices[^]*printer/.test($("#home").innerText), "other devices"); same(blue().length, 1); HM.others = false; renderScan();
    """


@case
def login_in_place():
    r"""
    blue()[0].click(); const f = $("#home form.login"); must(f, "in the same place"); same([f.user.value, f.password.type, $("#home h1 + p").textContent], ["odroid", "password", "Type how you log in on it."]); same(blue().length, 1); await until(() => document.activeElement === f.password, 1000, "focus on the password");
    F.connect = (b, ok) => ok({ error: "Wrong user or password.", need_password: true }, 401); f.password.value = "bad"; emitEv("scan_host", { host: { ip: "10.9.9.9", name: "x", odroid: false } }); same($("#home form.login").password.value, "bad", "typed text stays"); $("#home form.login").requestSubmit();
    await until(() => /Wrong user/.test($("#home .fld-err")?.textContent)); same(F.posts.filter(([p]) => p === "/api/connect").at(-1)[1].host, "10.9.9.5"); same([$("#home form.login").user.value, document.activeElement.name], ["odroid", "password"]); same(getComputedStyle($("#home .fld-err")).color, getComputedStyle(Object.assign(document.body.appendChild(document.createElement("i")), { style: "color:var(--bad)" })).color, "in red");
    let go; F.connect = (b, ok) => new Promise((r) => { go = () => r(ok({ error: "No answer." }, 502)); }); $("#home form.login").requestSubmit(); await until(() => /Connecting/.test($("#home").textContent)); must(blue()[0].disabled, "only once"); clickText("Cancel", $("#home")); go(); await sleep(150); must(!$("#home form.login") && !/No answer/.test($("#home").textContent) && !S.link, "Cancel");
    emitEv("scan_done"); must(/Look again/.test($("#home").textContent)); S.scanHosts.clear(); renderScan(); same($("#home h1").textContent, "No robot found yet"); must(/It needs about a minute[^]*cable in[^]*same network/.test($("#home").innerText), "three tips"); same(blue().map((x) => x.textContent), ["Look again"]);
    clickText("Type its address", $("#home")); must($("#home #manualForm [name=host]") && $("#home #manualForm [name=port]"), "the form in place"); same(blue().length, 1); clickText("Back", $("#home")); must(!$("#manualForm")); noPractice("login"); F.connect = null;
    """


@case
def programs_but_no_robot_yet():
    r"""
    const now = Date.now() / 1000; F.progs = [["Guard dog", 20], ["Second", 86400], ["Third", 86400 * 40]].map(([name, a]) => ({ name, changed: now - a })); for (const p of F.progs) await F.real("/api/blocks/program", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: p.name, data: LangProgram(p.name === "Guard dog" ? "when the program starts\n    forever\n        turn left 20 degrees" : "when the program starts\n    beep") }) });
    HM.scan = "on"; S.scanHosts.clear(); await renderHome(); must(/find your robot/.test($("#hmRobot h1").textContent)); same(blue().length, 1); emitEv("scan_host", { host: { ip: "10.9.9.5", name: "ODROID-N2.local", odroid: true } }); must(/ODROID-N2/.test($("#hmRobot").textContent), "hit in the card"); same(blue().map((x) => x.textContent), ["Connect"]); noPractice("no robot yet");
    blue()[0].click(); await until(() => $("#modalRoot form.login")); same($("#modalRoot .login [name=user]").value, "odroid"); $("#modalRoot").innerHTML = ""; Object.assign(HM, { host: null, dialog: null });
    """


@case
def every_state_has_one_blue_button():
    r"""
    F.boards = [{ id: "r1", name: "Robbie", host: "10.9.9.1", port: 22, user: "odroid", key_auth: true }, { id: "r2", name: "Arm", host: "10.9.9.2", port: 22, user: "odroid" }]; await loadConfig(); linkChanged(); const h1 = () => $("#hmRobot h1").textContent, t = () => $("#hmRobot").innerText, one = (label) => { same(blue().map((x) => x.textContent.trim()), [label], h1()); noPractice(h1()); }, link = (state, text = "", id = "r1") => { S.link = state && { id, state, text }; linkChanged(); };
    same(h1(), "Robbie is not connected"); one("Connect"); link("busy"); one("Connecting"); must(/Cancel/.test(t())); link("ask"); one("Connect"); must($("#hmRobot input[type=password]"), "password field"); $("#hmRobot input").focus(); $("#hmRobot input").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); must(!S.link, "Esc closes the field"); link("failed", "No route <b>"); same(h1(), "Robbie does not answer"); one("Try again"); must(/No route <b>/.test(t()), "why, escaped"); link("ask", "", "r2"); one("Connect"); must($(".hm-others input"), "in the row of Arm"); link(null);
    S.connected = true; S.board = F.boards[0]; HM.invOf = "r1"; BK.inv = null; linkChanged(); same(h1(), "Robbie is ready"); must(/Looking at what it has/.test(t())); one("New program");
    const inv = { model: "N2", sources: { distance: [{ id: "a", label: "HC-SR04" }] }, cameras: [{ id: 0 }], lidars: [], analog: [], displays: [], serial: [], servos: [], pads: [], topics: [], i2c: [], missing: [], ros: false, robot: null, pins: [], autostart: "Second" };
    BK.inv = BK.lastInv = inv; linkChanged(); must(/Distance\s+Camera\s+Set up Robbie/.test(t()), "parts and set-up: " + t()); one("New program"); inv.robot = { ...defaultRobot("Robbie", null), drive: { kind: "pins", left: [11, 13, 12], right: [15, 16, 18], top_cm_s: 38, top_deg_s: 100 } }; linkChanged(); must(/Wheels/.test(t()) && !/Set up/.test(t())); must(/Starts with Robbie/.test($("[data-program=Second] small").textContent)); same($$("#home .pg small")[0].textContent, "Just now");
    S.check = { checks: [{ id: "i2c", title: "The sensor bus is off", status: "warn", fix: "x" }] }; linkChanged(); same(h1(), "Robbie needs a small fix"); must(/sensor bus is off/.test(t()) && /Fix/.test(t())); one("New program"); S.check = null;
    BK.name = "Guard dog"; blk({ t: "run", mode: "robot", name: "Guard dog" }); blk({ t: "live", values: { distance: [47, "cm"], temperature: [22.4, "°C"], x: [1, "var"], y: [2, "var"] } }); same(h1(), "Robbie is busy"); must(/Running Guard dog/.test(t())); await until(() => /47 cm/.test(t())); same($$("#hmRobot .hm-vals > div").length, 3); one("New program"); must($("[data-program='Guard dog'].is-running")); same($$("#home .go:not(:disabled)").length, 0);
    blk({ t: "error", message: "The sensor is silent.", block: null }); blk({ t: "ended", code: 1, stderr: "" }); same([h1(), screenNow()], ["Guard dog stopped", "home"]); one("New program"); S.board = F.boards[0]; S.connected = false; S.retrying = true; linkChanged(); same(h1(), "Reconnecting to Robbie"); must(/Distance[^]*Stop trying/.test(t()), "parts stay"); S.retrying = false; S.board = null; linkChanged(); must(/stopped/.test(h1())); one("Connect"); clickText("Show why", $("#hmRobot")); await until(() => screenNow() === "program"); must(!$("#bkError").hidden && /silent/.test($("#bkError").textContent), "the reason"); await showScreen("home"); same(h1(), "Robbie is not connected", "told once"); BK.inv = null;
    """


@case
def the_robot_card_opens_the_robot_page():
    r"""S.connected = true; S.board = F.boards[0]; BK.inv = BK.lastInv; linkChanged(); $("#hmRobot .st").click(); same(screenNow(), "robot"); await showScreen("home"); $("#hmRobot [aria-label='Show Robbie']").click(); same(screenNow(), "robot"); S.connected = false; S.board = null; BK.inv = null; await showScreen("home"); linkChanged(); $("#hmRobot .st").click(); same(screenNow(), "home", "not without a connection");"""


@case
def cards_show_the_programs():
    r"""
    await until(() => $$("#home .pg .pic .blocklyPath").length >= 3 && $$("#home .pg").every((c) => $(".pic svg .blocklyPath", c)), 6000, "pictures"); same($$("#home .pg b").map((x) => x.textContent), ["Guard dog", "Second", "Third"]); for (const c of $$("#home .pg")) { must($("small", c).textContent, "second line"); must($("[aria-label^='More for']", c) && $("[aria-label^='Run ']", c), "buttons"); same([c.getAttribute("role"), c.tabIndex], ["link", 0]); } must(!$("#hmFind"), "no search field for three");
    F.progs = [...F.progs, { name: "Broken", changed: 1.6e9 }, { name: "Nothing", changed: 1.5e9 }]; F.bad = "Broken"; await F.real("/api/blocks/program", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: "Nothing", data: { blocks: { languageVersion: 0, blocks: [] } } }) }); await renderHome(); await until(() => /This file is damaged/.test($("[data-program=Broken]").textContent) && /Empty/.test($("[data-program=Nothing]").textContent), 5000, "damaged and empty"); must(/2020/.test($("[data-program=Broken] small").textContent), "with the year");
    $("#toasts").innerHTML = ""; $("[data-program=Broken]").click(); await until(() => $("#toasts").textContent); await sleep(100); same(screenNow(), "home", "a damaged program does not show another one");
    const f = $("#hmFind"); f.focus(); f.value = "SEC"; f.oninput(); same($$("#home .pg b").map((x) => x.textContent), ["Second"]); must($("#home .pg .blocklyPath"), "with its picture"); linkChanged(); same([$("#hmFind").value, document.activeElement.id, $$("#home .pg").length], ["SEC", "hmFind", 1], "stays when Home is drawn again"); $("#hmFind").value = "zzz"; $("#hmFind").oninput(); must(/No program is called that/.test($("#home").textContent)); $("#hmFind").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); same([$("#hmFind").value, $$("#home .pg").length], ["", 5]);
    """


@case
def menus_of_home():
    r"""
    const key = (k) => document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })), names = () => $$("#menu .mi .grow").map((x) => x.firstChild.textContent); $("#hmMore").focus(); $("#hmMore").click(); await sleep(20); same(names(), ["Open a file", "Bin", "Sort by date", "Sort by name"]); same($$("#menu [role=menuitemradio]").map((x) => x.getAttribute("aria-checked")), ["true", "false"]); key("ArrowDown"); must(/Bin/.test(document.activeElement.textContent)); key("Escape"); same(document.activeElement.id, "hmMore");
    $("#hmMore").click(); menuItem("Sort by name"); await sleep(50); same($$("#home .pg b").map((x) => x.textContent), ["Broken", "Guard dog", "Nothing", "Second", "Third"]); HM.sort = "date"; await renderHome();
    $("[data-program=Second]").dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true })); await sleep(20); same(names(), ["Open", "Run on the screen", "Rename", "Make a copy", "Save as a file", "Move to the bin"]); same($$("#menu .danger").length, 1); F.progs = F.progs.map((p) => (p.name === "Third" ? { ...p, changed: Date.now() / 1000 } : p)); await renderHome(); key("Escape"); same(document.activeElement, $("[data-program=Second] .icon-btn"), "focus back, also after Home was drawn again");
    """


@case
def bin_and_undo_from_a_card():
    r"""
    F.progs = null; F.bad = ""; await renderHome(); await until(() => $("[data-program=Third]")); $("#toasts").innerHTML = ""; const names = async () => (await api("/api/blocks/programs")).programs.map((p) => p.name); $("[data-program=Third] .icon-btn").click(); menuItem("Move to the bin"); await until(async () => !(await names()).includes("Third")); same($("#modalRoot").children.length, 0, "no question"); await until(() => !$("[data-program=Third]")); clickText("Undo", $("#toasts")); await until(() => $("[data-program=Third]")); must((await names()).includes("Third"), "it is back");
    """


@case
def run_from_home():
    r"""
    await setMode("practice", true); await showScreen("home"); $("[data-program='Guard dog'] .go").click(); $("[data-program=Second] .go").click(); await until(() => BK.running); same([screenNow(), BK.name], ["home", "Guard dog"]); await until(() => $("[data-program='Guard dog'].is-running")); must(/Running/.test($(".pg.is-running small").textContent)); same($$("#home .go:not(:disabled)").length, 0); same($("#hmRobot h1").textContent, "Robbie is not connected"); must(/Guard dog runs on the screen/.test($("#hmRobot").textContent)); same(blue().length, 1); noPractice("running"); clickText("Watch", $("#hmRobot")); same([screenNow(), BK.running], ["program", true], "watching does not stop it"); await showScreen("home"); $("#bkStop").click(); await until(() => !BK.running && !$(".pg.is-running"));
    $("[data-program='Guard dog'] .go").click(); stopNow(); await sleep(1200); same(BK.running, false, "Stop before it runs cancels"); await setMode("robot"); $("[data-program=Second] .go").click(); await until(() => !$("#menu").hidden); must(/Where should it run/.test($("#menu").textContent)); const m = $("#menu").getBoundingClientRect(), r = $("[data-program=Second] .go").getBoundingClientRect(); must(Math.abs(m.right - r.right) < 3 || Math.abs(m.left - r.left) < 3, "at the pressed button"); hideMenu();
    HM.ranAt = Date.now(); BK.runMode = "practice"; blk({ t: "run", mode: "practice", name: BK.name }); blk({ t: "error", message: "It broke.", block: null }); blk({ t: "ended", code: 1, stderr: "" }); await until(() => screenNow() === "program", 1500, "an error right at the start shows itself"); must(/It broke/.test($("#bkError").textContent)); hideError();
    """


@case
def add_a_robot_and_a_file():
    r"""
    await showScreen("home"); clickText("Add a robot", $(".hm-others")); await until(() => $("#modalRoot .finding")); HM.scan = "on"; S.scanHosts.clear(); emitEv("scan_host", { host: { ip: "10.9.9.1", name: "robbie", odroid: true } }); must(/In your list/.test($("#modalRoot").textContent) && !/Found your robot/.test($("#modalRoot").textContent), "a saved robot is not a new one"); emitEv("scan_host", { host: { ip: "10.9.9.6", name: "new.local", odroid: true } }); same($$("#modalRoot .btn.primary").length, 1); must(/Found your robot/.test($("#modalRoot").textContent)); clickText("Close", $("#modalRoot")); await sleep(50); same([HM.host, HM.form], [null, ""]);
    const d = new DataTransfer(); d.items.add(new File([toExchange("Dropped", LangProgram("when the program starts\n    beep"), "3.2.0")], "Dropped.robot")); $("#home").dispatchEvent(new DragEvent("dragover", { dataTransfer: d, bubbles: true, cancelable: true })); must($("#screens > .pf-drop"), "drop here"); $("#home").dispatchEvent(new DragEvent("drop", { dataTransfer: d, bubbles: true, cancelable: true })); must(!$("#screens > .pf-drop")); await until(() => /Dropped/.test(modalText())); clickText("Open it", $("#modalRoot")); await until(() => BK.name.startsWith("Dropped") && screenNow() === "program"); same(BK.running, false);
    """


@case
def connects_by_itself_at_the_start():
    r"""
    const seen = []; F.connect = (b, ok) => { seen.push(b.id); return ok({ error: "No answer." }, 502); }; await showScreen("home"); S.cfg.autoscan = true; S.ui.autoConnect = false; started(); await sleep(50); same(seen, [], "switched off"); S.ui.autoConnect = true; started(); await until(() => seen.length); await until(() => !S.link); same([$("#hmRobot h1").textContent, $("#modalRoot").children.length], ["Robbie is not connected", 0], "quiet when it does not work"); S.cfg.boards[0].key_auth = false; started(); await sleep(50); same(seen, ["r1"], "not when it needs a password"); S.cfg.autoscan = false;
    window.fetch = F.fetch; F.boards = null; await loadConfig(); linkChanged(); await setMode("practice", true); await enterBlocks();
    """


@case
def the_start_with_the_robot_follows_the_program():
    r"""
    await openText("Morning", "when the program starts\n    beep"); await openText("Other", "when the program starts\n    beep"); fakeRobot({ autostart: "Morning", autostart_hash: "x" }); await setMode("robot", true); const starts = window.starts = [], sub = window.fetch; let down = false; const names = async () => (await api("/api/blocks/programs")).programs.map((p) => p.name), quiet = () => { $("#toasts").innerHTML = ""; }, dialog = () => until(() => $("#modalRoot").children.length);
    window.fetch = async (u, o = {}) => { if (u !== "/api/blocks/autostart") return sub(u, o); const b = JSON.parse(o.body); starts.push(b); return down ? new Response('{"error":"The robot did not answer in time."}', { status: 504 }) : new Response(JSON.stringify({ ok: true, name: b.on ? b.name : "", hash: b.on ? "y" : "" })); };
    try {
      await showScreen("home"); await until(() => /Starts with Robbie/.test($("[data-program=Morning]")?.textContent)); await renameTo("Morning", "Evening"); await until(() => /Starts with Robbie/.test($("[data-program=Evening]")?.textContent), 2000, "the card keeps its line"); same(starts, [], "no new copy for the robot");
      down = true; quiet(); let d = deleteProgram("Evening"); await dialog(); must(/Evening starts with Robbie/.test(modalText()), "asks"); clickText("Move to the bin", $("#modalRoot")); await d; must((await names()).includes("Evening"), "stays when the robot does not answer"); must(!/is in the bin/.test($("#toasts").textContent)); same(BK.inv.autostart, "Evening");
      down = false; quiet(); d = deleteProgram("Evening"); await dialog(); clickText("Move to the bin", $("#modalRoot")); await d; same([BK.inv.autostart, (await names()).includes("Evening")], ["", false]); starts.length = 0; clickText("Undo", $("#toasts")); await until(() => /does not start with Robbie any more/.test($("#toasts").textContent), 2000, "says so"); must((await names()).includes("Evening")); same(starts, [], "not switched on again");
      BK.inv.autostart = "Old name"; quiet(); d = deleteProgram("Evening"); await dialog(); must(/no program called “Old name”/.test(modalText()), "renamed without the robot"); clickText("Cancel", $("#modalRoot")); await d; must((await names()).includes("Evening"), "Cancel"); d = deleteProgram("Evening"); await dialog(); clickText("Stop that", $("#modalRoot")); await d; same([BK.inv.autostart, starts.map((x) => x.on)], ["", [false]]);
      const p = LangProgram("when the program starts\n    beep"); p.blocks.blocks[0].inputs.DO.block.type = "future_block"; await post("/api/blocks/program", { name: "Newer", data: p }); BK.inv.autostart = "Newer"; quiet(); same(await toggleAutostart("Newer"), false, "off, also when its blocks are unknown"); same([BK.inv.autostart, $("#toasts").textContent], ["", ""]);
      BK.inv.autostart = "Newer"; down = true; same(await toggleAutostart("Newer"), true, "still on when the robot does not answer");
    } finally { window.fetch = __fetch; S.connected = false; S.board = null; BK.inv = null; quiet(); $("#modalRoot").innerHTML = ""; linkChanged(); await setMode("practice", true); }
    """


@case
def a_card_opens_what_it_shows():
    r"""
    await openText("Card", "when the program starts\n    beep"); await showScreen("home"); const n = () => $$("[data-program=Card] .pic .blocklyPath").length; await until(n); const one = n(); await enterBlocks(); for (let i = 0; i < 3; i++) addNode(newBlock("beep")); await until(() => BK.saveTimer); await until(() => !BK.saveTimer && $("#bkSaved").textContent === "saved"); await showScreen("home"); await until(() => n() > one, 3000, "a new picture");
    const undo = () => BK.ws.getUndoStack().length, u = undo(); must(u, "something to undo"); await openFromHome("Card"); same(undo(), u, "the same file is not opened again"); await showScreen("home");
    await post("/api/blocks/program", { name: "Card", data: LangProgram("when the program starts\n    say \"window two\"") }); $("[data-program=Card]").click(); await until(() => screenNow() === "program"); await sleep(80); same(typesNow(), ["when_start", "say"], "the work of the other window");
    """


@case
def the_program_screen_has_the_work_of_the_other_window():
    r"""
    const other = (text) => post("/api/blocks/program", { name: "Shared", data: LangProgram(`when the program starts\n    ${text}`) }), saved = async () => { await until(() => BK.saveTimer); await until(() => !BK.saveTimer && $("#bkSaved").textContent === "saved"); return server("Shared"); }; await openText("Shared", "when the program starts\n    beep"); await showScreen("home");
    await other("say \"two\""); $("#rail [data-screen=program]").click(); await until(() => typesNow().includes("say"), 2000, "through the rail"); await sleep(80); addNode(newBlock("stop")); must((await saved()).includes('"say"'), "the next change keeps it");
    await showScreen("home"); await other("turn left 90 degrees"); await useBlock("stop"); same(typesNow(), ["when_start", "turn", "stop"], "a block from another screen"); must((await saved()).includes('"turn"')); $("#toasts").innerHTML = "";
    await enterBlocks(); await other("say \"three\""); window.dispatchEvent(new Event("focus")); await until(() => typesNow().includes("say"), 2000, "coming back to a window that stayed on Program"); await sleep(80); addNode(newBlock("beep")); window.dispatchEvent(new Event("focus")); await sleep(150); must(typesNow().includes("beep"), "own changes stay"); await saved();
    """


@case
def loaded_again_while_a_program_starts():
    r"""
    await until(() => !programBusy()); const real = window.fetch, stops = []; let starting = "Shared"; window.fetch = async (u, o) => { if (u === "/api/blocks/stop") { stops.push(1); starting = ""; } return String(u) === "/api/blocks/programs" ? new Response(JSON.stringify({ ...(await (await real(u, o)).json()), running: false, mode: "robot", name: "", starting })) : real(u, o); };
    try { await showScreen("home"); must($("#bkStop").disabled); await syncRunning(); same([$("#bkStop").disabled, programBusy()], [false, true], "Stop is there"); same(runningName(), "Shared"); must($$("#home .go").every((x) => x.disabled), "nothing else can start"); await sleep(600); must(!$("#bkStop").disabled, "as long as it starts"); $("#bkStop").click(); await until(() => $("#bkStop").disabled, 2000, "over"); same([stops.length, programBusy()], [1, false]); } finally { window.fetch = real; }
    """


@case
def newer_and_damaged_programs_are_shown():
    r"""
    const p = LangProgram("when the program starts\n    beep\n    beep"); p.blocks.blocks[0].inputs.DO.block.next.block.type = "future_block"; await post("/api/blocks/program", { name: "Future", data: p }); await openText("Here", "when the program starts\n    beep"); await showScreen("home"); await until(() => $("[data-program=Future]")); $("[data-program=Future] .go").click(); await until(() => screenNow() === "program", 3000, "the copy is shown"); same([BK.name, BK.running], ["Future (copy)", false]);
    const real = window.fetch; window.fetch = async (u, o) => (String(u) === "/api/blocks/program?name=Junk" ? new Response('{"error":"This program file is damaged.","last_good":"v1"}', { status: 400 }) : String(u).startsWith("/api/blocks/version?") ? new Response(JSON.stringify(LangProgram("when the program starts\n    beep"))) : real(u, o));
    try { await showScreen("home"); $("#toasts").innerHTML = ""; await openFromHome("Junk"); same(screenNow(), "home"); clickText("Open the last good version", $("#toasts")); await until(() => screenNow() === "program", 3000, "the good version is shown"); same(BK.name, "Junk (repaired)"); } finally { window.fetch = real; $("#toasts").innerHTML = ""; }
    """


@case
def the_menu_says_where_it_runs():
    r"""
    await showScreen("home"); await until(() => $("[data-program=Here]")); fakeRobot(); const run = (name) => { cardMenu($(`[data-program="${name}"] .icon-btn`), name); const t = $$("#menu .mi .grow")[1].textContent; hideMenu(); return t; };
    try { await setMode("robot", true); same(run("Here"), "Run on Robbie"); await setMode("practice", true); same(run("Here"), "Run on the screen"); MissionView.held = true; same(run("Here"), "Run on Robbie", "the Practice of a mission ends with it"); }
    finally { MissionView.held = false; S.connected = false; S.board = null; BK.inv = null; linkChanged(); }
    """


@case
def a_running_program_keeps_its_new_name():
    r"""
    await setMode("practice", true); await openText("Runner", "when the program starts\n    forever\n        turn left 20 degrees"); await runProgram(); await until(() => BK.running); await showScreen("home"); await until(() => $("[data-program=Runner].is-running")); await renameTo("Runner", "Racer"); await until(() => $("[data-program=Racer].is-running"), 2000, "its card"); same($("#runSays").textContent, "Racer is running");
    await enterBlocks(); same([BK.runName, BK.running], ["Racer", true], "also after asking the server"); $("#bkStop").click(); await until(() => !BK.running);
    """
