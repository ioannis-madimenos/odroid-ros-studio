"""Screen tests of the Program screen: block groups, the field above them, zoom, removed blocks, the check, the side panel."""
CASES = {}


def case(fn):
    CASES[fn.__name__] = fn.__doc__
    return fn


@case
def block_groups():
    r"""
    window.groups = () => $$("#bkDiv .blocklyToolboxCategory").filter((x) => x.getClientRects().length).map((x) => x.textContent.trim()); window.MAIN = ["Start", "Control", "Move", "Sensors", "Detect", "Smart sensors", "Camera", "Show & sound", "Pins", "Smart", "More blocks"]; window.MORE = ["Remote control", "Math & text", "Memory", "My blocks", "ROS topics"];
    await setMode("practice", true); await openText("G1", "when the program starts\n    if distance is less than 20 then\n        stop driving"); same(groups(), ["My robot", ...MAIN], "folded"); must($$("#bkDiv .bk-tile").length > 9 && $$("#bkDiv .bk-tile").every((x) => $("svg", x)), "an icon on every tile");
    await setMode("robot", true); same(groups(), MAIN, "without a robot"); fakeRobot(); await setMode("robot", true); same(groups()[0], "My robot", "with a robot"); S.connected = false; S.board = null; BK.inv = null; await setMode("robot", true);
    const fold = () => BK.ws.getToolbox().getToolboxItems().find((x) => x.getName?.() === "More blocks"); $("#bkDiv .blocklyToolboxCategoryGroup .blocklyToolboxCategory, #bkDiv .blocklyToolboxCategory:last-child"); fold().onClick(new MouseEvent("click")); await sleep(80); same(groups(), [...MAIN, ...MORE], "open"); same((await api("/api/config")).ui.moreBlocks, true, "kept");
    fold().onClick(new MouseEvent("click")); await sleep(80); same(groups(), MAIN); same((await api("/api/config")).ui.moreBlocks, false); await openText("G2", "when the program starts\n    set count to 1"); same(groups(), [...MAIN, ...MORE], "a program that uses one opens it"); same(S.ui.moreBlocks, false);
    fold().onClick(new MouseEvent("click")); await sleep(80); syncToolbox(true); same(groups(), MAIN, "the user folds it"); await openText("G3", "when the program starts\n    beep"); same(groups(), MAIN);
    const m = MISSIONS[1]; await startMission(m.id); await sleep(150); same(groups().length, m.tools.length, "only the groups of the mission"); must(!groups().includes("More blocks") && !$("#bkDiv .blocklyTreeSeparator"), "a flat list"); leaveMission(); await sleep(100); await setMode("robot", true); same(groups(), MAIN, "all back");
    """


@case
def field_above_the_groups():
    r"""
    await setMode("robot", true); await openText("F2", "when the program starts\n    beep"); const inp = $("#bkSay"), q = $(".bk-quick"), box = $("#bkIdeas"), key = (k) => inp.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })), type = (t) => { inp.value = t; inp.oninput(); }, small = q.offsetWidth;
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "/", cancelable: true })); await sleep(50); same(document.activeElement, inp, "the key /"); must(q.offsetWidth >= 500, "wide " + q.offsetWidth); must(!box.hidden && /^Try/.test(box.textContent), "three sentences"); same($$("button", box).length, 3);
    for (const b of $$("button", box)) must(Lang.understand($(".t", b).textContent, langOpts()).sure, "understood: " + b.textContent);
    const r = box.getBoundingClientRect(); must(box.contains(document.elementFromPoint(r.left + 30, r.top + 40)), "above the block groups"); type("drive"); must(/whole sentence/.test(box.textContent) && $$("button", box).length >= 3, "one word shows more"); same($$(".on", box).length, 1); same(inp.getAttribute("aria-activedescendant"), $(".on", box).id);
    key("ArrowDown"); must($$("button", box)[1].classList.contains("on"), "down"); type("drive forward 20 cm"); key("Enter"); await sleep(120); must(typesNow().includes("drive_cm"), "added"); must(box.hidden, "out of the way"); type("turn"); key("Escape"); same([inp.value, box.hidden, q.offsetWidth], ["", true, small]); must(document.activeElement !== inp, "left");
    for (const t of ["drive forward 20 cm", "drive", "trun left", "distance", "blink the led", "if distance is less than 20 then stop", "say \"hi\"", "wait", "camera"]) { inp.focus(); type(t); const a = ideasFor(t); same($$("button", box).filter((b) => $("small", b).textContent !== "example program")[0]?.querySelector(".t").textContent, a.list[0]?.t, t); } inp.value = ""; inp.blur();
    """


