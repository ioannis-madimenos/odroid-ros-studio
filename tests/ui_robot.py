"""Screen tests of the Robot page and the Tools screen: rows, setup, pins, trying the sensors, without a robot. The robot is pretended inside the page."""
CASES = {}


def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


@case
def rows_setup_and_pins():
    r"""
    window.P = $("#robotPage"); window.act = (a, n = 0) => $$(`#robotPage [data-a="${a}"]`)[n]; window.rows = (sec) => $$(`#robotPage [aria-labelledby=${sec}] .li`).map((x) => $("b", x).textContent);
    window.ME = () => ({ v: 1, name: "Robbie", drive: { kind: "pins", left: [29, 31, 32], right: [35, 36, 26], topic: "/cmd_vel", top_cm_s: 38, top_deg_s: 200, measured: true }, front: "auto", ultra: { trig: 13, echo: 15 }, parts: [{ name: "lamp", pin: 11 }], brake_cm: 15 });
    window.withSensors = (over = {}) => { const bme = [{ id: "i2c:2:0x76:bme280", label: "BME280" }]; fakeRobot({ i2c: [{ bus: 2, addr: 118, kind: "bme280", label: "BME280" }], sources: { distance: [{ id: "ultra:13:15", label: "ultrasonic sensor" }], temperature: bme, humidity: bme, pressure: bme }, cameras: [{ id: "/dev/video0", label: "HD Webcam" }], robot: ME(), autostart: "", ...over }); S.check = { checks: [] }; linkChanged(); };
    window.REAL = (await post("/api/boards", { name: "Robbie", host: "10.9.9.1", port: 22, user: "odroid" })) && await loadConfig() || S.cfg.boards.at(-1); await openText("Guard dog", "when the program starts\n    beep"); withSensors(); S.board = REAL; linkChanged(); await setMode("robot", true); await showScreen("robot");
    same($("h1", P).textContent, "Robbie"); must(/Connected/.test($(".st", P).textContent) && $(".st", P).title.includes("odroid@"), "state with the address as title"); must($("h1", P) === document.activeElement, "focus on the title");
    same(rows("rpHas"), ["Distance", "Temperature, humidity, air pressure", "Camera", "Lamp", "Add a sensor", "Try the sensors", "Make a program for all of them"]); must(/looks ahead/.test($("[aria-labelledby=rpHas] .li small", P).textContent), "front sensor"); same($$(".li > .ic svg", P).length >= 11, true, "every row has an icon");
    same(rows("rpSet"), ["Wheels", "Brakes by itself", "Starts by itself", "Check the setup", "Set up Robbie again", "ROS settings"]); must(/38 cm per second/.test($("#bkRobot").textContent) && /All good/.test($("#bkRobot").textContent), "small lines");
    same($$(".pins button", P).length, 40); const kind = (n) => { const b = $(`.pins [data-pin="${n}"]`); return b.disabled ? "off" : b.classList.contains("mine") ? b.style.background : "free"; }, color = (c) => { const x = document.createElement("i"); x.style.background = catColor(c); return x.style.background; };
    same([1, 3, 5, 12, 11, 13, 29, 10].map(kind), ["off", color("camera"), color("camera"), "free", color("pins"), color("sense"), color("move"), "off"]); same($$(".key span", P).map((x) => x.textContent), ["wheels", "distance", "BME280", "lamp", "free", "power, or taken"]);
    same($$(".btn.primary", P).filter((b) => b.offsetParent).length, 0, "nothing to do, so no blue button");
    """


