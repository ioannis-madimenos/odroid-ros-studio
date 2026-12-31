"""Screen tests of the search (Ctrl K), Settings and Help."""
import json
import os

CASES = {}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sentences.txt"), encoding="utf-8") as _f:      # every 20th sentence that must be understood
    SOME = [x.split(" => ")[0].strip() for x in _f if " => " in x and not x.startswith("#") and not x.strip().endswith("=> ?")][::20]

def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


@case
def search_empty():
    r"""
    window.ALL = ["home", "program", "robot", "tools", "help", "settings"]; window.qkey = (k, o = {}) => document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...o }));
    window.rowsNow = () => $$(".qp-item").map((x) => $(".t b", x).textContent); window.groupsNow = () => $$(".qp-group").map((x) => x.textContent); window.closeSearch = () => { $("#modalRoot").innerHTML = ""; hideMenu(); };
    window.search = async (t) => { if (!$(".qp")) openFinder(); await until(() => $(".qp-item")); const i = $(".qp input"), was = $(".qp-list").firstChild; i.value = t; i.dispatchEvent(new Event("input")); await until(() => $(".qp-list").firstChild !== was && $(".qp-list").firstChild, 5000, "an answer to " + t); return rowsNow(); };
    for (const n of ["Alpha", "Beta", "Gamma", "Guard dog"]) { await openText(n, "when the program starts\n    beep"); await sleep(20); }
    for (const s of ALL) { await showScreen(s); await sleep(40); const a = document.activeElement; qkey("k", { ctrlKey: true }); await until(() => $(".qp-item"), 3000, "opens on " + s); same(groupsNow(), ["Programs", "Do"], s); same(rowsNow().slice(0, 3), ["Guard dog", "Gamma", "Beta"], "the last three on " + s); must($$(".qp-item").length <= 8, "short"); same($$(".qp-item.on").map((x) => x.id), ["qp0"], "first row marked"); same($(".qp input").getAttribute("aria-activedescendant"), "qp0"); qkey("Escape"); same([$(".qp"), document.activeElement], [null, a], "Esc on " + s); }
    openFinder(); await until(() => $(".qp-item")); qkey("ArrowDown"); same($(".qp-item.on").id, "qp1"); qkey("ArrowUp"); const o = $(".qp-item.on"); must(getComputedStyle($("small", o)).display !== "none" && getComputedStyle($("small", $("#qp1"))).display === "none", "the verb stands in the marked row"); same([$(".qp-list").getAttribute("role"), o.getAttribute("role"), o.getAttribute("aria-selected")], ["listbox", "option", "true"]); closeSearch();
    """


@case
def a_sentence_becomes_blocks():
    r"""
    await showScreen("home"); same((await search("if distance is less than 20 then stop driving")).slice(0, 2), ["Add to Guard dog", "Make a new program with it"]); must($(".qp-pic .blocklyPath"), "picture"); const p = $(".qp-pic").getBoundingClientRect(); must(p.height > 90 && p.height <= 160 && $(".qp-pic svg").getBoundingClientRect().width > 300, "size of the picture " + p.height); same($(".qp-item.on .t b").textContent, "Add to Guard dog");
    qkey("Enter"); await until(() => screenNow() === "program" && typesNow().includes("if")); must(typesNow().includes("stop") && BK.name === "Guard dog", "added"); same($(".qp"), null); await until(() => !BK.saveTimer);
    await search("turn left 45 degrees"); qkey("ArrowDown"); qkey("Enter"); await until(() => BK.name.startsWith("My program")); await sleep(300); same(typesNow(), ["when_start", "turn"]); must((await server(BK.name)).includes("turn"), "saved"); must((await server("Guard dog")).includes('"if"'), "the other one is kept");
    await search("when the camera sees red beep"); qkey("ArrowDown"); qkey("Enter"); await sleep(500); must(typesNow()[0] === "when_color" && !typesNow().includes("when_start"), "a start block stays the first: " + typesNow());
    const r = await search("pleese drive forwrd 20 cm"); must(/^Did you mean: drive forward 20 cm/.test(r[0]), r[0]); must(!$(".qp-pic"), "no picture for a guess"); closeSearch(); await openProgram("Guard dog");
    """


