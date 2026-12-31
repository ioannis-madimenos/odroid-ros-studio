/* ODROID ROS Studio - the search (Ctrl K): blocks, programs, robots and everything the app can do. Built on quickPick() in app.js. */
"use strict";

/* =====================================================================
   Finding: every typed word must begin a word of the entry, small typing mistakes are forgiven
   ===================================================================== */
const bare = (s) => [...String(s).toLowerCase()].map((c) => { const p = c.normalize("NFD").replace(/\p{M}/gu, ""); return p.length === c.length ? p : c; }).join("");      // same length as before, for the marks
const wordAt = (s, w) => { let i = -1; while ((i = s.indexOf(w, i + 1)) >= 0) if (!i || !/[\p{L}\p{N}]/u.test(s[i - 1])) return i; return -1; };
/** One letter wrong, missing, too many, or two swapped. */
function oneSlip(a, b) {
  if (Math.abs(a.length - b.length) > 1) return false; let i = 0; while (i < a.length && a[i] === b[i]) i++;
  const x = a.slice(i), y = b.slice(i); return x.slice(1) === y.slice(1) || x === y.slice(1) || x.slice(1) === y || (x[0] === y[1] && x[1] === y[0] && x.slice(2) === y.slice(2));
}
/** Small words of a question. They don't have to fit an entry of the do-list. */
const FILLER = new Set("a an the my your i me we you it this that is are do does how can could would to please pleese want like need show open go".split(" "));
const noFiller = (q) => q.split(/\s+/).filter((w) => !FILLER.has(bare(w))).join(" ") || q;
/** "please run the guard dog": {does: "run", typed: "the guard dog", what: "guard dog", rest: like typed, but "" when it only means "the program"} */
const VERBS = { open: "open", show: "open", run: "run", start: "run", play: "run", delete: "bin", remove: "bin" };
function wish(q) {
  const w = q.split(/\s+/), i = w.findIndex((x) => VERBS[bare(x)] || !FILLER.has(bare(x))), rest = w.slice(i + 1), what = rest.filter((x) => !FILLER.has(bare(x))).join(" "), typed = rest.join(" ");
  return { does: VERBS[bare(w[i] || "")] || "", what, typed, rest: /^programs?$/i.test(what) ? "" : typed };
}
/** "program guard dog" and "guard dog program": "guard dog" */
const justName = (q) => q.replace(/^programs? | programs?$/gi, "");
/** The fitting entries, best first. Entries: {label, words: "other words, for it", says: "words that mean only this"}. _sure: it was typed by its name. */
function fitting(list, query) {
  const q = bare(query).trim().replace(/\s+/g, " "), typed = q.split(/[^\p{L}\p{N}]+/u).filter(Boolean), out = []; if (!q) return list;
  list.forEach((it, i) => {
    const l = bare(it.label), others = bare(it.words || ""), at = typed.map((w) => wordAt(l, w)), inside = q.length > 2 ? l.indexOf(q) : -1; let score = 0, sure = false, marks = typed.map((w, k) => [at[k], w.length]);
    if (l === q || (it.says || "").split(", ").includes(q)) { score = 100; sure = true; } else if (l.startsWith(q)) { score = 80; sure = typed.length > 1; } else if (typed.length && at.every((x) => x >= 0)) score = 60; else if (others.split(", ").includes(q)) score = 55;
    else if (typed.length && typed.every((w, k) => at[k] >= 0 || wordAt(others, w) >= 0)) score = 30 + at.filter((x) => x >= 0).length; else if (inside >= 0) { score = 20; marks = [[inside, q.length]]; }
    else if (typed.some((w) => w.length > 3) && typed.every((w, k) => at[k] >= 0 || (w.length > 3 && `${l} ${others}`.split(/[^\p{L}\p{N}]+/u).some((x) => oneSlip(w, x))))) score = 10;
    if (score) out.push({ ...it, _sure: sure, _score: score - i / 1000, _idx: marks.flatMap(([a, n]) => (a < 0 ? [] : Array.from({ length: n }, (_, k) => a + k))) });
  });
  return out.sort((a, b) => b._score - a._score);
}

