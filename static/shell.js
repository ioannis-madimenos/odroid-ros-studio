/* ODROID ROS Studio - the frame around every screen: the rail, showScreen(), Stop, the look, the keys,
   and connecting to a robot (Home, the "Runs on" menu, the side panel and the Robot page all use the functions here). */
"use strict";

/* =====================================================================
   Screens
   ===================================================================== */
const SCREENS = { home: ["#home", () => renderHome()], program: ["#blocks", () => programShown()], robot: ["#robotPage", () => renderRobotPage()],
  tools: ["#ide", () => toolsShown()], help: ["#helpPage", () => renderHelp()], settings: ["#settingsPage", () => renderSettings()] };
/** "home" | "program" | "robot" | "tools" | "help" | "settings" */
const screenNow = () => document.body.dataset.screen || "";
/** Goes to a screen. It never stops a program and never disconnects. Resolves when the screen is drawn. */
function showScreen(name) {
  name = { blocks: "program", ide: "tools" }[name] || name; const was = screenNow(); if (!SCREENS[name]) return;
  hideMenu(); document.body.dataset.screen = name;
  for (const [k, [sel]] of Object.entries(SCREENS)) $(sel).hidden = k !== name;
  for (const b of $$("#rail [data-screen]")) b.dataset.screen === name ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current");
  updateStop();
  const drawn = SCREENS[name][1](), h1 = was && was !== name && $("h1", $(SCREENS[name][0]));
  if (h1) { h1.tabIndex = -1; h1.focus({ preventScroll: true }); }
  return drawn;
}
/** Draws the visible page again, after something changed that it shows. The Program screen and Tools keep themselves up to date. */
function refreshPage() { const s = screenNow(); if (S.ready && ["home", "robot", "help", "settings"].includes(s)) SCREENS[s][1](); }
/** Runs draw() for a box without losing what somebody is doing there: elements with data-keep="a name" keep their typed text and the focus, the page keeps its place. */
function redraw(box, draw) {
  const all = () => $$("[data-keep]", box), was = new Map(all().map((e) => [e.dataset.keep, e.value])), a = box.contains(document.activeElement) ? document.activeElement : null, k = a?.dataset.keep, caret = a && "selectionStart" in a ? [a.selectionStart, a.selectionEnd] : null, top = box.scrollTop;
  draw(); box.scrollTop = top;
  for (const e of all()) { const v = was.get(e.dataset.keep); if (v && "value" in e && e.tagName === "INPUT") e.value = v; }
  if (!k) return; const e = all().find((x) => x.dataset.keep === k); e?.focus({ preventScroll: true }); if (caret?.[0] != null && e?.setSelectionRange) try { e.setSelectionRange(...caret); } catch (x) {}
}
function initShell() {
  $$("#rail [data-screen]").forEach((b) => b.onclick = () => showScreen(b.dataset.screen));
  $("#railSearch").onclick = () => openFinder(); $("#bkStop").onclick = stopNow;
}

/* =====================================================================
   Stop: one button for the whole app
   ===================================================================== */