@case
def zoom_and_the_view():
    r"""
    await openText("Z1", "when the program starts\n    beep"); const pc = $(".bk-zoom .pc"), b = () => BK.ws.getTopBlocks(true)[0].getSvgRoot().getBoundingClientRect(), left = () => Math.round(b().left - $("#bkDiv .blocklyToolbox").getBoundingClientRect().right); BK.ws.setScale(SCALE); viewStart(); await sleep(60); same(pc.textContent, "100 %"); const x = left(); must(x > 30 && x < 50, "place " + x);
    $(".bk-zoom [data-z=in]").click(); await sleep(60); same(pc.textContent, "115 %"); $(".bk-zoom [data-z=out]").click(); $(".bk-zoom [data-z=out]").click(); await sleep(60); same(pc.textContent, "87 %"); BK.ws.scroll(-900, -900); pc.click(); await sleep(60); same(pc.textContent, "100 %", "small programs do not become huge"); same(left(), x);
    BK.ws.scroll(-900, -900); await openText("Z2", "when the program starts\n" + "    beep\n".repeat(60)); await sleep(60); same(left(), x, "another program starts at the top"); pc.click(); await sleep(60); must(parseInt(pc.textContent) < 100, "all of a long one: " + pc.textContent); same(getComputedStyle($("#bkDiv .blocklyTrash")).display, "none"); BK.ws.setScale(SCALE); await sleep(40);
    """


@case
def throwing_blocks_away():
    r"""
    await openText("D1", "when the program starts\n    beep\n    say \"hi\""); await sleep(80); const work = $(".bk-work"), say = BK.ws.getAllBlocks(false).find((b) => b.type === "say"), r = $(".blocklyPath", say.getSvgRoot()).getBoundingClientRect(), ev = (t, x, y, el = document) => el.dispatchEvent(new PointerEvent(t, { clientX: x, clientY: y, pointerId: 7, pointerType: "mouse", isPrimary: true, button: t === "pointermove" ? -1 : 0, buttons: t === "pointerup" ? 0 : 1, bubbles: true, cancelable: true }));
    const g = $("#bkDiv .blocklyToolbox").getBoundingClientRect(); ev("pointerdown", r.left + 6, r.top + 14, $(".blocklyPath", say.getSvgRoot())); ev("pointermove", r.left + 40, r.top + 40); ev("pointermove", r.left + 60, r.top + 60); await sleep(120); must(work.classList.contains("dropping"), "the hint"); must(!work.classList.contains("drop-now"));
    ev("pointermove", g.left + 60, g.top + 200); await sleep(60); must(work.classList.contains("drop-now"), "over the block groups"); same(getComputedStyle($(".bk-drop")).display, "flex"); ev("pointerup", g.left + 60, g.top + 200); await sleep(150); same(typesNow(), ["when_start", "beep"]); must(!work.classList.contains("drop-now") && !work.classList.contains("dropping"), "gone");
    must(anyRemoved(), "kept"); same(BK.ws.trashcan.contents.length, 1); $("#bkUndo").click(); await sleep(150); must(typesNow().includes("say"), "undo"); $("#bkUndo").disabled || same(BK.ws.trashcan.contents.length, 1, "undo removes nothing");
    replaceTree(LangProgram("when the program starts\n    drive forward 10 cm"), "words", true); await sleep(150); same(BK.ws.trashcan.contents.length, 1, "new words are no removing"); showRemoved(); await until(() => BK.ws.trashcan.contentsIsOpen()); BK.ws.trashcan.closeFlyout(); await openText("D2", "when the program starts\n    beep"); await sleep(150); must(!anyRemoved(), "another program has its own list");
    """


@case
def canvas_menu():
    r"""
    await openText("M2", "when the program starts\n    beep"); const S_ = Blockly.ContextMenuRegistry.ScopeType, of = (scope) => Blockly.ContextMenuRegistry.registry.getContextMenuOptions(scope, new PointerEvent("pointerdown")).map((x) => [x.text?.textContent ?? x.text, !!x.text?.querySelector?.("svg")]);
    same(of({ workspace: BK.ws, focusedNode: BK.ws }), ["Undo", "Redo", "Tidy up the blocks", "Show all blocks", "Blocks I removed"].map((x) => [x, true])); const l = of({ block: BK.ws.getAllBlocks(false).find((b) => b.type === "beep"), focusedNode: BK.ws.getAllBlocks(false).find((b) => b.type === "beep") }); same(l[0], ["Try only this", true]); must(l.every((x) => x[1]), "icons " + JSON.stringify(l)); must(l.some((x) => x[0] === "Remove this block"), JSON.stringify(l));
    """


