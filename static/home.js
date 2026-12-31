/* ODROID ROS Studio - Home: the robot, the programs, and the first start.
   The upper part has the drawings every screen may use: robotFace(), faceOf(), blockThumb(), groupTile(). */
"use strict";

/* =====================================================================
   Drawings for all screens
   ===================================================================== */
const BODIES = ["#dfe5ee", "#f0b37c", "#9fd3c0", "#e7a9b4", "#c3b5ee"];
/** The robot, drawn from what it really has. Eyes open: connected. Its width comes from the place (.bot). */
function robotFace({ awake = false, wheels = true, camera = false, body = BODIES[0] } = {}) {
  const r = (x, y, w, h, rx, fill, more = "") => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${rx}" fill="${fill}"${more}/>`, c = (x, y, n, fill) => `<circle cx="${x}" cy="${y}" r="${n}" fill="${fill}"/>`, dark = "#0c0f14", eye = "var(--bot-eye)", wheel = "var(--bot-wheel)", metal = "#9aa6b8";
  return `<svg class="bot" viewBox="0 0 160 124" aria-hidden="true">${wheels ? r(16, 66, 26, 52, 11, wheel) + r(118, 66, 26, 52, 11, wheel) : r(50, 106, 60, 12, 6, wheel)}`
    + (camera ? r(76, 20, 8, 18, 0, metal) + r(60, 6, 40, 22, 9, "var(--bot3)") + c(80, 17, 6.5, dark) + (awake ? c(80, 17, 3.5, eye) : "") : r(78, 20, 4, 18, 0, metal) + c(80, 16, 6, wheel))
    + r(30, 34, 100, 74, 22, body) + `<path d="M30 84v2a22 22 0 0 0 22 22h56a22 22 0 0 0 22-22v-2Z" fill="var(--bot2)"/>` + r(42, 47, 76, 34, 17, "var(--bot3)")
    + (awake ? c(62, 64, 10, dark) + c(98, 64, 10, dark) + c(62, 64, 5.5, eye) + c(98, 64, 5.5, eye) : `<path d="M56 65q6 5 12 0M92 65q6 5 12 0" stroke="${eye}" stroke-width="2.6" fill="none" stroke-linecap="round"/>`)
    + r(70, 92, 20, 5, 2.5, "var(--bot3)", ' opacity=".55"') + "</svg>";
}
const factsOf = (inv) => ({ wheels: inv.robot ? inv.robot.drive?.kind !== "none" : true, camera: !!inv.cameras?.length });
/** The face of a saved robot, or of the connected one. */
function faceOf(b = myRobot()) {
  const on = S.connected && (!b || S.board?.id === b.id), f = (on && BK.inv ? factsOf(BK.inv) : S.ui.faces?.[b?.id]) || {};
  return robotFace({ awake: on, wheels: f.wheels !== false, camera: !!f.camera, body: BODIES[Math.max(0, S.cfg.boards.findIndex((x) => x.id === b?.id)) % BODIES.length] });
}
/** Called after every look at the robot: its face stays right while it is not connected. */
function rememberFace(inv) { HM.invOf = S.board?.id; const id = S.board?.id, f = factsOf(inv); if (id && JSON.stringify(S.ui.faces?.[id]) !== JSON.stringify(f)) saveUi({ faces: { ...(S.ui.faces || {}), [id]: f } }); }
/** The coloured tile of a block group ("move", "robot", ...). */
function groupTile(cat) { const c = CATS.find((x) => x[0] === cat) || MY_ROBOT; return `<span class="bk-tile ${c[0] === "start" ? "dark" : ""}" style="background:${c[2]}">${ic(c[3])}</span>`; }
const plainTile = (name) => `<span class="bk-tile plain">${ic(name)}</span>`;