/** Something runs, starts, or will start as soon as the robot is connected. */
const programBusy = () => !!(BK.running || BK.launching || BK.starting || BK.connecting || BK.resuming);
const jobsRun = () => [...S.jobs.values()].some((j) => j.status === "running");
/** Jobs of Tools that can move the robot. An installation or a build is ended only in Tools. */
const MOVE_KINDS = ["run", "launch", "custom", "pub", "call"], moveJobs = () => [...S.jobs.values()].filter((j) => j.status === "running" && MOVE_KINDS.includes(j.kind));
/** Runs go(), which starts such a job: Stop works while it is starting. */
async function jobStarts(kind, go) {
  if (!MOVE_KINDS.includes(kind)) return go();
  S.starts = (S.starts || 0) + 1; updateStop(); try { return await go(); } finally { S.starts--; updateStop(); }
}
/** The program that started with the robot, while it runs there: its name, else "". */
const autoRuns = () => (S.connected && S.auto) || "";
let autoNo = 0;      // an answer that was asked for before the last change is old
function setAuto(name, no = autoNo) { if (no !== autoNo) return; autoNo++; if (S.auto === (name || "")) return; S.auto = name || ""; runButton(); }
/** What Stop would end now, for the user; "" when nothing runs. */
const stopsWhat = () => (programBusy() ? runningName() : autoRuns() || moveJobs()[0]?.title || "");
function updateStop() {
  $("#bkStop").disabled = !(programBusy() || autoRuns() || S.starts || moveJobs().length || (screenNow() === "tools" && jobsRun()));
  const t = BK.running ? `${runningName()} is running` : autoRuns() ? `${autoRuns()} is running. It started with ${robotLabel()}` : ""; if ($("#runSays").textContent !== t) $("#runSays").textContent = t;
}
/** What the user does: click, Shift F5, space bar. It always asks the server, also when this page believes that nothing runs.
    Only this also ends a program that started with the robot. */
async function stopNow() { if (screenNow() === "tools" && S.connected) stopAll(); else moveJobs().forEach((j) => stopJob(j.id)); const on = S.connected; if (await stopProgram(true) && on) setAuto(""); }
/** The name of the program that runs, for the user. */
const runningName = () => (BK.runName === "setup" ? "The set-up" : BK.runName || BK.name || "A program");

/* =====================================================================
   The look
   ===================================================================== */
const darkWish = matchMedia("(prefers-color-scheme: dark)");
/** "dark" or "light", as it is on the screen now. Never chosen means dark: old Qt engines report light on every computer. */
const lookNow = () => (S.ui.look === "light" || (S.ui.look === "auto" && !darkWish.matches) ? "light" : "dark");
function applyLook() {
  const l = lookNow(); if (document.documentElement.dataset.theme === l) return; document.documentElement.dataset.theme = l;
  if (monacoRef) monacoRef.editor.setTheme(l === "light" ? "studio-light" : "studio");
  for (const t of [...terms, jobX]) if (t) t.term.options.theme = XTERM_THEMES[l];
}
/** look: "dark" | "light" | "auto" (like the computer) */
function setLook(look) { S.ui.look = look; applyLook(); refreshPage(); return saveUi({ look }); }
darkWish.addEventListener("change", () => { applyLook(); refreshPage(); });
/** Settings of the app itself: kept by the server, because the desktop window can get another port, so another storage, each start. */
const saveUi = (patch) => { Object.assign(S.ui, patch); return post("/api/ui", patch).catch((e) => toastErr(e, "Could not save the setting")); };

/* =====================================================================
   Saved robots
   ===================================================================== */
/** The one used last comes first. */
const savedRobots = () => [...S.cfg.boards].sort((a, b) => (b.id === S.cfg.last) - (a.id === S.cfg.last));
/** The robot the app is about: the connected one, else the one used last, else null. */
const myRobot = () => S.board || savedRobots()[0] || null;
const robotLabel = (b = myRobot()) => b?.name || b?.host || "the robot";
/** "on" | "busy" (connecting) | "ask" (password needed) | "failed" | "lost" (reconnecting) | "off" */
function linkOf(b) {
  if (S.link && S.link.id === b?.id) return S.link.state;
  if (S.board && S.board.id === b?.id) return S.connected ? "on" : S.retrying ? "lost" : "off";
  return "off";
}
const LINK_WORDS = { on: "Connected", busy: "Connecting", ask: "Type its password", failed: "Does not answer", lost: "Reconnecting", off: "Not connected" };
const linkDot = (state) => `<span class="dot ${{ on: "on", busy: "wait", lost: "wait" }[state] || ""}"></span>`;
/** Setup problems the app can fix, from the last check. ROS is none: blocks work without it. */
const setupProblems = () => (S.connected ? S.check?.checks || [] : []).filter((c) => ["fail", "warn"].includes(c.status) && c.fix && c.id !== "ros");