@case
def a_sentence_is_kept_when_the_page_draws_slowly():
    r"""
    const draw = window.requestAnimationFrame; window.requestAnimationFrame = (f) => setTimeout(() => draw(f), 600);      // the canvas reports what changed only after that
    try {
      await openProgram("Guard dog"); await showScreen("home"); await search("play a tone"); const n = (await server("Guard dog")).length;
      await search("when the camera sees red beep"); qkey("Enter"); await until(() => screenNow() === "program" && typesNow().includes("when_color"));
      await openProgram("Alpha"); same(BK.name, "Alpha"); must((await server("Guard dog")).includes("when_color"), "the block is saved, although another program was opened at once");
    } finally { window.requestAnimationFrame = draw; closeSearch(); }
    """


@case
def the_same_answers_as_the_field():
    r"""
    await showScreen("program"); const say = $("#bkSay"); let n = 0;
    for (const t of ["drive forward 20 cm", "trun left", "distance", "drive", "wait 2 seconds", "take a photo", "follow", "say hello", "camera", "turn the lamp on", "blink pin 11", ...SOME]) {
      say.focus(); say.value = t; say.oninput(); const a = $(".t", $$("#bkIdeas .mi").find((x) => $(".bk-tile:not(.plain)", x)))?.textContent; say.value = ""; say.blur(); await search(t); const pic = $(".qp-pic"), first = $$(".qp-item").find((x) => /^Did you mean/.test($(".t b", x).textContent) || $(".bk-tile:not(.plain)", x)); closeSearch();
      must(a, "the field knows " + t); if (pic) same(ideasFor(t).list[0].t, a, t); else same($(".t b", first).textContent.replace(/^Did you mean: /, ""), a, t); n++;
    } must(n > 20, "some sentences of tests/sentences.txt too");
    """


CASES["the_same_answers_as_the_field"] = f"const SOME = {json.dumps(SOME)};" + CASES["the_same_answers_as_the_field"]


@case
def programs_robots_and_nothing():
    r"""
    await post("/api/boards", { name: "Zorba", host: "127.0.0.1", port: 9, user: "odroid" }); await loadConfig(); linkChanged(); await showScreen("home");
    same((await search("guard"))[0], "Guard dog"); same($(".qp-item.on mark").textContent, "G"); qkey("Enter"); await until(() => screenNow() === "program" && BK.name === "Guard dog"); must((await search("dgo gurad")).length && !rowsNow().includes("Guard dog"), "no nonsense"); must((await search("gurad")).includes("Guard dog"), "a slip of the finger");
    same((await search("zor"))[0], "Zorba"); must(groupsNow().includes("Robots") && !rowsNow().includes("Connect Zorba"), "only once"); same((await search("connect zorba"))[0], "Connect Zorba");
    same(await search("qqzz <b>x"), ["New program called “qqzz <b>x”"]); must(/Try drive, turn, wait, distance, camera/.test($(".qp-empty").textContent), "help"); qkey("Enter"); await until(() => BK.name === "qqzz <b>x"); same(typesNow(), ["when_start"]);
    openFinder({ only: "programs" }); await until(() => $(".qp-item")); same($(".qp input").placeholder, "Open a program"); same(groupsNow(), ["Programs"]); must(rowsNow().includes("Alpha") && !rowsNow().includes("New program"), "programs only"); same(await search("alp"), ["Alpha"]); qkey("Enter"); await until(() => BK.name === "Alpha");
    await setMode("practice", true); await openText("Runner", "when the program starts\n    forever\n        turn left 20 degrees"); await showScreen("home"); await search("runner"); qkey("Enter", { ctrlKey: true }); await until(() => BK.running); same(screenNow(), "home", "Ctrl Enter runs it from here");
    openFinder(); await until(() => $(".qp-item")); same(rowsNow()[0], "Stop Runner"); same((await search("stop"))[0], "Stop Runner"); qkey("Enter"); await until(() => !BK.running, 3000, "stopped");
    """


