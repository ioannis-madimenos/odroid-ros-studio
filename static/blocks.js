/* ODROID Studio - the blocks screen: editor, live panel, devices, words.
   Uses helpers from app.js and hardware.js, the block table (blocks_defs.js) and the language (blocks_lang.js). */
"use strict";

const BK = { ws: null, name: "", mode: "practice", running: false, runMode: "", inv: null, loading: false, saveTimer: 0, tab: "live", hist: new Map(), values: new Map(),
  world: null, robot: null, trail: [], active: new Set(), wordsEdited: false, pulse: null, seen: new Set(), meta: {}, readOnly: false, notes: [] };
const blocksActive = () => !$("#blocks").hidden;
const bkSend = (m) => { if (BK.running) post("/api/blocks/send", m).catch(() => {}); };
const APP = () => S.cfg?.version || "3.1.0";
const bkSave = () => ({ ...Blockly.serialization.workspaces.save(BK.ws), studio: { ...BK.meta, format: 1, app: APP() } });
const robotOf = () => (BK.mode === "robot" || S.connected ? BK.inv?.robot || null : null);
/** How close "drive forward" may get to an obstacle before the robot brakes by itself (0 = off). */
const brakeFor = (mode = BK.mode) => (mode === "robot" ? BK.inv?.robot?.brake_cm ?? 15 : missionActive() ? 0 : 15);
const pythonOf = (p, mode = BK.mode) => toPython(p, { brake: brakeFor(mode) });
const langOpts = () => ({ vars: usedNames("var"), funcs: usedNames("func"), smart: smartValue, parts: { ...Object.fromEntries(Object.entries(pinNotes(robotOf())).map(([n, t]) => [t.toLowerCase(), +n])), ...partNames(robotOf()) } });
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
  if (src === "pin") { const pins = (inv.pins || []).filter((p) => !p.used); const parts = pinNotes(robotOf()); return (pins.length ? pins : N2_PINS.map((n) => ({ n, note: "" }))).map((p) => ({ ...p, note: parts[p.n] || p.note })).map((p) => [p.note ? `${p.n} (${p.note})` : String(p.n), String(p.n)]); }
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
const MOTOR_PINS = new Set(["motor_pins"]);
/** Default pins that are already used for something else are replaced by a free one. */
function freshPins(id, fields) {
  if (MOTOR_PINS.has(id) || !BK.ws) return fields;
  const pins = Object.entries(DEF[id].args).filter(([k, a]) => a.src === "pin" && !(k in fields)); if (!pins.length) return fields;
  const taken = new Set(Object.keys(pinNotes(robotOf())).map(Number)); for (const r of pinRolesOf(bkSave())) if (DEF[r.block?.type || BK.ws.getBlockById(r.block)?.type]?.id !== id) taken.add(+r.pin);
  const out = { ...fields };
  for (const [k, a] of pins) if (taken.has(+a.d)) { const f = freePins(BK.inv, taken)[0]; if (f) { out[k] = String(f); taken.add(f); } }
  return out;
}
function newBlock(id, fields = {}, inputs = {}) {
  fields = freshPins(id, fields);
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
let toolCats = null;
/** Show only some block groups (missions); null shows all. */
function setToolboxCats(cats) { const k = JSON.stringify(cats); if (k === JSON.stringify(toolCats) || !BK.ws) return; toolCats = cats; BK.ws.getToolbox()?.clearSelection?.(); BK.ws.updateToolbox(toolbox()); }
function toolbox() {
  const cat = ([id, name, color, icon]) => ({ kind: "category", name: `${icon}  ${name}`, colour: color, custom: "BK_" + id });
  return { kind: "categoryToolbox", contents: [...(toolCats && !toolCats.includes("robot") ? [] : [{ kind: "category", name: "★  My robot", colour: "#22d3ee", custom: "BK_robot" }]), ...CATS.filter((c) => !toolCats || toolCats.includes(c[0])).map(cat)] };
}
function connectedQuantities() { return Object.keys(BK.inv?.sources || {}).filter((q) => QUANTITIES.some((x) => x[1] === q)); }
function flyouts() {
  const reg = (n, fn) => BK.ws.registerToolboxCategoryCallback("BK_" + n, fn);
  for (const [id] of CATS) reg(id, () => DEFS.filter((d) => d.cat === id).map((d) => item(d.id)));      // built when opened: default pins depend on what is used by then
  reg("robot", () => {
    const inv = BK.inv, out = [];
    if (!inv) return [label(S.connected ? "Looking at what is connected…" : "Connect a robot and its sensors appear here."), label("Until then, Practice pretends you have everything:"), ...["explore", "drive_for", "turn"].map((x) => item(x)), item("sense"), item("cam_sees")];
    for (const q of connectedQuantities()) { out.push(label(`${qInfo(q)[0]}: ${inv.sources[q][0].label}`), ...(q === "color" ? [item("color_is")] : [item("sense", { Q: q }), item("when_sensor", { Q: q })])); }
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
    undoButtons();
    if (e.isUiEvent || BK.loading) return;
    if (e.type === Blockly.Events.BLOCK_CHANGE && e.element === "field") refreshDependent(e.blockId, e.name);
    changed();
  });
  $("#bkRun").onclick = () => runProgram(); $("#bkStop").onclick = stopProgram; $("#bkCheck").onclick = toggleCheck;
  $("#bkUndo").onclick = () => BK.ws.undo(false); $("#bkRedo").onclick = () => BK.ws.undo(true);
  $("#bkProgram").onclick = (e) => programMenu(e.currentTarget);
  $("#bkAdvanced").onclick = () => { if (!S.connected) return toast("Connect a robot first", "The advanced tools (files, terminal, ROS) work on the robot itself.", { actions: [{ label: "Connect", run: goHome }] }); S.ui.advanced = true; post("/api/ui", { advanced: true }).catch(() => {}); goAdvanced(); };
  $("#bkChip").onclick = (e) => chipMenu(e.currentTarget);
  $$("#bkMode button").forEach((b) => b.onclick = () => setMode(b.dataset.mode, true));
  $$("#bkTabs button").forEach((b) => b.onclick = () => blocksTab(b.dataset.tab));
  $("#bkWords").oninput = () => { BK.wordsEdited = !!$("#bkWords").value.trim(); $("#bkToBlocks").disabled = !BK.wordsEdited; checkWords(); };
  $("#bkToBlocks").onclick = wordsToBlocks; $("#bkPython").onclick = showPython;
  initQuick(); initWorld(); initProgramFiles();
  new ResizeObserver(() => { Blockly.svgResize(BK.ws); drawMap(); }).observe($(".bk-work"));
  blocksTab("live");
}
function undoButtons() { $("#bkUndo").disabled = !BK.ws.getUndoStack().length; $("#bkRedo").disabled = !BK.ws.getRedoStack().length; }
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
  if (!BK.saveTimer || BK.readOnly) return;
  clearTimeout(BK.saveTimer); BK.saveTimer = 0;
  const body = JSON.stringify({ name: BK.name, data: bkSave(), reason: BK.reason || undefined });
  fetch("/api/blocks/program", { method: "POST", keepalive: body.length < 60000, headers: { "Content-Type": "application/json" }, body }).catch(() => {});
});
function goAdvanced() { showScreen("ide"); setTimeout(() => { fitAll(); terms.forEach((t) => t.closed && t.reconnect()); }, 30); }
async function leaveBlocks() { if (BK.running || BK.launching) await stopProgram(); if (BK.saveTimer) await saveProgram(); BK.inv = null; BK.wantMode = ""; }
async function goHome() { if (S.connected) return disconnect(); await leaveBlocks(); renderBoards(); showScreen("home"); }
function setMode(m, byUser) {
  if (byUser) BK.wantMode = m;       // someone who chose Practice stays in Practice, also after a reconnect
  if (m === "robot" && !S.connected) { if (byUser) toast("No robot connected", "Connect to your ODROID to run the program on the real robot.", { type: "warn", actions: [{ label: "Connect", run: goHome }] }); m = "practice"; }
  if (byUser && m !== BK.mode) stopProgram();      // also cancels a program that is just starting
  BK.mode = m; refreshAll(); missionShow();
  $$("#bkMode button").forEach((b) => { b.classList.toggle("on", b.dataset.mode === m); b.setAttribute("aria-pressed", b.dataset.mode === m); });
  renderLive();
}
function updateBkChip() { const c = $("#bkChip"); $(".dot", c).className = "dot " + (S.connected ? "on" : S.board ? "off" : ""); $("#bkChipText").textContent = S.connected ? S.board?.name || S.info.host : S.board ? "Reconnecting…" : "No robot"; }
function chipMenu(btn) {
  menuFor(btn, S.connected ? [{ label: "Devices", icon: "usb", action: () => blocksTab("devices") }, { label: "Set up my robot…", icon: "wrench", action: () => robotWizard() }, { label: "ROS settings…", icon: "gear", action: openSettings }, { label: "Check the setup", icon: "doctor", action: () => runBoardCheck({ popup: true, force: true }) }, "-", { label: "Keys and version…", icon: "info", action: showAbout }, { label: "Disconnect", icon: "logout", action: () => disconnect() }]
    : [{ label: "Connect a robot…", icon: "plug", action: goHome }, { label: "Keys and version…", icon: "info", action: showAbout }]);
}
function showAbout() {
  const k = (a, b) => `<tr><td><kbd>${a}</kbd></td><td>${b}</td></tr>`;
  modal({ icon: "info", title: `ODROID ROS Studio ${APP()}`, subtitle: "What is new: github.com/ioannis-madimenos/odroid-ros-studio/releases", body: `<table class="bk-keys">${k("F5", "Run")}${k("Shift F5", "Stop")}${k("Space", "Stop, while the real robot is running")}${k("Ctrl Z", "Undo")}${k("Ctrl Shift Z", "Do it again")}${k("Ctrl K", "Tell the robot what to do")}${k("Ctrl C / Ctrl V", "Copy and paste blocks")}${k("Delete", "Remove the selected block")}</table>` });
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
  if (list.length) {
    await openProgram(list.some((p) => p.name === last) ? last : list[0].name); if (BK.name) return;
    loadProgram(await freeName("My program"), LangProgram("when the program starts")); return changed();      // damaged: never leave the user without a program that can be saved
  }
  loadProgram("My program", LangProgram(`when the program starts\n    drive forward 40 cm at 60 %\n    turn left 90 degrees\n    say "Hello!"`)); changed(); if (!BK.noGallery) gallery(true);
}
const LangProgram = (text) => Lang.program(text, { smart: smartValue }).program;
function loadProgram(name, data, tidyUp = true) {
  BK.loading = true; BK.wordsEdited = false; clearTimeout(BK.saveTimer); BK.saveTimer = 0; BK.reason = "";
  const { studio, ...tree } = splitKnown(data).program; let broken = null;
  try { BK.ws.clear(); Blockly.serialization.workspaces.load(tree, BK.ws); if (tidyUp) layout(); }
  catch (e) { broken = e; }
  BK.readOnly = !!broken; BK.meta = { ...(studio || {}) };      // a program that did not open completely is never saved over
  finishLoad(name);
  if (broken) showError(`“${name}” could not be opened completely. Your file is safe: nothing is saved while it looks like this.`, null, broken.message, { title: "This program is damaged", copy: true });
}
function finishLoad(name) {
  setTimeout(() => { BK.loading = false; BK.ws.clearUndo(); undoButtons(); refreshAll(); checkAutostartCopy().catch(() => {}); }, 30);
  BK.unsaved = false; BK.name = name; $("#bkName").textContent = name; if (!BK.readOnly) store.set("bkLast", name); BK.values.clear(); BK.hist.clear(); BK.ending = BK.hitBlock = null; $("#bkLog").innerHTML = ""; $("#bkSaved").textContent = ""; hideError(); hideCheck();
  resetWorld(); missionLoaded(); controlsKey = ""; renderLive();
}
function layout() { let y = 24; for (const b of BK.ws.getTopBlocks(true)) { const p = b.getRelativeToSurfaceXY(); b.moveBy(28 - p.x, y - p.y); y += b.getHeightWidth().height + 40; } BK.ws.scroll(8, 8); }
async function openProgram(name) {
  if (!(await mayLeave())) return;
  if (BK.running || BK.launching) await stopProgram();
  try {
    const data = await api("/api/blocks/program?" + qs({ name })), { unknown, reset } = splitKnown(data);
    if (!unknown.length && !reset?.length) return loadProgram(name, data, false);
    const copy = await freeName([...name].slice(0, 50).join("") + " (copy)"); loadProgram(copy, data, false); await saveProgram();
    toast("Made with a newer version", `This program uses ${unknown.length ? (unknown.length === 1 ? "a block" : unknown.length + " blocks") : "a choice in a block"} this version doesn't know. I opened a copy without ${unknown.length > 1 ? "them" : "it"}. Your original is untouched.`, { type: "warn", timeout: 12000 });
  } catch (e) {
    if (e.data?.last_good) return toast("This program file is damaged", "An earlier version is still fine.", { type: "error", timeout: 0, actions: [{ label: "Open the last good version", run: async () => { try { const d = await api("/api/blocks/version?" + qs({ name, id: e.data.last_good })); await settleProgram(); loadProgram(await freeName([...name].slice(0, 50).join("") + " (repaired)"), d, false); await saveProgram(); } catch (x) { toastErr(x); } } }] });
    toastErr(e, "Could not open it");
  }
}
function changed(reason) {
  if (BK.readOnly) return;
  if (reason) BK.reason = reason;
  clearTimeout(BK.saveTimer); $("#bkSaved").textContent = "saving…"; BK.saveTimer = setTimeout(saveProgram, 700); refreshAll();
}
async function saveProgram(reason) {
  clearTimeout(BK.saveTimer); BK.saveTimer = 0; if (BK.readOnly) return;
  reason = reason || BK.reason || undefined; BK.reason = ""; const name = BK.name;
  try { await post("/api/blocks/program", { name, data: bkSave(), reason }); $("#bkSaved").textContent = "saved"; if (BK.name === name) BK.unsaved = false; } catch (e) { $("#bkSaved").textContent = ""; if (BK.name === name) BK.unsaved = true; toastErr(e, "Could not save"); }
}
/** Before another program comes on the screen. false: the last changes could not be saved, and the user wants to keep them. */
async function mayLeave() {
  if (BK.saveTimer || BK.unsaved) await saveProgram();
  if (BK.unsaved && !(await confirmModal("This program could not be saved", "If you go on, your last changes are lost.", { okLabel: "Go on", danger: true }))) return false;
  BK.unsaved = false; return true;
}
let refreshT = 0;
function refreshAll() { clearTimeout(refreshT); refreshT = setTimeout(() => { markLoose(); refreshCheck(); if (BK.tab === "words" && !BK.wordsEdited) refreshWords(); if (BK.tab === "live") renderControls(); }, 120); }
function refreshDependent(id, name) { const b = BK.ws.getBlockById(id); if (b?.type === "topic_val" && name === "T") { const o = smartOptions("field", b); if (!o.some((x) => x[1] === b.getFieldValue("F"))) b.setFieldValue(o[0][1], "F"); } if (b?.type === "sense" && name === "Q") b.setFieldValue("auto", "SRC"); }
function markLoose() {   // stacks that are not under a "when" block don't run: show that
  const tops = BK.ws.getTopBlocks(false), hats = tops.some((b) => DEF[b.type]?.hat);
  for (const b of tops) b.getSvgRoot().classList.toggle("bk-loose", !!DEF[b.type] && !DEF[b.type].hat && (hats || !!DEF[b.type].out));
}
async function freeName(base) { const have = new Set((await api("/api/blocks/programs")).programs.map((p) => p.name)); let n = base, i = 2; while (have.has(n)) n = `${base} ${i++}`; return n; }
async function programMenu(btn) {
  const { programs } = await api("/api/blocks/programs");
  menuFor(btn, [{ label: "New program…", icon: "plus", action: () => gallery(false) }, { label: "Missions…", icon: "school", action: missionsDialog }, "-", { label: "Rename…", icon: "edit", action: renameProgram }, { label: "Make a copy", icon: "copy", action: copyProgram },
    S.connected && { label: BK.inv?.autostart === BK.name ? "Don't start with the robot" : "Start by itself with the robot", icon: "power", action: toggleAutostart },
    S.connected && BK.inv?.autostart && BK.inv.autostart !== BK.name && { label: `Stop starting “${BK.inv.autostart}” with the robot`, icon: "power", action: autostartOff },
    S.connected && BK.inv?.autostart && { label: "What it said when it started by itself…", icon: "list", action: autostartLog },
    { label: "Tidy up the blocks", icon: "broom", action: layout }, "-", ...programMenuItems(), "-", { header: "My programs" },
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
  if (!(await confirmModal(`Delete “${BK.name}”?`, "You can get it back: program menu, Deleted programs.", { okLabel: "Delete", danger: true }))) return;
  if (BK.running || BK.launching) await stopProgram();
  clearTimeout(BK.saveTimer); BK.saveTimer = 0; await saveProgram(); if (S.connected && BK.inv?.autostart === BK.name) await autostartOff(); await post("/api/blocks/op", { op: "delete", name: BK.name }); BK.name = ""; BK.unsaved = false; await openLast();
}
async function autostartOff() {
  try { await post("/api/blocks/autostart", { on: false }); if (BK.inv) BK.inv.autostart = ""; toast("Switched off", "The robot waits for you again.", { type: "success" }); } catch (e) { toastErr(e, "That didn't work"); }
}
async function toggleAutostart() {
  const on = BK.inv?.autostart !== BK.name;
  try { const r = await post("/api/blocks/autostart", { name: BK.name, code: pythonOf(bkSave(), "robot"), on }); if (BK.inv) { BK.inv.autostart = r.name; BK.inv.autostart_hash = r.hash || ""; } toast(on ? "It starts by itself now" : "Switched off", on ? `“${BK.name}” runs whenever the robot is switched on, even without this computer.` : "The robot waits for you again.", { type: "success" }); }
  catch (e) { toastErr(e, "That didn't work"); }
}
async function autostartLog() {
  try { const r = await api("/api/blocks/autostart_log"); modal({ icon: "list", title: "The program that starts by itself", subtitle: "The last lines it wrote.", wide: true, body: `<pre class="bk-pre">${esc(r.text || "It has not run by itself yet.")}</pre>` }); } catch (e) { toastErr(e); }
}
/** The robot runs its own copy at power-on: say so when it is older than the open program. */
async function checkAutostartCopy() {
  const inv = BK.inv; if (!S.connected || !inv?.autostart_hash || inv.autostart !== BK.name || BK.readOnly) return;
  const name = BK.name, code = pythonOf(bkSave(), "robot");
  if ((await codeHash(code)) === inv.autostart_hash || BK.toldOld === inv.autostart_hash) return; BK.toldOld = inv.autostart_hash;      // once for every copy on the robot
  toast("The robot still has the older version", `“${name}” starts by itself as it was before your changes.`, { timeout: 15000, actions: [{ label: "Send the new one", run: async () => { if (BK.inv?.autostart !== name) return; try { const r = await post("/api/blocks/autostart", { name, code: BK.name === name ? pythonOf(bkSave(), "robot") : code, on: true }); if (BK.inv) BK.inv.autostart_hash = r.hash || ""; toast("The robot has the new version now", "", { type: "success" }); } catch (e) { toastErr(e); } } }] });
}
async function gallery(first) {
  const body = document.createElement("div"); body.className = "bk-gallery";
  body.innerHTML = `<button data-ex="__missions" class="wide"><i class="gx">★</i><b>Missions</b><span>Eight small challenges that check themselves. The best way to start.</span></button><button data-ex=""><i class="gx">＋</i><b>Empty program</b><span>Start from nothing.</span></button>` + BLOCK_EXAMPLES.map((e) => `<button data-ex="${e.id}"><i class="gx">${e.icon}</i><b>${esc(e.title)}</b><span>${esc(e.about)}</span></button>`).join("");
  const done = modal({ icon: "puzzle", title: first ? "What should your robot do?" : "New program", subtitle: "Pick one and press Run. You can change everything.", wide: true, body, actions: [{ label: first ? "Skip" : "Cancel", value: null }], onOpen: (ctl) => $$("button", body).forEach((b) => b.onclick = () => ctl.close(b.dataset.ex)) });
  const id = await done; if (id === null) return; if (id === "__missions") return missionsDialog();
  if (!(await mayLeave())) return; if (BK.running || BK.launching) await stopProgram();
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
    const { needs } = programNeeds(p), inv = BK.inv;
    if (inv) {
      const pkgs = [...needs].map((n) => NEED_PKG[n]).filter((x) => x && inv.missing.includes(x));
      if (pkgs.length) { const v = await modal({ icon: "download", title: "Two minutes of setup first", body: `<p>These blocks need a free helper on the robot: <b>${esc(pkgs.join(", "))}</b>. Install it now?</p>`, actions: [{ label: "Cancel", value: null }, { label: "Install", primary: true, icon: "download", value: 1 }] }); if (v) installHelpers(pkgs, true); return; }
      const lack = [...needs].filter((n) => (NEED_WORDS[n] ? !NEED_WORDS[n][1](inv) : n.startsWith("q:") && !BOARD_Q.includes(n.slice(2)) && !inv.sources[n.slice(2)]?.length)).map((n) => (NEED_WORDS[n] ? NEED_WORDS[n][0] : `a sensor for ${qInfo(n.slice(2))[0]}`));
      const noWheels = needs.has("wheels") && !hasWheels(p, inv); if (noWheels) lack.push("wheels: I don't know yet how your robot drives");
      if (lack.length) {
        const v = await modal({ icon: "warn", title: "Something isn't connected", body: `<p>Your program uses:</p><ul>${lack.map((x) => `<li>${esc(x)}</li>`).join("")}</ul><p class="muted">Plug it in and press “Look again”, or try the program in Practice, where it is pretended.</p>`,
          actions: [{ label: "Run anyway", value: "go", left: true }, noWheels ? { label: "Set up my robot", value: "setup" } : { label: "Look again", value: "scan" }, { label: "Try in Practice", primary: true, value: "practice" }] });
        if (v === "setup") return robotWizard();
        if (v === "scan") { await loadInventory(true); return runProgram(program); }
        if (v === "practice") { BK.wantMode = "practice"; setMode("practice"); } else if (v !== "go") return;
      }
    }
  }
  if (BK.mode === "robot" && !(await safeToDrive(p, program))) return;
  $("#bkLog").innerHTML = ""; BK.values.clear(); BK.hist.clear(); BK.hitBlock = null; BK.ending = null; BK.waitTold = false; BK.trail = []; BK.robot = null; $("#bkCam").hidden = true; blocksTab("live");
  $("#bkRun").disabled = true; $("#bkStop").disabled = false;      // Stop works while it is still starting
  BK.launching = (BK.launching || 0) + 1; BK.partial = !!program; BK.ran = p;      // "try only this" is no attempt at a mission
  try { await post("/api/blocks/run", { name: BK.name, mode: BK.mode, code: pythonOf(p), ...(BK.mode === "practice" ? { world: { ...currentWorld(), fakes: { ...(currentWorld().fakes || {}), ...(BK.meta.fakes || {}) } } } : {}) }); }
  catch (e) { toastErr(e, "Could not start"); $("#bkRun").disabled = false; }
  finally { if (!--BK.launching) $("#bkStop").disabled = !BK.running; }
}
/** Real wheels: ask once per robot, and never start with two things on one pin. */
async function safeToDrive(p, single) {
  const bad = single ? null : checkNow(p).find((n) => n.level === "danger");
  if (bad) {
    const v = await modal({ icon: "warn", title: "One thing before it runs", body: `<p>${esc(bad.text)}</p>`, actions: [{ label: "Cancel", value: null }, { label: "Run anyway", value: "go", left: true }, ...(bad.fix ? [{ label: bad.fix.label, primary: true, value: "fix" }] : [])] });
    if (v === "fix") { fixNote(bad); return false; } if (v !== "go") return false;
  }
  const key = S.board?.id || S.info?.host || "robot", seen = S.ui.seen || {};
  if (!programNeeds(p).needs.has("wheels") || seen["wheels:" + key]) return true;
  const v = await modal({ icon: "warn", title: "The wheels will turn", body: `<p>Lift the robot so the wheels are in the air, or give it free space on the floor.</p><p>The <b>Stop</b> button, <kbd>Shift F5</kbd> or the <kbd>space bar</kbd> stops it.</p>`, actions: [{ label: "Cancel", value: null }, { label: "Ready, run it", primary: true, value: 1 }] });
  if (!v) return false;
  S.ui.seen = { ...seen, ["wheels:" + key]: 1 }; post("/api/ui", { seen: S.ui.seen }).catch(() => {}); return true;
}
/** Runs a small program of the app itself (set-up wizard). */
async function runCode(code, { mode = "robot", name = "setup" } = {}) { BK.ending = null; await post("/api/blocks/run", { name, mode, code }); }
async function stopProgram() { BK.stops = (BK.stops || 0) + 1; try { await post("/api/blocks/stop"); } catch (e) { toastErr(e); } }
function tryBlock(block) {
  const j = Blockly.serialization.blocks.save(block, { addNextBlocks: false }); delete j.x; delete j.y;
  const d = DEF[block.type], motors = robotOf()?.drive && robotOf().drive.kind !== "none" ? [] : wheelBlocks(bkSave()).map(({ next, ...x }) => x),
    defs = (b) => (JSON.stringify(b).includes('"call"') ? (bkSave().blocks?.blocks || []).filter((x) => x.type === "def") : []),      // its own blocks belong to it
    start = (b) => ({ blocks: { languageVersion: 0, blocks: [{ type: "when_start", id: block.id, inputs: { DO: { block: ["motor_pins", "top_speed"].includes(b.type) ? b : motors.reduceRight((n, m) => ({ ...m, next: { block: n } }), b) } } }, ...defs(b)] } });
  if (d.hat) return j.inputs?.DO ? runProgram(start(j.inputs.DO.block)) : null;
  runProgram(d.out ? start({ type: "for_time", id: "t", inputs: { N: { shadow: { type: "num", fields: { NUM: 20 } } }, DO: { block: { type: "show", id: block.id, inputs: { X: { block: j }, L: { shadow: { type: "txt", fields: { TEXT: "result" } } } } } } } }) : start(j));
}
function setRunning(on) {
  BK.running = on; $("#bkRun").disabled = false; $("#bkStop").disabled = !on && !BK.launching; $("#bkRun span").textContent = on ? "Restart" : "Run"; $("#blocks").classList.toggle("is-running", on);
  if (!on) { glow([]); BK.robotMoving = false; clearTimeout(BK.waitT); refreshAll(); } else hideCheck(); renderLive();
}
function glow(ids) { const want = new Set(ids); for (const id of BK.active) if (!want.has(id)) BK.ws.getBlockById(id)?.getSvgRoot().classList.remove("bk-now"); for (const id of want) BK.ws.getBlockById(id)?.getSvgRoot().classList.add("bk-now"); BK.active = want; }
function hideError() { $("#bkError").hidden = true; $$("#bkDiv .bk-bad").forEach((x) => x.classList.remove("bk-bad")); }
function showError(msg, id, details, opts = {}) {
  const box = $("#bkError"), b = id && BK.ws.getBlockById(id); box.hidden = false;
  box.innerHTML = `${ic("alert")}<div><b>${esc(opts.title || "The program stopped")}</b><p></p><div class="row gap"></div></div>`; $("p", box).textContent = msg;
  const add = (l, fn) => { const x = document.createElement("button"); x.className = "btn sm"; x.textContent = l; x.onclick = fn; $(".row", box).appendChild(x); };
  if (b) { b.getSvgRoot().classList.add("bk-bad"); BK.ws.centerOnBlock(b.id); add("Show the block", () => { BK.ws.centerOnBlock(b.id); Blockly.common?.setSelected?.(b); }); }
  if (/Install helpers/.test(msg) && S.connected) add("Install helpers", () => installHelpers(BK.inv?.missing || [], false));
  if (opts.copy) add("Open as a copy", async () => { const n = await freeName([...BK.name].slice(0, 50).join("") + " (copy)"); BK.readOnly = false; finishLoad(n); await saveProgram(); });
  else if (BK.runMode === "robot") add("Try in Practice", () => { BK.wantMode = "practice"; setMode("practice"); runProgram(); });
  if (details) add("Details", () => modal({ icon: "info", title: "Technical details", wide: true, body: `<pre class="bk-pre">${esc(details)}</pre>` }));
  if (BK.tab !== "live") blocksTab("live");
}
const speakers = { say(t) { try { speechSynthesis.speak(new SpeechSynthesisUtterance(t)); } catch (e) {} },
  beep(f, s) { try { const c = (speakers.c ||= new AudioContext()), o = c.createOscillator(), g = c.createGain(); o.frequency.value = f; g.gain.value = 0.08; o.connect(g).connect(c.destination); o.start(); o.stop(c.currentTime + Math.min(s, 5)); } catch (e) {} } };
const ENDINGS = { stop: "Stopped by you.", closed: "Stopped, because the app was closed.", block: "Stopped by the block “stop the program”.", killed: "Stopped from outside.", link: "The connection was lost. The robot stopped its wheels by itself." };
function endLine(m) {
  const extra = [m.seconds != null && `${Math.round(m.seconds)} s`, m.cm >= 1 && `${Math.round(m.cm)} cm driven`].filter(Boolean).join(", ");
  const t = m.reason === "done" || (!m.reason && m.finished) ? "Finished: all steps are done" : (ENDINGS[m.reason] || "").replace(/\.$/, ""); return t && t + (extra ? ` (${extra}).` : ".");
}
/** A line in the log with buttons, for things the user can do something about. */
function logHint(text, buttons = []) {
  logLine(text, "warn"); const d = $("#bkLog").lastChild, r = document.createElement("div"); r.className = "row gap"; for (const [l, fn] of buttons) { const b = document.createElement("button"); b.className = "btn sm"; b.textContent = l; b.onclick = fn; r.appendChild(b); } if (buttons.length) d.appendChild(r);
}
function showBlock(id) { const b = BK.ws.getBlockById(id); if (b) { BK.ws.centerOnBlock(id); Blockly.common?.setSelected?.(b); } }
function afterRun() {
  const e = BK.ending, hit = BK.hitBlock; BK.ending = BK.hitBlock = null; if (missionActive() || !e) return;      // told once
  if (hit) logHint("The robot hit something while doing this block.", [["Show the block", () => showBlock(hit)]]);
  else if (e.reason === "done" && BK.runMode === "practice" && programNeeds(bkSave()).needs.has("wheels") && !(e.cm >= 2) && Math.abs((BK.robot?.th || 0) - (BK.startTh || 0)) < 0.09) {
    const n = checkNow().find((x) => x.rule === "brief"); if (n) logHint(n.text, [["Show the block", () => showBlock(n.block)], ...(n.fix ? [[n.fix.label, () => fixNote(n)]] : [])]);
  }
}
/** Nothing moves on for 8 s because a sensor is silent: say what it waits for. */
function watchWaiting(ids) {
  clearTimeout(BK.waitT); if (BK.waitTold) return; const id = ids.find((x) => ["wait_until", "until", "while"].includes(BK.ws.getBlockById(x)?.type)); if (!id) return;
  BK.waitT = setTimeout(() => { const v = [...BK.values].find(([, x]) => x.v == null); if (!BK.running || !v) return; BK.waitTold = true; logHint(`Still waiting: ${v[0]} has no reading.`, [["Show the block", () => showBlock(id)]]); }, 8000);
}
onEvent("blk", (m) => {
  if (!BK.ws) return;
  if (["world", "robot", "bump", "brake", "log"].includes(m.t)) worldEvent(m);
  missionEvent(m);
  ({
    run() { $("#bkLog").innerHTML = ""; BK.runMode = m.mode; BK.failed = false; BK.ending = null; BK.startTh = null; setRunning(true); }, active() { glow(m.blocks); watchWaiting(m.blocks); }, 
    bump() { BK.hitBlock = (m.blocks || [])[m.blocks.length - 1] || null; }, brake() { if (m.text) logLine(m.text, "warn"); }, notify() { toast(m.text, "", { timeout: 8000 }); logLine(m.text, "msg"); },
    robot() { BK.startTh ??= m.th; },
    live() { for (const [k, [v, u]] of Object.entries(m.values)) { BK.values.set(k, { v, u }); if (typeof v === "number") { const h = BK.hist.get(k) || []; h.push([Date.now(), v]); if (h.length > 90) h.shift(); BK.hist.set(k, h); } } renderValues(); },
    log() { logLine(m.text, m.level); }, camera() { const c = $("#bkCam"); c.hidden = false; c.src = "data:image/jpeg;base64," + m.jpg; }, speak() { speakers.say(m.text); }, beep() { speakers.beep(m.freq, m.seconds); },
    error() { BK.failed = true; showError(m.message, m.block); }, stopped() { BK.ending = m; const t = endLine(m); if (t && !(missionActive() && (MissionView.state?.won || MissionView.state?.failed))) logLine(t, "end"); },
    ended() { const ran = BK.ran; BK.ran = null; if (BK.runMode === "robot" && ran) setTimeout(() => rememberMotors(ran), 300); const lost = BK.running && !BK.ending && !BK.failed && BK.runMode === "robot" && !m.stderr; setRunning(false); if (lost) logLine(ENDINGS.link.replace("stopped", "stops"), "warn"); afterRun(); if (typeof WZ === "undefined" || !WZ) checkAutostartCopy().catch(() => {}); if (m.stderr && !BK.failed && m.code) showError("Something unexpected happened. The details may help to find out why.", null, m.stderr); },
  })[m.t]?.();
});

/* =====================================================================
   Live panel
   ===================================================================== */
function renderLive() {
  if (!BK.ws) return;
  const sim = BK.mode === "practice"; $("#bkMap").hidden = $("#bkRooms").hidden = !sim; if (sim) drawMap();
  $("#bkIdle").hidden = BK.running || BK.values.size > 0 || !!$("#bkLog").children.length;
  $("#bkIdle").innerHTML = sim ? `<b>This is your practice robot.</b>Press Run and watch it follow your blocks.${missionActive() ? "" : " You can drag the robot, the balls and the boxes."}` : `<b>Ready to run on ${esc(S.board?.name || "the robot")}.</b>Put the robot on the floor with free space around it. Stop, or closing this window, stops the wheels.`;
  renderControls(); renderValues();
}
/** A button that does something for as long as it is held. */
function holdButton(b, fn) {
  let on = false; const set = (x) => { if (on === x) return; on = x; b.classList.toggle("held", x); fn(x); };
  b.onpointerdown = (e) => { if (b.disabled) return; b.setPointerCapture(e.pointerId); set(true); }; b.onpointerup = b.onpointercancel = b.onlostpointercapture = b.onblur = () => set(false);
  b.onkeydown = (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat) set(true); } }; b.onkeyup = (e) => { if (e.key === " " || e.key === "Enter") set(false); };
}
/** Pretend values: kept with the program, so they are there from the first moment of the next run. */
function setFake(k, value) { const f = { ...(BK.meta.fakes || {}) }; if (value === null) delete f[k]; else f[k] = value; if (Object.keys(f).length) BK.meta.fakes = f; else delete BK.meta.fakes; bkSend({ fake: k, value }); changed(); }
let controlsKey = "";
function renderControls() {
  const sim = BK.mode === "practice", n = programNeeds(bkSave()), fakes = sim ? [...n.needs].filter((x) => x.startsWith("q:") && !["distance", "heading", "turn_rate", "color", ...BOARD_Q].includes(x.slice(2))).map((x) => x.slice(2)) : [];
  const flags = sim && n.needs.has("camera") ? [["motion", "something moves"], ["faces", "a face is visible"]].filter(([k]) => BK.ws.getAllBlocks(false).some((b) => b.type === (k === "motion" ? "cam_move" : "cam_faces"))) : [];
  const key = JSON.stringify([BK.name, BK.running, sim, n.buttons, n.sliders, n.pins, fakes, flags, n.needs.has("pad")]); if (key === controlsKey) return; controlsKey = key;
  const box = $("#bkControls"); box.innerHTML = ""; const off = !BK.running;
  const group = (t) => { const d = document.createElement("div"); d.className = "bk-group"; d.innerHTML = `<div class="h-sub">${t}</div>`; box.appendChild(d); return d; };
  const hold = (b, fn) => { holdButton(b, fn); b.addEventListener("pointerup", () => b.blur()); };      // after a click the space bar stops the robot again
  const slider = (parent, name, min, max, val, unit, fn, always) => { const l = document.createElement("label"); l.className = "bk-slide"; l.innerHTML = `<span></span><input type="range" min="${min}" max="${max}" step="any" value="${val}"><b></b>`; $("span", l).textContent = name; const i = $("input", l), o = $("b", l); i.disabled = off && !always; const show = () => o.textContent = Math.round(i.value) + (unit ? " " + unit : ""); show(); i.oninput = () => { show(); fn(+i.value); }; l.follow = (v) => { i.value = v; show(); }; parent.appendChild(l); return l; };
  if (n.buttons.length || n.sliders.length || n.needs.has("pad")) {
    const g = group("Your controls"), row = document.createElement("div"); row.className = "bk-btns"; g.appendChild(row);
    for (const name of n.buttons) { const b = document.createElement("button"); b.className = "btn"; b.textContent = name; b.disabled = off; hold(b, (on) => bkSend({ button: name, on })); row.appendChild(b); }
    n.sliders.forEach((name) => slider(g, name, 0, 100, 50, "", (value) => bkSend({ slider: name, value })));
    if (n.needs.has("pad")) { g.insertAdjacentHTML("beforeend", `<div class="bk-pad"><div class="bk-stick" tabindex="0" role="application" aria-label="Joystick, also works with the arrow keys"><i></i></div><div class="bk-btns">${["A", "B", "X", "Y"].map((x) => `<button class="btn" data-pad="${x}" ${off ? "disabled" : ""}>${x}</button>`).join("")}</div></div>`); stick($(".bk-stick", g)); $$("[data-pad]", g).forEach((b) => hold(b, (on) => bkSend({ pad: b.dataset.pad, on }))); }
  }
  if (fakes.length || n.pins.length && sim || flags.length) {
    const g = group("Pretend sensors");
    const R = { temperature: [-10, 60, 24], humidity: [0, 100, 45], light: [0, 1000, 300], tilt_fb: [-90, 90, 0], tilt_lr: [-90, 90, 0], shake: [0, 200, 0], pressure: [950, 1050, 1013], voltage: [0, 14, 11.8], current: [0, 2000, 450], battery: [0, 100, 80] };
    for (const q of fakes) if (R[q]) {
      const mine = BK.meta.fakes?.[q], l = slider(g, qInfo(q)[0], R[q][0], R[q][1], mine ?? R[q][2], qInfo(q)[2], (value) => { l.classList.remove("auto"); setFake(q, value); }, true);
      l.dataset.fake = q; l.classList.toggle("auto", mine == null); l.title = "Move it to pretend a value. Double click: it changes by itself again."; l.ondblclick = () => { l.classList.add("auto"); setFake(q, null); };
    }
    for (const [k, name] of [...n.pins.map((p) => ["pin " + p, "pin " + p]), ...flags]) { const l = document.createElement("label"); l.className = "check"; l.innerHTML = `<input type="checkbox" ${BK.meta.fakes?.[k] ? "checked" : ""}><span></span>`; $("span", l).textContent = name; $("input", l).onchange = (e) => setFake(k, e.target.checked ? 1 : 0); g.appendChild(l); }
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
    for (const l of $$("#bkControls .auto[data-fake]")) { const x = BK.values.get(qInfo(l.dataset.fake)[0])?.v; if (typeof x === "number") l.follow(x); }
    for (const [k, { v, u }] of BK.values) {
      let el = [...box.children].find((x) => x.dataset.k === k);
      if (!el) { el = document.createElement("div"); el.className = "bk-val"; el.dataset.k = k; el.innerHTML = "<span></span><b></b><em></em>"; $("span", el).textContent = k; box.appendChild(el); }
      $("b", el).textContent = text2(v); if (!["var", "list", "show", "pin", "sent"].includes(u) && typeof v === "number") $("b", el).insertAdjacentHTML("beforeend", `<small> ${esc(u)}</small>`);
      const h = BK.hist.get(k), pin = /^pin \d+$/.test(k), servo = /^servo /.test(k) && typeof v === "number"; el.classList.toggle("lit", pin && (v === "on" || v === true || v > 0));
      $("em", el).innerHTML = pin ? '<i class="led"></i>' : servo ? `<svg class="servo" viewBox="0 0 60 34" aria-hidden="true"><path d="M6 30a24 24 0 0 1 48 0"/><line x1="30" y1="30" x2="${(30 - 22 * Math.cos((v * Math.PI) / 180)).toFixed(1)}" y2="${(30 - 22 * Math.sin((v * Math.PI) / 180)).toFixed(1)}"/></svg>` : h && h.length > 2 ? spark(h) : "";
    }
    $("#bkIdle").hidden = true;
  }, 120);
}
function logLine(t, level = "say") {
  const box = $("#bkLog"), d = document.createElement("div"); d.className = "l-" + level; d.textContent = t; box.appendChild(d); while (box.children.length > 200) box.firstChild.remove(); box.scrollTop = box.scrollHeight; $("#bkIdle").hidden = true;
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
      BK.inv = await api("/api/blocks/inventory"); refreshAll(); checkAutostartCopy().catch(() => {}); offerSetup();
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
/** First time with this robot: offer to set it up, once. */
function offerSetup() {
  const key = "setup:" + (S.board?.id || S.info?.host || ""), seen = S.ui.seen || {}; if (BK.inv?.robot || seen[key] || !blocksActive()) return;
  S.ui.seen = { ...seen, [key]: 1 }; post("/api/ui", { seen: S.ui.seen }).catch(() => {});
  toast("Tell me about your robot once", "Then every program knows its wheels and sensors.", { timeout: 20000, actions: [{ label: "Set up my robot", run: () => robotWizard() }] });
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
    if (inv.pins.length || /N2/i.test(inv.model)) h += `<div class="h-sub" style="margin-top:16px">Pins (click one to use it)</div><div class="bk-pins">${Array.from({ length: 40 }, (_, i) => { const n = i + 1, p = inv.pins.find((x) => x.n === n), w = HEADER[n]; return `<button ${p && !p.used ? `data-pin="${n}"` : "disabled"} class="${w ? "pw" : p ? (p.used || pinNotes(inv.robot)[n] ? "mine" : p.note ? "sp" : "io") : ""}" title="${esc(w ? `Pin ${n}: ${w}` : p ? `Pin ${n}${pinNotes(inv.robot)[n] || p.note ? ": " + (pinNotes(inv.robot)[n] || p.note) : ""}${p.used ? " (in use)" : ""}` : `Pin ${n}`)}"><b>${n}</b>${w ? `<small>${w}</small>` : ""}</button>`; }).join("")}</div>`;
  }
  box.innerHTML = h; if (inv) box.prepend(robotCard());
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
    const q = inp.value.trim(); ideas = []; sel = -1; let head = "", make = "";
    if (q) {
      const u = Lang.understand(q, langOpts());
      if (u.node) { ideas.push({ n: u.node, t: chainWords(u.node), hint: u.sure ? "Enter adds this" : "" }); if (u.sure) sel = 0; head = [u.sure ? "" : u.readAs ? "I read this as" : "I'm not sure. Did you mean", u.note].filter(Boolean).join(". "); }
      else head = "I'm not sure. Did you mean";
      const ex = BLOCK_EXAMPLES.find((e) => q.length > 3 && e.title.toLowerCase().includes(q.toLowerCase())); if (ex) ideas.push({ ex, t: ex.title, hint: "example program" });
      for (const x of (u.ideas || []).slice(0, 6)) { const c = CATS.find((y) => y[0] === DEF[x.node.type]?.cat); if (!ideas.some((y) => y.t === x.words.trim().replace(/\n\s*/g, "  ›  "))) ideas.push({ n: x.node, t: x.words.trim().replace(/\n\s*/g, "  ›  "), hint: c?.[1] || "", c: c?.[2] }); }
      if (!u.node && /^[a-z][\w ]{1,20}$/i.test(q) && q.split(" ").length <= 3 && okName(q)) make = q;
    }
    box.hidden = !q; box.innerHTML = q && !ideas.length ? `<div class="none">I don't know that yet. Try words like drive, turn, wait, if, distance, camera, pin…</div>` : q && head ? `<div class="none">${esc(head)}${/[.?!]$/.test(head) ? "" : ":"}</div>` : "";
    if (make) ideas.push({ make, t: `Make a new block called “${make}”`, hint: "My blocks" });
    ideas.forEach((x, i) => { const d = document.createElement("button"); d.dataset.i = i; d.className = i === sel ? "on" : ""; d.innerHTML = `<i style="background:${x.c || "var(--accent2)"}"></i><span></span><small></small>`; $("span", d).textContent = x.t; $("small", d).textContent = x.hint; d.onmousedown = (e) => { e.preventDefault(); take(x); }; box.appendChild(d); });
  };
  const mark = () => $$("button", box).forEach((c) => c.classList.toggle("on", +c.dataset.i === sel));
  const chainWords = (n) => { const out = []; for (let b = n; b; b = b.next?.block) out.push(words({ ...b, next: undefined })); return out.join("  +  "); };
  const take = (x) => { if (x.ex) loadExample(x.ex); else if (x.make) { addNode({ type: "def", fields: { F: x.make } }); addNode(newBlock("call", { F: x.make })); } else addNode(x.n); inp.value = ""; show(); inp.focus(); };
  const loadExample = async (ex) => { if (!(await mayLeave())) return; if (BK.running || BK.launching) await stopProgram(); loadProgram(await freeName(ex.title), LangProgram(ex.text)); setTimeout(saveProgram, 80); };
  inp.oninput = show; inp.onfocus = show; inp.onblur = () => { box.hidden = true; };
  inp.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); if (ideas[sel]) take(ideas[sel]); else if (ideas.length) { sel = 0; mark(); box.classList.remove("nudge"); void box.offsetWidth; box.classList.add("nudge"); } } else if (e.key === "Escape") { inp.value = ""; show(); } else if (["ArrowDown", "ArrowUp"].includes(e.key) && ideas.length) { e.preventDefault(); sel = sel < 0 ? (e.key === "ArrowDown" ? 0 : ideas.length - 1) : (sel + (e.key === "ArrowDown" ? 1 : ideas.length - 1)) % ideas.length; mark(); } };
}