/** Something about the connection, the saved robots or the check has changed: every place that shows it. */
function linkChanged() {
  const n = setupProblems().length, b = $("#rail [data-screen=robot]"); $(".warn-dot", b)?.remove(); if (n) b.insertAdjacentHTML("beforeend", '<span class="warn-dot"></span>'); n ? b.setAttribute("aria-label", "Robot, needs a small fix") : b.removeAttribute("aria-label");
  updateBkChip(); renderNoRobot(); if (BK.ws) renderParts(); drawTools(); if (ideInit) updateStatusBar(); updateStop(); menuAgain(); refreshPage();
}

/* =====================================================================
   Connecting. S.link = {id, state: "busy" | "ask" | "failed", text, all: text with the words of the system} while something is going on, else null.
   ===================================================================== */
/** target: the id of a saved robot, or {host, port, user, name}. Resolves with true when it is connected.
    When a password is needed S.link.state is "ask", and the caller shows a field (askPassword()).
    run: the number of the "Connect and run" it belongs to; any other attempt takes its place. */
async function connectRobot(target, password = null, { quiet = false, run = 0 } = {}) {
  if ((BK.connecting || 0) !== run) { BK.connecting = run; runButton(); } const left = leftFor();
  const params = typeof target === "string" ? { id: target } : target, id = params.id || "new", b = S.cfg.boards.find((x) => x.id === id);
  if (S.connected && S.board?.id === id) return true;
  const asked = S.link?.id === id && S.link.state === "ask";
  if (b && !b.key_auth && !password && !asked) { if (!quiet) { S.link = { id, state: "ask", text: "" }; linkChanged(); focusPassword(id); } return false; }      // a robot that is connected stays until the password is typed
  if (S.connected) {      // another robot
    if (BK.running && !(await confirmModal(`Stop ${runningName()} and connect to ${robotLabel(b || params)}?`, "The program stops first.", { okLabel: "Stop and connect" }))) return false;
    if (!(await disconnect(false, id))) return false;
  }
  if (S.board && !S.connected && S.board.id !== id && !(await disconnect(false, id))) return false;      // open files of the robot that was lost never go to another one
  stopAutoReconnect(); if (S.board && !S.connected) S.board = null;
  const turn = S.link = { id, state: "busy", text: "" };
  const now = (state, text = "") => { if (S.link !== turn) return false; if (state) Object.assign(turn, { state, text: plainWhy(text), all: text }); else S.link = null; linkChanged(); if (state === "ask") focusPassword(id); return false; };
  linkChanged(); let r, bad;
  try { r = await connectFlow(params, password, { quiet, wanted: () => S.link === turn }); } catch (e) { bad = e; }
  if (r !== "ok" && S.connected && !linking && (S.link === turn || !S.link)) {      // a cancelled attempt had come through, and this one, maybe cancelled too, has ended it
    try { applyStatus(await api("/api/status")); } catch (e) {} if (!S.connected) S.board = null; linkChanged();
  }
  if (bad) return quiet || /cancelled/i.test(bad.message) ? now(null) : now(password || bad.data?.need_password ? "ask" : "failed", bad.message);
  if (r === "need_password") return quiet ? now(null) : now("ask", password ? "That was not the right password." : "");
  if (r !== "ok") return now(null);
  if (!quiet && !left() && BK.mode === "practice" && !BK.running && !missionOpen()) { BK.wantMode = "robot"; setMode("robot"); }      // choosing a robot ends Practice
  now(null); return true;
}
/** Remembers where programs run now. The answer says later: has the user chosen Practice since then? */
function leftFor() { const n = BK.chosen; return () => BK.chosen !== n && BK.wantMode === "practice"; }
/** An error without the words of the system in brackets at its end. */
const plainWhy = (t) => String(t || "").replace(/\s*\((?:[^()]|\([^()]*\))*\)$/, "");
/** "Cancel" while it is connecting, or in the password field. */
function cancelLink() { S.link = null; BK.connecting = 0; linkChanged(); runButton(); }
/** The pressed button has made room for the password field: the cursor goes there. Only at that moment, because in a field the space bar is no Stop. */
function focusPassword(id) {
  if (document.activeElement && document.activeElement !== document.body || MENU.open || $("#modalRoot").firstChild) return;
  $(`[data-keep="pw-${CSS.escape(id)}"]`, $(SCREENS[screenNow()][0]))?.focus({ preventScroll: true });
}
/** The field for the password of a robot, as an element. go(password) */
function askPassword(b, go = (pw) => connectRobot(b.id, pw)) {
  const el = document.createElement("div"); el.innerHTML = `<form class="ask"><label class="field"><input type="password" autocomplete="current-password" data-keep="pw-${esc(b.id)}" placeholder="Password of ${esc(robotLabel(b))}" aria-label="Password of ${esc(robotLabel(b))}"></label><button class="btn primary" data-keep="pw-go-${esc(b.id)}">Connect</button><button type="button" class="link q" data-keep="pw-no-${esc(b.id)}">Cancel</button></form>${S.link?.text ? `<div class="why" role="alert">${esc(S.link.text)}</div>` : ""}`;
  $("form", el).onsubmit = (e) => { e.preventDefault(); go($("input", el).value || null); }; $("[type=button]", el).onclick = cancelLink; return el;
}
/** One saved robot with face, state and Connect, as an element. primary: its button is the blue one. */
function robotRow(b, { primary = false, sub = "" } = {}) {
  const el = document.createElement("div"), state = linkOf(b); el.className = "rb-row"; el.dataset.robot = b.id;
  if (state === "ask") { el.append(askPassword(b)); return el; }
  el.innerHTML = `${faceOf(b)}<div class="grow"><b>${esc(robotLabel(b))}</b><small class="${state === "failed" ? "bad" : ""}" ${state === "failed" ? `title="${esc(S.link.all || S.link.text)}"` : ""}>${esc(state === "failed" ? S.link.text : state === "off" && sub ? sub : LINK_WORDS[state])}</small></div>`
    + (state === "on" ? "" : `<button class="btn sm ${primary ? "primary" : ""}" ${state === "busy" ? "disabled" : ""} data-keep="go-${esc(b.id)}">${state === "busy" ? '<span class="spinner"></span>' : state === "failed" ? "Try again" : "Connect"}</button>`);
  if ($(".btn", el)) $(".btn", el).onclick = () => connectRobot(b.id); return el;
}
function addRobotRow() { const b = document.createElement("button"); b.className = "rb-row"; b.innerHTML = `<span class="tile">${ic("plus")}</span>Add a robot`; b.onclick = addRobot; return b; }