@case
def everything_can_be_found():
    r"""
    fakeRobot({ missing: [] }); BK.inv.robot = defaultRobot("Robbie", null); await openText("Finder", "when the program starts\n    beep"); await setMode("robot", true); const inner = window.fetch, ok = (x) => new Response(JSON.stringify(x)); window.did = [];
    const fake = { "/api/blocks/autostart": { name: "Finder", hash: "" }, "/api/blocks/autostart_log": { text: "" }, "/api/board/check": { checks: [] }, "/api/hardware": { devices: [], i2c: [], types: {}, removed: [] }, "/api/blocks/inventory": BK.inv, "/api/disconnect": { ok: true }, "/api/fs/find": { files: [] } }; window.fetch = async (u, o) => { const p = String(u).split("?")[0]; did.push(p); return S.connected && fake[p] ? ok(fake[p]) : inner(u, o); };
    pickFile = () => did.push("pick"); await showScreen("program"); await sleep(200); const all = doList(), labels = all.map((x) => x.label);
    for (const w of ["New program", "Run Finder", "Connect Zorba", "Set up Robbie again", "Check Robbie", "Undo", "Redo", "Rename the program", "Make a copy", "Tidy up the blocks", "Earlier versions", "Blocks I removed", "Save as a file", "Open a file", "Bin", "Start with Robbie", "What it said last time", "Program in words", "Show Python", "Add a robot", "Disconnect Robbie", "Test the wheels", "Look at the sensors again", "Try the sensors", "Name a pin", "ROS settings", "Tools", "Practice on the screen", "Missions", "Dark look", "Light look", "Show all block groups", "Keys", "What is new, About"]) must(labels.includes(w), "in the list: " + w);
    for (const x of all) { must(ICONS[x.icon], "icon of " + x.label); for (const w of [x.label, ...x.words.split(", ")]) { await showScreen("program"); must((await search(w)).includes(x.label), `“${w}” finds ${x.label}, not ${rowsNow()}`); } } closeSearch();
    for (const label of labels.filter((l) => !/^(Disconnect|Run|Connect)/.test(l))) { await showScreen("program"); const x = doList().find((y) => y.label === label); if (!x) continue; const p = x.run({}); await sleep(120); closeSearch(); $$("#toasts > *").forEach((t) => t.remove()); if (WZ) WZ.dispose(); if (BK.running || programBusy()) { stopNow(); await until(() => !programBusy(), 4000, "over: " + label); } if (S.ui.look !== "dark") await setLook("dark"); await setMode("robot", true); }
    must(did.includes("pick") && did.includes("/api/blocks/autostart_log") && did.includes("/api/hardware"), "really done"); await saveUi({ moreBlocks: false }); await showScreen("program");
    S.connected = false; S.board = null; BK.inv = null; window.fetch = window.__fetch; linkChanged(); const none = doList().map((x) => x.label).join("|"); must(!/Robbie|wheels|sensors|ROS settings|Name a pin|last time/.test(none), "nothing that needs a robot: " + none);
    """


@case
def open_run_and_delete_by_name():
    r"""
    await setMode("practice", true); for (const n of ["Alpha", "Beta", "Guard dog", "Guard dog copy"]) await openText(n, "when the program starts\n    forever\n        turn left 20 degrees"); await showScreen("home"); const names = async () => (await api("/api/blocks/programs")).programs.map((p) => p.name), acts = () => $$(".qp-item").map((x) => $("small", x)?.textContent);
    for (const q of ["open guard dog", "show guard dog", "please open the guard dog", "open my guard dog", "the guard dog"]) { const r = await search(q); same([r[0], acts()[0]], ["Guard dog", "Open"], q); if (/open|show/.test(q)) must(!r.some((x) => /^(Run|Move) /.test(x)), "nothing else than opening: " + r); }
    await search("open guard dog"); qkey("Enter"); await until(() => BK.name === "Guard dog" && screenNow() === "program"); await sleep(200); same(programBusy(), false, "it does not run"); same((await search("open beta"))[0], "Beta"); closeSearch(); await openProgram("Guard dog copy"); await showScreen("home");
    for (const [q, want] of Object.entries({ "delete guard dog": "Move Guard dog to the bin", "delete alpha": "Move Alpha to the bin", "remove the beta": "Move Beta to the bin", "run guard dog": "Run Guard dog", "start alpha": "Run Alpha", "please run my beta": "Run Beta", "delete guard dog copy": "Move Guard dog copy to the bin", "run": "Run Guard dog copy", "delete it": "Move Guard dog copy to the bin", "delete this program": "Move Guard dog copy to the bin" })) same((await search(q))[0], want, q);
    await search("run alpha"); qkey("Enter"); await until(() => BK.running); same([BK.name, BK.runName], ["Alpha", "Alpha"]); $("#bkStop").click(); await until(() => !BK.running); await openProgram("Guard dog copy"); $("#toasts").innerHTML = ""; await search("delete guard dog"); qkey("Enter"); await until(() => /Guard dog is in the bin/.test($("#toasts").textContent)); const left = await names(); same([left.includes("Guard dog"), left.includes("Guard dog copy"), BK.name], [false, true, "Guard dog copy"]);
    clickText("Undo", $("#toasts")); await until(async () => (await names()).includes("Guard dog")); await deleteProgram("Guard dog copy"); $("#toasts").innerHTML = ""; await openProgram("Guard dog");
    """


