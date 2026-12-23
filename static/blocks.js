/* ODROID Studio - the blocks screen: editor, live panel, devices, words.
   Uses helpers from app.js and hardware.js, the block table (blocks_defs.js) and the language (blocks_lang.js). */
"use strict";

const BK = { ws: null, name: "", mode: "practice", running: false, runMode: "", inv: null, loading: false, saveTimer: 0, tab: "live", hist: new Map(), values: new Map(),
  world: null, robot: null, trail: [], active: new Set(), wordsEdited: false, pulse: null, seen: new Set() };
const blocksActive = () => !$("#blocks").hidden;
const bkSend = (m) => { if (BK.running) post("/api/blocks/send", m).catch(() => {}); };
const bkSave = () => Blockly.serialization.workspaces.save(BK.ws);
const N2_PINS = [7, 11, 12, 13, 15, 16, 18, 19, 21, 22, 23, 24, 26, 29, 31, 32, 33, 35, 36];
const HEADER = { 1: "3.3V", 2: "5V", 4: "5V", 6: "GND", 9: "GND", 14: "GND", 17: "3.3V", 20: "GND", 25: "GND", 30: "GND", 34: "GND", 37: "AIN", 38: "1.8V", 39: "GND", 40: "AIN" };
const qInfo = (q) => QUANTITIES.find((x) => x[1] === q) || [q, q, ""];

/* =====================================================================
   Lists that know what is connected
   ===================================================================== */
function usedNames(group) {
  const s = new Set(); if (!BK.ws) return [];
  for (const b of BK.ws.getAllBlocks(false)) for (const [k, a] of Object.entries(DEF[b.type]?.args || {})) if (a.k === "name" && a.group === group) s.add(b.getFieldValue(k));
  return [...s];
}
function smartOptions(src, block) {
  const inv = BK.inv || {}, list = (a) => (a || []).map((x) => [x.label, x.id]);
  if (src === "sense") return [["automatic", "auto"], ...list(inv.sources?.[block?.getFieldValue("Q") || "distance"])];
  if (src === "serial") return [["the USB device", "auto"], ...(inv.serial || []).filter((s) => ["values", "serial"].includes(s.kind)).map((s) => [s.label, s.path])];
  if (src === "serialname") { const p = block?.getFieldValue("P"); return [...new Set((inv.serial || []).filter((s) => !p || p === "auto" || s.path === p).flatMap((s) => s.names || []))].map((n) => [n, n]).concat([["another name…", "__new"]]); }
  if (src === "analog") return [["automatic", "auto"], ...list(inv.analog)];
  if (src === "pin") { const pins = (inv.pins || []).filter((p) => !p.used); return (pins.length ? pins : N2_PINS.map((n) => ({ n, note: "" }))).map((p) => [p.note ? `${p.n} (${p.note})` : String(p.n), String(p.n)]); }
  if (src === "servo") return [...list(inv.servos), ...smartOptions("pin").map(([l, v]) => ["pin " + l, v])];
  if (src === "topic") return [...(inv.topics || []).map((t) => [t.name, t.name]), ["another topic…", "__new"]];
  if (src === "field") { const t = (inv.topics || []).find((x) => x.name === block?.getFieldValue("T")); return [...(t?.fields?.length ? t.fields.map(([f]) => [f.replace(/\./g, " › "), f]) : [["data", "data"]]), ["another value…", "__new"]]; }
  return [];
}
function blocksSmartLabel(src, v, b) {
  if (src === "sense" || src === "serial" || src === "analog" || src === "servo") {
    const inv = BK.inv || {}, all = src === "sense" ? inv.sources?.[b?.fields?.Q] : src === "servo" ? inv.servos : src === "analog" ? inv.analog : (inv.serial || []).map((s) => ({ id: s.path, label: s.label }));
    return ((l) => (l && !l.includes('"') && all.filter((x) => x.label === l).length === 1 ? l : v))((all || []).find((x) => x.id === v)?.label);
  }
  return v;
}
function smartValue(src, label, q) {
  if (label === "auto" || label === "automatic") return "auto";
  const inv = BK.inv || {}, all = src === "sense" ? (q ? inv.sources?.[q] : Object.values(inv.sources || {}).flat()) : src === "servo" ? inv.servos : src === "analog" ? inv.analog : (inv.serial || []).map((s) => ({ id: s.path, label: s.label }));
  return (["sense", "servo", "analog", "serial"].includes(src) && (all || []).find((x) => x.label.toLowerCase() === label.toLowerCase())?.id) || label;
}
const NEW_WORDS = { var: "New thing to remember", list: "New list", message: "New message", button: "New screen button", slider: "New slider", func: "New block name" };

const okName = (n) => { const a = Lang.sentence(`set ${n} to 1`, { vars: [n] }), b = Lang.sentence(`say ${n}`, { vars: [n] })?.inputs?.X?.block; return a?.type === "var_set" && a.fields.V === n && !a.next && b?.type === "var_get" && b.fields.V === n; };