@case
def check_and_saved():
    r"""
    await setMode("practice", true); await openText("K1", "when the program starts\n    forever\n        turn left 20 degrees"); await sleep(250); const c = $("#bkCheck"); must(/Looks good/.test(c.textContent) && c.className === "ok", c.textContent); await runProgram(); await until(() => BK.running); same([c.className, c.textContent, getComputedStyle(c).visibility, c.disabled], ["run", "Running", "visible", true]); must($(".spinner", c)); same([$("#bkRun").disabled, $("#bkChip").disabled], [true, true]);
    BK.since = Date.now() - 134000; await until(() => c.textContent === "Running 2:14" || c.textContent === "Running 2:15", 3000, "minutes: " + c.textContent); $("#bkStop").click(); await until(() => !BK.running); await until(() => /Looks good/.test(c.textContent)); must(!c.disabled, "usable again");
    await openText("K2", "when the program starts\n    turn pin 11 on\nwhen the button on pin 11 is pressed\n    beep"); fakeRobot(); BK.inv.robot = defaultRobot("Robbie", null); await setMode("robot", true); await until(() => c.textContent === "1 problem", 2000, "a problem, not " + c.textContent); same(c.className, "warn bad"); c.click(); must(/I looked at your program/.test($("#bkNotes").textContent)); same($$("#bkNotes .bk-note.danger .btn").some((b) => b.textContent === "Leave it"), false, "a danger stays"); hideCheck(); S.connected = false; S.board = null; BK.inv = null; await setMode("practice", true);
    const real = window.fetch; window.fetch = async (u, o) => (u === "/api/blocks/program" && o?.method === "POST" ? new Response('{"error":"disk full"}', { status: 500 }) : real(u, o)); addNode(newBlock("beep")); await until(() => $("#bkSaved").textContent === "not saved", 3000); must($("#bkSaved").classList.contains("bad"), "red"); window.fetch = real; await saveProgram(); same([$("#bkSaved").textContent, $("#bkSaved").className], ["saved", ""]); $("#toasts").innerHTML = "";
    """


@case
def side_panel_of_the_robot():
    r"""
    await openText("P2", "when the program starts\n    beep"); fakeRobot({ sources: { distance: [{ id: "auto", label: "ultrasonic sensor" }], temperature: [{ id: "bme", label: "BME280" }] }, cameras: [{ id: "c", label: "USB camera" }] }); BK.inv.robot = { ...defaultRobot("Robbie", null), drive: { kind: "pins", left: [29, 31, 32], right: [35, 36, 26], top_cm_s: 38, top_deg_s: 100, measured: true }, parts: [{ name: "lamp", pin: 11 }] }; await setMode("robot", true); linkChanged();
    same([$("#bkParts").hidden, $("#bkNoRobot").hidden, $("#bkIdle").hidden, $("#bkMap").hidden], [false, true, true, true]); same($("#bkParts h3").textContent, "What Robbie has"); same($$("#bkParts .bk-val:not(.fold)").map((x) => x.textContent), ["Distanceultrasonic sensor", "TemperatureBME280", "Cameracolours, faces, movement", "Wheels38 cm per second", "Lamppin 11"]); same($("#bkTabs [data-tab=live]").textContent, "Robbie");
    for (const [n, t] of [["Distance", "sense"], ["Wheels", "drive_cm"], ["Lamp", "pin_set"]]) { $(`#bkParts [aria-label="Use ${n} in the program"]`).click(); await sleep(60); if (n === "Distance") { menuItem("Only the value"); await sleep(60); } must(typesNow().includes(t), n); } same(BK.ws.getAllBlocks(false).find((b) => b.type === "pin_set").getFieldValue("P"), "11");
    const f = $("#bkParts .fold"); same(f.getAttribute("aria-expanded"), "false"); f.click(); same($$("#bkParts [data-pin], #bkParts .bk-pins :disabled").length, 40); $("#bkParts [data-pin='16']").click(); await until(() => !$("#menu").hidden); must(/Blink it/.test($("#menu").textContent)); hideMenu(); $("#bkParts .fold").click(); must(!$("#bkParts .bk-pins"), "folded");
    S.ui.seen = { ["wheels:b1"]: 1 }; await runProgram(); await until(() => BK.running); must($("#bkParts").hidden, "hidden while it runs"); R.ev({ t: "live", values: { distance: [46.7, "cm"], temperature: [22.44, "°C"] } }); R.ev({ t: "log", level: "say", text: "Hello" }); await sleep(200); same($$("#bkValues .bk-val").map((x) => $(".grow", x).textContent + " " + $("b", x).textContent), ["Distance 47 cm", "Temperature 22.4 °C"]); must($$("#bkValues .ic svg").length === 2, "icons"); must(/What it says/.test(getComputedStyle($("#bkLog"), "::before").content), "heading");
    R.end(true); await sleep(100); must(!$("#bkParts").hidden && $("#bkValues").children.length === 2, "values stay, the parts follow"); BK.inv = { ...BK.inv, sources: {}, cameras: [], robot: null }; renderLive(); must(/No sensors found/.test($("#bkParts").textContent) && /not set up yet/.test($("#bkParts").textContent)); S.connected = false; S.board = null; BK.inv = null; renderLive(); must($("#bkValues").classList.contains("old"), "grey values"); must($("#bkParts").hidden && !$("#bkNoRobot").hidden, "no robot"); await setMode("practice", true); await openText("P3", "when the program starts\n    beep"); must(!$("#bkIdle").hidden && /Use my robot instead/.test($("#bkIdle").textContent)); must(/Start again/.test($("#bkRooms").textContent)); $("#bkIdle .btn").click(); same(BK.mode, "robot");
    """