/* =====================================================================
   What can be done, now
   ===================================================================== */
const runItem = (n, run, more) => ({ label: `Run ${n}`, icon: "play", words: "start, go, run program, start program, play", does: "run", run, ...more }), binItem = (n) => ({ label: `Move ${n} to the bin`, icon: "trash", words: "delete, remove, delete program, remove program", does: "bin", run: () => deleteProgram(n) });
/** Entries: {label, icon, words (other words for it), run, kbd, first (shown before anything is typed), robot (its id), says}.
    An exact phrase of the other words, between two ", ", counts more than its single words. name: the open program, or the one that opens with the editor. */
function doList(name = BK.name) {
  const on = S.connected, busy = programBusy(), r = robotLabel(), at = screenNow() === "program", saved = savedRobots().filter((b) => linkOf(b) !== "on"), done = BK.inv?.robot, wheels = done && BK.inv.robot.drive?.kind !== "none";
  const here = (fn) => async () => { await showScreen("program"); return fn(); }, keys = (k, ok = at) => (ok ? k : "");
  return [
    stopsWhat() && { label: `Stop ${stopsWhat()}`, icon: "stop", words: "stop, halt", kbd: "Shift F5", run: stopNow, stop: true },
    { label: "Add a sensor", icon: "plus", words: "connect a sensor, wire, wiring, how to connect, new sensor, dfrobot, gravity, i2c, calibrate, analog, soil, missing sensor, not found", run: () => addSensor(), first: on },
    on && { label: "Show me", icon: "sparkle", words: "teach, find the limit, threshold, notice, calibrate, which sensor", run: showMe },
    { label: "New program", icon: "plus", words: "create, empty, new project, make a program, examples", kbd: keys("Ctrl N", inWindow), run: () => gallery(false), first: true },
    name && !busy && runItem(name, here(() => runProgram()), { says: "run, start", kbd: keys("F5"), first: on }),
    ...saved.map((b, i) => ({ label: `Connect ${robotLabel(b)}`, icon: "plug", words: "robot, network, wifi", run: () => findRobotAndConnect(b), first: !on && !i, robot: b.id })),
    on && { label: done ? `Set up ${r} again` : `Set up ${r}`, icon: "wrench", words: "wizard, wheels, sensors, setup, set up, robot, calibrate", run: () => robotWizard(), first: !done },
    on && { label: `Check ${r}`, icon: "doctor", words: "setup check, fix, problems, robot, not working", run: () => runBoardCheck({ popup: true, force: true }), first: !!done },
    at && { label: "Undo", icon: "undo", words: "take back", kbd: "Ctrl Z", run: () => BK.ws.undo(false) }, at && { label: "Redo", icon: "redo", words: "do it again", kbd: "Ctrl Shift Z", run: () => BK.ws.undo(true) },
    name && { label: "Rename the program", icon: "edit", words: "name, title, change name", kbd: keys("F2"), run: here(editName) }, name && { label: "Make a copy", icon: "copy", words: "duplicate", run: () => copyProgram(name) },
    name && { label: "Tidy up the blocks", icon: "broom", words: "clean, order", run: here(layout) }, name && { label: "Earlier versions", icon: "clock", words: "history, back, old version, restore", run: here(showHistory), first: at },
    name && { label: "Blocks I removed", icon: "trash", words: "trash, bin", run: here(showRemoved) }, name && { label: "Save as a file", icon: "download", words: "export, share, save program, backup", run: () => exportProgram(name) }, { label: "Saved measurements", icon: "list", words: "csv, data, file, table, excel, spreadsheet, measurements, log, history, download values", run: () => showTable() }, name && { label: "Add another program to this one", icon: "plus", words: "combine, join, merge, mix, put together", run: here(joinProgram) }, name && binItem(name),
    { label: "Open a file", icon: "folderOpen", words: "import", run: pickFile }, { label: "Open another program", icon: "search", words: "my programs, list programs, load program, switch program", run: () => openFinder({ only: "programs" }) }, { label: "Bin", icon: "trash", words: "deleted programs, trash, restore, recover deleted program", run: showBin },
    on && name && { label: BK.inv?.autostart === name ? `Don’t start with ${r}` : `Start with ${r}`, icon: "power", words: "autostart, boot, when it boots, by itself", run: () => toggleAutostart(name) }, on && { label: "What it said last time", icon: "list", words: "autostart log", run: autostartLog },
    name && { label: "Program in words", icon: "list", words: "text, sentences", run: here(() => blocksTab("words")) }, name && { label: "Show Python", icon: "fileCode", words: "code", run: here(showPython) },
    { label: "Add a robot", icon: "plus", words: "scan, find, connect, network, wifi, new robot", run: addRobot }, on && { label: `Disconnect ${r}`, icon: "logout", words: "leave, log out", says: "log out", run: () => disconnect() },
    on && { label: `Restart ${r}`, icon: "refresh", words: "reboot, restart robot, reboot robot", run: () => power("reboot") }, on && { label: `Switch ${r} off`, icon: "power", words: "turn off, shut down, shutdown, power off, turn off robot", run: () => power("poweroff") },
    myRobot() && { label: `Rename ${r}`, icon: "edit", words: "robot name, change robot name", run: () => renameRobot() }, { label: "Robot", icon: "robot", words: "robot settings, parts, what can it do", run: () => showScreen("robot") },
    on && { label: "Test the wheels", icon: "wheel", words: "motors, drive, wheels not working, calibrate, speed", run: () => robotWizard(wheels ? { step: "wheels" } : {}) }, on && { label: "Look at the sensors again", icon: "refresh", words: "scan, devices, find", run: () => scanHardware().then(() => loadInventory(true)) },
    on && typeof trySensors === "function" && { label: "Try the sensors", icon: "activity", words: "values, measure", run: async () => { await showScreen("robot"); return trySensors(); } },
    on && BK.inv && { label: "Name a pin", icon: "pin", words: "gpio, pin names", run: () => editPart(-1) }, on && { label: "ROS settings", icon: "gear", words: "workspace, domain, font size", run: openSettings },
    { label: "Tools", icon: "terminal", words: "advanced, files, terminal, code", run: () => showScreen("tools") }, { label: "Practice on the screen", icon: "screen", words: "simulator, without a robot", run: practiceNow, first: true },
    { label: "Missions", icon: "school", words: "learn, challenge, tutorial, lessons, game", run: missionsDialog }, { label: "Dark look", icon: "screen", words: "theme, change colours, dark mode, background, night", run: () => setLook("dark") }, { label: "Light look", icon: "bulb", words: "theme, change colours, light mode, background, bright", run: () => setLook("light") },
    { label: S.ui.moreBlocks ? "Fold up “More blocks”" : "Show all block groups", icon: "blocks", words: "more blocks, memory, math", run: here(() => { saveUi({ moreBlocks: !S.ui.moreBlocks }); syncToolbox(true); }) },
    { label: "Settings", icon: "gear", words: "options, preferences", run: () => showScreen("settings") }, { label: "Keys", icon: "keyb", words: "shortcuts, help, keyboard shortcuts", run: () => showScreen("help") }, { label: "What is new, About", icon: "info", words: "version, update", run: showAbout },
  ].filter(Boolean);
}
function findRobotAndConnect(b) { showScreen("home"); return connectRobot(b.id); }