let SmartField = null;   // created once Blockly is there
function makeSmartField() {
  SmartField = class extends Blockly.FieldDropdown {
    constructor(options, value, label) {
      const me = {};
      super(() => { const o = me.f ? options(me.f.getSourceBlock()) : []; const v = me.f ? me.f.getValue() : value; if (!o.some((x) => x[1] === v)) o.unshift([label ? label(v) : String(v), v]); return o; });
      me.f = this; this.label = label; this.setValue(value);
    }
    doClassValidation_(v) {
      if (v === "__new" || v === "__rename") { setTimeout(() => this.ask(v === "__rename"), 0); return null; }
      return v === undefined ? null : v;
    }
    getText_() { const v = this.getValue(), o = this.getOptions(false).find((x) => x[1] === v); return typeof o?.[0] === "string" ? o[0] : String(v ?? ""); }
    async ask(rename) {
      const b = this.getSourceBlock(), a = DEF[b.type].args[this.name], old = this.getValue();
      const v = await formModal({ title: rename ? `Rename “${old}”` : NEW_WORDS[a.group] || "Type the name", icon: "edit", submitLabel: "OK", fields: [{ key: "n", label: "Name", value: rename ? old : "" }],
        onSubmit: async (x) => { if (!x.n || /["\\{}]/.test(x.n) || x.n.length > 40 || (a.group === "var" && /^\d|[()+*/<>=]/.test(x.n))) throw new Error("Please use a short name made of letters and numbers.");
          if (a.group === "var" && !okName(x.n)) throw new Error(`That word already means something else. Try “my ${x.n}”.`); } });
      if (!v) return;
      if (!rename) return this.setValue(v.n);
      for (const x of BK.ws.getAllBlocks(false)) for (const [k, y] of Object.entries(DEF[x.type]?.args || {})) if (y.k === "name" && y.group === a.group && x.getFieldValue(k) === old) x.setFieldValue(v.n, k);
    }
  };
}
const nameOptions = (group) => (b) => { const names = usedNames(group), v = b && Object.entries(DEF[b.type].args).find(([, a]) => a.group === group); const cur = v && b.getFieldValue(v[0]);
  return [...names.map((n) => [n, n]), ["new…", "__new"], ...(cur && !b.isInFlyout ? [["rename…", "__rename"]] : [])]; };

/* =====================================================================
   Turning the table into Blockly blocks
   ===================================================================== */
function defineBlocks() {
  makeSmartField();
  const color = Object.fromEntries(CATS.map((c) => [c[0], c[2]]));
  const field = (a) => a.k === "field" ? (a.text ? new Blockly.FieldTextInput(a.d) : new Blockly.FieldNumber(a.d))
    : a.k === "opt" ? new Blockly.FieldDropdown(a.opts.map((o) => [String(o[0]), String(o[1])]))
    : a.k === "name" ? new SmartField(nameOptions(a.group), a.d) : new SmartField((b) => smartOptions(a.src, b), a.d, a.src === "sense" || a.src === "serial" || a.src === "analog" ? (v) => `${String(v).split("/").pop().slice(0, 26)} (not connected)` : null);
  for (const d of DEFS) Blockly.Blocks[d.id] = { init() {
    let wait = [];
    const flush = (inp) => { wait.forEach((f) => inp.appendField(...f)); wait = []; };
    for (const s of segments(d.text)) {
      if (!s.arg) { wait.push([s]); continue; }
      const a = d.args[s.arg];
      if (a.k === "do") { if (wait.length) flush(this.appendDummyInput()); this.appendStatementInput(s.arg); }
      else if (["num", "any", "txt", "bool"].includes(a.k)) flush(this.appendValueInput(s.arg).setCheck(a.k === "bool" ? "Boolean" : a.k === "any" ? null : ["Number", "String"]));
      else { const f = field(a); if (a.k === "opt") f.setValue(String(a.d)); wait.push([f, s.arg]); }
    }
    if (wait.length) flush(this.appendEndRowInput());
    this.setInputsInline(true); this.setColour(color[d.cat]);
    if (d.out) this.setOutput(true, d.out === "bool" ? "Boolean" : d.out === "txt" ? "String" : ["Number", "String"]);
    else if (d.hat) this.hat = "cap"; else { this.setPreviousStatement(true); if (d.id !== "stop_all") this.setNextStatement(true); }
    this.setTooltip(d.tip || "");
  } };
}
const shadowOf = (a) => (typeof a.d === "string" ? { type: "txt", fields: { TEXT: a.d } } : { type: "num", fields: { NUM: a.d ?? 0 } });
function newBlock(id, fields = {}, inputs = {}) {
  const d = DEF[id], b = { type: id, fields: { ...fields }, inputs: { ...inputs } };
  for (const [k, a] of Object.entries(d.args)) if (["num", "any", "txt"].includes(a.k)) b.inputs[k] = { shadow: shadowOf(a), ...(b.inputs[k] || {}) };
  return b;
}
/* a sensible first limit for each measurement: [below or above, value] */
const LIMITS = { distance: ["<", 20], temperature: [">", 30], humidity: [">", 60], light: ["<", 50], tilt_fb: [">", 25], tilt_lr: [">", 25], turn_rate: [">", 90], shake: [">", 40], heading: [">", 180], pressure: ["<", 1000], voltage: ["<", 11], current: [">", 1000],
  battery: ["<", 20], gps_speed: [">", 5], satellites: [">", 5], altitude: [">", 100], cpu_temp: [">", 75], cpu_load: [">", 90], memory: [">", 90], wifi: ["<", 30] };
function item(id, fields = {}, inputs = {}) {
  const l = (id === "when_sensor" || id === "sense_is") && LIMITS[fields.Q || "distance"];
  if (l) { fields = { OP: l[0], ...fields }; inputs = { N: { shadow: { type: "num", fields: { NUM: l[1] } } }, ...inputs }; }
  return { kind: "block", ...newBlock(id, fields, inputs) };
}
const label = (text) => ({ kind: "label", text });

/* ---------- toolbox ---------- */
function toolbox() {
  const cat = ([id, name, color, icon]) => ({ kind: "category", name: `${icon}  ${name}`, colour: color, ...(["sense", "vars", "mine", "ros"].includes(id) ? { custom: "BK_" + id } : { contents: DEFS.filter((d) => d.cat === id).map((d) => item(d.id)) }) });
  return { kind: "categoryToolbox", contents: [{ kind: "category", name: "★  My robot", colour: "#22d3ee", custom: "BK_robot" }, ...CATS.map(cat)] };
}
function connectedQuantities() { return Object.keys(BK.inv?.sources || {}).filter((q) => QUANTITIES.some((x) => x[1] === q)); }
function flyouts() {
  const reg = (n, fn) => BK.ws.registerToolboxCategoryCallback("BK_" + n, fn);
  reg("robot", () => {
    const inv = BK.inv, out = [];
    if (!inv) return [label(S.connected ? "Looking at what is connected…" : "Connect a robot and its sensors appear here."), label("Until then, Practice pretends you have everything:"), ...["explore", "drive_for", "turn"].map((x) => item(x)), item("sense"), item("cam_sees")];
    for (const q of connectedQuantities()) { out.push(label(`${qInfo(q)[0]}: ${inv.sources[q][0].label}`), item("sense", { Q: q })); if (q !== "color") out.push(item("when_sensor", { Q: q })); else out.push(item("color_is")); }
    if (inv.cameras.length) out.push(label("Camera: " + inv.cameras[0].label), ...["cam_sees", "cam_pos", "cam_move", "cam_faces", "follow_color"].map((x) => item(x)));
    if (inv.lidars.length) out.push(label("Laser scanner"), ...["lidar", "explore", "follow_wall"].map((x) => item(x)));
    if (inv.pads.length) out.push(label("Controller: " + inv.pads[0].label), ...["pad_drive", "pad_axis", "when_pad"].map((x) => item(x)));
    for (const s of inv.serial.filter((x) => x.kind === "values")) out.push(label(`${s.label} sends:`), ...s.names.map((n) => item("serial", { V: n, P: s.path })), item("serial_send", { P: s.path }));
    if (inv.servos.length) out.push(label("Servo board"), item("servo", { P: inv.servos[0].id }));
    if (inv.displays.length) out.push(label("Display"), item("display"));
    for (const t of inv.topics.filter((x) => x.fields.length && !TOPIC_HIDE.test(x.name)).slice(0, 14)) out.push(label(t.name), item("topic_val", { T: t.name, F: t.fields[0][0] }));
    return out.length ? out : [label("No sensors found yet. Plug one in, then press “Look again” under Devices.")];
  });
  reg("sense", () => {
    const have = connectedQuantities(), out = [], one = (q) => [item("sense", { Q: q })];
    out.push(item("sense_is", have[0] ? { Q: have.includes("distance") ? "distance" : have[0] } : {}));
    if (have.length) out.push(label("● connected"), ...have.flatMap(one), label("other measurements"));
    out.push(...QUANTITIES.map((x) => x[1]).filter((q) => !have.includes(q) && !BOARD_Q.includes(q)).flatMap(one), label("about the board"), ...BOARD_Q.flatMap(one), label("special sensors"));
    return out.concat(DEFS.filter((d) => d.cat === "sense" && !["sense", "sense_is"].includes(d.id)).map((d) => item(d.id)));
  });
  reg("vars", () => { const v = usedNames("var"); return [...(v.length ? v.map((n) => item("var_get", { V: n })) : [item("var_get")]), item("var_set", v[0] ? { V: v[0] } : {}), item("var_change", v[0] ? { V: v[0] } : {}), label("lists"), ...DEFS.filter((d) => d.id.startsWith("list_")).map((d) => item(d.id))]; });
  reg("mine", () => [item("def"), ...(usedNames("func").length ? usedNames("func") : ["dance"]).map((n) => item("call", { F: n }))]);
  reg("ros", () => [...(BK.inv?.topics?.length ? BK.inv.topics.filter((t) => !TOPIC_HIDE.test(t.name)).slice(0, 25).map((t) => item("topic_val", { T: t.name, F: t.fields[0]?.[0] || "data" })) : [item("topic_val")]), item("topic_send")]);
}
const TOPIC_HIDE = /^\/(rosout|parameter_events|tf|tf_static|clock)$|\/(compressed|camera_info|theora|zstd)/;

/* =====================================================================
   Start, leave, switch
   ===================================================================== */
function initBlocks() {
  defineBlocks();
  const theme = Blockly.Theme.defineTheme("studio", { name: "studio", base: Blockly.Themes.Zelos, fontStyle: { family: 'Inter, "Segoe UI", system-ui, sans-serif', size: 11.5, weight: "600" }, startHats: false,
    componentStyles: { workspaceBackgroundColour: "#0d1017", toolboxBackgroundColour: "#11151e", toolboxForegroundColour: "#b8c0d2", flyoutBackgroundColour: "#151a25", flyoutForegroundColour: "#8d97ac", flyoutOpacity: 0.97, scrollbarColour: "#2e374b", insertionMarkerColour: "#ffffff", insertionMarkerOpacity: 0.35, cursorColour: "#22d3ee" } });
  Blockly.Scrollbar.scrollbarThickness = 9;
  BK.ws = Blockly.inject("bkDiv", { toolbox: toolbox(), renderer: "zelos", theme, media: "/static/vendor/blockly/media/", trashcan: true, sounds: false, disable: false, maxTrashcanContents: 20,
    grid: { spacing: 28, length: 2, colour: "#1d2432", snap: false }, zoom: { controls: true, wheel: false, pinch: true, startScale: 0.82, maxScale: 1.6, minScale: 0.4, scaleSpeed: 1.15 }, move: { scrollbars: true, drag: true, wheel: true } });
  flyouts();
  Blockly.ContextMenuRegistry.registry.register({ id: "bk_try", weight: 0, scopeType: Blockly.ContextMenuRegistry.ScopeType.BLOCK, displayText: () => "▶ Try only this", preconditionFn: (s) => (s.block.isInFlyout || s.block.isShadow() ? "hidden" : "enabled"), callback: (s) => tryBlock(s.block) });
  BK.ws.addChangeListener((e) => {
    if (e.isUiEvent || BK.loading) return;
    if (e.type === Blockly.Events.BLOCK_CHANGE && e.element === "field") refreshDependent(e.blockId, e.name);
    changed();
  });
  $("#bkRun").onclick = () => runProgram(); $("#bkStop").onclick = stopProgram;
  $("#bkProgram").onclick = (e) => programMenu(e.currentTarget);
  $("#bkAdvanced").onclick = () => { if (!S.connected) return toast("Connect a robot first", "The advanced tools (files, terminal, ROS) work on the robot itself.", { actions: [{ label: "Connect", run: goHome }] }); S.ui.advanced = true; post("/api/ui", { advanced: true }).catch(() => {}); goAdvanced(); };
  $("#bkChip").onclick = (e) => chipMenu(e.currentTarget);
  $$("#bkMode button").forEach((b) => b.onclick = () => setMode(b.dataset.mode, true));
  $$("#bkTabs button").forEach((b) => b.onclick = () => blocksTab(b.dataset.tab));
  $("#bkWords").oninput = () => { BK.wordsEdited = !!$("#bkWords").value.trim(); $("#bkToBlocks").disabled = !BK.wordsEdited; checkWords(); };
  $("#bkToBlocks").onclick = wordsToBlocks; $("#bkPython").onclick = showPython;
  initQuick();
  new ResizeObserver(() => { Blockly.svgResize(BK.ws); drawMap(); }).observe($(".bk-work"));
  blocksTab("live");
}
async function enterBlocks() {
  showScreen("blocks");
  if (!BK.ws) { initBlocks(); await openLast(); } else Blockly.svgResize(BK.ws);
  await syncRunning();
  setMode(BK.running ? BK.runMode : S.connected && BK.wantMode !== "practice" ? "robot" : "practice"); updateBkChip();
}
/** After a reload or a lost message: is a program running? */
async function syncRunning() {
  if (!BK.ws) return;
  try { const r = await api("/api/blocks/programs"); if (r.running) BK.runMode = r.mode; if (r.running !== BK.running) setRunning(r.running); } catch (e) {}
}
document.addEventListener("studio:events", syncRunning);
window.addEventListener("pagehide", () => {      // don't lose the last change when the window closes
  if (!BK.saveTimer) return;
  clearTimeout(BK.saveTimer); BK.saveTimer = 0;
  const body = JSON.stringify({ name: BK.name, data: bkSave() });
  fetch("/api/blocks/program", { method: "POST", keepalive: body.length < 60000, headers: { "Content-Type": "application/json" }, body }).catch(() => {});
});
function goAdvanced() { showScreen("ide"); setTimeout(() => { fitAll(); terms.forEach((t) => t.closed && t.reconnect()); }, 30); }
async function leaveBlocks() { if (BK.running || BK.launching) await stopProgram(); if (BK.saveTimer) await saveProgram(); BK.inv = null; BK.wantMode = ""; }
async function goHome() { if (S.connected) return disconnect(); await leaveBlocks(); renderBoards(); showScreen("home"); }
function setMode(m, byUser) {
  if (byUser) BK.wantMode = m;       // someone who chose Practice stays in Practice, also after a reconnect
  if (m === "robot" && !S.connected) { if (byUser) toast("No robot connected", "Connect to your ODROID to run the program on the real robot.", { type: "warn", actions: [{ label: "Connect", run: goHome }] }); m = "practice"; }
  if (byUser && m !== BK.mode) stopProgram();      // also cancels a program that is just starting
  BK.mode = m;
  $$("#bkMode button").forEach((b) => { b.classList.toggle("on", b.dataset.mode === m); b.setAttribute("aria-pressed", b.dataset.mode === m); });
  renderLive();
}
function updateBkChip() { const c = $("#bkChip"); $(".dot", c).className = "dot " + (S.connected ? "on" : S.board ? "off" : ""); $("#bkChipText").textContent = S.connected ? S.board?.name || S.info.host : S.board ? "Reconnecting…" : "No robot"; }
function chipMenu(btn) {
  menuFor(btn, S.connected ? [{ label: "Devices", icon: "usb", action: () => blocksTab("devices") }, { label: "Robot settings…", icon: "gear", action: openSettings }, { label: "Check the setup", icon: "wrench", action: () => runBoardCheck({ popup: true, force: true }) }, "-", { label: "Disconnect", icon: "logout", action: () => disconnect() }]
    : [{ label: "Connect a robot…", icon: "plug", action: goHome }]);
}
function blocksTab(t) {
  BK.tab = t; $$("#bkTabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t)); $$(".bk-tab").forEach((x) => x.hidden = x.dataset.tab !== t);
  if (t === "words" && !BK.wordsEdited) refreshWords(); if (t === "devices") renderDevices(); if (t === "live") renderLive();
}

/* =====================================================================
   Programs: open, save, examples
   ===================================================================== */
async function openLast() {
  let list = []; try { list = (await api("/api/blocks/programs")).programs; } catch (e) { toastErr(e); }
  const last = store.get("bkLast", "");
  if (list.length) return openProgram(list.some((p) => p.name === last) ? last : list[0].name);
  loadProgram("My program", LangProgram(`when the program starts\n    drive forward 40 cm at 60 %\n    turn left 90 degrees\n    say "Hello!"`)); changed(); gallery(true);
}
const LangProgram = (text) => Lang.program(text, { smart: smartValue }).program;
function loadProgram(name, data, tidyUp = true) {
  BK.loading = true; BK.wordsEdited = false;
  try { BK.ws.clear(); Blockly.serialization.workspaces.load(data, BK.ws); if (tidyUp) layout(); }
  catch (e) { toast("This program could not be opened completely", e.message, { type: "error" }); }
  finally { setTimeout(() => { BK.loading = false; BK.ws.clearUndo(); refreshAll(); }, 30); }
  BK.name = name; $("#bkName").textContent = name; store.set("bkLast", name); BK.values.clear(); BK.hist.clear(); $("#bkLog").innerHTML = ""; hideError();
}
function layout() { let y = 24; for (const b of BK.ws.getTopBlocks(true)) { const p = b.getRelativeToSurfaceXY(); b.moveBy(28 - p.x, y - p.y); y += b.getHeightWidth().height + 40; } BK.ws.scroll(8, 8); }
async function openProgram(name) {
  if (BK.saveTimer) await saveProgram();
  if (BK.running || BK.launching) await stopProgram();
  try { loadProgram(name, await api("/api/blocks/program?" + qs({ name })), false); $("#bkSaved").textContent = ""; } catch (e) { toastErr(e, "Could not open it"); }
}
function changed() {
  clearTimeout(BK.saveTimer); $("#bkSaved").textContent = "saving…"; BK.saveTimer = setTimeout(saveProgram, 700); refreshAll();
}
async function saveProgram() {
  clearTimeout(BK.saveTimer); BK.saveTimer = 0;
  try { await post("/api/blocks/program", { name: BK.name, data: bkSave() }); $("#bkSaved").textContent = "saved"; } catch (e) { $("#bkSaved").textContent = ""; toastErr(e, "Could not save"); }
}
let refreshT = 0;
function refreshAll() { clearTimeout(refreshT); refreshT = setTimeout(() => { markLoose(); if (BK.tab === "words" && !BK.wordsEdited) refreshWords(); if (BK.tab === "live") renderControls(); }, 120); }
function refreshDependent(id, name) { const b = BK.ws.getBlockById(id); if (b?.type === "topic_val" && name === "T") { const o = smartOptions("field", b); if (!o.some((x) => x[1] === b.getFieldValue("F"))) b.setFieldValue(o[0][1], "F"); } if (b?.type === "sense" && name === "Q") b.setFieldValue("auto", "SRC"); }
function markLoose() {   // stacks that are not under a "when" block don't run: show that
  const tops = BK.ws.getTopBlocks(false), hats = tops.some((b) => DEF[b.type]?.hat);
  for (const b of tops) b.getSvgRoot().classList.toggle("bk-loose", !!DEF[b.type] && !DEF[b.type].hat && (hats || !!DEF[b.type].out));
}
async function freeName(base) { const have = new Set((await api("/api/blocks/programs")).programs.map((p) => p.name)); let n = base, i = 2; while (have.has(n)) n = `${base} ${i++}`; return n; }
async function programMenu(btn) {
  const { programs } = await api("/api/blocks/programs");
  menuFor(btn, [{ label: "New program…", icon: "plus", action: () => gallery(false) }, { label: "Rename…", icon: "edit", action: renameProgram }, { label: "Make a copy", icon: "copy", action: copyProgram },
    S.connected && { label: BK.inv?.autostart === BK.name ? "Don't start with the robot" : "Start by itself with the robot", icon: "power", action: toggleAutostart },
    S.connected && BK.inv?.autostart && BK.inv.autostart !== BK.name && { label: `Stop starting “${BK.inv.autostart}” with the robot`, icon: "power", action: autostartOff },
    { label: "Tidy up the blocks", icon: "broom", action: layout }, "-", { header: "My programs" },
    ...programs.map((p) => ({ label: p.name + (p.name === BK.inv?.autostart ? "  (starts with the robot)" : ""), icon: p.name === BK.name ? "check" : "puzzle", action: () => p.name !== BK.name && openProgram(p.name) })), "-",
    { label: "Delete this program…", icon: "trash", danger: true, action: deleteProgram }]);
}
async function renameProgram() {
  await saveProgram();
  await formModal({ title: "Rename program", icon: "edit", submitLabel: "Rename", fields: [{ key: "n", label: "Name", value: BK.name }], onSubmit: async (v) => { if (v.n === BK.name) return; await post("/api/blocks/op", { op: "rename", name: BK.name, to: v.n }); BK.name = v.n; $("#bkName").textContent = v.n; store.set("bkLast", v.n); } });
}
async function copyProgram() {
  try { await saveProgram(); const n = await freeName([...BK.name].slice(0, 50).join("") + " copy"); await post("/api/blocks/program", { name: n, data: bkSave() }); await openProgram(n); toast("Copied", `You are now working on “${n}”.`); }
  catch (e) { toastErr(e, "Could not copy it"); }
}
async function deleteProgram() {
  if (!(await confirmModal(`Delete “${BK.name}”?`, "A copy is kept in the folder “deleted” next to your programs.", { okLabel: "Delete", danger: true }))) return;
  clearTimeout(BK.saveTimer); BK.saveTimer = 0; await saveProgram(); if (S.connected && BK.inv?.autostart === BK.name) await autostartOff(); await post("/api/blocks/op", { op: "delete", name: BK.name }); await openLast();
}
async function autostartOff() {
  try { await post("/api/blocks/autostart", { on: false }); if (BK.inv) BK.inv.autostart = ""; toast("Switched off", "The robot waits for you again.", { type: "success" }); } catch (e) { toastErr(e, "That didn't work"); }
}
async function toggleAutostart() {
  const on = BK.inv?.autostart !== BK.name;
  try { const r = await post("/api/blocks/autostart", { name: BK.name, code: toPython(bkSave()), on }); if (BK.inv) BK.inv.autostart = r.name; toast(on ? "It starts by itself now" : "Switched off", on ? `“${BK.name}” runs whenever the robot is switched on, even without this computer. After changing it, choose this again.` : "The robot waits for you again.", { type: "success" }); }
  catch (e) { toastErr(e, "That didn't work"); }
}
async function gallery(first) {
  const body = document.createElement("div"); body.className = "bk-gallery";
  body.innerHTML = `<button data-ex=""><i class="gx">＋</i><b>Empty program</b><span>Start from nothing.</span></button>` + BLOCK_EXAMPLES.map((e) => `<button data-ex="${e.id}"><i class="gx">${e.icon}</i><b>${esc(e.title)}</b><span>${esc(e.about)}</span></button>`).join("");
  const done = modal({ icon: "puzzle", title: first ? "What should your robot do?" : "New program", subtitle: "Pick one and press Run. You can change everything.", wide: true, body, actions: [{ label: first ? "Skip" : "Cancel", value: null }], onOpen: (ctl) => $$("button", body).forEach((b) => b.onclick = () => ctl.close(b.dataset.ex)) });
  const id = await done; if (id === null) return;
  if (BK.saveTimer) await saveProgram(); if (BK.running || BK.launching) await stopProgram();
  const e = BLOCK_EXAMPLES.find((x) => x.id === id);
  loadProgram(await freeName(e ? e.title : "My program"), LangProgram(e ? e.text : "when the program starts")); setTimeout(saveProgram, 80);
}

/* =====================================================================
   Running
   ===================================================================== */
const NEED_WORDS = { camera: ["a camera", (i) => i.cameras.length], lidar: ["a laser scanner (LiDAR)", (i) => i.lidars.length], analog: ["an analog input", (i) => i.analog.length], display: ["a small display", (i) => i.displays.length],
  serial: ["an Arduino or other USB device that sends values", (i) => i.serial.some((s) => ["values", "serial"].includes(s.kind))], ros: ["ROS 2", (i) => i.ros], pins: ["the pin header", (i) => i.pins.length] };
const NEED_PKG = { camera: "python3-opencv", display: "python3-pil", speech: "espeak-ng" };
async function runProgram(program = null) {
  hideError(); hideMenu();
  let p = program || bkSave(); const name = BK.name, stops = BK.stops;
  if (!(p.blocks?.blocks || []).length) return toast("Nothing to run yet", "Drag a block in from the left, or type what the robot should do.", { type: "warn" });
  if (BK.mode === "robot") {
    if (!BK.inv) {
      const turn = (stops || 0) + 1; if (BK.starting === turn) return;      // a Run after Stop counts again
      BK.starting = turn; $("#bkRun").disabled = true; $("#bkStop").disabled = false; $("#bkRun span").textContent = "Looking…";
      try { await loadInventory(); } finally { BK.starting = false; $("#bkRun").disabled = false; $("#bkStop").disabled = !BK.running; $("#bkRun span").textContent = "Run"; }
      if (BK.mode !== "robot" || BK.name !== name || BK.stops !== stops) return;     // connection lost, Stop pressed, or another mode or program meanwhile
      if (!program) p = bkSave();          // the blocks may have been edited meanwhile
    }
    const { needs } = programNeeds(p), inv = BK.inv, own = new Set((p.blocks.blocks || []).length ? BK.ws.getAllBlocks(false).map((b) => b.type) : []);
    if (inv) {
      const pkgs = [...needs].map((n) => NEED_PKG[n]).filter((x) => x && inv.missing.includes(x));
      if (pkgs.length) { const v = await modal({ icon: "download", title: "Two minutes of setup first", body: `<p>These blocks need a free helper on the robot: <b>${esc(pkgs.join(", "))}</b>. Install it now?</p>`, actions: [{ label: "Cancel", value: null }, { label: "Install", primary: true, icon: "download", value: 1 }] }); if (v) installHelpers(pkgs, true); return; }
      const lack = [...needs].filter((n) => (NEED_WORDS[n] ? !NEED_WORDS[n][1](inv) : n.startsWith("q:") && !BOARD_Q.includes(n.slice(2)) && !inv.sources[n.slice(2)]?.length)).map((n) => (NEED_WORDS[n] ? NEED_WORDS[n][0] : `a sensor for ${qInfo(n.slice(2))[0]}`));
      if (needs.has("wheels") && !inv.ros && !own.has("motor_pins")) lack.push("wheels: add the block “my robot's motors…” (or install ROS 2 for a ROS robot)");
      if (lack.length) {
        const v = await modal({ icon: "warn", title: "Something isn't connected", body: `<p>Your program uses:</p><ul>${lack.map((x) => `<li>${esc(x)}</li>`).join("")}</ul><p class="muted">Plug it in and press “Look again”, or try the program in Practice, where it is pretended.</p>`,
          actions: [{ label: "Run anyway", value: "go", left: true }, { label: "Look again", value: "scan" }, { label: "Try in Practice", primary: true, value: "practice" }] });
        if (v === "scan") { await loadInventory(true); return runProgram(program); }
        if (v === "practice") { BK.wantMode = "practice"; setMode("practice"); } else if (v !== "go") return;
      }
    }
  }
  $("#bkLog").innerHTML = ""; BK.values.clear(); BK.hist.clear(); BK.trail = []; BK.robot = null; $("#bkCam").hidden = true; blocksTab("live");
  $("#bkRun").disabled = true; $("#bkStop").disabled = false;      // Stop works while it is still starting
  BK.launching = (BK.launching || 0) + 1;
  try { await post("/api/blocks/run", { name: BK.name, mode: BK.mode, code: toPython(p) }); }
  catch (e) { toastErr(e, "Could not start"); $("#bkRun").disabled = false; }
  finally { if (!--BK.launching) $("#bkStop").disabled = !BK.running; }
}
async function stopProgram() { BK.stops = (BK.stops || 0) + 1; try { await post("/api/blocks/stop"); } catch (e) { toastErr(e); } }
function tryBlock(block) {
  const j = Blockly.serialization.blocks.save(block, { addNextBlocks: false }); delete j.x; delete j.y;
  const d = DEF[block.type], start = (b) => ({ blocks: { languageVersion: 0, blocks: [{ type: "when_start", id: block.id, inputs: { DO: { block: b } } }] } });
  if (d.hat) return j.inputs?.DO ? runProgram(start(j.inputs.DO.block)) : null;
  runProgram(d.out ? start({ type: "for_time", id: "t", inputs: { N: { shadow: { type: "num", fields: { NUM: 20 } } }, DO: { block: { type: "show", id: block.id, inputs: { X: { block: j }, L: { shadow: { type: "txt", fields: { TEXT: "result" } } } } } } } }) : start(j));
}
function setRunning(on) {
  BK.running = on; $("#bkRun").disabled = false; $("#bkStop").disabled = !on && !BK.launching; $("#bkRun span").textContent = on ? "Restart" : "Run"; $("#blocks").classList.toggle("is-running", on);
  if (!on) { glow([]); BK.robotMoving = false; } renderLive();
}
function glow(ids) { const want = new Set(ids); for (const id of BK.active) if (!want.has(id)) BK.ws.getBlockById(id)?.getSvgRoot().classList.remove("bk-now"); for (const id of want) BK.ws.getBlockById(id)?.getSvgRoot().classList.add("bk-now"); BK.active = want; }
function hideError() { $("#bkError").hidden = true; $$("#bkDiv .bk-bad").forEach((x) => x.classList.remove("bk-bad")); }
function showError(msg, id, details) {
  const box = $("#bkError"), b = id && BK.ws.getBlockById(id); box.hidden = false;
  box.innerHTML = `${ic("alert")}<div><b>The program stopped</b><p></p><div class="row gap"></div></div>`; $("p", box).textContent = msg;
  const add = (l, fn) => { const x = document.createElement("button"); x.className = "btn sm"; x.textContent = l; x.onclick = fn; $(".row", box).appendChild(x); };
  if (b) { b.getSvgRoot().classList.add("bk-bad"); BK.ws.centerOnBlock(b.id); add("Show the block", () => { BK.ws.centerOnBlock(b.id); Blockly.common?.setSelected?.(b); }); }
  if (/Install helpers/.test(msg) && S.connected) add("Install helpers", () => installHelpers(BK.inv?.missing || [], false));
  if (BK.runMode === "robot") add("Try in Practice", () => { BK.wantMode = "practice"; setMode("practice"); runProgram(); });
  if (details) add("Details", () => modal({ icon: "info", title: "Technical details", wide: true, body: `<pre class="bk-pre">${esc(details)}</pre>` }));
  if (BK.tab !== "live") blocksTab("live");
}
const speakers = { say(t) { try { speechSynthesis.speak(new SpeechSynthesisUtterance(t)); } catch (e) {} },
  beep(f, s) { try { const c = (speakers.c ||= new AudioContext()), o = c.createOscillator(), g = c.createGain(); o.frequency.value = f; g.gain.value = 0.08; o.connect(g).connect(c.destination); o.start(); o.stop(c.currentTime + Math.min(s, 5)); } catch (e) {} } };
onEvent("blk", (m) => {
  if (!BK.ws) return;
  ({
    run() { BK.runMode = m.mode; BK.failed = false; setRunning(true); }, active() { glow(m.blocks); }, world() { BK.world = m; drawMap(); }, notify() { toast(m.text, "", { timeout: 8000 }); logLine(m.text, "msg"); },
    robot() { BK.robot = m; const t = BK.trail, l = t[t.length - 1]; if (!l || Math.hypot(l[0] - m.x, l[1] - m.y) > 3) { t.push([m.x, m.y]); if (t.length > 600) t.shift(); } drawMap(); },
    live() { for (const [k, [v, u]] of Object.entries(m.values)) { BK.values.set(k, { v, u }); if (typeof v === "number") { const h = BK.hist.get(k) || []; h.push([Date.now(), v]); if (h.length > 90) h.shift(); BK.hist.set(k, h); } } renderValues(); },
    log() { logLine(m.text, m.level); }, camera() { const c = $("#bkCam"); c.hidden = false; c.src = "data:image/jpeg;base64," + m.jpg; }, speak() { speakers.say(m.text); }, beep() { speakers.beep(m.freq, m.seconds); },
    error() { BK.failed = true; showError(m.message, m.block); }, stopped() { if (m.finished) logLine("The program is finished.", "end"); },
    ended() { setRunning(false); if (m.stderr && !BK.failed && m.code) showError("Something unexpected happened. The details may help to find out why.", null, m.stderr); },
  })[m.t]?.();
});

/* =====================================================================
   Live panel
   ===================================================================== */
function renderLive() {
  if (!BK.ws) return;
  const sim = BK.mode === "practice"; $("#bkMap").hidden = !sim; if (sim) drawMap();
  $("#bkIdle").hidden = BK.running || BK.values.size > 0 || !!$("#bkLog").children.length;
  $("#bkIdle").innerHTML = sim ? `<b>This is your practice robot.</b>Press Run and watch it follow your blocks. Sensors, camera and pins are pretended.` : `<b>Ready to run on ${esc(S.board?.name || "the robot")}.</b>Put the robot on the floor with free space around it. Stop, or closing this window, stops the wheels.`;
  renderControls(); renderValues();
}
let controlsKey = "";
function renderControls() {
  const sim = BK.mode === "practice", n = programNeeds(bkSave()), fakes = sim ? [...n.needs].filter((x) => x.startsWith("q:") && !["distance", "heading", "turn_rate", "color", ...BOARD_Q].includes(x.slice(2))).map((x) => x.slice(2)) : [];
  const flags = sim && n.needs.has("camera") ? [["motion", "something moves"], ["faces", "a face is visible"]].filter(([k]) => BK.ws.getAllBlocks(false).some((b) => b.type === (k === "motion" ? "cam_move" : "cam_faces"))) : [];
  const key = JSON.stringify([BK.running, sim, n.buttons, n.sliders, n.pins, fakes, flags, n.needs.has("pad")]); if (key === controlsKey) return; controlsKey = key;
  const box = $("#bkControls"); box.innerHTML = ""; const off = !BK.running;
  const group = (t) => { const d = document.createElement("div"); d.className = "bk-group"; d.innerHTML = `<div class="h-sub">${t}</div>`; box.appendChild(d); return d; };
  const hold = (b, fn) => { b.onpointerdown = (e) => { b.setPointerCapture(e.pointerId); b.classList.add("held"); fn(true); }; b.onpointerup = b.onpointercancel = () => { b.classList.remove("held"); fn(false); }; b.onkeydown = (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) fn(true); }; b.onkeyup = (e) => { if (e.key === " " || e.key === "Enter") fn(false); }; };
  const slider = (parent, name, min, max, val, unit, fn) => { const l = document.createElement("label"); l.className = "bk-slide"; l.innerHTML = `<span></span><input type="range" min="${min}" max="${max}" step="any" value="${val}"><b></b>`; $("span", l).textContent = name; const i = $("input", l), o = $("b", l); i.disabled = off; const show = () => o.textContent = Math.round(i.value) + (unit ? " " + unit : ""); show(); i.oninput = () => { show(); fn(+i.value); }; parent.appendChild(l); };
  if (n.buttons.length || n.sliders.length || n.needs.has("pad")) {
    const g = group("Your controls"), row = document.createElement("div"); row.className = "bk-btns"; g.appendChild(row);
    for (const name of n.buttons) { const b = document.createElement("button"); b.className = "btn"; b.textContent = name; b.disabled = off; hold(b, (on) => bkSend({ button: name, on })); row.appendChild(b); }
    n.sliders.forEach((name) => slider(g, name, 0, 100, 50, "", (value) => bkSend({ slider: name, value })));
    if (n.needs.has("pad")) { g.insertAdjacentHTML("beforeend", `<div class="bk-pad"><div class="bk-stick" tabindex="0" role="application" aria-label="Joystick, also works with the arrow keys"><i></i></div><div class="bk-btns">${["A", "B", "X", "Y"].map((x) => `<button class="btn" data-pad="${x}" ${off ? "disabled" : ""}>${x}</button>`).join("")}</div></div>`); stick($(".bk-stick", g)); $$("[data-pad]", g).forEach((b) => hold(b, (on) => bkSend({ pad: b.dataset.pad, on }))); }
  }
  if (fakes.length || n.pins.length && sim || flags.length) {
    const g = group("Pretend sensors");
    const R = { temperature: [-10, 60, 24], humidity: [0, 100, 45], light: [0, 1000, 300], tilt_fb: [-90, 90, 0], tilt_lr: [-90, 90, 0], shake: [0, 200, 0], pressure: [950, 1050, 1013], voltage: [0, 14, 11.8], current: [0, 2000, 450], battery: [0, 100, 80] };
    for (const q of fakes) if (R[q]) slider(g, qInfo(q)[0], ...R[q], qInfo(q)[2], (value) => bkSend({ fake: q, value }));
    for (const [k, name] of [...n.pins.map((p) => ["pin " + p, "pin " + p]), ...flags]) { const l = document.createElement("label"); l.className = "check"; l.innerHTML = `<input type="checkbox" ${off ? "disabled" : ""}><span></span>`; $("span", l).textContent = name; $("input", l).onchange = (e) => bkSend({ fake: k, value: e.target.checked ? 1 : 0 }); g.appendChild(l); }
  }
}
function stick(el) {
  const knob = $("i", el), send = (x, y) => { knob.style.transform = `translate(${x * 34}px,${-y * 34}px)`; bkSend({ axis: "left stick ↔", value: Math.round(x * 100) }); bkSend({ axis: "left stick ↕", value: Math.round(y * 100) }); }; let last = 0;
  const at = (e) => { const r = el.getBoundingClientRect(); let x = (e.clientX - r.left - r.width / 2) / 40, y = -(e.clientY - r.top - r.height / 2) / 40; const d = Math.hypot(x, y); if (d > 1) { x /= d; y /= d; } return [x, y]; };
  el.onpointerdown = (e) => { if (!BK.running) return; el.setPointerCapture(e.pointerId); send(...at(e)); };
  el.onpointermove = (e) => { if (!el.hasPointerCapture(e.pointerId) || Date.now() - last < 60) return; last = Date.now(); send(...at(e)); };
  el.onpointerup = el.onpointercancel = () => send(0, 0);
  const keys = new Set(), K = { ArrowUp: [0, 1], ArrowDown: [0, -1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] }, go = () => { let x = 0, y = 0; keys.forEach((k) => { x += K[k][0]; y += K[k][1]; }); send(x, y); };
  el.onkeydown = (e) => { if (K[e.key] && !keys.has(e.key)) { e.preventDefault(); keys.add(e.key); go(); } }; el.onkeyup = (e) => { if (keys.delete(e.key)) go(); }; el.onblur = () => { if (keys.size) { keys.clear(); go(); } };
}
function spark(h) {
  const w = 120, H = 30, v = h.map((x) => x[1]), lo = Math.min(...v), hi = Math.max(...v), t0 = h[0][0], dt = h[h.length - 1][0] - t0 || 1, y = (x) => (hi === lo ? H / 2 : H - 3 - ((x - lo) / (hi - lo)) * (H - 6));
  return `<svg class="spark" viewBox="0 0 ${w} ${H}" preserveAspectRatio="none" role="img" aria-label="from ${text2(lo)} to ${text2(hi)}"><title>lowest ${text2(lo)}, highest ${text2(hi)}</title><polyline points="${h.map((p) => `${(((p[0] - t0) / dt) * w).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ")}"/></svg>`;
}
const text2 = (x) => (typeof x === "number" ? String(Math.round(x * 100) / 100) : x === true ? "yes" : x === false ? "no" : x == null ? "no reading" : String(x));
let valuesT = 0;
function renderValues() {
  if (valuesT) return;
  valuesT = setTimeout(() => { valuesT = 0;
    const box = $("#bkValues"); if (!BK.values.size) { box.innerHTML = ""; return; }
    for (const el of [...box.children]) if (!BK.values.has(el.dataset.k)) el.remove();
    for (const [k, { v, u }] of BK.values) {
      let el = [...box.children].find((x) => x.dataset.k === k);
      if (!el) { el = document.createElement("div"); el.className = "bk-val"; el.dataset.k = k; el.innerHTML = "<span></span><b></b><em></em>"; $("span", el).textContent = k; box.appendChild(el); }
      $("b", el).textContent = text2(v); if (!["var", "list", "show", "pin", "sent"].includes(u) && typeof v === "number") $("b", el).insertAdjacentHTML("beforeend", `<small> ${esc(u)}</small>`);
      const h = BK.hist.get(k); $("em", el).innerHTML = h && h.length > 2 ? spark(h) : "";
    }
    $("#bkIdle").hidden = true;
  }, 120);
}
function logLine(t, level = "say") {
  const box = $("#bkLog"), d = document.createElement("div"); d.className = "l-" + level; d.textContent = t; box.appendChild(d); while (box.children.length > 200) box.firstChild.remove(); box.scrollTop = box.scrollHeight; $("#bkIdle").hidden = true;
}
const BALL = { red: "#f2555a", green: "#3fb950", blue: "#4c8dff", yellow: "#f2cc3c", orange: "#f28c28" };
const DEFAULT_WORLD = { w: 400, h: 300, r: 11, boxes: [[130, 45, 42, 38], [270, 150, 40, 70], [90, 200, 60, 35]], balls: { red: [345, 60], green: [40, 270], blue: [215, 255], yellow: [200, 30], orange: [330, 265] } };
let mapT = 0;
function drawMap() { if (!mapT) mapT = requestAnimationFrame(() => { mapT = 0; paintMap(); }); }
function paintMap() {
  const c = $("#bkMap"); if (c.hidden || !c.clientWidth) return;
  const W = BK.world || DEFAULT_WORLD, r = BK.robot || { x: 60, y: 135, th: 0 }, k = devicePixelRatio || 1, w = c.clientWidth, h = w * W.h / W.w; c.style.height = h + "px"; if (c.width !== Math.round(w * k)) { c.width = Math.round(w * k); c.height = Math.round(h * k); }
  const g = c.getContext("2d"), s = (w * k) / W.w; g.setTransform(s, 0, 0, s, 0, 0); g.fillStyle = "#141a26"; g.fillRect(0, 0, W.w, W.h);
  g.strokeStyle = "#1e2636"; g.lineWidth = 0.8; for (let x = 50; x < W.w; x += 50) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, W.h); g.stroke(); } for (let y = 50; y < W.h; y += 50) { g.beginPath(); g.moveTo(0, y); g.lineTo(W.w, y); g.stroke(); }
  g.fillStyle = "#39445c"; for (const [x, y, bw, bh] of W.boxes) { g.beginPath(); g.roundRect(x, y, bw, bh, 5); g.fill(); }
  for (const [n, [x, y]] of Object.entries(W.balls)) { g.fillStyle = BALL[n]; g.beginPath(); g.arc(x, y, 7, 0, 7); g.fill(); }
  if (BK.trail.length > 1) { g.strokeStyle = "rgba(34,211,238,.45)"; g.lineWidth = 2; g.lineJoin = "round"; g.beginPath(); BK.trail.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); g.stroke(); }
  if (r.d) { g.strokeStyle = "rgba(255,255,255,.28)"; g.setLineDash([3, 4]); g.lineWidth = 1; g.beginPath(); g.moveTo(r.x, r.y); g.lineTo(r.x + Math.cos(r.th) * (r.d + W.r), r.y - Math.sin(r.th) * (r.d + W.r)); g.stroke(); g.setLineDash([]); }
  g.save(); g.translate(r.x, r.y); g.rotate(-r.th); g.fillStyle = "#0b0e14"; g.fillRect(-7, -W.r - 1, 14, 4); g.fillRect(-7, W.r - 3, 14, 4); g.fillStyle = "#22d3ee"; g.beginPath(); g.arc(0, 0, W.r - 1, 0, 7); g.fill(); g.fillStyle = "#06222a"; g.beginPath(); g.moveTo(8, 0); g.lineTo(0, 5); g.lineTo(0, -5); g.fill(); g.restore();
}

/* =====================================================================
   Devices: what is connected, and blocks for it
   ===================================================================== */
let invBusy = null;
async function loadInventory(announce = false) {
  if (!S.connected) return null; if (invBusy) return invBusy;
  invBusy = (async () => {
    const before = BK.inv ? new Set(connectedQuantities()) : null; renderDevices();
    try {
      BK.inv = await api("/api/blocks/inventory");
      const fresh = before ? connectedQuantities().filter((q) => !before.has(q) && !BOARD_Q.includes(q)) : [];
      if (fresh.length) toast(`New: ${fresh.map((q) => qInfo(q)[0]).join(", ")}`, `Found ${BK.inv.sources[fresh[0]][0].label}. Its blocks are under “My robot”.`, { type: "success", actions: [{ label: "Show the blocks", run: showMyRobot }] });
      else if (announce) toast("Looked again", connectedQuantities().length ? `Connected: ${connectedQuantities().map((q) => qInfo(q)[0]).join(", ")}.` : "No new sensors. Check the wires and that the sensor has power.", { type: "success" });
      if (BK.ws) { BK.ws.refreshToolboxSelection(); BK.ws.getAllBlocks(false).forEach((b) => { for (const f of b.getFields()) if (SmartField && f instanceof SmartField) f.forceRerender(); }); }
    } catch (e) { if (S.connected) toastErr(e, "Could not look at the robot's devices"); }
    finally { invBusy = null; renderDevices(); }
    return BK.inv;
  })();
  return invBusy;
}
function showMyRobot() { const t = BK.ws.getToolbox(); t.setSelectedItem(t.getToolboxItems()[0]); }
document.addEventListener("studio:connected", () => { BK.inv = null; updateBkChip(); setTimeout(() => loadInventory(), 2600); });
onEvent("hardware", (m) => { if ((m.added?.length || m.removed?.length) && !(BK.running && BK.runMode === "robot")) setTimeout(() => loadInventory(), 800); if (BK.tab === "devices") renderDevices(); });
onEvent("status", () => { if (BK.ws) { updateBkChip(); if (!S.connected && BK.mode === "robot") { BK.inv = null; setMode("practice"); } } });
document.addEventListener("studio:exit", (e) => { if (["blocks_deps", "install_ros"].includes(e.detail.kind) && e.detail.code === 0) loadInventory(); });
async function installHelpers(packages, thenRun) {
  const j = await startJob({ kind: "blocks_deps", packages }); if (!j) return;
  const r = await waitForJob(j.id); if (r.code === 0) { await loadInventory(); toast("Helpers installed", "", { type: "success", actions: thenRun ? [{ label: "Run the program", run: () => runProgram() }] : undefined }); }
}
function renderDevices() {
  const box = $("#bkDevices"); if (!box || BK.tab !== "devices") return;
  if (!S.connected) { box.innerHTML = `<div class="bk-idle"><b>No robot connected</b>Connect your ODROID and this list fills itself: sensors, cameras, pins, controllers and microcontrollers.<br><button class="btn primary sm" id="bdConnect" style="margin-top:12px">Connect a robot</button></div>`; $("#bdConnect").onclick = goHome; return; }
  const inv = BK.inv; let h = "";
  const bad = (S.check?.checks || []).filter((c) => ["fail", "warn"].includes(c.status) && (c.fix || c.id === "ros"));
  if (bad.length) h += `<div class="bk-dev warn">${ic("wrench")}<div><b>The robot needs ${bad.length === 1 ? "one small fix" : bad.length + " small fixes"}</b><span>${esc(bad.map((c) => c.title).join(", "))}</span></div><button class="btn sm primary" data-a="fix">Fix</button></div>`;
  if (inv?.missing?.length) h += `<div class="bk-dev">${ic("download")}<div><b>Helpers for camera, voice and displays</b><span>${esc(inv.missing.join(", "))}</span></div><button class="btn sm" data-a="helpers">Install</button></div>`;
  h += `<div class="row" style="margin:12px 2px 6px"><div class="h-sub grow" style="margin:0">Connected</div><button class="btn sm" data-a="again" ${invBusy ? "disabled" : ""}>${invBusy ? '<span class="spinner"></span>Looking…' : "Look again"}</button></div>`;
  if (inv) {
    const by = new Map(); for (const q of connectedQuantities()) for (const s of inv.sources[q]) { if (!by.has(s.label)) by.set(s.label, []); by.get(s.label).push([q, s.id]); }
    for (const [name, qs_] of by) h += `<div class="bk-dev">${ic("activity")}<div><b>${esc(name)}</b><span class="chips">${qs_.map(([q, id]) => `<button class="chip-b" data-q="${q}" data-id="${esc(id)}" title="Add this block">+ ${esc(qInfo(q)[0])}</button>`).join("")}</span></div></div>`;
    const simple = (list, icon, blocks) => list.forEach((x) => { h += `<div class="bk-dev">${ic(icon)}<div><b>${esc(x.label)}</b><span class="chips">${blocks.map(([id, t]) => `<button class="chip-b" data-b="${id}">+ ${esc(t)}</button>`).join("")}</span></div></div>`; });
    simple(inv.cameras, "camera", [["cam_sees", "sees a colour"], ["cam_faces", "faces"], ["follow_color", "follow"]]); simple(inv.lidars, "radar", [["lidar", "distance"], ["explore", "avoid things"]]);
    simple(inv.pads, "gamepad", [["pad_drive", "drive"], ["when_pad", "button"]]); simple(inv.displays, "list", [["display", "write"]]); if (inv.servos.length) simple([{ label: "Servo board (16 servos)" }], "cpu", [["servo", "move servo"]]);
    for (const s of inv.serial.filter((x) => !["lidar", "gps", "microros"].includes(x.kind))) h += `<div class="bk-dev">${ic("usb")}<div><b>${esc(s.label)}</b>${s.kind === "values" ? `<span class="chips">${s.names.map((n) => `<button class="chip-b" data-sv="${esc(n)}" data-p="${esc(s.path)}">+ ${esc(n)}</button>`).join("")}</span>` : `<span>${s.kind === "busy" ? "Used by another program right now." : "Quiet. Let it print lines like temp:21.5 and they become blocks."}</span>`}</div></div>`;
    for (const b of inv.boards || []) h += `<div class="bk-dev">${ic("cpu")}<div><b>${esc(b.label)}</b><span>${b.microros ? `Part of ROS${b.microros.node ? ` as “${esc(b.microros.node)}”` : ""}. Its values are under “My robot”.` : b.group === "mcu" ? "Can become part of the robot with micro-ROS." : "Can send its sensor values as blocks."}</span></div>${b.microros ? "" : `<button class="btn sm" data-mcu="${esc(b.key)}">Set up</button>`}</div>`;
    if (![...by].length && !inv.cameras.length && !inv.serial.length) h += `<div class="bk-idle" style="padding:14px">No sensors found. Plug in a USB device, or connect an I2C sensor to pins 1 (3.3V), 3 (data), 5 (clock) and 6 (GND), then press “Look again”.</div>`;
    if (inv.pins.length || /N2/i.test(inv.model)) h += `<div class="h-sub" style="margin-top:16px">Pins (click one to use it)</div><div class="bk-pins">${Array.from({ length: 40 }, (_, i) => { const n = i + 1, p = inv.pins.find((x) => x.n === n), w = HEADER[n]; return `<button ${p && !p.used ? `data-pin="${n}"` : "disabled"} class="${w ? "pw" : p ? (p.used || p.note ? "sp" : "io") : ""}" title="${esc(w ? `Pin ${n}: ${w}` : p ? `Pin ${n}${p.note ? ": " + p.note : ""}${p.used ? " (in use)" : ""}` : `Pin ${n}`)}"><b>${n}</b>${w ? `<small>${w}</small>` : ""}</button>`; }).join("")}</div>`;
  }
  box.innerHTML = h;
  const on = (sel, fn) => $$(sel, box).forEach((b) => b.onclick = () => fn(b));
  on("[data-a=fix]", () => runBoardCheck({ popup: true, force: true })); on("[data-a=helpers]", () => installHelpers(inv.missing, false)); on("[data-a=again]", () => scanHardware().then(() => loadInventory(true)));
  on("[data-q]", (b) => addNode(newBlock("sense", { Q: b.dataset.q, SRC: b.dataset.id }))); on("[data-b]", (b) => addNode(newBlock(b.dataset.b))); on("[data-sv]", (b) => addNode(newBlock("serial", { V: b.dataset.sv, P: b.dataset.p })));
  on("[data-mcu]", (b) => { const d = S.hw?.devices.find((x) => x.key === b.dataset.mcu); if (d) d.info.group === "mcu" ? microRosWizard(d) : bridgeWizard(d); });
  on("[data-pin]", (b) => menuFor(b, [["Turn it on or off", "pin_set"], ["Blink it", "pin_blink"], ["Dim it", "pin_dim"], ["Servo", "servo"], ["Buzzer", "buzzer"], ["Button is pressed", "pin_button"], ["When the button is pressed", "when_pinbutton"]].map(([l, id]) => ({ label: l, icon: "puzzle", action: () => addNode(newBlock(id, { P: b.dataset.pin })) }))));
}

/* =====================================================================
   Type what the robot should do
   ===================================================================== */
/** Put a block where it makes sense: under the selected block, else at the end of the start stack. */
function addNode(json) {
  const d = DEF[json.type], ws = BK.ws; Blockly.Events.setGroup(true);
  try {
    const m = ws.getMetricsManager().getViewMetrics(true), low = ws.getTopBlocks(false).length ? ws.getBlocksBoundingBox().bottom + 36 : 24, b = Blockly.serialization.blocks.append({ ...json, x: d.hat ? 28 : m.left + m.width / 3, y: d.hat ? low : m.top + m.height / 3 }, ws, { recordUndo: true });
    if (!d.hat && !d.out) {
      let sel = Blockly.getSelected(); sel = sel && sel.type && DEF[sel.type] && sel.workspace === ws && sel !== b ? sel : null; while (sel && DEF[sel.type].out) sel = sel.getParent();
      let c = null;
      const deepest = (con) => { while (con?.targetBlock()) { const t = con.targetBlock(); if (!t.nextConnection) return null; con = t.nextConnection; } return con; };
      if (sel && sel !== b) { const inp = sel.getInput("DO"); c = inp && (DEF[sel.type].hat || !inp.connection.targetBlock()) ? deepest(inp.connection) : sel.nextConnection; }
      if (!c) { let hat = ws.getTopBlocks(true).find((x) => x.type === "when_start"); if (!hat) hat = Blockly.serialization.blocks.append({ type: "when_start", x: 28, y: 24 + (ws.getTopBlocks(false).length > 1 ? ws.getBlocksBoundingBox().bottom : 0) }, ws, { recordUndo: true }); c = deepest(hat.getInput("DO").connection); }
      if (c) c.connect(b.previousConnection);
    }
    Blockly.common?.setSelected ? Blockly.common.setSelected(b) : b.select?.(); setTimeout(() => ws.centerOnBlock(b.id, true), 40); return b;
  } catch (e) { toastErr(e, "Could not add that block"); } finally { Blockly.Events.setGroup(false); }
}
function initQuick() {
  const inp = $("#bkSay"), box = $("#bkIdeas"); let ideas = [], sel = 0;
  const words = (n) => toWords({ blocks: { blocks: [n] } }).trim().replace(/\n\s*/g, "  ›  ");
  const show = () => {
    const q = inp.value.trim(); ideas = []; sel = 0;
    if (q) {
      const n = Lang.sentence(q, { vars: usedNames("var"), smart: smartValue }); if (n) ideas.push({ n, t: chainWords(n), hint: "Enter adds this" });
      const ex = BLOCK_EXAMPLES.find((e) => q.length > 3 && e.title.toLowerCase().includes(q.toLowerCase())); if (ex) ideas.push({ ex, t: ex.title, hint: "example program" });
      for (const d of Lang.search(q).slice(0, 6)) { const b = newBlock(d.id); const t = d.out ? toWords({ blocks: { blocks: [{ type: "say", inputs: { X: { block: b } } }] } }).trim().slice(4).replace(/^\(|\)$/g, "") : words(b); if (!ideas.some((x) => x.t === t)) ideas.push({ n: b, t, hint: CATS.find((c) => c[0] === d.cat)[1], c: CATS.find((c) => c[0] === d.cat)[2] }); }
    }
    box.hidden = !q; box.innerHTML = ideas.length ? "" : q ? `<div class="none">I don't know that yet. Try words like drive, turn, wait, if, distance, camera, pin…</div>` : "";
    ideas.forEach((x, i) => { const d = document.createElement("button"); d.className = i === sel ? "on" : ""; d.innerHTML = `<i style="background:${x.c || "var(--accent2)"}"></i><span></span><small></small>`; $("span", d).textContent = x.t; $("small", d).textContent = x.hint; d.onmousedown = (e) => { e.preventDefault(); take(x); }; box.appendChild(d); });
  };
  const chainWords = (n) => { const out = []; for (let b = n; b; b = b.next?.block) out.push(words({ ...b, next: undefined })); return out.join("  +  "); };
  const take = (x) => { if (x.ex) { loadExample(x.ex); } else addNode(x.n); inp.value = ""; show(); inp.focus(); };
  const loadExample = async (ex) => { if (BK.saveTimer) await saveProgram(); loadProgram(await freeName(ex.title), LangProgram(ex.text)); setTimeout(saveProgram, 80); };
  inp.oninput = show; inp.onfocus = show; inp.onblur = () => { box.hidden = true; };
  inp.onkeydown = (e) => { if (e.key === "Enter" && ideas[sel]) { e.preventDefault(); take(ideas[sel]); } else if (e.key === "Escape") { inp.value = ""; show(); } else if (["ArrowDown", "ArrowUp"].includes(e.key) && ideas.length) { e.preventDefault(); sel = (sel + (e.key === "ArrowDown" ? 1 : ideas.length - 1)) % ideas.length; [...box.children].forEach((c, i) => c.classList.toggle("on", i === sel)); } };
}

/* ---------- the program in words ---------- */
function refreshWords() { BK.wordsEdited = false; $("#bkToBlocks").disabled = true; $("#bkWordErrors").innerHTML = ""; $("#bkWords").value = toWords(bkSave()); }
function checkWords() {
  const r = Lang.program($("#bkWords").value, { vars: usedNames("var"), smart: smartValue });
  $("#bkWordErrors").innerHTML = r.errors.slice(0, 4).map((e) => `<div class="bk-werr">Line ${e.line}: I don't understand “${esc(e.text)}”.${e.ideas.length ? ` Did you mean: ${e.ideas.map((i) => `<code>${esc(i)}</code>`).join(" or ")}` : ""}</div>`).join(""); return r;
}
function wordsToBlocks() {
  const r = checkWords(); if (r.errors.length) return toast("Some lines are not clear yet", "See the notes under the text.", { type: "warn" });
  const old = bkSave();
  Blockly.Events.setGroup(true); try { Blockly.serialization.workspaces.load(r.program, BK.ws, { recordUndo: true }); layout(); } catch (e) { Blockly.serialization.workspaces.load(old, BK.ws); return toastErr(e, "Could not turn it into blocks"); } finally { Blockly.Events.setGroup(false); } changed(); refreshWords(); toast("Turned into blocks", "", { type: "success", timeout: 1800 });
}
function showPython() { modal({ icon: "fileCode", title: "The Python behind your blocks", subtitle: "For the curious. The blocks write this for you.", wide: true, body: `<pre class="bk-pre">${esc(toPython(bkSave()).replace(/^ *at\(.*\)\n/gm, ""))}</pre>`, actions: [{ label: "Close", primary: true, value: 1 }] }); }

/* ---------- background tasks (installing, building) while on the blocks screen ---------- */
const taskText = {};
onEvent("start", (m) => { if (blocksActive()) showTask(m.job, "starting…"); });
onEvent("out", (m) => { if (!blocksActive()) return; const j = S.jobs.get(m.job); if (!j) return; const l = stripAnsi(new TextDecoder().decode(unb64(m.data))).split("\n").map((x) => x.trim()).filter(Boolean).pop(); if (l) { taskText[j.id] = l; showTask(j, l); } });
document.addEventListener("studio:exit", (e) => { const j = e.detail, b = $("#bkTask"); if (b.dataset.id !== String(j.id)) return; if (j.code === 0) setTimeout(() => { if (b.dataset.id === String(j.id)) b.hidden = true; }, 2500); showTask(j, j.code === 0 ? "Done" : "It didn't work: " + (S.hintsByJob.get(j.id)?.[0]?.text || taskText[j.id] || `code ${j.code}`), true); });
function showTask(j, line, ended) {
  const b = $("#bkTask"); b.hidden = false; b.dataset.id = j.id; b.innerHTML = `${ended ? ic(j.code === 0 ? "checkCircle" : "alert", "ic", `color:var(--${j.code === 0 ? "good" : "bad"})`) : '<span class="spinner"></span>'}<div><b></b><span></span></div><button class="btn sm ghost" data-a="d">Details</button><button class="icon-btn sm" data-a="x" title="Hide">${icon("x")}</button>`;
  $("b", b).textContent = j.title; $("div span", b).textContent = line; $("[data-a=x]", b).onclick = () => b.hidden = true; $("[data-a=d]", b).onclick = () => { selectJob(j.id); goAdvanced(); showPanel("output"); };
}

window.addEventListener("keydown", (e) => { if (!blocksActive() || $(".modal-back")) return; if (e.key === "F5") { e.preventDefault(); e.shiftKey ? stopProgram() : runProgram(); } }, true);
$("#btnPractice").onclick = () => enterBlocks();