@case
def empty_program_and_new():
    r"""
    await openText("E1", "when the program starts"); must(!$("#bkEmpty").hidden, "says what to do"); addNode(newBlock("beep")); await until(() => $("#bkEmpty").hidden, 1000); BK.ws.clear(); await until(() => !$("#bkEmpty").hidden, 1000); gallery(false); await until(() => $("#modalRoot .bk-gallery")); same($("#modalRoot h3").textContent, "New program"); must(/^Empty program/.test($("#modalRoot .bk-gallery button").textContent.trim())); must($$("#modalRoot .bk-gallery button").every((b) => $(".bk-tile svg", b)), "tiles"); for (const t of ["Open a file", "Learn with missions"]) must(modalText().includes(t), t);
    clickText("Drive a square", $("#modalRoot")); await until(() => BK.name.startsWith("Drive a square")); must($("#bkEmpty").hidden); await sleep(200);
    """


@case
def a_block_from_another_screen_is_saved():
    r"""
    await openText("U1", "when the program starts\n    beep"); await showScreen("robot"); BK.name = ""; $("#toasts").innerHTML = ""; await useBlock("say"); same(BK.name, "U1", "the last program opened"); must(/Added to U1/.test($("#toasts").textContent)); await until(async () => (await server("U1")).includes('"say"'), 3000, "on the disk"); must(!$("#bkUndo").disabled, "can be undone"); await enterBlocks();
    """


@case
def typed_words_stay_when_another_window_saves():
    r"""
    await setMode("practice", true); await openText("Shared", "when the program starts\n    beep"); blocksTab("words"); const w = $("#bkWords"), mine = w.value + '\n    say "my long new text"'; w.value = mine; w.oninput(); await until(() => BK.disk);
    const save = (text) => post("/api/blocks/program", { name: "Shared", data: LangProgram("when the program starts\n    beep\n" + text) }); await save("    stop driving"); window.dispatchEvent(new Event("focus")); await until(() => typesNow().includes("stop"), 3000, "the newer blocks"); await sleep(300); same([w.value, BK.wordsEdited, $("#bkToBlocks").disabled], [mine, true, false], "the typed words");
    await showScreen("home"); await save("    wait 1 seconds"); await showScreen("program"); await until(() => typesNow().includes("wait")); await sleep(300); same(w.value, mine, "after Home too"); w.value = ""; w.oninput(); await save("    say \"new\""); await freshEditor(); await until(() => /say "new"/.test(w.value), 3000, "nothing typed: the words of the newer program"); blocksTab("live");
    """


@case
def opening_is_not_a_change():
    r"""
    await setMode("practice", true); const raf = window.requestAnimationFrame, own = window.fetch, saved = [], text = "when the program starts\n    beep"; await openText("Slow A", text); await openText("Slow B", text); await sleep(900);
    try { window.requestAnimationFrame = (f) => raf(() => setTimeout(f, 200)); window.fetch = (u, o) => { if (u === "/api/blocks/program" && o?.method === "POST") saved.push(JSON.parse(o.body).name); return own(u, o); };      // a computer that draws late
      await openProgram("Slow A"); await openProgram("Slow B"); await new Promise((r) => setTimeout(r, 1300)); same([saved, BK.saveTimer, BK.ws.getUndoStack().length], [[], 0, 0], "nothing saved, nothing to undo");
      addNode(newBlock("say")); await until(() => saved.length, 3000, "a real change is saved"); same(saved, ["Slow B"]); await until(() => BK.ws.getUndoStack().length, 2000, "and can be undone"); } finally { window.requestAnimationFrame = raf; window.fetch = own; }
    """