@case
def tools_find_commands_and_files():
    r"""
    fakeRobot(); S.info = { home: "/h", ros_distros: [] }; S.root = "/h/ws"; const inner = window.fetch; window.fetch = async (u, o) => (String(u).startsWith("/api/fs/find") ? new Response(JSON.stringify({ files: ["/h/ws/src/talker/node_one.py"] })) : inner(u, o)); S.fileIndex = null; document.body.dataset.screen = "tools";
    const r = await search("terminal"); must(groupsNow().includes("Tools") && r.includes("New terminal"), "commands: " + r); await until(async () => (await search("node_one")).some((x) => /node_one\.py/.test(x)), 4000, "files"); must(groupsNow().includes("Files"), "group"); closeSearch(); document.body.dataset.screen = "program"; must(!(await search("terminal")).includes("New terminal"), "only on Tools"); closeSearch();
    S.connected = false; S.board = null; S.root = null; S.info = {}; S.fileIndex = null; BK.inv = null; window.fetch = window.__fetch; linkChanged();
    """


@case
def settings_work_at_once():
    r"""
    await showScreen("settings"); const page = $("#settingsPage"), radio = () => $$("[role=radio]", page).map((b) => b.getAttribute("aria-checked")), cfg = async () => (await api("/api/config")).ui; await setLook("dark"); same(radio(), ["true", "false", "false"]); must($$("[role=radio] svg.lk", page).length === 4, "pictures"); must(!/Save/.test(page.innerText), "no Save");
    $("[data-look=dark]", page).focus(); qkey("ArrowRight"); same([document.documentElement.dataset.theme, document.activeElement.dataset.look, $$("[role=radio][tabindex='0']", page).length], ["light", "light", 1]); same(radio(), ["false", "true", "false"]); await until(async () => (await cfg()).look === "light", 2000, "stored"); qkey("ArrowRight"); same([S.ui.look, document.documentElement.dataset.theme], ["auto", darkWish.matches ? "dark" : "light"]); qkey("ArrowRight"); same(S.ui.look, "dark");
    const sw = (a) => $(`[data-a=${a}]`, page); same([sw("auto").getAttribute("aria-checked"), sw("more").getAttribute("aria-checked")], ["true", "false"]); sw("auto").focus(); sw("auto").click(); same([S.ui.autoConnect, sw("auto").getAttribute("aria-checked"), document.activeElement === sw("auto")], [false, "false", true]); await until(async () => (await cfg()).autoConnect === false, 2000); sw("auto").closest(".li").click(); same(S.ui.autoConnect, true, "the whole row");
    sw("more").click(); same(S.ui.moreBlocks, true); await until(async () => (await cfg()).moreBlocks === true, 2000); sw("more").click(); same(S.ui.moreBlocks, false); must(sw("ros").disabled && /Connect a robot first/.test(sw("ros").textContent), "without a robot");
    S.connected = true; S.board = { id: "b1", name: "Robbie" }; renderSettings(); sw("ros").click(); await until(() => /ROS and code editor/.test(modalText())); closeSearch(); S.connected = false; S.board = null; linkChanged();
    """


