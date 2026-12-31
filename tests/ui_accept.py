"""Screen tests over the whole app: every size and both looks (sizes, contrast), every menu, the keyboard, the mouse, never practice by itself."""
CASES = {}


def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


# what the page must fulfil in every state: A8, A25 to A28
LOOK_AT = r"""
    const LUM = (c) => { const f = (x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); }, RGB = (s) => (s.match(/[\d.]+/g) || []).map(Number), over = (a, b) => [0, 1, 2].map((i) => a[i] * (a[3] ?? 1) + b[i] * (1 - (a[3] ?? 1)));
    const ground = (e) => { const l = []; for (let x = e; x; x = x.parentElement) { const c = RGB(getComputedStyle(x).backgroundColor); if (c.length && (c[3] ?? 1) > 0) { l.push(c); if ((c[3] ?? 1) === 1) break; } } return l.reverse().reduce((b, c) => over(c, b), [255, 255, 255]); };
    const seen = (e) => { const r = e.getBoundingClientRect(); if (!r.width || !r.height) return false; for (let x = e; x; x = x.parentElement) { const s = getComputedStyle(x); if (s.visibility === "hidden" || +s.opacity === 0) return false; } return true; };
    window.lookAt = (where) => { const bad = [], dark = document.documentElement.dataset.theme === "dark", open = $("#modalRoot .modal, #modalRoot .qp"), note = (w, e) => bad.push(`${where}: ${w}: ${e.id || e.className} “${e.textContent.trim().slice(0, 30)}”`);
      for (const e of $$("body *")) { if (e.closest(".blocklySvg, .blocklyFlyout, svg, .ic, #editor, .xterm, .vh, .blocklyWidgetDiv, .blocklyDropDownDiv, .ms-stars, option") || !seen(e)) continue; const s = getComputedStyle(e), r = e.getBoundingClientRect(), own = [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
        if (own && /^(BUTTON|B|SMALL|SPAN|H1|H2|H3|P)$/.test(e.tagName) && s.display !== "inline" && s.textOverflow !== "ellipsis" && e.clientWidth && e.scrollWidth > e.clientWidth + 1) note("cut off", e); if (r.right > innerWidth + 1 && !e.closest(".pins, .bk-pins")) note("over the edge", e);
        if (own && !e.closest(":disabled, .hm-lost, .old")) { const g = ground(e), a = LUM(over(RGB(s.color), g)), b = LUM(g), k = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), px = parseFloat(s.fontSize); if (k < (px >= 24 || (px >= 19 && +s.fontWeight >= 700) ? 3 : 4.5)) note("contrast " + k.toFixed(2), e); }
        const c = RGB(s.backgroundColor); if (!dark && c.length && (c[3] ?? 1) === 1 && LUM(c) < 0.2 && !e.closest(".btn, .bk-tile, .toggle, .sw, .dot, .pins, .bk-pins, .key, .looks, [data-look], .count, .badge, #bkMap, .rm-pic, .wz-steps, .wz-pins, .warn-dot, .led, .bar, .ms-no, .num")) note("dark in the light look " + s.backgroundColor, e); }
      for (const b of $$("button, input, select, textarea, [role=button], [role=link]")) if (seen(b) && !b.closest(".blocklySvg, #editor, .xterm") && !(b.textContent.trim() || b.getAttribute("aria-label") || b.title || b.labels?.length || b.placeholder)) note("no name", b);
      const blue = $$(".btn.primary").filter((b) => seen(b) && !(open && !open.contains(b)) && !b.closest("#bkNotes")); if (blue.length > 1) note(blue.length + " blue buttons", blue[1]);
      const a = $("#bkRun").getBoundingClientRect(), z = $("#bkStop").getBoundingClientRect(); if (screenNow() === "program" && a.right > z.left) note("Run and Stop overlap", $("#bkRun")); return bad; };
    window.ALL = ["home", "program", "robot", "tools", "help", "settings"];
"""