let thumbWs = null;
/** A picture of a program: the real blocks, drawn by one hidden workspace. program: as in a program file. Returns an element. */
function blockThumb(program, scale = 0.54) {
  defineBlocks();
  if (!thumbWs) { const d = document.createElement("div"); d.style.cssText = "position:absolute;left:-9999px;top:0;width:900px;height:900px;visibility:hidden"; d.setAttribute("aria-hidden", "true"); document.body.append(d); thumbWs = Blockly.inject(d, { renderer: "zelos", theme: studioTheme(), readOnly: true, media: "/static/vendor/blockly/media/", sounds: false }); }
  const { studio, ...tree } = splitKnown(program).program, el = document.createElement("div"); el.className = "zelos-renderer studio-theme"; Blockly.Events.disable();
  try {
    thumbWs.clear(); Blockly.serialization.workspaces.load(tree, thumbWs);
    let y = 0; for (const b of thumbWs.getTopBlocks(true)) { const r = b.getBoundingRectangle(); b.moveBy(-r.left, y - r.top); y += r.bottom - r.top + 24; }
    if (!y) return el;
    const box = thumbWs.getBlocksBoundingBox(), g = thumbWs.getCanvas().cloneNode(true); g.removeAttribute("transform");
    for (const e of [g, ...g.querySelectorAll("*")]) for (const a of [...e.attributes]) if (/^(id|data-id|tabindex|role|aria-.*)$/.test(a.name)) e.removeAttribute(a.name);      // only a picture
    const w = Math.ceil(box.right - box.left) + 4, h = Math.ceil(box.bottom - box.top) + 4, s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [k, v] of Object.entries({ viewBox: `${box.left - 2} ${box.top - 2} ${w} ${h}`, width: w * scale, height: h * scale, "aria-hidden": "true", class: "blocklySvg" })) s.setAttribute(k, v);
    s.append(g); el.append(s); return el;
  } finally { Blockly.Events.enable(); }
}

/* =====================================================================
   The page. HM.programs: [{name, changed}] of the last look, null before the first one.
   HM.fail: {name, open} of the program that stopped with an error, until somebody has seen why.
   ===================================================================== */
const HM = { why: "", busy: false, programs: null, find: "", sort: "date", form: "", host: null, others: false, more: false, scan: "", fail: null, ranAt: 0, invOf: "", pics: new Map(), queue: [], turn: 0 };
/** Draws Home from what is known, and looks for changed programs. Safe to call at any time. */
function renderHome() {
  if (!S.ready || screenNow() !== "home") return Promise.resolve();
  if (HM.programs) drawHome();
  const turn = ++HM.turn;
  return api("/api/blocks/programs").then((r) => { if (turn !== HM.turn) return; const old = JSON.stringify(HM.programs); HM.programs = r.programs; if (old !== JSON.stringify(HM.programs)) drawHome(); }, (e) => { if (!HM.programs) { HM.programs = []; drawHome(); toastErr(e); } });
}
function drawHome() {
  if (screenNow() !== "home" || !HM.programs) return; const box = $("#home"), none = !S.cfg.boards.length;
  if (none && !HM.scan && !S.connected && evWs?.readyState === 1) startScan(true);      // also when the last robot was forgotten
  if (drawIn(box, none && !HM.programs.length && !S.connected ? firstStart() : normalHome())) loadPics(box);
}
/** Puts el into box, but only when it shows something new: nobody loses a click, an open part or a turning spinner. Returns whether it did. */
function drawIn(box, el) {
  const now = el.outerHTML; if (box.shows === now && box.firstChild) return false;
  redraw(box, () => box.replaceChildren(el)); box.shows = now;
  const btn = MENU.open && MENU.btn; if (btn && !btn.isConnected && btn.dataset.keep) { const b = $(`[data-keep="${CSS.escape(btn.dataset.keep)}"]`, box); if (b) { MENU.btn = b; b.setAttribute("aria-haspopup", "menu"); b.setAttribute("aria-expanded", "true"); b.classList.add("on"); } }      // the focus finds its way back
  return true;
}
const html = (cls, h, tag = "div") => { const e = document.createElement(tag); e.className = cls; e.innerHTML = h; return e; };