/** Every place that says "connect a robot first" comes here. */
function askConnect() {
  if (screenNow() === "program") return runsOnMenu();
  showScreen("home"); setTimeout(() => $("#home .btn.primary")?.focus(), 60);
}
let runNo = 0;
/** The rows with robots of both menus. run: what to start on the robot that is chosen. */
function robotItems(again, run) {
  const go = async (b, pw) => {
    const stops = BK.stops, name = BK.name, left = leftFor(), no = run ? ++runNo : 0; let ok = false;
    try { ok = await connectRobot(b.id, pw, { run: no }); } finally { if (BK.connecting === no) BK.connecting = 0; runButton(); }      // not the number of a newer attempt
    if (left()) return;      // Practice was chosen meanwhile: it stays
    if (!ok) { if (S.link?.id === b.id && !MENU.open && (!run || BK.stops === stops)) again(); return; }
    hideMenu(true); BK.wantMode = "robot"; await setMode("robot");
    if (run && BK.stops === stops && BK.name === name) run();      // not after Stop, and not with another program
  };
  return [...savedRobots().map((b, i) => {
    const state = linkOf(b), base = { pic: faceOf(b), label: robotLabel(b), sub: LINK_WORDS[state] };
    if (state === "ask") return { el: askPassword(b, (pw) => go(b, pw)) };
    if (state === "on") return { ...base, checked: BK.mode === "robot", act: run ? "Run" : "", first: !!run, action: async () => { await setMode("robot", true); run?.(); } };
    return { ...base, title: state === "failed" ? S.link.all || S.link.text : "", sub: run && state === "off" && b.id === S.cfg.last ? "Last used" : base.sub, act: state === "busy" ? "" : run ? "Connect and run" : "Connect", keep: true, first: !!run && !i, disabled: state === "busy", action: () => go(b) };
  }), { label: "Add a robot", icon: "plus", action: addRobot }];
}
/** The menu of #bkChip: which robot, or the screen. */
function runsOnMenu(btn = $("#bkChip")) {
  const draw = (anew) => menuFor(btn, [...robotItems(() => draw(true)), "-", { label: "Practice on the screen", icon: "screen", checked: BK.mode === "practice", action: () => setMode("practice", true) }, "-",
    S.connected && { label: `Disconnect ${robotLabel()}`, icon: "logout", action: () => disconnect() }], { title: "Runs on", big: true, again: () => draw(true), anew });
  draw();
}
/** Run without a robot: asks at the pressed button. run: starts the program once a robot is connected, or on the screen. */
function whereToRun(btn = $("#bkRun"), run = () => runProgram()) {
  const keep = btn?.dataset.keep, seen = (b) => b?.isConnected && b.getClientRects().length && getComputedStyle(b).visibility === "visible";
  const at = () => [btn, keep && $(`[data-keep="${CSS.escape(keep)}"]`), $("#bkRun"), $("#railSearch")].find(seen) || $("#railSearch");      // a page may have been drawn again meanwhile
  const draw = () => menuFor(at(), [...robotItems(draw, run), "-", { label: "Practice on the screen", icon: "screen", action: async () => { await setMode("practice", true); run(); } }], { title: "Where should it run?", big: true, again: draw, anew: true });
  draw();
}