/* ---------- the program in words ---------- */
function refreshWords() { BK.wordsEdited = false; $("#bkToBlocks").disabled = true; $("#bkWordErrors").innerHTML = ""; $("#bkWords").value = toWords(bkSave()); }
function checkWords() {
  const r = Lang.program($("#bkWords").value, langOpts()), box = $("#bkWordErrors"); box.innerHTML = "";
  for (const e of r.errors.slice(0, 4)) {
    const d = document.createElement("div"); d.className = "bk-werr"; d.textContent = `Line ${e.line}: I don't understand “${e.text}”.${e.ideas.length ? " Did you mean:" : ""}`;
    for (const i of e.ideas) { const b = document.createElement("button"); b.className = "chip-b"; b.textContent = i.words.trim().replace(/\n\s*/g, "  ›  "); b.onclick = () => replaceLine(e.line, i.words); d.appendChild(b); }
    box.appendChild(d);
  }
  return r;
}
function replaceLine(no, words) { const t = $("#bkWords"), l = t.value.split("\n"), ind = l[no - 1].match(/^\s*/)[0]; l[no - 1] = words.split("\n").map((x) => ind + x).join("\n"); t.value = l.join("\n"); t.oninput(); }
/** Swap all blocks for another version of the program, as one step that Undo takes back. */
function replaceTree(program, reason, tidyUp) {
  const old = bkSave(), sx = BK.ws.scrollX, sy = BK.ws.scrollY; Blockly.Events.setGroup(true);
  try { Blockly.serialization.workspaces.load(program, BK.ws, { recordUndo: true }); if (tidyUp) layout(); else BK.ws.scroll(sx, sy); }
  catch (e) { Blockly.serialization.workspaces.load(old, BK.ws); toastErr(e, "Could not change the blocks"); return false; } finally { Blockly.Events.setGroup(false); }
  changed(reason); return true;
}