/* ---------- the robot ---------- */
/** What the robot has, each kind once: [icon, name] */
function robotParts(inv = BK.inv) {
  if (!inv) return []; const Q = { distance: "ruler", temperature: "thermo", pressure: "activity", light: "bulb", battery: "power" }, has = Object.keys(inv.sources || {}).filter((q) => !BOARD_Q.includes(q) && !AXIS_Q.includes(q) && QUANTITIES.some((x) => x[1] === q));
  return [...(inv === BK.inv ? robotThings(inv).filter((t) => t.qs?.length || t.says || t.more).map((t) => [t.icon, t.title]) : has.map((q) => [Q[q] || qIcon(q), cap(qInfo(q)[0])])), inv.cameras?.length && ["camera", "Camera"], inv.lidars?.length && ["radar", "Laser scanner"], inv.pads?.length && ["gamepad", "Controller"],
    inv.robot && inv.robot.drive?.kind !== "none" && ["wheel", "Wheels"]].filter(Boolean);
}
const cap = (t) => String(t).charAt(0).toUpperCase() + String(t).slice(1);
function robotCardHome() {
  const b = myRobot(), name = robotLabel(b), state = b ? linkOf(b) : "off", on = state === "on", el = html("card hm-robot", "", "section"); el.id = "hmRobot";
  const put = (h1, line, more = "", face = faceOf(b)) => { el.innerHTML = `${face}<div class="grow"><h1 data-keep="title" tabindex="-1">${esc(h1)}</h1><div class="st">${line}</div>${more}</div>`; };
  const btn = (label, icon_, fn, cls = "primary") => { const d = $(".acts", el) || $(".grow", el).appendChild(html("acts", "")), x = html(cls === "link q" ? cls : `btn ${cls}`, `${icon_ ? ic(icon_) : ""}${esc(label)}`, "button"); x.dataset.keep = "hm-" + label; x.onclick = fn; d.append(x); return x; };
  if (!b) return newRobotCard(put, btn, el);
  const ours = HM.programs.some((p) => p.name === BK.runName), screen = BK.running && BK.runMode === "practice", starts = !BK.running && !!(BK.launching || BK.starting), fail = !programBusy() && HM.fail?.open === BK.name && HM.fail;
  const doing = screen ? `<span>${esc(runningName())} runs on the screen</span>` : starts ? `<span>Starting ${esc(BK.starts ? runningName() : BK.name)}</span>` : "", facts = (inv, cls) => partsHtml(inv, cls);
  if (state === "busy") { put(`${name} is not connected`, "This takes a few seconds."); const x = btn("Connecting", "", null); x.disabled = true; x.innerHTML = spin("Connecting"); btn("Cancel", "", cancelLink, "link q"); }
  else if (state === "ask") { put(`${name} is not connected`, "Type its password to connect."); $(".grow", el).append(askPassword(b)); }
  else if (state === "failed") { put(`${name} does not answer`, `<span title="${esc(S.link.all || S.link.text)}">${esc(S.link.text)}</span>`); btn("Try again", "refresh", () => connectRobot(b.id)); }
  else if (state === "lost") { put(`Reconnecting to ${name}`, `${linkDot("lost")}<span>The connection was lost.${BK.running && BK.runMode === "robot" ? " The robot stops its wheels by itself." : ""}</span>`, facts(HM.invOf === b.id ? BK.lastInv : null, "hm-lost")); btn("Stop trying", "", () => disconnect(), "link q"); }
  else if (on && BK.running && !screen) put(`${name} is busy`, `${linkDot("on")}<span>${ours ? `Running <b>${esc(runningName())}</b>` : esc(runningName())}</span>`, `<div class="hm-vals">${valuesHtml()}</div>`);
  else if (on && autoRuns() && !starts) put(`${name} is busy`, `${linkDot("on")}<span><b>${esc(autoRuns())}</b> is running. It started with ${esc(name)}.</span>`, facts(BK.inv));
  else if (on && RP.job && !RP.job.ended) { put(`${name} is busy`, spin(RP.job.title), `<div class="hm-job small">${esc(RP.job.line)}</div>`); btn("Details", "", RP_DO.details, "link q"); }
  else if (fail) { put(`${fail.name} stopped`, "It had a problem and could not go on."); if (!on) btn("Connect", "plug", () => connectRobot(b.id)); btn("Show why", "", () => showScreen("program"), ""); }
  else if (!on) { put(`${name} is not connected`, doing || "Is it switched on? Then connect."); btn("Connect", "plug", () => connectRobot(b.id)); }
  else if (setupProblems().length && !doing) { put(`${name} needs a small fix`, esc(setupProblems()[0].title)); const x = btn(S.checking ? "Checking" : "Fix", "wrench", () => runBoardCheck({ popup: true, force: true }), ""); if (S.checking) { x.disabled = true; x.innerHTML = spin("Checking"); } }
  else { put(`${name} is ready`, S.checking === "asked" && !doing ? spin("Checking the setup") : linkDot("on") + (doing || "Connected"), BK.inv ? facts(BK.inv) : `<div class="hm-facts"><span>${spin("Looking at what it has")}</span></div>`); if (BK.inv && !BK.inv.robot) btn(`Set up ${name}`, "wrench", () => robotWizard(), "sm"); }
  if (screen) { const x = html("link", "Watch", "button"); x.dataset.keep = "hm-watch"; x.setAttribute("aria-label", `Watch ${runningName()}`); x.onclick = () => showScreen("program"); $(".st", el).append(x); }
  if (!on) return el;
  const go = html("icon-btn", ic("chev"), "button"); go.dataset.keep = "hm-go"; go.setAttribute("aria-label", `Show ${name}`); go.onclick = () => showScreen("robot"); el.append(go);
  el.classList.add("opens"); el.onclick = (e) => { if (!e.target.closest("button, input") && !String(getSelection())) showScreen("robot"); }; return el;
}
const partsHtml = (inv, cls = "") => { const p = robotParts(inv).slice(0, 6); return p.length ? `<div class="hm-facts ${cls}">${p.map(([i, t]) => `<span>${ic(i)}${esc(t)}</span>`).join("")}</div>` : ""; };
const valuesHtml = () => [...BK.values].slice(0, 3).map(([k, { v, u }]) => `<div><b>${esc(text2(v))}${typeof v === "number" && !["var", "list", "show", "pin", "sent"].includes(u) ? " " + esc(u || "") : ""}</b><span>${esc(cap(k))}</span></div>`).join("");
let hmValsT = 0;
/* An error of a program that was just started from here shows itself, a later one waits behind "Show why". */
onEvent("blk", (m) => {
  if (m.t === "run") HM.fail = null;
  else if (m.t === "error" || (m.t === "ended" && m.stderr && m.code && !BK.failed)) { if (screenNow() !== "program" && BK.runName !== "setup") HM.fail = { name: runningName(), open: BK.name }; }
  if (m.t !== "ended" || !HM.fail || screenNow() !== "home") return;
  if (Date.now() - HM.ranAt < 4000) showScreen("program"); else renderHome();
});
new MutationObserver(() => { if (screenNow() === "program") HM.fail = null; }).observe(document.body, { attributes: true, attributeFilter: ["data-screen"] });
onEvent("blk", (m) => { if (m.t === "live" && !hmValsT && screenNow() === "home") hmValsT = setTimeout(() => { hmValsT = 0; const b = $(".hm-vals"); if (b) b.innerHTML = valuesHtml(); }, 250); });
/** Programs, but no robot saved yet: the search happens in the card. */
function newRobotCard(put, btn, el) {
  const h = scanHits()[0]; put("Let’s find your robot", HM.scan === "done" ? (h ? "Found it on your network." : "No robot found yet. Is it switched on?") : spin("Looking on your network"), "", robotFace({ camera: true }));
  if (h) { const d = html("hit", `<div class="grow"><b>${esc(hostName(h))}</b><small>${esc(h.ip)}</small></div>`), b = html("btn primary", "Connect", "button"); b.dataset.keep = "hm-hit"; b.onclick = () => findDialog({ host: h }); d.append(b); $(".grow", el).append(d); }
  else if (HM.scan === "done") btn("Look again", "refresh", () => startScan());
  return el;
}