/** Once at the start, when the messages of the server arrive: look for a first robot, or connect to the last one. */
function started() {
  if (!S.ready || S.connected || !S.cfg.autoscan) return;      // tests don't touch the network
  const b = savedRobots()[0]; if (!b) return startScan(true);
  if (S.ui.autoConnect !== false && b.key_auth && b.id === S.cfg.last) connectRobot(b.id, null, { quiet: true });
}

/* =====================================================================
   Keys: one handler for the whole app, before the code editor and the blocks see them
   ===================================================================== */
const inWindow = /QtWebEngine/.test(navigator.userAgent);      // a browser keeps Ctrl N and Ctrl O for itself
window.addEventListener("keydown", (e) => {
  const k = e.key.toLowerCase(), ctrl = e.ctrlKey || e.metaKey, at = screenNow(), dialog = $("#modalRoot .modal-back"), go = (fn) => { e.preventDefault(); e.stopPropagation(); fn?.(); };
  const typing = e.target.closest?.("input:not([type=range], [type=checkbox]), textarea, select, [contenteditable]");
  // 1. Stop comes first, also when a dialog, a menu or the search is open
  if (e.key === "F5" && e.shiftKey) return go(stopNow);
  if (e.key === " " && ((BK.running ? BK.runMode : (BK.launching || BK.starting) && BK.mode) === "robot" || autoRuns()) && at !== "tools" && !dialog && !typing && !e.target.closest?.("#bkControls button")) return go(stopNow);
  // 2. the open menu
  if (menuKey(e)) return go();
  // 3. the search
  if (ctrl && !e.shiftKey && !e.altKey && k === "k") return go(() => { if (!dialog) openFinder(); });
  if (dialog) return;
  if (inWindow && ctrl && !e.shiftKey && !e.altKey && at !== "tools" && (k === "n" || k === "o")) return go(k === "n" ? () => gallery(false) : () => openFinder({ only: "programs" }));
  // 4. the screen
  const fn = at === "tools" ? S.connected || S.board ? toolsKey(e, k, ctrl) : null : at === "program" ? programKey(e, typing) : null; if (fn) go(fn);
}, true);