@case
def a_robot_and_programs():
    r"""%s
    window.ME = () => ({ v: 1, name: "Robbie", drive: { kind: "pins", left: [29, 31, 32], right: [35, 36, 26], topic: "/cmd_vel", top_cm_s: 38, top_deg_s: 200, measured: true }, front: "auto", ultra: { trig: 13, echo: 15 }, parts: [{ name: "lamp", pin: 11 }], brake_cm: 15 });
    for (const [n, t] of [["Guard dog", "when the program starts\n    say \"I am on guard\"\n    forever\n        if distance is less than 60 then\n            beep\n        else\n            drive forward at 40 %%\n\nwhen the camera sees red\n    pop up \"red\""], ["A name that is nearly as long as a name can ever be", "when the program starts\n    drive forward"], ["C", "when the program starts\n    beep"], ["D", "when the program starts\n    beep"]]) await openText(n, t);
    for (const [name, host] of [["Arm", "10.9.9.2"], ["Robbie", "10.9.9.1"]]) await post("/api/boards", { name, host, port: 22, user: "odroid" }); await loadConfig(); S.cfg.last = S.cfg.boards.find((b) => b.name === "Robbie").id; await openProgram("Guard dog");
    window.on = async (over = {}) => { const bme = [{ id: "i2c:2:0x76:bme280", label: "BME280" }]; fakeRobot({ i2c: [{ bus: 2, addr: 118, kind: "bme280", label: "BME280" }], sources: { distance: [{ id: "ultra:13:15", label: "ultrasonic sensor" }], temperature: bme, humidity: bme, pressure: bme }, cameras: [{ id: "/dev/video0", label: "HD Webcam" }], robot: ME(), autostart: "D", ...over }); S.board = S.cfg.boards.find((b) => b.id === S.cfg.last); S.info = { ros_distros: ["jazzy"] }; S.check = { checks: [] }; S.stats = { cpu: 12, temp: 48, mem_total: 4e9, mem_avail: 3e9, load: [0.1], cpus: 6, uptime: 9, disk_used: 1, disk_total: 2 }; await setMode("robot", true); linkChanged(); };
    window.off = async () => { S.connected = false; S.board = null; S.check = null; BK.inv = null; await setMode("robot", true); linkChanged(); }; window.shut = () => { hideMenu(); $("#modalRoot").innerHTML = ""; $("#toasts").innerHTML = ""; };
    """


a_robot_and_programs.__doc__ = a_robot_and_programs.__doc__.replace("%s", LOOK_AT, 1).replace("%%", "%")
CASES["a_robot_and_programs"] = a_robot_and_programs.__doc__


@case
def never_practice_by_itself():
    r"""
    await off(); await showScreen("program"); same([BK.mode, $("#bkMap").hidden, $("#bkNoRobot").hidden], ["robot", true, false], "without a robot"); await openProgram("C"); same(BK.mode, "robot", "after opening a program"); await on(); same([BK.mode, $("#bkNoRobot").hidden, $("#bkParts").hidden], ["robot", true, false], "with a robot");
    S.connected = false; S.retrying = true; (evHandlers.status || []).forEach((f) => f({ type: "status", connected: false, info: {}, board: null, jobs: [] })); S.retrying = false; same(BK.mode, "robot", "after a lost connection"); await off(); await startMission("star"); await sleep(150); same([BK.mode, $("#bkMap").hidden], ["practice", false], "a mission"); leaveMission(); await sleep(150); same([BK.mode, $("#bkMap").hidden], ["robot", true], "after the mission");
    await setMode("practice", true); await showScreen("home"); await showScreen("program"); same(BK.mode, "practice", "chosen by the user, so it stays"); await off(); await openProgram("Guard dog");
    """