@case
def plus_adds_a_block():
    r"""
    $("#toasts").innerHTML = ""; const has = (t) => typesNow().includes(t); act("use").click(); same($$("#menu .mi").map((x) => x.textContent), ["Show distance on the screen", "When distance goes below 20 cm", "Save distance to a file", "Only the value"], "complete pieces first"); menuItem("Only the value"); await until(() => has("sense")); same(screenNow(), "robot"); must(/Added to Guard dog/.test($("#toasts").textContent), "says where it went"); same(act("use").getAttribute("aria-label"), "Use Distance in Guard dog");
    act("use", 1).click(); must($$("#menu .mi").length === 6 && /Show temperature/.test($("#menu").textContent) && /When humidity goes above 60/.test($("#menu").textContent), "for each measurement"); menuItem("Show humidity"); await until(() => BK.ws.getAllBlocks(false).some((b) => b.type === "sense" && b.getFieldValue("Q") === "humidity"));
    act("use", 3).click(); await until(() => has("pin_set")); same(BK.ws.getAllBlocks(false).find((b) => b.type === "pin_set").getFieldValue("P"), "11"); clickText("Show", $("#toasts")); await until(() => screenNow() === "program"); await showScreen("robot");
    """


@case
def settings_go_to_the_robot():
    r"""
    const pick = (a, v) => { const s = act(a); s.value = v; s.dispatchEvent(new Event("change", { bubbles: true })); }; must(!act("front"), "one sensor, no choice"); pick("brake", "30"); await until(() => R.posts.at(-1)?.brake_cm === 30); await until(() => act("brake").value === "30");
    R.fail = "The robot is busy."; pick("brake", "10"); await until(() => /robot is busy/.test($("#toasts").textContent)); same(act("brake").value, "30", "a refused change is taken back"); R.fail = null; $("#toasts").innerHTML = "";
    withSensors({ lidars: [{ id: "topic:/scan", label: "laser scanner (/scan)" }], sources: { distance: [{ id: "ultra:13:15", label: "ultrasonic sensor" }, { id: "lidar:topic:/scan", label: "laser scanner (/scan), front" }] } }); S.board = REAL; linkChanged();
    same(rows("rpHas").slice(0, 3), ["Distance", "Camera", "Laser scanner"], "the scanner is one row"); must(/looks ahead/.test($$("[aria-labelledby=rpHas] .li", P)[2].textContent), "automatic takes the scanner"); same([...act("front").options].map((o) => o.value), ["auto", "topic:/scan", "ultra:13:15"]);
    pick("front", "ultra:13:15"); await until(() => R.posts.at(-1).front === "ultra:13:15"); await until(() => /looks ahead/.test($("[aria-labelledby=rpHas] .li", P).textContent)); withSensors(); S.board = REAL; linkChanged();
    """


@case
def a_pin_gets_a_name():
    r"""
    const b = $(".pins [data-pin='12']"); b.focus(); b.click(); await sleep(30); const all = $$("#menu .mi"); same(all[0].textContent, "Give it a name"); must(all.length <= 11 && all.every((x) => /^menuitem/.test(x.getAttribute("role"))) && $("#menu").getAttribute("role") === "menu", "a proper menu");
    const key = (k) => document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })), was = document.activeElement; key("ArrowDown"); must(document.activeElement !== was && $("#menu").contains(document.activeElement), "arrow keys"); key("Escape"); same([$("#menu").hidden, document.activeElement.dataset.pin], [true, "12"]);
    $(".pins [data-pin='12']").click(); menuItem("Give it a name"); await until(() => w$("input[name=name]")); same(w$("select").value, "12"); w$("input[name=name]").value = "fan"; clickText("OK", $("#modalRoot")); await until(() => R.robot?.parts.length === 2); same(R.robot.parts[1], { name: "fan", pin: 12 }); await until(() => rows("rpHas").includes("Fan"));
    act("part", 1).click(); same($$("#menu .mi").map((x) => x.textContent), ["Change the name", "Remove the name"]); menuItem("Remove"); await until(() => R.robot.parts.length === 1); await until(() => !rows("rpHas").includes("Fan"));
    $(".pins [data-pin='29']").click(); same($$("#menu .mi").map((x) => x.textContent), ["Test the wheels", "Change the pins"]); hideMenu(); $(".pins [data-pin='3']").click(); same($$("#menu .mi").length, 6, "the sensor on it"); hideMenu();
    """