$("#home").addEventListener("keydown", (e) => { if (e.key === "Escape" && S.link?.state === "ask" && e.target.closest(".ask")) cancelLink(); });

/* ---------- the programs ---------- */
function normalHome() {
  const w = html("wrap", ""), top = html("hm-top", ""), others = html("card hm-others", "", "section"), mine = myRobot(), me = robotCardHome(); others.setAttribute("aria-label", mine ? "Other robots" : "Other ways"); top.append(me, others); w.append(top);
  if (mine) others.append(...savedRobots().filter((b) => b.id !== mine.id).map((b) => robotRow(b)), addRobotRow());
  else for (const [t, i, fn] of [["Type its address", "edit", () => openForm("new")], S.scanHosts.size > scanHits().length && [scanHits().length ? "It is not in the list" : "Show other devices", "help", () => findDialog({ others: true })]].filter(Boolean)) { const b = html("rb-row", `<span class="tile">${ic(i)}</span>${t}`, "button"); b.dataset.keep = "way-" + i; b.onclick = fn; others.append(b); }
  $$("small.bad", others).forEach((x) => { x.title = x.textContent; });
  if ($(".btn.primary", others)) $(".btn.primary", me)?.classList.remove("primary");      // only one blue button: where somebody types a password
  const many = HM.programs.length >= 5, bar = html("hm-bar", `<h2 class="grow">Programs</h2>${many ? `<label class="field">${ic("search")}<input id="hmFind" data-keep="find" placeholder="Find a program" aria-label="Find a program" autocomplete="off" spellcheck="false"></label>` : ""}<button class="icon-btn" id="hmMore" data-keep="hm-more" aria-label="More: open a file, bin, sort">${ic("more")}</button><button class="btn ${$(".btn.primary", top) ? "" : "primary"}" id="hmNew" data-keep="hm-new">${ic("plus")}New program</button>`), grid = html("pg-grid", "");
  w.append(bar, grid); $("#hmNew", bar).onclick = () => gallery(false); $("#hmMore", bar).onclick = (e) => homeMenu(e.currentTarget);
  if (many) {
    const f = $("#hmFind", bar), find = (q) => { HM.find = f.value = q; fillGrid(grid); loadPics(grid); $("#home").shows = ""; }; f.value = HM.find; f.oninput = () => find(f.value);
    f.onkeydown = (e) => { if (e.key === "Escape" && f.value) { e.stopPropagation(); find(""); } };
  } else HM.find = "";
  fillGrid(grid); return w;
}
function fillGrid(grid) {
  const q = HM.find.trim().toLowerCase(), list = [...HM.programs].filter((p) => !q || p.name.toLowerCase().includes(q)).sort((a, b) => (HM.sort === "name" ? a.name.localeCompare(b.name) : b.changed - a.changed)); grid.innerHTML = "";
  if (!HM.programs.length) { const b = html("card pg new", `${ic("plus")}Make your first program`, "button"); b.onclick = () => gallery(false); return grid.append(b); }
  if (!list.length) return grid.append(html("hm-none", "No program is called that.", "p"));
  grid.append(...list.map(programCard));
}
/** "Just now", "Today", "Yesterday", "Monday", "12 December" */
function changedWords(t, now = new Date()) {
  const d = new Date(t * 1000), day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(), days = Math.round((day(now) - day(d)) / 864e5);
  return now - d < 12e4 ? "Just now" : days <= 0 ? "Today" : days === 1 ? "Yesterday" : days <= 6 ? d.toLocaleDateString("en-GB", { weekday: "long" }) : d.toLocaleDateString("en-GB", { day: "numeric", month: "long", ...(d.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }) });
}
function programCard(p) {
  const runs = (BK.running && BK.runName === p.name) || autoRuns() === p.name, auto = S.connected && BK.inv?.autostart === p.name, el = html(`card pg ${runs ? "is-running" : ""}`, `<div class="pic"></div><div class="ft"><div class="grow"><b>${esc(p.name)}</b>${runs ? `<small class="auto">${linkDot("on")}Running</small>` : auto ? `<small class="auto">${ic("power")}Starts with ${esc(robotLabel())}</small>` : `<small>${changedWords(p.changed)}</small>`}</div><button class="icon-btn" aria-label="More for ${esc(p.name)}" data-keep="more-${esc(p.name)}">${ic("more")}</button><button class="go" aria-label="Run ${esc(p.name)}" data-keep="run-${esc(p.name)}" ${programBusy() ? "disabled" : ""}>${ic("play")}</button></div>`);
  el.tabIndex = 0; el.setAttribute("role", "link"); el.setAttribute("aria-label", `Open ${p.name}`); el.dataset.program = p.name; el.dataset.changed = p.changed; el.dataset.keep = "pg-" + p.name; el.pic = p;
  const [more, run] = $$("button", el); more.onclick = (e) => { e.stopPropagation(); cardMenu(more, p.name); }; run.onclick = (e) => { e.stopPropagation(); runFromHome(p.name, run); };
  el.onclick = () => openFromHome(p.name); el.onkeydown = (e) => { if (e.key === "Enter" && e.target === el) openFromHome(p.name); }; el.oncontextmenu = (e) => { e.preventDefault(); if (MENU.btn !== more) cardMenu(more, p.name); }; return el;
}
const picSeen = new IntersectionObserver((list) => { for (const x of list) if (x.isIntersecting) { picSeen.unobserve(x.target); HM.queue.push(x.target); } nextPic(); });
const picKey = (p) => p.name + "\n" + p.changed;
/** Shows the pictures that are there, the others are drawn when their card comes into view. */
function loadPics(box) {
  HM.queue = HM.queue.filter((x) => x.isConnected);
  for (const x of $$(".pg", box)) if (x.pic) { const pic = HM.pics.get(picKey(x.pic)); pic ? $(".pic", x).replaceChildren(pic) : picSeen.observe(x); }
}
let picBusy = false;
/** One picture per idle moment, kept by name and time of the last change. */
async function nextPic() {
  if (picBusy) return; picBusy = true;
  try {
    for (let el; (el = HM.queue.shift());) {
      if (!el.isConnected) continue; const p = el.pic, key = picKey(p); let pic = HM.pics.get(key);
      if (!pic) {
        let data = null; try { data = await api("/api/blocks/program?" + qs({ name: p.name })); } catch (e) { if (e.status !== 400) continue; }      // renamed or deleted meanwhile, or no answer: it may work next time
        await new Promise((r) => (window.requestIdleCallback || setTimeout)(r, { timeout: 300 }));
        try { if (!data) throw 0; pic = blockThumb(data); if (!pic.firstChild) pic = html("note", "Empty"); } catch (e) { pic = html("note", "This file is damaged"); }
        HM.pics.set(key, pic); if (HM.pics.size > 300) HM.pics.delete(HM.pics.keys().next().value);
      }
      const at = $$("#home .pg").find((x) => x.pic && picKey(x.pic) === key); if (at) $(".pic", at).replaceChildren(pic);
    }
  } finally { picBusy = false; }
}