@case
def every_menu():
    r"""
    await on(); const key = (k) => document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })), names = () => $$("#menu .mi .grow").map((x) => ($("b", x) || x).textContent);
    const check = async (what, screen, find, want) => { await showScreen(screen); await sleep(60); const b = find(); must(b, "the button of " + what); b.focus(); b.click(); await until(() => !$("#menu").hidden, 3000, what); await sleep(30); const all = $$("#menu .mi"); must(all.length && all.length <= 11, what + " is short: " + all.length); same($("#menu").getAttribute("role"), "menu"); must(all.every((x) => /^menuitem(checkbox|radio)?$/.test(x.getAttribute("role"))), "roles of " + what); must(all.every((x) => $("svg", x)), "icons of " + what); must(all.every((x) => !/(…|\.\.\.)$/.test(x.textContent.trim())), "no dots in " + what); must($$("#menu .danger").length <= 1, "one red entry in " + what);
      if (want) same(names(), want, what); same(lookAt(what), []); const was = document.activeElement; must($("#menu").contains(was), "the first row of " + what); if (all.length > 1) { key("ArrowDown"); must($("#menu").contains(document.activeElement) && document.activeElement !== was, "arrow keys in " + what); } key("Escape"); must($("#menu").hidden, what + " closes"); must(document.activeElement === find(), "focus back after " + what); };
    window.checkMenu = check; await openProgram("Guard dog");
    await check("the program menu", "program", () => $("#bkProgram"), ["New program", "Open another", "Add another program to this one", "Rename", "Make a copy", "Tidy up the blocks", "Earlier versions", "Save as a file", "Saved measurements", "Start with Robbie", "Move to the bin"]);
    await check("the card menu", "home", () => $("[data-program='Guard dog'] .icon-btn"), ["Open", "Run on Robbie", "Rename", "Make a copy", "Save as a file", "Start with Robbie", "Move to the bin"]); await check("the menu of the programs", "home", () => $("#hmMore"), ["Open a file", "Bin", "Sort by date", "Sort by name"]);
    await check("Runs on", "program", () => $("#bkChip"), ["Robbie", "Arm", "Add a robot", "Practice on the screen", "Disconnect Robbie"]); await check("the robot menu", "robot", () => $("#robotPage [data-a=more]"), ["Rename", "Change address or user", "Restart the robot", "Switch the robot off", "Forget this robot"]);
    await check("a pin", "robot", () => $(".pins [data-pin='12']"), ["Give it a name", "A sensor is connected here", "Turn it on or off", "Blink it", "Dim it", "Servo", "Buzzer", "Button is pressed", "When the button is pressed"]); await check("Other robots", "robot", () => $("#robotPage [data-a=others]")); await check("Starts by itself", "robot", () => $("#robotPage [data-a=starts]")); if (!ideInit) { initIDE(); ideInit = true; } await check("Build", "tools", () => $("#tbBuildMenu"));
    await off(); await check("the program menu without a robot", "program", () => $("#bkProgram"), ["New program", "Open another", "Add another program to this one", "Rename", "Make a copy", "Tidy up the blocks", "Earlier versions", "Save as a file", "Saved measurements", "Move to the bin"]); await check("Where should it run", "program", () => $("#bkRun"), ["Robbie", "Arm", "Add a robot", "Practice on the screen"]);
    """


@case
def fits_and_can_be_read_everywhere():
    r"""
    const bad = [], look = (w) => bad.push(...lookAt(w)), sizes = [[1000, 650], [1400, 900], [2560, 1440]];
    for (const l of ["dark", "light"]) for (const s of sizes) { await qt("size", ...s); await until(() => innerWidth === s[0] && innerHeight === s[1], 4000, "the size"); await setLook(l); await sleep(60); const at = ` ${l} ${s[0]}`;
      await off(); for (const x of ALL) { shut(); await showScreen(x); await sleep(80); look(x + " without a robot" + at); }
      await on({ missing: ["python3-opencv"] }); for (const x of ALL) { shut(); await showScreen(x); await sleep(80); look(x + at); }
      await showScreen("home"); $("[data-program='Guard dog'] .icon-btn").click(); await sleep(30); look("card menu" + at); shut(); S.check = { checks: [{ id: "groups", status: "warn", fix: "groups", title: "Access to USB devices", detail: "" }] }; for (const x of ["home", "robot"]) { await showScreen(x); linkChanged(); await sleep(40); look(x + " with a fix" + at); } S.check = { checks: [] };
      S.link = { id: S.cfg.boards.find((b) => b.name === "Arm").id, state: "ask", text: "That was not the right password." }; linkChanged(); for (const x of ["home", "program"]) { await showScreen(x); await sleep(40); look(x + " asks for a password" + at); } S.link = null; linkChanged();
      showError("The distance sensor on pins 13 and 15 does not answer. Check its wires.", null, "Traceback"); await sleep(40); look("an error" + at); hideError();
      for (const [n, f] of [["new program", () => gallery(false)], ["missions", missionsDialog], ["about", showAbout], ["bin", showBin], ["versions", showHistory], ["keys", showHelp], ["search", () => openFinder()], ["settings", openSettings], ["wizard", () => robotWizard()], ["wizard, pins", () => robotWizard({ step: "pins" })], ["wizard, wheels", () => robotWizard({ step: "wheels" })], ["wizard, sensor", () => robotWizard({ step: "sensor" })], ["wizard, speed", () => robotWizard({ step: "measure" })], ["a robot", addRobot]]) { f(); await until(() => $("#modalRoot").children.length, 3000, n); await sleep(60); look(n + at); document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); await sleep(20); shut(); } }
    await off(); await setLook("dark"); await qt("size", 1400, 900); await showScreen("program"); same(bad.slice(0, 12), [], bad.length + " places:");
    """