/* ---------- program check: usual mistakes, with one-click fixes ---------- */
const noteKey = (n) => `${n.rule}:${n.block || ""}`;
function checkNow(p = bkSave()) { try { return check(p, { inv: BK.mode === "robot" ? BK.inv : null, mode: BK.mode, world: currentWorld(), brake: brakeFor() }).filter((n) => n.level === "danger" || !(BK.meta.hush || []).includes(noteKey(n))); } catch (e) { console.error(e); return []; } }
function refreshCheck() {
  if (!BK.ws || BK.running || BK.ws.isDragging()) return;
  for (const n of BK.notes) BK.ws.getBlockById(n.block)?.setWarningText(null, "check");
  const empty = !BK.ws.getAllBlocks(false).length; BK.notes = empty ? [] : checkNow();
  const real = BK.notes.filter((n) => n.level !== "tip"), b = $("#bkCheck");
  for (const n of real) BK.ws.getBlockById(n.block)?.setWarningText(n.text, "check");
  b.className = "btn bk-check " + (real.length ? "warn" : BK.notes.length ? "tips" : "ok"); b.innerHTML = `${ic(real.length ? "warn" : BK.notes.length ? "bulb" : "checkCircle")}<span>${BK.notes.length ? `${BK.notes.length} ${BK.notes.length === 1 ? "tip" : "tips"}` : "Looks good"}</span>`; b.hidden = empty;
  if (!$("#bkNotes").hidden) renderNotes();
}
function toggleCheck() { const b = $("#bkNotes"); if (!b.hidden) return hideCheck(); b.hidden = false; renderNotes(); }
function hideCheck() { $("#bkNotes").hidden = true; }
function renderNotes() {
  const box = $("#bkNotes"); box.innerHTML = `<div class="row"><b class="grow">${BK.notes.length ? "I looked at your program" : "I looked at your program and found no mistakes."}</b><button class="icon-btn sm" title="Close">${icon("x")}</button></div>`; $(".icon-btn", box).onclick = hideCheck;
  for (const n of BK.notes) {
    const d = document.createElement("div"); d.className = "bk-note " + n.level; d.innerHTML = `${ic(n.level === "tip" ? "bulb" : "warn")}<div><p></p><div class="row gap"></div></div>`; $("p", d).textContent = n.text;
    const add = (l, fn, cls = "") => { const b = document.createElement("button"); b.className = "btn sm " + cls; b.textContent = l; b.onclick = fn; $(".row", d).appendChild(b); };
    if (n.fix) add(n.fix.label, () => fixNote(n), "primary"); if (n.block) add("Show", () => showBlock(n.block)); if (n.level !== "danger") add("Don't tell me this again", () => { BK.meta.hush = [...(BK.meta.hush || []), noteKey(n)]; changed(); }, "ghost"); box.appendChild(d);
  }
}
function fixNote(n) {
  if (!checkNow().some((x) => noteKey(x) === noteKey(n))) return toast("That is already done", "The program has changed since then.");      // a second click, or an old line in the log
  if (replaceTree(applyFix(bkSave(), n.fix.ops), "fix")) { hideError(); setTimeout(() => showBlock(n.block), 60); }
}