@case
def try_the_sensors():
    r"""
    act("try").click(); await until(() => BK.running); const run = R.runs.at(-1); same([run.mode, run.name], ["robot", "Trying the sensors"]); must(!/drive|pin_set|motor|servo/.test(run.code), "it only reads"); for (const q of ["distance", "temperature", "humidity", "pressure"]) must(run.code.includes(`sense("${q}"`), q); must(/doing_for\(60\)/.test(run.code), "a minute");
    R.ev({ t: "live", values: { distance: [84.23, "cm"], temperature: [24.11, "°C"], "air pressure": [1013.4, "hPa"], humidity: [null, "%"] } }); await until(() => /84\.2 cm/.test($("[aria-labelledby=rpHas]", P).textContent)); same($$(".rp-vals", P).map((x) => $$("span", x).map((y) => y.textContent)), [["84.2 cm"], ["Temperature24.1 °C", "Humidityno reading", "Air pressure1013 hPa"]]);
    must(!act("use").closest(".li").textContent.includes("Distance"), "the value takes the place of +"); must(!$("#bkStop").disabled && getComputedStyle($("#bkStop")).display !== "none", "Stop is there"); for (const a of ["brake", "wheels", "setup"]) same([act(a).disabled, act(a).title], [true, "Stop the program first."], a);
    await showScreen("home"); must(/Trying the sensors/.test($("#hmRobot").textContent), "Home says it"); await showScreen("robot"); must(/84\.2 cm/.test(P.textContent), "still there"); const n = R.stops; act("hide").click(); await until(() => !BK.running); must(R.stops > n, "Hide stops it"); same([$$(".rp-vals", P).length, !!act("try"), act("brake").disabled], [0, true, false]);
    R.slow = 300; act("try").click(); await sleep(60); must(!$("#bkStop").disabled, "Stop while it starts"); $("#bkStop").click(); await sleep(700); must(!R.on && !BK.running, "a late start is stopped again"); R.slow = 0;
    """


@case
def locked_while_a_program_runs():
    r"""
    S.ui.seen = { ["wheels:" + S.board.id]: 1 }; await runProgram(); await until(() => BK.running); must(/running Guard dog/.test($(".st", P).textContent), "says what runs"); for (const a of ["brake", "wheels", "setup", "try"]) must(act(a).disabled, a); $(".pins [data-pin='12']").click(); must($("#menu .mi").disabled, "no new name now"); hideMenu(); await stopProgram(); await until(() => !BK.running); must(!act("brake").disabled, "free again");
    """


@case
def starts_by_itself():
    r"""
    const inner = window.fetch, sent = []; window.fetch = async (u, o = {}) => { if (u !== "/api/blocks/autostart") return inner(u, o); const b = JSON.parse(o.body); sent.push(b); return new Response(JSON.stringify({ ok: true, name: b.on ? b.name : "", hash: b.on ? await codeHash(b.code) : "" })); };
    must(/Nothing/.test($$("#bkRobot .li", P)[2].textContent), "nothing yet"); act("starts").click(); await until(() => MENU.open); const all = $$("#menu .mi"); same([all[0].textContent, all[0].getAttribute("aria-checked"), all.at(-1).textContent], ["Nothing", "true", "What it said last time"]); must(all.length <= 11, "short"); menuItem("Guard dog");
    await until(() => sent.length === 1 && /Guard dog/.test($$("#bkRobot .li", P)[2].textContent)); same([sent[0].name, sent[0].on, !!act("update")], ["Guard dog", true, false]);
    BK.inv.autostart_hash = "old"; RP.oldAt = 0; renderRobotPage(); await until(() => act("update"), 3000, "Update"); must(/An older version of Guard dog/.test($("#bkRobot").textContent), "says so"); act("update").click(); await until(() => sent.length === 2 && !act("update")); same(sent[1].name, "Guard dog");
    act("starts").click(); await until(() => MENU.open); same($$("#menu [aria-checked=true]").map((x) => x.textContent), ["Guard dog"]); menuItem("Nothing"); await until(() => sent.length === 3 && /Nothing/.test($$("#bkRobot .li", P)[2].textContent)); same(sent[2].on, false); window.fetch = inner;
    """