@case
def like_the_computer():
    r"""
    const say = (dark) => { Object.defineProperty(darkWish, "matches", { value: dark, configurable: true }); darkWish.dispatchEvent(new Event("change")); }, now = () => document.documentElement.dataset.theme; await setLook("auto"); say(true); same(now(), "dark"); say(false); same(now(), "light"); same(getComputedStyle(document.documentElement).colorScheme, "light"); await setLook("dark"); say(false); same(now(), "dark", "a choice of its own stays"); delete darkWish.matches;
    """


@case
def the_keyboard_reaches_everything():
    r"""
    const ring = (e) => [e, e.closest(".field, label"), e.nextElementSibling].filter(Boolean).map((x) => getComputedStyle(x)).some((x) => (x.outlineStyle !== "none" && parseFloat(x.outlineWidth) > 0) || x.boxShadow !== "none"), bare = [];
    const tabs = async (n, shift) => { const l = []; for (let i = 0; i < n; i++) { await qt("key", "Tab", !!shift); const e = document.activeElement; l.push(e); if (e !== document.body && !e.closest(".injectionDiv, .qp-in") && !ring(e)) bare.push(`${screenNow()}: ${e.outerHTML.slice(0, 120)}`); } return l; };
    await on(); S.ui.seen = { ["wheels:" + S.board.id]: 1 };
    for (const s of ["home", "robot", "help", "settings", "program"]) { await showScreen(s); if (s === "home") { await runProgram(); await until(() => BK.running); } $("#rail button").focus(); const l = await tabs(s === "home" ? 45 : 16); must(l.some((e) => $(SCREENS[s][0]).contains(e)), "Tab goes from the rail into " + s); if (s === "home") { must(l.includes($("#bkStop")), "Tab reaches Stop"); await stopProgram(); await until(() => !BK.running); } }
    for (const [n, f] of [["new program", () => gallery(false)], ["about", showAbout], ["the search", () => openFinder()], ["rename", () => renameProgram("C")], ["a robot", addRobot]]) { f(); await until(() => $("#modalRoot [role=dialog]"), 3000, n); await sleep(80); const d = $("#modalRoot [role=dialog]"); same(d.getAttribute("aria-modal"), "true", n); must(d.getAttribute("aria-label") || document.getElementById(d.getAttribute("aria-labelledby"))?.textContent, "a name for " + n); for (const e of [...await tabs(14), ...await tabs(3, true)]) must(d.contains(e), n + " keeps the focus, not " + (e.id || e.tagName)); await qt("key", "Escape"); await sleep(30); same($("#modalRoot").children.length, 0, n + " closes with Esc"); }
    same([...new Set(bare)], [], "a visible outline on everything:"); await off();
    """


@case
def a_block_is_thrown_away_with_the_mouse():
    r"""
    await showScreen("program"); shut(); document.activeElement.blur(); await openText("Mouse", "when the program starts\n    beep\n    wait 2 seconds"); await sleep(200); const b = BK.ws.getAllBlocks(false).find((x) => x.type === "wait"), r = b.getSvgRoot().getBoundingClientRect(), from = [Math.round(r.left + 14), Math.round(r.top + r.height / 2)], to = $("#bkDiv .blocklyToolbox, #bkDiv .blocklyToolboxDiv").getBoundingClientRect(), goal = [Math.round(to.left + 60), Math.round(to.top + 300)];
    await qt("mouse", "press", ...from); for (let i = 1; i <= 8; i++) await qt("mouse", "move", from[0] + ((goal[0] - from[0]) * i) / 8, from[1] + ((goal[1] - from[1]) * i) / 8); await until(() => $(".bk-work").classList.contains("dropping"), 1000, "the place to drop"); await until(() => $(".bk-work").classList.contains("drop-now") && seenDrop(), 1000, "the light"); await qt("mouse", "release", ...goal); await sleep(150);
    must(!typesNow().includes("wait"), "gone"); must(!$(".bk-work").classList.contains("dropping"), "the place goes away"); must(anyRemoved(), "kept under Blocks I removed"); $("#bkUndo").click(); await sleep(150); must(typesNow().includes("wait"), "Undo");
    """


CASES["a_block_is_thrown_away_with_the_mouse"] = CASES["a_block_is_thrown_away_with_the_mouse"].replace("seenDrop()", '$(".bk-drop").getClientRects().length > 0')