@case
def help_leads_everywhere():
    r"""
    await showScreen("help"); const page = $("#helpPage"), go = (a) => { showScreen("help"); $(`[data-a=${a}]`, page).click(); }; must(/Eight small challenges on the screen\. \d of 8 solved/.test(page.innerText) && page.innerText.includes(`ODROID ROS Studio ${APP()}`), "texts"); same($$(".li.key", page).length, 12, "keys in the window"); must($("[data-a=ros]", page).disabled, "Learn ROS needs a robot");
    go("missions"); await until(() => $("#modalRoot .ms-list")); closeSearch(); go("keys"); await until(() => $("#modalRoot .shortcuts")); closeSearch(); go("about"); await until(() => /What is new/.test(modalText()) && /releases/.test(modalText())); must(!$("#modalRoot table"), "the keys are on the page now"); closeSearch();
    await setMode("robot", true); go("practice"); await until(() => screenNow() === "program" && BK.mode === "practice");
    """


@case
def fits_and_can_be_read():
    r"""
    const rgb = (c) => { const m = c.match(/[\d.]+/g).map(Number); return m.length < 4 ? [...m, 1] : m; }, over = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3])).concat(1), lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
    const ground = (e) => { const l = []; for (; e; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c[3]) { l.push(c); if (c[3] === 1) break; } } return l.reverse().reduce((a, c) => over(c, a), [255, 255, 255, 1]); };
    const look = (box, where) => { for (const e of $$("b, small, span, h1, h2, kbd, button, input, .qp-group, .qp-empty", box)) { if (!e.getClientRects().length || e.closest(":disabled, .lk, .both, .qp-pic, .bk-tile")) continue; const s = getComputedStyle(e); must(e.scrollWidth <= e.clientWidth + 1 || s.textOverflow === "ellipsis" || !e.clientWidth, `${where}: “${e.textContent.slice(0, 30)}” is cut`); must(e.getBoundingClientRect().right <= innerWidth, where + ": over the edge");
      if (![...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim())) continue; const g = ground(e), a = lum(over(rgb(s.color), g)), b = lum(g), r = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); must(r >= 4.5, `${where}: “${e.textContent.slice(0, 30)}” ${r.toFixed(2)}`); } };
    for (const l of ["light", "dark"]) { await setLook(l); for (const s of ["settings", "help"]) { await showScreen(s); await sleep(150); look($(SCREENS[s][0]), s + " " + l); } for (const q of ["", "drive", "rob", "turn left 45 degrees", "pleese drive forwrd 20 cm", "qqzz"]) { if (q) await search(q); else { openFinder(); await until(() => $(".qp-item")); } look($(".qp"), `search “${q}” ${l}`); closeSearch(); } showAbout(); await sleep(250); look($("#modalRoot .modal"), "about " + l); closeSearch(); }
    """


@case
def programs_by_name_with_small_words():
    r"""
    await setMode("practice", true); for (const n of ["My program", "Watch dog", "Alpha"]) await openText(n, "when the program starts\n    forever\n        turn left 20 degrees"); const first = async (q) => { await search(q); return $(".qp-item.on .t b")?.textContent; }, no = [];
    for (const [q, want] of Object.entries({ "delete my program": "Move My program to the bin", "run my program": "Run My program", "open my program": "My program", "delete the program": "Move Alpha to the bin", "run program": "Run Alpha", "delete program watch dog": "Move Watch dog to the bin", "run the program watch dog": "Run Watch dog", "start watch dog program": "Run Watch dog", "open program watch dog": "Watch dog", "program watch dog": "Watch dog" })) { const got = await first(q); if (got !== want) no.push(`${q}: ${got}`); } same(no, []);
    closeSearch(); openFinder({ only: "programs" }); await until(() => $(".qp-item")); same(await search("program watch dog"), ["Watch dog"], "Open another"); closeSearch();
    await showScreen("program"); await runProgram(); await until(() => BK.running); same([await first("run watch dog"), rowsNow().some((x) => /^New program|^Run/.test(x))], ["Watch dog", false], "while Alpha runs"); same(await first("run alpha"), "Alpha"); closeSearch(); $("#bkStop").click(); await until(() => !BK.running);
    for (const n of ["My program", "Watch dog", "Alpha"]) await post("/api/blocks/op", { op: "delete", name: n }); BK.name = ""; await openLast();
    """