/* ---------- what the cards do ---------- */
/** A program was made, changed, renamed or removed: Home shows it. */
const programsChanged = () => { if (screenNow() === "home") renderHome(); };
async function openFromHome(name) {
  await ensureEditor({ open: false }); const was = BK.name; if (was !== name || (await changedElsewhere())) await openProgram(name, { keepWords: true });
  if ((BK.name === name || (BK.name && BK.name !== was)) && !blocksActive()) await showScreen("program");      // not when it did not open. A newer program opens as a copy
}
/** Runs a program and stays on Home. btn: the pressed button, where it asks for the robot. */
async function runFromHome(name, btn) {
  if (programBusy() || HM.opening) return; HM.opening = true; const stops = BK.stops; let was = "";
  try { await ensureEditor({ open: false }); was = BK.name; if (was !== name || (await changedElsewhere())) await openProgram(name, { keepWords: true }); } finally { HM.opening = false; }
  if (BK.name && BK.name !== name && BK.name !== was) return showScreen("program");      // a newer program opened as a copy: show it
  if (BK.name !== name || BK.stops !== stops) return;      // it did not open, or Stop was pressed meanwhile
  HM.ranAt = Date.now(); await runProgram(null, btn);
}
function cardMenu(btn, name) {
  const sim = BK.mode === "practice" && (name === BK.name || !MissionView.held);      // a mission's Practice ends with the mission
  menuFor(btn, [{ label: "Open", icon: "blocks", action: () => openFromHome(name) }, { label: sim ? "Run on the screen" : S.connected ? `Run on ${robotLabel()}` : "Run", icon: "play", disabled: programBusy(), action: () => runFromHome(name, btn) }, "-", { label: "Rename", icon: "edit", action: () => renameProgram(name) }, { label: "Make a copy", icon: "copy", action: () => copyProgram(name) },
    { label: "Save as a file", icon: "download", action: () => exportProgram(name) }, "-", autostartItem(name), "-", { label: "Move to the bin", icon: "trash", danger: true, action: () => deleteProgram(name) }], { label: `More for ${name}` });
}
function homeMenu(btn) {
  const sort = (by) => { HM.sort = by; renderHome(); };
  menuFor(btn, [{ label: "Open a file", icon: "folderOpen", action: pickFile }, { label: "Bin", icon: "trash", action: showBin }, "-", { label: "Sort by date", icon: "clock", checked: HM.sort === "date", action: () => sort("date") }, { label: "Sort by name", icon: "list", checked: HM.sort === "name", action: () => sort("name") }]);
}