@case
def robot_menu_and_name():
    r"""
    act("more").click(); const all = $$("#menu .mi").map((x) => x.textContent); same(all, ["Rename", "Change address or user", "Restart the robot", "Switch the robot off", "Forget this robot"]); must($$("#menu .mi svg").length >= 5, "icons"); menuItem("Rename"); await until(() => w$("input[name=n]")); same(w$("input[name=n]").value, "Robbie"); w$("input[name=n]").value = "Rosie"; clickText("OK", $("#modalRoot"));
    await until(() => $("h1", P).textContent === "Rosie"); same([R.robot.name, S.cfg.boards.find((b) => b.id === REAL.id).name, S.board.name], ["Rosie", "Rosie", "Rosie"], "on the robot and in the list"); await until(() => rows("rpSet").includes("Set up Rosie again")); await nameBoard(S.board, "Robbie"); BK.inv.robot.name = "Robbie"; REAL = S.board; $("#toasts").innerHTML = "";
    """


@case
def what_needs_doing_comes_first():
    r"""
    S.check = { checks: [{ id: "groups", status: "warn", fix: "groups", title: "Access to USB devices", detail: "" }, { id: "x", status: "ok", title: "fine", detail: "" }] }; BK.inv.missing = ["python3-opencv"]; linkChanged(); must(/needs a small fix/.test($(".rp-note", P).textContent) && /Access to USB devices/.test($(".rp-note", P).textContent), "the fix"); must(act("helpers") && /1 small fix/.test($("#bkRobot").textContent), "helpers and the row"); same($$(".btn.primary", P).map((b) => b.dataset.a), ["fix"]);
    if (!ideInit) { initIDE(); ideInit = true; } const say = (t, m) => (evHandlers[t] || []).forEach((f) => f({ type: t, ...m })); say("start", { job: { id: 77, kind: "blocks_deps", title: "Install helpers", status: "running" } }); must(/Install helpers/.test($("#rpJob").textContent) && screenNow() === "robot", "progress on the page"); say("out", { job: 77, data: btoa("Unpacking opencv\r\n"), end: 18 }); same($("#rpJob small").textContent, "Unpacking opencv"); emit("exit", { ...S.jobs.get(77), code: 1, status: "exited" }); await until(() => /It didn't work/.test($("#rpJob").textContent)); act("hidejob").click(); must(!$("#rpJob"), "hidden"); S.jobs.clear(); renderJobs();
    fakeRobot({ robot_copy: true }); S.board = REAL; S.check = null; linkChanged(); same(rows("rpSet"), ["Set up Robbie", "Use the settings saved on this computer", "Starts by itself", "Check the setup", "ROS settings"]); same($$(".btn.primary", P).map((b) => b.dataset.a), ["setup"], "the one blue button"); must(/No sensors found/.test(P.textContent) && /shows how to connect it/.test(P.textContent) && !act("try"), "no sensors"); act("setup").click(); await until(() => w$(".wz")); $("#modalRoot .wz").closest(".modal-back").dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); await until(() => !w$(".wz"));
    """