@case
def typed_words_never_replace_newer_blocks_unasked():
    r"""
    await setMode("practice", true); const save = (text, reason) => post("/api/blocks/program", { name: "Shared2", data: LangProgram("when the program starts\n    " + text), reason }), w = $("#bkWords"), type = () => { blocksTab("words"); w.value = 'when the program starts\n    say "typed"'; w.oninput(); };
    await openText("Shared2", "when the program starts\n    beep"); await until(() => BK.disk); type(); await save("stop driving"); await freshEditor(); same([typesNow().includes("stop"), /typed/.test(w.value)], [true, true], "newer blocks, own words");
    $("#bkToBlocks").click(); await until(() => /changed in another window/.test(modalText()), 2000, "a question"); clickText("Cancel", $("#modalRoot")); await sleep(50); same([typesNow().includes("stop"), /typed/.test(w.value)], [true, true], "nothing replaced");
    $("#bkToBlocks").click(); await until(() => modalText()); clickText("Replace", $("#modalRoot")); await until(() => typesNow().includes("say"), 2000, "replaced"); type(); $("#bkToBlocks").click(); await sleep(50); same(modalText(), "", "own blocks: no question"); await saveProgram(); blocksTab("live"); $("#toasts").innerHTML = "";
    """


@case
def an_earlier_version_brings_its_own_words():
    r"""
    await setMode("practice", true); await openText("Back", "when the program starts\n    beep"); loadProgram("Back", LangProgram('when the program starts\n    say "new"')); await saveProgram("words"); blocksTab("words"); const w = $("#bkWords"); w.value += '\n    say "typed"'; w.oninput();
    showHistory(); await until(() => /beep/.test($("#modalRoot .pf-words")?.textContent)); await sleep(50); clickText("Go back to this", $("#modalRoot")); await until(() => typesNow().includes("beep"), 3000, "the earlier version");
    await until(() => /beep/.test(w.value) && !/typed/.test(w.value), 2000, "its words, not the typed ones"); same($("#bkToBlocks").disabled, true); blocksTab("live"); $("#toasts").innerHTML = "";
    """


@case
def a_value_block_gets_a_free_place():
    r"""
    await openText("V1", "when the program starts\n" + "    beep\n".repeat(11)); $("#toasts").innerHTML = ""; for (let i = 0; i < 2; i++) { addNode(newBlock("sense")); await sleep(80); } const r = BK.ws.getTopBlocks(true).map((b) => b.getBoundingRectangle()); same(r.length, 3); must(r[1].top > r[0].bottom && r[2].top > r[1].bottom, "nothing lies on another block"); must(/into a gap of another block/.test($("#toasts").textContent), "says what to do"); $("#toasts").innerHTML = "";
    """


@case
def undo_of_the_bin_stops_nothing():
    r"""
    await setMode("practice", true); await openText("Loop", "when the program starts\n    forever\n        turn left 20 degrees"); await openText("Gone", "when the program starts\n    beep"); $("#toasts").innerHTML = ""; await deleteProgram(); await openProgram("Loop"); await sleep(60); await runProgram(); await until(() => BK.running); clickText("Undo", $("#toasts")); await until(() => /Gone is back/.test($("#toasts").textContent), 3000, "says it is back"); same([BK.running, BK.name], [true, "Loop"]); must((await api("/api/blocks/programs")).programs.some((p) => p.name === "Gone")); $("#bkStop").click(); await until(() => !BK.running); $("#toasts").innerHTML = "";
    """


@case
def unknown_wheels_are_asked_for():
    r"""
    await openText("W2", "when the program starts\n    drive forward 20 cm"); fakeRobot(); await setMode("robot", true); const ask = async () => { const r = runProgram(); await until(() => $("#modalRoot").children.length); const t = [$("#modalRoot h3").textContent, modalText()]; $("#modalRoot .modal-back").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); $("#modalRoot").innerHTML = ""; return t; };
    try { let [h, t] = await ask(); same(h, "How does your robot drive?"); must(!/Look again|Plug/.test(t), t); await openText("W3", "when the program starts\n    drive forward 20 cm\n    wait until the camera sees red"); BK.inv.missing = []; [h, t] = await ask(); same(h, "Something isn't connected"); must(/a camera/.test(t) && !/Look again/.test(t), "no word about a button that is not there: " + t); }
    finally { S.connected = false; S.board = null; BK.inv = null; await setMode("practice", true); }
    """