function wordsToBlocks() {
  const r = checkWords(); if (r.errors.length) return toast("Some lines are not clear yet", "See the notes under the text.", { type: "warn" });
  if (!replaceTree(r.program, "words", true)) return; refreshWords(); toast("Turned into blocks", (r.notes || []).join(" "), { type: "success", timeout: r.notes?.length ? 7000 : 1800 });
}
function showPython() { modal({ icon: "fileCode", title: "The Python behind your blocks", subtitle: "For the curious. The blocks write this for you.", wide: true, body: `<pre class="bk-pre">${esc(pythonOf(bkSave()).replace(/^ *at\(.*\)\n/gm, ""))}</pre>`, actions: [{ label: "Close", primary: true, value: 1 }] }); }

/* ---------- background tasks (installing, building) while on the blocks screen ---------- */
const taskText = {};
onEvent("start", (m) => { if (blocksActive()) showTask(m.job, "starting…"); });
onEvent("out", (m) => { if (!blocksActive()) return; const j = S.jobs.get(m.job); if (!j) return; const l = stripAnsi(new TextDecoder().decode(unb64(m.data))).split("\n").map((x) => x.trim()).filter(Boolean).pop(); if (l) { taskText[j.id] = l; showTask(j, l); } });
document.addEventListener("studio:exit", (e) => { const j = e.detail, b = $("#bkTask"); if (b.dataset.id !== String(j.id)) return; if (j.code === 0) setTimeout(() => { if (b.dataset.id === String(j.id)) b.hidden = true; }, 2500); showTask(j, j.code === 0 ? "Done" : "It didn't work: " + (S.hintsByJob.get(j.id)?.[0]?.text || taskText[j.id] || `code ${j.code}`), true); });
function showTask(j, line, ended) {
  const b = $("#bkTask"); b.hidden = false; b.dataset.id = j.id; b.innerHTML = `${ended ? ic(j.code === 0 ? "checkCircle" : "alert", "ic", `color:var(--${j.code === 0 ? "good" : "bad"})`) : '<span class="spinner"></span>'}<div><b></b><span></span></div><button class="btn sm ghost" data-a="d">Details</button><button class="icon-btn sm" data-a="x" title="Hide">${icon("x")}</button>`;
  $("b", b).textContent = j.title; $("div span", b).textContent = line; $("[data-a=x]", b).onclick = () => b.hidden = true; $("[data-a=d]", b).onclick = () => { selectJob(j.id); goAdvanced(); showPanel("output"); };
}

window.addEventListener("keydown", (e) => { if (!blocksActive() || $(".modal-back")) return; 
  if (e.key === "F5") { e.preventDefault(); e.shiftKey ? stopProgram() : runProgram(); }
  else if (e.key === "k" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopPropagation(); $("#bkSay").focus(); }
  else if (e.key === " " && BK.running && BK.runMode === "robot" && !e.target.closest?.("input:not([type=range], [type=checkbox]), textarea, select, [contenteditable], #bkControls button")) { e.preventDefault(); e.stopPropagation(); stopProgram(); } }, true);
$("#btnPractice").onclick = () => enterBlocks();
$("#btnMissions").onclick = () => missionsDialog();