@case
def names_from_devices_are_only_text():
    r"""
    window.HACK = 0; const x = `<img src=x onerror="HACK=1">`; withSensors({ sources: { distance: [{ id: "topic:/a", label: x }, { id: `serial:/dev/x"'#d`, label: x }] }, displays: [{ id: "i2c:2:0x3c", label: x }], serial: [{ path: `/dev/x"'`, label: x, kind: "values", names: [x] }], boards: [{ key: x, label: x, group: "mcu" }], robot: { ...ME(), ultra: null, parts: [{ name: x, pin: 12 }] }, autostart: x, missing: [x] }); S.board = { ...REAL, name: x }; linkChanged(); await sleep(150); same([$$("img", P).length, HACK], [0, 0]);
    const keys = robotThings().flatMap((t) => t.reads.map((r) => r.key)); same(new Set(keys).size, keys.length, "every sensor has its own name"); act("try").click(); await until(() => BK.running); must(!/^.*onerror=\"HACK=1\"/m.test(R.runs.at(-1).code), "quotes stay inside the text"); $("#bkStop").click(); await until(() => !BK.running); withSensors(); S.board = REAL; linkChanged();
    """


@case
def fits_in_every_size():
    r"""
    const wide = () => $$("#robotPage button, #robotPage b, #robotPage small, #robotPage h1, #robotPage h2").filter((x) => x.offsetParent && x.scrollWidth > x.clientWidth + 1 && getComputedStyle(x).display !== "inline").map((x) => x.textContent.slice(0, 30)); same(wide(), []); same(P.scrollWidth <= P.clientWidth, true, "nothing sticks out"); const box = $("#screens"); box.style.width = "620px"; await sleep(50); same(P.scrollWidth <= P.clientWidth, true, "also when it is narrow"); must($(".pins", P).scrollWidth > $(".pins", P).clientWidth && $(".pins button", P).getBoundingClientRect().width >= 28, "the pins scroll in their card"); box.style.width = "";
    """


@case
def not_connected_and_no_robot():
    r"""
    S.connected = false; S.board = null; BK.inv = null; linkChanged(); same($$(".btn.primary", P).map((b) => b.textContent.trim()), ["Connect"]); same($$(".li", P).map((x) => $("b", x).textContent), ["Change address or user"]); must(!$(".pins", P), "no pins"); act("connect").focus(); act("connect").click(); await until(() => $("form.ask", P)); const i = $("form.ask input", P); same(document.activeElement, i, "ready to type"); i.value = "sec"; refreshPage(); linkChanged(); same([$("form.ask input", P).value, document.activeElement === $("form.ask input", P)], ["sec", true], "typing goes on"); clickText("Cancel", P); same($$("form.ask", P).length, 0);
    act("more").click(); same($$("#menu .mi").map((x) => x.textContent), ["Rename", "Change address or user", "Forget this robot"]); hideMenu(); for (const b of [...S.cfg.boards]) await api("/api/boards/" + b.id, { method: "DELETE" }); await loadConfig(); linkChanged(); must(/find your robot/i.test($("h1:not([hidden])", $("#bkDevices")).textContent) && $("#rpHead").hidden, "the search"); must($$("button.link", P).some((b) => /Type its address/.test(b.textContent)), "or its address");
    """


@case
def tools_screen():
    r"""
    await showScreen("tools"); must(!$("#toolsOff").hidden && /Tools work on the robot/.test($("#toolsOff").textContent), "without a robot"); same($$("#toolsOff .btn.primary").length, 1); same($$("#activity button").map((b) => b.querySelector("span").textContent), ["Files", "Packages", "ROS", "Find in files", "Hardware", "Computer"]); must($$("#activity button, #tbBuild, #tbRun").every((b) => b.disabled), "nothing to press"); same($("#sbConn").textContent.trim(), "Not connected");
    const r = (s) => $(s).getBoundingClientRect(); must(r("#tbRun").right <= r("#bkStop").left, "Run and Stop side by side"); same(["#tbStop", "#tbDisconnect", "#boardChip", "#tbSettings", "#actLearn"].filter((s) => $(s)), []); fakeRobot(); S.info = { ros_distros: [] }; S.stats = { cpu: 12, temp: 48, mem_total: 4e9, mem_avail: 3e9, load: [0.1], cpus: 6, uptime: 9, disk_used: 1, disk_total: 2 }; linkChanged(); await showScreen("tools"); updateStatusBar();
    must(!$("#workbench").hidden && $("#toolsOff").hidden, "the workbench"); same([$("#sbCpu").textContent, $("#sbTemp").textContent], ["Load 12 %", "48 °C"]); showView("board"); must($("#activity [data-view=board]").classList.contains("on") && /Restart the robot/.test($("#boardView").textContent) && !/\bboard\b/i.test($("#boardView").textContent), "Computer, in plain words"); $("#activity [data-view=board]").click(); must($("#workbench").classList.contains("noside"), "a second click hides the side"); showView("files"); must(!commands().some((c) => /…$|\bboard\b/i.test(c.label)), "names of the commands");
    S.connected = false; S.board = null; S.stats = null; BK.inv = null; linkChanged(); await enterBlocks(); await setMode("practice", true);
    """