/* =====================================================================
   Finding a robot: the first start, and "Add a robot"
   ===================================================================== */
const hostName = (h) => (h.name || "").replace(/\.local$/, "") || "ODROID";
const byIp = (a, b) => a.ip.localeCompare(b.ip, undefined, { numeric: true });
const scanHits = () => [...S.scanHosts.values()].filter((h) => h.odroid).sort(byIp);
/** alone: nobody asked for it, so it doesn't report trouble in pop-ups. HM.scan: "" | "on" | "done" */
async function startScan(alone = false) {
  if (HM.scan === "on" || (alone === true && !S.cfg.autoscan)) return; HM.scan = "on"; S.scanHosts.clear();      // tests do not search the network
  renderScan();
  try { await post("/api/scan"); } catch (e) { HM.scan = "done"; renderScan(); if (alone !== true) toastErr(e); }
}
onEvent("scan_host", (m) => { S.scanHosts.set(m.host.ip, m.host); renderScan(); });
onEvent("scan_done", () => { HM.scan = "done"; renderScan(); });
document.addEventListener("studio:events", () => { if (HM.scan === "on") { HM.scan = "done"; renderScan(); } });      // the end of the search got lost with the connection to the app
/** The places where found robots are listed. */
function renderScan() { if (screenNow() === "home") drawHome(); else refreshPage(); const d = $("#modalRoot .finding"); if (d) drawIn(d, findRobot(true)); }
/** The saved robot at the address of a found one. */
const savedAt = (h) => S.cfg.boards.find((b) => [h.ip, h.name, hostName(h)].includes(b.host));