@case
def stop_works_in_every_dialog():
    r"""
    await setMode("practice", true); await openText("Round", "when the program starts\n    forever\n        turn left 20 degrees"); const inside = () => { const r = $("#bkStop").getBoundingClientRect(); return $("#bkStop").contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); };
    for (const s of ["home", "program", "robot", "tools", "help", "settings"]) { await enterBlocks(); await runProgram(); await until(() => BK.running); await showScreen(s); const p = modal({ title: "A dialog" }); await sleep(40); must(inside(), "free above a dialog on " + s); must($("#bkStop").getBoundingClientRect().right === innerWidth - 16, "in its place on " + s); await qt("key", "F5", true); await until(() => !BK.running, 3000, "Shift F5 in a dialog on " + s); shut(); }
    await enterBlocks(); await runProgram(); await until(() => BK.running); const r = $("#bkStop").getBoundingClientRect(), at = [r.x + r.width / 2, r.y + r.height / 2]; missionsDialog(); await sleep(200); await qt("mouse", "press", ...at); await qt("mouse", "release", ...at); await until(() => !BK.running, 3000, "a real click"); shut(); await setLook("light");
    """


@case
def reload_keeps_the_look():
    r"""same(document.documentElement.dataset.theme, "light"); same(localStorage.getItem("look"), null, "not kept in the page"); same(document.documentElement.classList.contains("boot"), false, "the page is shown"); await setLook("dark");"""


@case
def stacks_do_not_lie_on_each_other():
    r"""const p = LangProgram("when the program starts\n    beep\n    beep\nwhen the camera sees red\n    beep"); for (const b of p.blocks.blocks) { delete b.x; delete b.y; } await post("/api/blocks/program", { name: "No places", data: p }); await enterBlocks(); await openProgram("No places"); await sleep(100); const [a, b] = BK.ws.getTopBlocks(true).map((x) => [x.getRelativeToSurfaceXY().y, x.getHeightWidth().height]); must(b[0] >= a[0] + a[1], "one below the other");"""


@case
def lists_of_start_blocks_are_dark_on_yellow():
    r"""
    await showScreen("program"); await openText("Yellow", "when distance goes below 20\n    beep\nwhen the program starts\n    wait until distance is less than 20"); const lum = (c) => { const f = (x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }; const [r, g, b] = c.match(/[\d.]+/g).map(Number); return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
    for (const type of ["when_sensor", "sense"]) { const b = BK.ws.getAllBlocks(false).find((x) => x.type === type), f = [...b.getFields()].find((x) => x instanceof Blockly.FieldDropdown); f.showEditor(); const div = await until(() => $(".blocklyDropDownDiv .blocklyMenuItemContent")), x = lum(getComputedStyle(div).color), y = lum(getComputedStyle($(".blocklyDropDownDiv")).backgroundColor), k = (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); must(k >= 4.5, `${type}: ${k.toFixed(2)}`); Blockly.DropDownDiv.hideWithoutAnimation(); }
    """


@case
def messages_are_read_out():
    r"""
    $("#toasts").innerHTML = ""; same(["role", "aria-live", "aria-atomic"].map((a) => $("#toasts").getAttribute(a)), ["status", "polite", "false"]); toast("Saved"); toastErr(new Error("no")); same($$("#toasts .toast").map((t) => t.getAttribute("role")), [null, "alert"]); $("#toasts").innerHTML = "";
    """


@case
def no_robot_yet_offers_no_missing_list():
    r"""
    const boards = S.cfg.boards, last = S.cfg.last, scan = HM.scan; S.cfg.boards = []; S.connected = false; S.board = null; HM.scan = "done"; S.scanHosts.clear(); await showScreen("home"); await renderHome(); const ways = () => $$(".hm-others .rb-row").map((x) => x.textContent); same(ways(), ["Type its address"], "nothing was found");
    S.scanHosts.set("10.9.9.7", { ip: "10.9.9.7", name: "printer", odroid: false }); await renderHome(); same(ways(), ["Type its address", "Show other devices"]); S.scanHosts.set("10.9.9.5", { ip: "10.9.9.5", name: "ODROID-N2", odroid: true }); await renderHome(); same(ways(), ["Type its address", "It is not in the list"]);
    S.scanHosts.clear(); Object.assign(S.cfg, { boards, last }); HM.scan = scan; linkChanged();
    """