@case
def ros_is_optional():
    r"""
    fakeRobot(); BK.inv.robot = defaultRobot("Robbie", null); const ros = { id: "ros", title: "ROS 2", status: "warn", detail: "Not installed. Blocks work without it.", why: "", fix: "install_ros" }, inner = window.fetch; window.fetch = async (u, o) => (u === "/api/board/check" ? new Response(JSON.stringify({ checks: [ros] })) : inner(u, o)); S.check = { checks: [ros] };
    await showScreen("home"); linkChanged(); must(/Robbie is ready/.test($("#hmRobot").textContent), "ready: " + $("#hmRobot").textContent); same($$("#rail .warn-dot").length, 0, "no amber dot"); await showScreen("robot"); must(/All good/.test($("#bkRobot").textContent) && !$("#robotPage [data-a=fix]"), "nothing to fix");
    $("#robotPage [data-a=check]").click(); await until(() => w$(".fix-list")); must(/ROS 2 \(optional\)/.test(modalText()), "still in the list"); const box = w$("input"), ok = $$("#modalRoot .modal-foot .btn").at(-1); same([box.checked, ok.disabled], [false, true], "nothing ticked, nothing to press"); box.click(); same(ok.disabled, false); box.click(); same(ok.disabled, true); clickText("Not now", $("#modalRoot")); $("#toasts").innerHTML = ""; window.fetch = inner;
    """


@case
def progress_on_every_screen():
    r"""
    fakeRobot(); BK.inv.robot = defaultRobot("Robbie", null); if (!ideInit) { initIDE(); ideInit = true; } const inner = window.fetch, posts = [], bad = { id: "groups", title: "Access to sensors", status: "warn", detail: "", why: "", fix: "groups" }; let answer; window.fetch = async (u, o) => { if (u === "/api/board/check") { await new Promise((r) => { answer = r; }); return new Response(JSON.stringify({ checks: [bad] })); } if (u === "/api/board/fix" || u === "/api/jobs") { posts.push(u); return new Response(JSON.stringify({ id: 80 + posts.length })); } return inner(u, o); };
    const say = (t, m) => (evHandlers[t] || []).forEach((f) => f({ type: t, ...m })), card = () => $("#hmRobot").textContent; S.check = { checks: [bad] }; await showScreen("home"); linkChanged(); clickText("Fix", $("#hmRobot")); await until(() => answer); must(/Checking/.test(card()) && $("#hmRobot .acts .btn").disabled, "it is looking: " + card()); runBoardCheck({ popup: true, force: true }); answer(); await until(() => w$(".fix-list")); same($$("#modalRoot .fix-list").length, 1, "one dialog"); clickText("Fix selected", $("#modalRoot")); await until(() => posts.length === 1);
    say("start", { job: { id: 81, kind: "fix", title: "Fix the robot setup", status: "running" } }); must(/Fix the robot setup/.test(card()) && $("#hmRobot .spinner") && !/small fix/.test(card()), "on Home: " + card()); say("out", { job: 81, data: btoa("Unpacking\r\n"), end: 11 }); must(/Unpacking/.test(card()), "its last line"); await showScreen("robot"); must(/Fix the robot setup/.test($("#rpJob")?.textContent), "on the Robot page, started elsewhere"); await showScreen("home");
    $("#toasts").innerHTML = ""; await fixChecks(["groups"]); await installHelpers(["python3-opencv"]); same(posts.length, 1, "no second one"); must(/still running/.test($("#toasts").textContent), "says why"); S.jobs.get(81).status = "exited"; emit("exit", { ...S.jobs.get(81), code: 1 }); must(!/Fix the robot setup/.test(card()) && /didn’t work/.test($("#toasts").textContent), "a failure is told");
    S.jobs.clear(); S.exitWaiters.clear(); RP.job = null; renderJobs(); S.check = { checks: [] }; S.checking = ""; window.fetch = inner; $("#toasts").innerHTML = ""; $("#modalRoot").innerHTML = ""; linkChanged();
    """