/* =====================================================================
   The search
   ===================================================================== */
/** Adds a block to the open program and shows it there. */
async function addFound(node) { await showScreen("program"); if (BK.name) addNode(node); }
/** Opens a new program in place of the open one, which is saved. */
async function newWith(name, data) {
  await ensureEditor({ open: false }); try { await openAs(name, data); } catch (e) { return toastErr(e, "Could not make the program"); }
  await showScreen("program");
}
/** node inside "when the program starts" */
function programAround(node) { const p = LangProgram("when the program starts"), hat = p.blocks.blocks[0]; if (DEF[node.type].hat) p.blocks.blocks = [{ ...node, x: 28, y: 24 }]; else hat.inputs = { ...hat.inputs, DO: { block: node } }; return p; }
let sentencePic = ["", null];
function pictureOf(node) {
  const key = JSON.stringify(node); if (sentencePic[0] === key) return sentencePic[1];
  const el = html("qp-pic", ""), pic = blockThumb({ blocks: { languageVersion: 0, blocks: [node] } }, 0.88); if (+$("svg", pic)?.getAttribute("height") > 134) pic.classList.add("cut");
  el.append(pic); sentencePic = [key, el]; return el;
}
/** The rows for a sentence and for single blocks. {sure, near, sentence: [...], blocks: [...]}. A block that does not have the typed words is only a guess. near: they begin the words of a block. */
function sentenceRows(q, name) {
  const { sure, head, node, list } = ideasFor(q), typed = bare(noFiller(q)).split(/[^\p{L}\p{N}]+/u).filter(Boolean), said = (t) => { const l = bare(t).split(/[^\p{L}\p{N}]+/u); return typed.every((w) => l.some((x) => x === w || (typed.length > 1 && w.length > 3 && oneSlip(w, x)))); }, near = !!node || list.some((x) => typed.every((w) => wordAt(bare(x.t), w) >= 0)), long = q.split(/\s+/).length > 2, sentence = [];
  if (long && sure) {
    sentence.push({ el: pictureOf(node) }); if (name) sentence.push({ label: `Add to ${name}`, detail: head, tile: plainTile("plus"), run: () => addFound(node) });
    if (!DEF[node.type].out) sentence.push({ label: "Make a new program with it", tile: plainTile("blocks"), run: () => newWith("My program", programAround(node)) });
    return { sure, near, sentence, blocks: [] };
  }
  const blocks = list.filter((x) => name || !x.do).slice(0, 5).map((x) => ({ label: x.t, tile: groupTile(x.cat), group: "Blocks", act: name ? "Add" : "New program", guess: !sure && x.n !== node && !said(x.t) && !x.do, run: () => (x.do ? showScreen("program").then(x.do) : name ? addFound(x.n) : newWith("My program", programAround(x.n))) }));
  if (long && blocks.length) sentence.push({ ...blocks[0], label: `Did you mean: ${blocks.shift().label}`, group: undefined });
  return { sure, near, sentence, blocks };
}
const opens = (p) => ({ label: p.name, tile: plainTile("blocks"), group: "Programs", act: "Open", run: async (e) => { if (e.ctrl) return runFromHome(p.name, $("#railSearch")); await openFromHome(p.name); if (BK.name === p.name) await showScreen("program"); } });
/** Opens the search. only: "programs" shows nothing but programs ("Open another"). */
function openFinder({ only = "" } = {}) {
  let programs = null, files = null, box = null; const tools = !only && screenNow() === "tools" && S.connected;
  const loaded = api("/api/blocks/programs").then((r) => { programs = r.programs.sort((a, b) => b.changed - a.changed); }, () => { programs = []; });
  if (tools) fileIndex().then((f) => { files = f; if (box.input.isConnected) box.refresh(); }, () => {});
  const rows = async (q) => {
    if (!programs) await loaded; const list = programs.map(opens), plain = noFiller(q), { does, what, typed, rest: said } = wish(q), both = (a, b) => [...a, ...b.filter((x) => !a.some((y) => y.label === x.label))];
    let called = said ? both(fitting(list, said).filter((x) => what || x._sure), what ? fitting(list, what) : []) : fitting(list.filter((x) => bare(x.label) === bare(typed)), typed); if (!called.length && said && what) called = fitting(list, justName(what));      // "my program" is the open one, unless one has that name
    let progs = both(both(fitting(list, q), does === "open" || (does === "run" && programBusy()) ? called : []), fitting(list, plain)); if (!progs.length) progs = fitting(list, only ? justName(plain) : plain.replace(/^programs? /i, "")); if (only) return progs.length || !q ? progs : [{ el: html("qp-empty", "No program is called that.") }];
    const last = store.get("bkLast", ""), name = BK.name || (programs.some((p) => p.name === last) ? last : programs[0]?.name || ""), row = (x) => ({ ...x, tile: plainTile(x.icon), icon: undefined, group: "Do" }); let all = doList(name);
    const meant = called.slice(0, 3).map((x) => x.label);      // "delete alpha": Alpha, not the open program
    if (does === "open") all = all.filter((x) => !x.does); else if (does && meant.length) all = [...meant.filter((n) => does === "bin" || !programBusy()).map((n) => (does === "bin" ? binItem(n) : runItem(n, async () => { await showScreen("program"); return runFromHome(n, $("#bkRun")); }))), ...all.filter((x) => x.does !== does)];
    if (!q) return [...all.filter((x) => x.stop).map((x) => ({ ...row(x), group: undefined })), ...progs.slice(0, 3), ...all.filter((x) => x.first).slice(0, 5).map(row)];
    await ensureEditor({ open: programs.length > 0 });
    const { sure, near, sentence, blocks } = sentenceRows(q, name), robots = fitting(savedRobots().map((b) => { const on = linkOf(b) === "on"; return { label: robotLabel(b), detail: LINK_WORDS[linkOf(b)], tile: plainTile("robot"), group: "Robots", id: b.id, act: on ? "Show" : "Connect", run: () => (on ? showScreen("robot") : findRobotAndConnect(b)) }; }), q);
    const acts = both(fitting(all, q), fitting(all, plain)).filter((x) => !x.robot || !robots.some((b) => b.id === x.robot)).slice(0, 6).map(row), more = tools ? fitting(commands().filter((x) => !acts.some((a) => a.label === x.label)), q).slice(0, 8).map((x) => ({ ...x, label: x.label.replace(/…$/, ""), tile: plainTile(x.icon), group: "Tools" })) : [];
    const inFiles = files ? rankItems(files.map((p) => { const i = fileIcon(basename(p)); return { label: relPath(p), icon: i.icon, iconColor: i.color, group: "Files", act: "Open", run: () => openFile(p) }; }), q).slice(0, 12) : [];
    const number = looksLikeNumber(q), sens = findSensors(q).slice(0, number ? 6 : 3).map((x) => ({ label: x.name, detail: numbersOf(x)[0] || "", tile: plainTile(sensorIcon(x)), group: "Sensors", act: "Show", _score: 40, run: () => addSensor("", { sensor: x }) }));
    if (number && (sens.length || /^(?:sen|dfr|tel)[ -]?\d/i.test(q))) return sens.length ? sens : [{ label: `I don’t know ${q}. Tell me what it is`, tile: plainTile("plus"), run: () => addSensor(q) }];      // a part number means exactly that part
    const shown = fitting(BLOCK_EXAMPLES.map((e) => ({ label: e.title, words: /^examples?$/i.test(q) ? "example, examples" : e.about.toLowerCase(), tile: groupTile(e.cat), group: "Examples", act: "Open", run: async () => { await newWith(e.title, LangProgram(e.text)); } })), plain).filter((x) => x._score > 25).slice(0, /^examples?$/i.test(q) ? 20 : 3);
    // what was typed by its name comes before what the words could also mean, and what fits well comes before a guess
    const groups = [progs.slice(0, 5), robots, acts, more], stop = acts.filter((x) => x.stop), named = groups.filter((g) => g.some((x) => x._sure || (!sure && x._score > (near ? 54 : 10)))), rest = groups.filter((g) => !named.includes(g)), found = [...named, sentence, blocks, shown, sens, ...rest, inFiles].flat().filter((x) => !stop.includes(x));
    if (stop.length || found.some((x) => !x.el)) return [...stop, ...found];
    return [{ el: html("qp-empty", "I don’t know that. Try drive, turn, wait, distance, camera.") }, { label: `New program called “${q}”`, tile: plainTile("plus"), run: () => newWith(q, LangProgram("when the program starts")) }];
  };
  return (box = quickPick({ placeholder: only ? "Open a program" : "Search, or say what the robot should do", label: only ? "Open a program" : "Search", getItems: (q) => rows(q.trim()) }));
}