@case
def everyday_words():
    r"""
    fakeRobot({ missing: [] }); BK.inv.robot = defaultRobot("Robbie", null); await openText("Morning", "when the program starts\n    beep"); await setMode("robot", true); await showScreen("home"); const boards = S.cfg.boards, no = [], marked = () => { const m = $(".qp-item.on"); return m && [$(".t b", m).textContent, !!$(".bk-tile:not(.plain)", m)]; };
    const want = { "Dark look": "dark mode, dark, night, change the background", "Light look": "light mode", "Switch Robbie off": "shut down, shutdown, turn off, turn off the robot, switch off, power off, switch the robot off please", "Restart Robbie": "restart, restart robot, reboot, reboot the robot", "Add a robot": "how do i connect my robot, connect my robot, find my robot, new robot, wifi", "Move Morning to the bin": "delete morning, delete program, delete, remove program",
      "Run Morning": "run, start, run my program, start program, how do i start", "New program": "create program, new project, examples", "Open another program": "load program, list programs, show my programs", "Save as a file": "save, save my program, export", "Rename the program": "rename, change name", "Rename Robbie": "rename my robot, change robot name, robot name", "Test the wheels": "test motors, wheels, wheels not working", "Set up Robbie again": "setup, set up, setup robot", "Earlier versions": "old version, history",
      Bin: "recover deleted program, open the bin", Missions: "tutorial, learn, game", Settings: "settings, open settings", Keys: "help, keyboard shortcuts", Robot: "robot settings, what can it do", "Start with Robbie": "autostart, start when it boots", "Disconnect Robbie": "disconnect, log out", "Look at the sensors again": "look at the sensors", "Add a sensor": "add sensor, connect a sensor, dfrobot", "Name a pin": "pin names", "What is new, About": "update, about" };
    S.cfg.boards = []; for (const [label, list] of Object.entries(want)) for (const q of list.split(", ")) { await search(q); if (marked()?.[0] !== label) no.push(`${q}: ${marked()} instead of ${label}`); } same(no, []);
    for (const q of ["black background", "close", "bigger text", "play music", "where is my program", "sleep", "football", "hello", "password", "zoom in", "quit", "my robot does not connect"]) { await search(q); must(!marked()?.[1], `“${q}” marks a block: ${marked()}`); }
    for (const q of ["turn", "camera", "distance", "trun left", "pleese drive forwrd 20 cm", "drive"]) { await search(q); must(marked()?.[1], `“${q}” is about the robot: ${marked()}`); }
    await search("play music"); const n = typesNow().length; qkey("Enter"); must($(".qp") && marked()[1], "Enter only marks a guess"); same([typesNow().length, screenNow()], [n, "home"]); qkey("ArrowDown"); must(marked(), "the arrows work"); closeSearch(); await search("play music"); qkey("ArrowDown"); same($(".qp-item.on").id, "qp0"); closeSearch();
    S.cfg.boards = boards; const posts = [], inner = window.fetch; window.fetch = async (u, o) => { if (u === "/api/board/power") posts.push(u); return inner(u, o); }; await search("shut down"); qkey("Enter"); await until(() => /Switch Robbie off\?/.test(modalText())); clickText("Cancel", $("#modalRoot")); await sleep(50); same(posts, [], "it asks first"); window.fetch = inner;
    await search("delete morning"); qkey("Enter"); await until(() => /Morning is in the bin/.test($("#toasts").textContent)); clickText("Undo", $("#toasts")); await until(async () => (await api("/api/blocks/programs")).programs.some((p) => p.name === "Morning")); $("#toasts").innerHTML = "";
    S.connected = false; S.board = null; BK.inv = null; window.fetch = window.__fetch; linkChanged(); must(!doList("Morning").some((x) => /^(Restart|Switch)/.test(x.label)), "not without a robot");
    """