@case
def the_side_panel_follows():
    r"""
    fakeRobot(); await setMode("robot", true); await showScreen("program"); const inv = BK.inv, t = () => $("#bkParts").textContent; renderLive(); must(/not set up yet/.test(t()), "before"); await saveRobot({ drive: { kind: "pins", left: [29, 31, 32], right: [35, 36, 26], top_cm_s: 38, top_deg_s: 200, measured: true } }); must(/38 cm per second/.test(t()) && !/not set up yet/.test(t()), "after the set-up: " + t());
    await saveRobot({ parts: [{ name: "fan", pin: 12 }] }); must(/Fan/i.test(t()), "a new name"); BK.inv = null; renderLive(); must(/could not see/.test(t()), "nothing known"); BK.inv = inv; linkChanged(); must(/Fan/i.test(t()), "the robot has answered: " + t());
    """


@case
def the_bigger_map_ends_with_practice():
    r"""
    const main = $(".bk-main"), big = () => [main.classList.contains("big"), Math.round($(".bk-side").getBoundingClientRect().width) > 400]; await showScreen("program"); await setMode("practice", true); bigMap(true); same(big(), [true, true]); await setMode("robot", true); same(big(), [false, false], "the editor gets its place back"); await setMode("practice", true); same(big(), [true, true], "remembered"); same($("#bkRooms [data-r=big]").getAttribute("aria-pressed"), "true", "its button"); bigMap(false); same(big(), [false, false]); await setMode("robot", true);
    """


@case
def the_tour_ends_with_the_connection():
    r"""if (!ideInit) { initIDE(); ideInit = true; } S.guideOpen = true; activate(GUIDE); must(!$("#guide").hidden, "the tour"); await closeAllTabs(true); same([S.active, $("#guide").hidden, $("#welcome").hidden], [null, true, false], "the welcome page");"""


@case
def set_up_before_the_editor_was_opened():
    r"""
    const f = document.createElement("iframe"); f.style = "position:fixed;left:0;top:0;width:1200px;height:800px;z-index:99"; f.src = location.href; document.body.append(f); const run = (c) => f.contentWindow.eval(c), all = (s) => [...f.contentDocument.querySelectorAll(s)]; await until(() => { try { return run("S.booted && screenNow() === 'home'"); } catch (e) { return false; } }, 12000, "a fresh start");
    run(`window.sleep = ${sleep}; window.fakeRobot = ${fakeRobot}; fakeRobot(); linkChanged();`); same(run("BK.ws || null"), null, "no editor yet"); const b = await until(() => all("#hmRobot .btn").find((x) => /Set up/.test(x.textContent)), 4000, "the button"); b.click(); b.click(); await until(() => all("#modalRoot .wz").length, 6000, "the set-up"); await sleep(200); same(all("#modalRoot .wz").length, 1, "once"); f.remove();
    """