/** The list of found robots with its links. HM.form: "" the list, "new" the form for an address; HM.host: the host that is being logged in to. */
function findRobot(inDialog) {
  const all = HM.others, rest = [...S.scanHosts.values()].filter((h) => !h.odroid).sort(byIp), hits = scanHits(), fresh = hits.filter((h) => !savedAt(h)), done = HM.scan === "done", wide = html("first", ""), link = (t, fn) => { const b = html("link q", t, "button"); b.dataset.keep = "way-" + t; b.onclick = fn; return b; };
  const [h1, p] = HM.form ? ["Type its address", "The robot must be on the same network."] : HM.host ? [HM.host.odroid ? "Found your robot" : "Connect to it", "Type how you log in on it."] : fresh.length ? ["Found your robot", inDialog ? "" : "Connect, and it is ready for your first program."] : done ? [hits.length ? "No other robot found" : "No robot found yet", ""] : ["Let’s find your robot", "Switch it on and plug it into your network."];
  wide.innerHTML = `${inDialog && (HM.form || HM.host) ? "" : robotFace({ awake: !HM.form && !!(fresh.length || HM.host), camera: true })}<h1 data-keep="title" tabindex="-1">${h1}</h1>${p ? `<p>${p}</p>` : ""}`; const card = html("card found", ""), ways = html("ways", ""); wide.append(card, ways);
  const row = (h) => {
    const mine = HM.host?.ip === h.ip, r = html("r", `<span class="tile">${ic("cpu")}</span><div class="grow"><b>${esc(h.odroid ? hostName(h) : h.name || h.ip)}</b><small>${esc(h.ip)}</small></div>`); card.append(r); if (mine) return card.append(loginForm(h));
    if (savedAt(h)) return r.append(html("have", "In your list", "small"));
    const b = html(`btn ${h === fresh[0] ? "primary" : ""}`, "Connect", "button"); b.dataset.keep = "host-" + h.ip; b.onclick = () => pickHost(h); r.append(b);
  };
  if (HM.form) { const f = html("manual", ""); f.append(manualForm(HM.host)); card.append(f); ways.append(link("Back", () => { const busy = HM.busy; Object.assign(HM, { form: "", host: null, why: "", busy: false }); if (busy) cancelLink(); renderScan(); })); }
  else if (HM.host) row(HM.host);
  else {
    [...fresh, ...hits.filter(savedAt)].forEach(row); if (all && rest.length) { card.append(html("h-sub other", "Other devices")); rest.forEach(row); }
    if (!done) card.append(html("look", spin(fresh.length ? "Still looking for others" : "Looking on your network")));
    else { if (!fresh.length) card.append(html("tips", "Is it switched on? It needs about a minute.<br>Is the network cable in, or is it on your Wi-Fi?<br>Is this computer on the same network?")); const l = html("look", ""), b = html(fresh.length ? "link" : "btn primary", "Look again", "button"); b.dataset.keep = "again"; b.onclick = () => startScan(); l.append(b); card.append(l); }
  }
  if (!HM.form) {
    const more = !all && rest.length && (fresh.length || done); if (more) ways.append(link(fresh.length ? "My robot is not in the list" : "Show other devices", () => { HM.others = true; HM.host = null; renderScan(); }));
    if (!more || !fresh.length) ways.append(link(fresh.length && !all ? "My robot is not in the list" : "Type its address", () => openForm("new")));
  }
  if (!inDialog) ways.append(link("Start without a robot", () => gallery(true))); if (card.children.length === 1 && $(".look .spinner", card)) card.classList.add("only"); return wide;
}
/** The found host that somebody wants to connect to: its row asks how to log in. */
function pickHost(h) { HM.host = h; HM.why = ""; renderScan(); setTimeout(() => ($("#modalRoot .finding .login [name=password]") || $("#home .login [name=password]"))?.focus(), 60); }
const firstStart = () => findRobot(false);
/** Opens the form for an address, on the first start in place, else as a dialog. */
function openForm(form, host = null) {
  Object.assign(HM, { form, host, why: "" });
  if ((screenNow() === "home" && $("#home .first")) || $("#modalRoot .finding")) renderScan(); else findDialog({ form, host });
  setTimeout(() => $(host ? "#manualForm [name=password]" : "#manualForm [name=host]")?.focus(), 60);
}
/** "Add a robot": the same search as a dialog. */
function addRobot() { startScan(true); findDialog(); }
/** host: this one was chosen already. others: with the devices that are no ODROID. */
async function findDialog({ form = "", host = null, others = false } = {}) {
  Object.assign(HM, { form, host, others, why: "", busy: false }); const body = html("finding", ""); drawIn(body, findRobot(true)); if (host && !form) pickHost(host);
  await modal({ icon: "robot", title: "Add a robot", body, actions: [{ label: "Close", value: null }], onOpen: (ctl) => { HM.dialog = ctl; } });
  if (HM.busy) cancelLink(); Object.assign(HM, { dialog: null, form: "", host: null, others: false, why: "", busy: false });
}
/** Connects with what was typed. HM.why: what went wrong, HM.busy: it is connecting. */
async function connectTyped(params, password) {
  HM.why = ""; HM.busy = true; renderScan();
  const at = HM.host, form = HM.form, ok = await connectRobot(params, password || null); if (!ok && (HM.host !== at || HM.form !== form)) return;      // "Cancel" or "Back"
  HM.busy = false;
  if (ok) { HM.form = ""; HM.host = null; HM.others = false; HM.dialog?.close(null); return refreshPage(); }
  HM.why = S.link?.text || (S.link?.state === "ask" ? "This robot needs a password." : ""); S.link = null; renderScan();
  const pw = $("#modalRoot .finding [name=password]") || $("#home .first [name=password]"); pw?.focus(); pw?.select();
}
const submitButton = () => `<button type="submit" class="btn primary" ${HM.busy ? "disabled" : ""}>${HM.busy ? spin("Connecting") : "Connect"}</button>`;
function formError(f, msg) { let e = $(".fld-err", f); if (!e) { e = html("fld-err", "", "p"); e.setAttribute("role", "alert"); f.insertBefore(e, $(".end, [type=button]", f)); } e.textContent = msg; e.hidden = !msg; }
function loginForm(h) {
  const f = html("login", `<label><span>User name on the robot</span><span class="field"><input name="user" data-keep="login-user" value="odroid" autocomplete="off" spellcheck="false"></span></label><label><span>Password</span><span class="field"><input name="password" type="password" autocomplete="current-password" data-keep="login-pw"></span></label><p>The password is only kept while the app is open.</p><button type="button" class="btn">Cancel</button>${submitButton()}`, "form");
  const back = () => { const busy = HM.busy; HM.host = null; HM.busy = false; HM.why = ""; if (busy) cancelLink(); renderScan(); }; $("[type=button]", f).onclick = back; f.onkeydown = (e) => { if (e.key === "Escape") { e.stopPropagation(); back(); } };
  f.onsubmit = (e) => { e.preventDefault(); connectTyped({ host: h.ip, port: 22, user: f.user.value.trim(), name: h.odroid ? hostName(h) : "" }, f.password.value); }; if (HM.why) formError(f, HM.why); return f;
}
function manualForm(h) {
  const f = html("", `<label class="fld"><span>Name or address</span><input name="host" data-keep="m-host" placeholder="odroid.local" value="${esc(h?.ip || "")}" required></label><div class="grid-2"><label class="fld"><span>User name on the robot</span><input name="user" data-keep="m-user" placeholder="odroid" value="${h ? "odroid" : ""}" required></label><label class="fld"><span>Password</span><input name="password" data-keep="m-pw" type="password" autocomplete="current-password"></label></div>
    <details class="more" ${HM.more ? "open" : ""}><summary>More options</summary><div class="grid2"><label class="fld"><span>What is it called?</span><input name="name" data-keep="m-name" value="${h?.odroid ? esc(hostName(h)) : ""}"></label><label class="fld"><span>SSH port</span><input name="port" data-keep="m-port" value="22" inputmode="numeric"></label></div></details><div class="row gap end">${submitButton()}</div>`, "form"); f.id = "manualForm"; f.autocomplete = "off"; $("details", f).ontoggle = (e) => { HM.more = e.target.open; };
  f.onsubmit = (e) => { e.preventDefault(); const v = Object.fromEntries(new FormData(f).entries()); connectTyped({ host: v.host.trim(), port: v.port || 22, user: v.user.trim(), name: v.name.trim() }, v.password); }; if (HM.why) formError(f, HM.why); return f;
}
