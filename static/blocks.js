/* ODROID Studio - the Program screen: blocks, the panel beside them, words.
   Uses helpers from app.js and hardware.js, the block table (blocks_defs.js) and the language (blocks_lang.js). */
"use strict";

const BK = { ws: null, name: "", mode: "robot", running: false, runMode: "", runName: "", inv: null, loading: false, saveTimer: 0, tab: "live", hist: new Map(), values: new Map(),
  world: null, robot: null, trail: [], active: new Set(), wordsEdited: false, wordsOld: false, pulse: null, seen: new Set(), meta: {}, readOnly: false, notes: [] };
const blocksActive = () => !$("#blocks").hidden;
const bkSend = (m) => { if (BK.running) post("/api/blocks/send", m).catch(() => {}); };
const APP = () => S.cfg?.version || "3.5.0";
const bkSave = () => ({ ...Blockly.serialization.workspaces.save(BK.ws), studio: { ...BK.meta, format: 1, app: APP() } });
const robotOf = () => (BK.mode === "robot" || S.connected ? BK.inv?.robot || null : null);
/** How close "drive forward" may get to an obstacle before the robot brakes by itself (0 = off). */
const brakeFor = (mode = BK.mode) => (mode === "robot" ? BK.inv?.robot?.brake_cm ?? 15 : missionActive() ? 0 : 15);
const pythonOf = (p, mode = BK.mode) => toPython(p, { brake: brakeFor(mode) });
/** What this robot can sense, for sentences like "when somebody is there". Without a robot nothing is known. */
const sensesOf = () => { const inv = S.connected ? BK.inv : null; return inv ? { q: Object.keys(inv.sources || {}), switches: (inv.switches || []).map((x) => ({ id: x.id, name: x.label, says: SENSOR["pin:" + x.kind]?.says || "" })), camera: !!inv.cameras?.length, wheels: inv.robot ? inv.robot.drive?.kind !== "none" : !!inv.ros } : null; };
const langOpts = () => ({ senses: sensesOf(), vars: usedNames("var"), funcs: usedNames("func"), smart: smartValue, parts: { ...Object.fromEntries(Object.entries(pinNotes(robotOf())).map(([n, t]) => [t.toLowerCase(), +n])), ...partNames(robotOf()) } });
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
  if (src === "switch") return [["the on/off sensor", "auto"], ...list(inv.switches), ...(S.connected ? [["add a sensor…", "__add"]] : [])];
  if (src === "heard") return HEARS.map((w) => [w, w]);
  if (src === "pin") { const pins = (inv.pins || []).filter((p) => !p.used); const parts = pinNotes(robotOf()); return (pins.length ? pins : N2_PINS.map((n) => ({ n, note: "" }))).map((p) => ({ ...p, note: parts[p.n] || p.note })).map((p) => [p.note ? `${p.n} (${p.note})` : String(p.n), String(p.n)]); }
  if (src === "servo") return [...list(inv.servos), ...smartOptions("pin").map(([l, v]) => ["pin " + l, v])];
  if (src === "topic") return [...(inv.topics || []).map((t) => [t.name, t.name]), ["another topic…", "__new"]];
  if (src === "field") { const t = (inv.topics || []).find((x) => x.name === block?.getFieldValue("T")); return [...(t?.fields?.length ? t.fields.map(([f]) => [f.replace(/\./g, " › "), f]) : [["data", "data"]]), ["another value…", "__new"]]; }
  return [];
}
function blocksSmartLabel(src, v, b) {
  if (src === "switch" && v === "auto") return "the on/off sensor";
  if (src === "sense" || src === "serial" || src === "analog" || src === "servo" || src === "switch") {
    const inv = BK.inv || {}, all = src === "switch" ? inv.switches : src === "sense" ? inv.sources?.[b?.fields?.Q] : src === "servo" ? inv.servos : src === "analog" ? inv.analog : (inv.serial || []).map((s) => ({ id: s.path, label: s.label }));
    return ((l) => (l && !l.includes('"') && all.filter((x) => x.label === l).length === 1 ? l : v))((all || []).find((x) => x.id === v)?.label);
  }
  return v;
}
function smartValue(src, label, q) {
  if (label === "auto" || label === "automatic") return "auto";
  if (src === "switch") return /^(?:the |my )?(?:on\/off )?sensor(?: on (?:a|the) pin)?$/i.test(label) ? "auto" : /^own:\w+$/.test(label) ? label : (BK.inv?.switches || []).find((x) => x.label.toLowerCase() === label.toLowerCase().replace(/^(?:the|my) /, ""))?.id ?? null;
  const inv = BK.inv || {}, all = src === "sense" ? (q ? inv.sources?.[q] : Object.values(inv.sources || {}).flat()) : src === "servo" ? inv.servos : src === "analog" ? inv.analog : (inv.serial || []).map((s) => ({ id: s.path, label: s.label }));
  return (["sense", "servo", "analog", "serial"].includes(src) && (all || []).find((x) => x.label.toLowerCase() === label.toLowerCase())?.id) || label;
}
const NEW_WORDS = { var: "New thing to remember", list: "New list", message: "New message", button: "New screen button", slider: "New slider", func: "New block name", state: "What does it learn?" };

const okName = (n) => { const a = Lang.sentence(`set ${n} to 1`, { vars: [n], given: [] }), b = Lang.sentence(`say ${n}`, { vars: [n], given: [] })?.inputs?.X?.block; return a?.type === "var_set" && a.fields.V === n && !a.next && b?.type === "var_get" && b.fields.V === n; };

let SmartField = null;   // created once Blockly is there
function makeSmartField() {
  SmartField = class extends Blockly.FieldDropdown {
    constructor(options, value, label) {
      const me = {};
      super(() => { const o = me.f ? options(me.f.getSourceBlock()) : []; const v = me.f ? me.f.getValue() : value; if (!o.some((x) => x[1] === v)) o.unshift([label ? label(v) : String(v), v]); return o; });
      me.f = this; this.label = label; this.setValue(value);
    }
    doClassValidation_(v) {
      if (v === "__add") { setTimeout(() => addSensor("motion"), 0); return null; }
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
let blocksDefined = false;
function defineBlocks() {
  if (blocksDefined) return; blocksDefined = true; makeSmartField();
  const color = Object.fromEntries(CATS.map((c) => [c[0], c[2]]));
  const field = (a) => a.k === "field" ? (a.text ? new Blockly.FieldTextInput(a.d) : new Blockly.FieldNumber(a.d))
    : a.k === "opt" ? new Blockly.FieldDropdown(a.opts.map((o) => [String(o[0]), String(o[1])]))
    : a.k === "name" ? new SmartField(nameOptions(a.group), a.d) : new SmartField((b) => smartOptions(a.src, b), a.d, ["sense", "serial", "analog", "switch"].includes(a.src) ? (v) => v.startsWith("own:") ? "a removed sensor" : `${String(v).split("/").pop().slice(0, 26)} (not connected)` : null);
  for (const d of DEFS) Blockly.Blocks[d.id] = { init() {
    let wait = [];
    const flush = (inp) => { wait.forEach((f) => inp.appendField(...f)); wait = []; };
    for (const s of segments(d.text)) {
      if (!s.arg) { wait.push(d.id === "sense" && s === "from" ? [s, "FROM"] : [s]); continue; }
      const a = d.args[s.arg];
      if (a.k === "do") { if (wait.length) flush(this.appendDummyInput()); this.appendStatementInput(s.arg); }
      else if (["num", "any", "txt", "bool"].includes(a.k)) flush(this.appendValueInput(s.arg).setCheck(a.k === "bool" ? "Boolean" : a.k === "any" ? null : ["Number", "String"]));
      else { const f = field(a); if (a.k === "opt") f.setValue(String(a.d)); wait.push([f, s.arg]); }
    }
    if (wait.length) flush(this.appendEndRowInput());
    if (d.id === "sense") { const q = this.getField("Q"), src = this.getField("SRC"), look = () => { setTimeout(() => showSource(this), 0); }; q.setValidator(() => { look(); return undefined; }); src.setValidator(() => { look(); return undefined; }); showSource(this); }
    this.setInputsInline(true); this.setColour(color[d.cat]);
    if (d.out) this.setOutput(true, d.out === "bool" ? "Boolean" : d.out === "txt" ? "String" : ["Number", "String"]);
    else if (d.hat) this.hat = "cap"; else { this.setPreviousStatement(true); if (d.id !== "stop_all") this.setNextStatement(true); }
    this.setTooltip(d.tip || ""); if (d.cat === "start") this.getSvgRoot?.()?.classList.add("b-start");      // yellow, so its words are dark
  } };
}
/** "from automatic" says nothing: the choice is only there when two sensors measure the same, or when one was chosen. */
function showSource(b) {
  if (b.isDisposed?.()) return; const src = b.getField("SRC"), from = b.getField("FROM"), on = src.getValue() !== "auto" || (BK.inv?.sources?.[b.getFieldValue("Q")] || []).length > 1; if (src.isVisible() === on) return;
  src.setVisible(on); from.setVisible(on); if (b.rendered) b.queueRender();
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
const LIMITS = { distance: ["<", 20], temperature: [">", 30], humidity: [">", 60], light: ["<", 50], tilt_fb: [">", 25], tilt_lr: [">", 25], turn_rate: [">", 90], shake: [">", 40], heading: [">", 180], pressure: ["<", 1000], voltage: ["<", 11], current: [">", 1000], voltage2: ["<", 4.5], current2: [">", 1000], voltage3: ["<", 3], current3: [">", 1000],
  battery: ["<", 20], gps_speed: [">", 5], satellites: [">", 5], altitude: [">", 100], gforce: [">", 1.5], grav_x: [">", 0.5], grav_y: [">", 0.5], grav_z: ["<", 0], magnet: [">", 150], mag_x: [">", 100], mag_y: [">", 100], mag_z: [">", 100],
  people: [">", 0], person_dist: ["<", 100], person_dir: [">", 20], person_speed: [">", 30], breath: [">", 20], heart: [">", 100], co2: [">", 1000], tvoc: [">", 500], dust: [">", 35], hottest: [">", 32], moisture: ["<", 30], sound: [">", 70], gas: [">", 30], uv: [">", 5], wind: [">", 8], level: [">", 50], angle: [">", 90], ph: ["<", 6], tds: [">", 500], turbidity: [">", 1000], ec: [">", 2], water_o2: ["<", 5], orp: ["<", 200], water_press: [">", 400], voc_index: [">", 200], o2: ["<", 19.5], co: [">", 30], o3: [">", 100], no2: [">", 1], nh3: [">", 25], h2s: [">", 5], h2: [">", 100], so2: [">", 1], cl2: [">", 0.5], hcl: [">", 2], hf: [">", 1], ph3: [">", 0.3], spo2: ["<", 92], weight: [">", 50], rain: [">", 5], rain_hour: [">", 2], cpu_temp: [">", 75], cpu_load: [">", 90], memory: [">", 90], wifi: ["<", 30] };
function item(id, fields = {}, inputs = {}) {
  const l = (id === "when_sensor" || id === "sense_is") && LIMITS[fields.Q || "distance"];
  if (l) { fields = { OP: l[0], ...fields }; inputs = { N: { shadow: { type: "num", fields: { NUM: l[1] } } }, ...inputs }; }
  return { kind: "block", ...newBlock(id, fields, inputs) };
}
const label = (text) => ({ kind: "label", text });

/** Another measurement was chosen: a limit that nobody has changed yet becomes the usual one of the new measurement. */
function limitFor(b) {
  const now = LIMITS[b.getFieldValue("Q")], t = b.getInputTargetBlock("N"); if (!now || !t?.isShadow()) return; const v = +t.getFieldValue("NUM"), op = b.getFieldValue("OP");
  if (Object.values(LIMITS).some((l) => l[1] === v && l[0] === op) || v === 20) { b.setFieldValue(now[0], "OP"); t.setFieldValue(String(now[1]), "NUM"); }
}
/* ---------- toolbox ---------- */
let toolCats = null;
/** Show only some block groups (missions); null shows all. */
function setToolboxCats(cats) { if (JSON.stringify(cats) === JSON.stringify(toolCats)) return; toolCats = cats; syncToolbox(); }
let toolKey = "";
/** "More blocks" stays as the user left it (S.ui.moreBlocks). It opens by itself for a program that uses one of them, until the user folds it. */
const moreOpen = () => !!(S.ui.moreBlocks || BK.moreUsed);
const toolsWanted = () => JSON.stringify([toolCats, S.connected || BK.mode === "practice", !toolCats && moreOpen()]);
/** Builds the block groups again when other ones are needed. */
function syncToolbox(always) {
  if (!BK.ws) return; const key = toolsWanted(); if (key === toolKey && !always) return; toolKey = key;
  BK.ws.getToolbox()?.clearSelection?.(); BK.ws.updateToolbox(toolbox());
}
function toolbox() {
  const cat = ([id, name, colour, icon]) => ({ kind: "category", name, colour, icon, dark: id === "start", custom: "BK_" + id }), sep = { kind: "sep" };
  if (toolCats) return { kind: "categoryToolbox", contents: [...(toolCats.includes("robot") ? [cat(MY_ROBOT)] : []), ...CATS.filter((c) => toolCats.includes(c[0])).map(cat)] };
  const more = (c) => CAT_MORE.includes(c[0]);
  return { kind: "categoryToolbox", contents: [...(S.connected || BK.mode === "practice" ? [cat(MY_ROBOT), sep] : []), ...CATS.filter((c) => !more(c)).map(cat), sep, { kind: "category", name: "More blocks", icon: "chevdown", expanded: String(moreOpen()), contents: CATS.filter(more).map(cat) }] };
}
/** Blockly's own toolbox, with a coloured tile and a line icon for every group. */
function studioToolbox() {
  const look = (Base) => class extends Base {
    createIconDom_() { const d = this.toolboxItemDef_, fold = d.icon === "chevdown", s = document.createElement("span"); s.className = `bk-tile${fold ? " plain" : ""}${d.dark ? " dark" : ""}`; if (!fold) s.style.background = d.colour; s.innerHTML = ic(d.icon); s.title = d.name; return s; }
    addColourBorder_() {}
    setSelected(on) { this.rowDiv_?.classList.toggle("blocklyToolboxSelected", on); this.htmlDiv_?.setAttribute("aria-selected", String(on)); }
  };
  const Fold = class extends look(Blockly.CollapsibleToolboxCategory) {
    toggleExpanded() { super.toggleExpanded(); BK.moreUsed = false; saveUi({ moreBlocks: this.isExpanded() }); toolKey = toolsWanted(); }      // only a click or a key comes here
  };
  const T = Blockly.registry.Type.TOOLBOX_ITEM; Blockly.registry.register(T, "category", look(Blockly.ToolboxCategory), true); Blockly.registry.register(T, "collapsibleCategory", Fold, true);
}
let theTheme = null;
/** The colours are variables, so they follow the look by themselves. */
const studioTheme = () => theTheme ||= Blockly.Theme.defineTheme("studio", { name: "studio", base: Blockly.Themes.Zelos, startHats: false, fontStyle: { family: 'Inter, "Segoe UI", system-ui, "Noto Sans", sans-serif', size: 11.5, weight: "600" },
  componentStyles: { workspaceBackgroundColour: "var(--bg2)", toolboxBackgroundColour: "var(--bg)", toolboxForegroundColour: "var(--text)", flyoutBackgroundColour: "var(--surface)", flyoutForegroundColour: "var(--text2)", flyoutOpacity: 1, scrollbarColour: "var(--line2)", insertionMarkerColour: "var(--text)", insertionMarkerOpacity: 0.35 } });
/** The blocks that make something of a measurement. */
const DETECT = { gforce: ["when_motion", "motion_is", "side_up"], people: ["when_person", "person_here", "person"], magnet: ["when_magnet", "magnet_near", "compass_cal"], heading: ["compass_point"], weight: ["scale_empty"], lidar: ["lidar_near", "lidar_at", "lidar_zone", "lidar_things", "room_learn", "lidar_new", "lidar_new_at"] };
const DETECT_GROUPS = [["Movement and position", ["when_motion", "motion_is", "side_up", "set_level"]], ["Sensors that say yes or no", ["when_notice", "notice"]], ["People (radar)", ["when_person", "person_here", "person", "radar_swap"]], ["Magnets and compass", ["when_magnet", "magnet_near", "compass_point", "compass_cal"]],
  ["Laser scanner", ["lidar_near", "lidar_at", "lidar_things", "lidar_zone", "room_learn", "lidar_new", "lidar_new_at", "lidar_turn"]], ["Any measurement", ["passes", "trend", "rate", "extreme", "climbed"]]];
const TALK_GROUPS = [["Gestures", ["when_gesture", "last_gesture"], "gesture"], ["Voice", ["when_heard", "last_heard"], "voice"], ["HUSKYLENS camera", ["husky_look", "husky_sees", "husky_where", "husky_count", "husky_learn"], "husky"], ["Cards", ["when_card", "card_no"], "card"],
  ["Touch pads and knob", ["when_touch", "pad_touched"], "touchpad"], ["", ["when_knob"], "knob"], ["Scale", ["scale_empty", "scale_cal"]], ["Lightning", ["when_lightning", "storm_km"], "lightning"]];
function connectedQuantities() { return Object.keys(BK.inv?.sources || {}).filter((q) => QUANTITIES.some((x) => x[1] === q)); }
function flyouts() {
  const reg = (n, fn) => BK.ws.registerToolboxCategoryCallback("BK_" + n, fn);
  for (const [id] of CATS) reg(id, () => DEFS.filter((d) => d.cat === id).map((d) => item(d.id)));      // built when opened: default pins depend on what is used by then
  reg("robot", () => {
    const inv = BK.inv, out = [];
    if (!inv) return [label(S.connected ? "Looking at what it has." : "Connect a robot and its sensors appear here."), label("Until then, the screen pretends you have everything:"), ...["explore", "drive_for", "turn"].map((x) => item(x)), item("sense"), item("cam_sees")];
    for (const t of robotThings(inv).filter((x) => x.qs?.length)) {      // one heading for each device
      const qs = t.qs.filter((q) => !AXIS_Q.includes(q)); if (!qs.length) continue; out.push(label(t.label));
      for (const q of qs) { const more = inv.sources[q].length > 1 && t.src ? { SRC: t.src } : {}; out.push(...(q === "color" ? [item("color_is")] : [item("sense", { Q: q, ...more }), ...(qs.length < 5 || q === "gforce" ? [item("when_sensor", { Q: q })] : [])])); }
      out.push(...[...new Set(qs.flatMap((q) => DETECT[q] || []))].map((x) => item(x)));
    }
    for (const [, ids, need] of TALK_GROUPS) if (inv.extras?.[need]?.length) out.push(label(inv.extras[need][0].label), ...ids.map((x) => item(x)));
    for (const x of inv.switches || []) out.push(label(x.label), item("when_notice", { S: x.id }), item("notice", { S: x.id }));
    if (inv.cameras.length) out.push(label("Camera: " + inv.cameras[0].label), ...["cam_sees", "cam_pos", "cam_move", "cam_faces", "follow_color"].map((x) => item(x)));
    if (inv.lidars.length) out.push(label("Laser scanner"), ...["lidar", ...DETECT.lidar, "explore", "follow_wall"].map((x) => item(x)));
    if (inv.pads.length) out.push(label("Controller: " + inv.pads[0].label), ...["pad_drive", "pad_axis", "when_pad"].map((x) => item(x)));
    for (const s of inv.serial.filter((x) => x.kind === "values")) out.push(label(`${s.label} sends:`), ...s.names.map((n) => item("serial", { V: n, P: s.path })), item("serial_send", { P: s.path }));
    if (inv.servos.length) out.push(label("Servo board"), item("servo", { P: inv.servos[0].id }));
    if (inv.displays.length) out.push(label("Display"), item("display"));
    for (const t of inv.topics.filter((x) => x.fields.length && !TOPIC_HIDE.test(x.name)).slice(0, 14)) out.push(label(t.name), item("topic_val", { T: t.name, F: t.fields[0][0] }));
    return [...(out.length ? out : [label("No sensors found yet.")]), { kind: "button", text: "Add a sensor", callbackkey: "ADD_SENSOR" }];
  });
  reg("sense", () => {
    const have = connectedQuantities(), out = [], one = (q) => [item("sense", { Q: q })];
    const is = item("sense_is", have[0] ? { Q: have.includes("distance") ? "distance" : have[0] } : {});
    out.push(is); const mine = have.length ? robotThings(BK.inv).filter((t) => t.qs?.length) : [], told = new Set();
    for (const t of mine) { const qs = t.qs.filter((q) => !AXIS_Q.includes(q) && q !== "color" && !told.has(q)); if (qs.length) out.push(label(t.label), ...qs.flatMap(one)); qs.forEach((q) => told.add(q)); }
    const exact = have.filter((q) => AXIS_Q.includes(q)); if (exact.length) out.push(label("For exact work"), ...exact.flatMap(one));
    for (const [name, qs] of Q_GROUPS) { const l = qs.filter((q) => !have.includes(q)); if (l.length) out.push(label(name), ...l.flatMap(one)); }
    out.push(label("About the robot’s computer"), ...BOARD_Q.flatMap(one), label("Special sensors"));
    return out.concat(DEFS.filter((d) => d.cat === "sense" && !["sense", "sense_is"].includes(d.id)).map((d) => item(d.id)));
  });
  reg("talk", () => { const have = (g) => !!BK.inv?.extras?.[g[2]]?.length; return [...TALK_GROUPS].sort((a, b) => have(b) - have(a)).flatMap(([name, ids]) => [...(name ? [label(name)] : []), ...ids.map((id) => item(id))]); });      // what is connected comes first
  reg("detect", () => DETECT_GROUPS.flatMap(([name, ids]) => [label(name), ...ids.map((id) => item(id))]));
  BK.ws.registerButtonCallback("ADD_SENSOR", () => addSensor());
  reg("vars", () => { const v = usedNames("var"); return [...(v.length ? v.map((n) => item("var_get", { V: n })) : [item("var_get")]), item("var_set", v[0] ? { V: v[0] } : {}), item("var_change", v[0] ? { V: v[0] } : {}), label("Lists"), ...DEFS.filter((d) => d.id.startsWith("list_")).map((d) => item(d.id))]; });
  reg("mine", () => [item("def"), ...(usedNames("func").length ? usedNames("func") : ["dance"]).map((n) => item("call", { F: n }))]);
  reg("ros", () => [...(BK.inv?.topics?.length ? BK.inv.topics.filter((t) => !TOPIC_HIDE.test(t.name)).slice(0, 25).map((t) => item("topic_val", { T: t.name, F: t.fields[0]?.[0] || "data" })) : [item("topic_val")]), item("topic_send")]);
}
const TOPIC_HIDE = /^\/(rosout|parameter_events|tf|tf_static|clock)$|\/(compressed|camera_info|theora|zstd)/;

/* =====================================================================
   Start, leave, switch
   ===================================================================== */
const SCALE = 0.86;      // shown as 100 %
function initBlocks() {
  defineBlocks(); studioToolbox(); Blockly.Scrollbar.scrollbarThickness = 7;
  BK.ws = Blockly.inject("bkDiv", { toolbox: toolbox(), renderer: "zelos", theme: studioTheme(), media: "/static/vendor/blockly/media/", trashcan: true, sounds: false, disable: false, maxTrashcanContents: 20,
    grid: { spacing: 28, length: 2, colour: "#262a32", snap: false }, zoom: { controls: false, wheel: false, pinch: true, startScale: SCALE, maxScale: 1.6, minScale: 0.4, scaleSpeed: 1.15 }, move: { scrollbars: true, drag: true, wheel: true } });
  flyouts();
  canvasMenus(); initZoom(); initBin();
  BK.ws.addChangeListener((e) => {
    if (e.group === OPENING) BK.ws.clearUndo();      // on a slow computer this arrives when BK.loading is long over
    undoButtons(); if (e.type === Blockly.Events.VIEWPORT_CHANGE) showZoom(); else if (!e.isUiEvent) showEmpty();
    if (e.isUiEvent || BK.loading || e.group === OPENING) return;
    if (e.type === Blockly.Events.BLOCK_CHANGE && e.element === "field") refreshDependent(e.blockId, e.name);
    changed();
  });
  $("#bkRun").onclick = () => runProgram(); $("#bkCheck").onclick = toggleCheck;
  $("#bkUndo").onclick = () => BK.ws.undo(false); $("#bkRedo").onclick = () => BK.ws.undo(true);
  $("#bkProgram").onclick = (e) => programMenu(e.currentTarget); $("#bkChip").onclick = (e) => runsOnMenu(e.currentTarget); initName();
  $$("#bkTabs button").forEach((b) => b.onclick = () => blocksTab(b.dataset.tab));
  $("#bkWords").oninput = () => { BK.wordsEdited = !!$("#bkWords").value.trim(); $("#bkToBlocks").disabled = !BK.wordsEdited; checkWords(); };
  $("#bkToBlocks").onclick = wordsToBlocks; $("#bkPython").onclick = showPython;
  initQuick(); initWorld();
  new ResizeObserver(() => { BK.ws.getToolbox()?.handleToolboxItemResize(); Blockly.svgResize(BK.ws); drawMap(); }).observe($(".bk-work"));
  blocksTab("live");
}
/* ---------- the canvas: zoom, menus, throwing blocks away ---------- */
function initZoom() { for (const [a, fn] of [["out", () => BK.ws.zoomCenter(-1)], ["all", showAll], ["in", () => BK.ws.zoomCenter(1)]]) $(`.bk-zoom [data-z=${a}]`).onclick = fn; showZoom(); }
function showZoom() { const z = BK.ws.scale, o = BK.ws.options.zoomOptions; $(".bk-zoom [data-z=all]").textContent = `${Math.round((z / SCALE) * 100)} %`; $(".bk-zoom [data-z=out]").disabled = z <= o.minScale + 0.001; $(".bk-zoom [data-z=in]").disabled = z >= o.maxScale - 0.001; }
/** Every block in view, but a small program does not become huge. */
function showAll() { BK.ws.zoomToFit(); if (BK.ws.scale > SCALE) { BK.ws.setScale(SCALE); viewStart(); } }
/** The first block stands at the top left of the canvas. */
function viewStart() { const b = BK.ws.getBlocksBoundingBox(), z = BK.ws.scale; BK.ws.scroll(40 - b.left * z, 34 - b.top * z); }
/** Nothing in the program yet: say what to do. */
function showEmpty() { const all = BK.ws.getAllBlocks(false).filter((b) => !b.isShadow()); $("#bkEmpty").hidden = !(!all.length || (all.length === 1 && all[0].type === "when_start")) || !!missionActive(); }
const anyRemoved = () => !!BK.ws?.trashcan?.hasContents();
function showRemoved() { if (anyRemoved()) BK.ws.trashcan.openFlyout(); else toast("No blocks removed yet", "Blocks you remove from this program are kept here while it is open."); }
const Removed = { kept: [], skip: new Set() };
/** Before all blocks are exchanged. That is no "removing", so Blockly's list of removed blocks stays as it was. fresh: another program, with an empty list. */
function exchanging(fresh) { for (const b of BK.ws.getTopBlocks(false)) Removed.skip.add(b.id); if (fresh) { Removed.kept = []; BK.ws.trashcan.emptyContents(); } }
function initBin() {
  const work = $(".bk-work"), box = $("#bkDiv .blocklyToolbox, #bkDiv .blocklyToolboxDiv"); let fresh = "";
  new MutationObserver(() => work.classList.toggle("drop-now", box.classList.contains("blocklyToolboxDelete"))).observe(box, { attributes: true, attributeFilter: ["class"] });
  BK.ws.addChangeListener((e) => {
    if (e.type === Blockly.Events.BLOCK_DELETE && !e.wasShadow) { const l = BK.ws.trashcan.contents; if (Removed.skip.delete(e.blockId) || !e.recordUndo) l.splice(0, l.length, ...Removed.kept); else Removed.kept = [...l]; }
    else if (e.type === Blockly.Events.BLOCK_CREATE && e.group !== OPENING) { fresh = e.blockId; setTimeout(() => { fresh = ""; }, 400); }      // just pulled out of a group: nobody wants to throw it away yet
    else if (e.type === Blockly.Events.BLOCK_DRAG) work.classList.toggle("dropping", e.isStart && e.blockId !== fresh);
  });
}
const BLOCK_WORDS = { ADD_COMMENT: "Add a note", REMOVE_COMMENT: "Remove the note", DUPLICATE_BLOCK: "Make a copy", COLLAPSE_BLOCK: "Fold it up", EXPAND_BLOCK: "Unfold it", EXTERNAL_INPUTS: "Spread it out", INLINE_INPUTS: "Put it on one line" };
/** Right click: our words, an icon on every row, and nothing that needs explaining. */
function canvasMenus() {
  Object.assign(Blockly.Msg, BLOCK_WORDS);
  const reg = Blockly.ContextMenuRegistry.registry, { BLOCK, WORKSPACE } = Blockly.ContextMenuRegistry.ScopeType;
  const row = (i, text, cls = "") => { const d = document.createElement("span"); d.className = "bk-mrow " + cls; d.innerHTML = ic(i); d.append(text); return d; }, yes = (x) => (x ? "enabled" : "disabled");
  for (const id of ["undoWorkspace", "redoWorkspace", "cleanWorkspace", "collapseWorkspace", "expandWorkspace", "workspaceDelete"]) if (reg.getItem(id)) reg.unregister(id);
  [["undo", "Undo", () => yes(BK.ws.getUndoStack().length), () => BK.ws.undo(false)], ["redo", "Redo", () => yes(BK.ws.getRedoStack().length), () => BK.ws.undo(true)], ["broom", "Tidy up the blocks", () => yes(BK.ws.getTopBlocks(false).length), layout],
    ["maximize", "Show all blocks", () => yes(BK.ws.getTopBlocks(false).length), showAll], ["trash", "Blocks I removed", () => yes(anyRemoved()), showRemoved]].forEach(([i, text, on, fn], n) =>
    reg.register({ id: "bk_" + i, weight: n + 1, scopeType: WORKSPACE, displayText: () => row(i, text), preconditionFn: (s) => (s.workspace === BK.ws ? on() : "hidden"), callback: fn }));
  reg.register({ id: "bk_try", weight: 0, scopeType: BLOCK, displayText: () => row("play", "Try only this"), preconditionFn: (s) => (s.block.isInFlyout || s.block.isShadow() ? "hidden" : "enabled"), callback: (s) => tryBlock(s.block) });
  const real = (b) => b.getDescendants(false).filter((x) => !x.isShadow()).length, del = reg.getItem("blockDelete");
  del.displayText = ({ block: b }) => { const n = real(b) - (b.getNextBlock() ? real(b.getNextBlock()) : 0); return row("trash", n > 1 ? `Remove these ${n} blocks` : "Remove this block", "bad"); };      // Blockly also counts the numbers inside a block
  for (const [id, i, cls] of [["blockDuplicate", "copy"], ["blockComment", "edit"], ["blockInline", "list"], ["blockCollapseExpand", "collapse"], ["blockDisable", "power"], ["commentDelete", "trash", "bad"]]) {
    const it = reg.getItem(id), text = it?.displayText; if (it) it.displayText = (s) => row(i, typeof text === "function" ? text(s) : text, cls);
  }
}
function undoButtons() { $("#bkUndo").disabled = !BK.ws.getUndoStack().length; $("#bkRedo").disabled = !BK.ws.getRedoStack().length; }
/** The program editor exists, and a program is in it (open: false leaves it empty when there is none yet). It does not change the screen:
    #blocks is only invisible on the other screens, so Blockly measures every word right. */
let opening = null;
async function ensureEditor({ open = true } = {}) {
  if (!BK.ws) { initBlocks(); syncToolbox(); updateBkChip(); }
  if (open && !BK.name) await (opening ||= openLast().finally(() => { opening = null; }));
  while (BK.loading) await new Promise((r) => setTimeout(r, 20));      // until then a new block counts as part of the opening: not saved, no undo
}
/** The same, and the open program is as another window has saved it. */
async function freshEditor({ quiet = false } = {}) { const was = BK.noGallery; if (quiet) BK.noGallery = true; try { await ensureEditor(); } finally { BK.noGallery = was; } if (await changedElsewhere()) { await openProgram(BK.name, { keepWords: true }); await ensureEditor(); } }
window.addEventListener("focus", () => { if (screenNow() === "program" && BK.name && !$("#modalRoot").firstChild) freshEditor(); });
const enterBlocks = () => showScreen("program");
/** Called by showScreen(). */
async function programShown() {
  await freshEditor(); BK.ws.getToolbox()?.handleToolboxItemResize(); Blockly.svgResize(BK.ws);
  await syncRunning();
  setMode(BK.running && !["setup", TRY_NAME].includes(BK.runName) ? BK.runMode : BK.wantMode === "practice" ? "practice" : "robot");
}
const askRunning = () => api("/api/blocks/programs").catch(() => null);
/** After a reload or a lost message: is a program running? Its Stop button must be there on every screen. */
async function syncRunning() {
  const was = BK.running, ask = askRunning; let r = await ask(); if (!r || BK.running !== was) return;      // it started or ended while asking: that is newer
  if (r.running) { BK.runMode = r.mode; BK.runName = r.name; }
  if (r.running && !BK.name) {      // the editor opens the running program first, and only then hears that it runs: opening another one would stop it
    BK.resuming = true; updateStop(); try { await ensureEditor(); r = (await ask()) || r; } finally { BK.resuming = false; }
  }
  if (r.running !== BK.running) setRunning(r.running); else updateStop();
  if (r.starting && !r.running && !BK.launching) waitForStart(r);
}
/** This page was loaded while a program starts, or another window starts one: it is busy until that is over. BK.starts: its name */
async function waitForStart(r) {
  BK.launching = 1; BK.runMode = r.mode; BK.runName = BK.starts = r.starting; runButton();
  while (r?.starting && !BK.running) { await sleep(400); r = await askRunning(); }
  BK.starts = ""; BK.launching--; runButton();
}
document.addEventListener("studio:events", syncRunning);
window.addEventListener("pagehide", () => {      // don't lose the last change when the window closes
  if (!BK.saveTimer || BK.readOnly) return;
  clearTimeout(BK.saveTimer); BK.saveTimer = 0;
  const body = JSON.stringify({ name: BK.name, data: bkSave(), reason: BK.reason || undefined });
  fetch("/api/blocks/program", { method: "POST", keepalive: body.length < 60000, headers: { "Content-Type": "application/json" }, body }).catch(() => {});
});
async function leaveBlocks() { if (BK.running || BK.launching || BK.starting) await stopProgram(); if (BK.saveTimer) await saveProgram(); BK.inv = null; }
/** Where the program runs: "robot" (also when none is connected yet) or "practice". byUser: a choice that stays, also after a reconnect. */
function setMode(m, byUser) {
  if (byUser) { BK.wantMode = m; BK.chosen = (BK.chosen || 0) + 1; MissionView.held = false; }
  const stopped = byUser && m !== BK.mode ? stopProgram() : null;      // also cancels a program that is just starting. Wait for it before running again
  BK.mode = m; updateBkChip(); if (!BK.ws) return stopped;
  syncToolbox(); refreshAll(); missionShow(); renderLive(); return stopped;
}
/** #bkChip, "Runs on". */
function updateBkChip() {
  const c = $("#bkChip"), b = myRobot(), state = b ? linkOf(b) : "off", sim = BK.mode === "practice", t = sim ? "Practice" : state === "busy" ? "Connecting" : state === "lost" ? "Reconnecting" : S.connected ? robotLabel() : "No robot";
  c.innerHTML = `<em>Runs on</em>${sim ? ic("screen", "ic scr") : linkDot(state)}<span id="bkChipText">${esc(t)}</span>${ic("chevdown")}`; c.disabled = !!(BK.running || BK.launching); c.setAttribute("aria-haspopup", "menu");
  $("#bkTabs [data-tab=live]").textContent = sim ? "Practice" : S.connected || state === "lost" ? robotLabel() : "Robot";
}
function blocksTab(t) {
  if (t === "devices") return showScreen("robot");
  BK.tab = t; $$("#bkTabs button").forEach((b) => { b.classList.toggle("on", b.dataset.tab === t); b.setAttribute("aria-selected", String(b.dataset.tab === t)); }); $$(".bk-tab").forEach((x) => x.hidden = x.dataset.tab !== t);
  if (t === "words" && !BK.wordsEdited) refreshWords(); if (t === "live") renderLive();
}

/* =====================================================================
   Programs: open, save, examples
   ===================================================================== */
async function openLast() {
  let list = []; try { list = (await api("/api/blocks/programs")).programs; } catch (e) { toastErr(e); }
  const last = BK.runMode && list.some((p) => p.name === BK.runName) && (BK.running || BK.resuming) ? BK.runName : store.get("bkLast", "");
  if (list.length) {
    await openProgram(list.some((p) => p.name === last) ? last : list[0].name, { stop: false }); if (BK.name) return;      // nothing was open, so nothing of it can run
    loadProgram(await freeName("My program"), LangProgram("when the program starts")); return changed();      // damaged: never leave the user without a program that can be saved
  }
  loadProgram("My program", LangProgram(noWheels() ? `when the program starts\n    say "Hello!"` : `when the program starts\n    drive forward 40 cm at 60 %\n    turn left 90 degrees\n    say "Hello!"`)); changed(); if (!BK.noGallery && !$("#modalRoot").firstChild) gallery(true);
}
/** The user has said that this robot has no wheels. */
const noWheels = (inv = BK.inv) => S.connected && inv?.robot?.drive?.kind === "none";
const LangProgram = (text) => Lang.program(text, { smart: smartValue }).program;
/** The mark on what the canvas reports because a program was opened, and not changed by the user. */
const OPENING = "opening";
function loadProgram(name, data, tidyUp = true) {
  const { studio, ...tree } = splitKnown(data).program; let broken = null;
  BK.loading = true; BK.wordsEdited = BK.wordsOld = false; clearTimeout(BK.saveTimer); BK.saveTimer = 0; BK.reason = "";
  BK.moreUsed = false; exchanging(true); Blockly.Events.setGroup(OPENING);
  try { BK.ws.clear(); Blockly.serialization.workspaces.load(tree, BK.ws); BK.moreUsed = BK.ws.getAllBlocks(false).some((b) => !b.isShadow() && b.type !== "compare" && !DEF[b.type]?.literal && CAT_MORE.includes(DEF[b.type]?.cat)); const tops = tree.blocks?.blocks || []; if (tidyUp || (tops.length > 1 && tops.some((b) => b.x === undefined))) layout(); viewStart(); }      // without places the stacks would lie on top of each other
  catch (e) { broken = e; } finally { Blockly.Events.setGroup(false); }
  BK.readOnly = !!broken; BK.meta = { ...(studio || {}) };      // a program that did not open completely is never saved over
  finishLoad(name);
  if (broken) showError(`“${name}” could not be opened completely. Your file is safe: nothing is saved while it looks like this.`, null, broken.message, { title: "This program is damaged", copy: true });
}
function finishLoad(name) {
  setTimeout(() => { BK.loading = false; BK.ws.clearUndo(); undoButtons(); refreshAll(); checkAutostartCopy().catch(() => {}); }, 30);
  BK.unsaved = false; BK.disk = ""; BK.name = name; showName(); if (!BK.readOnly) store.set("bkLast", name); BK.values.clear(); BK.hist.clear(); BK.scan = null; BK.ending = BK.hitBlock = null; $("#bkLog").innerHTML = ""; $("#bkCam").hidden = true; showSaved(BK.readOnly ? "" : "saved"); hideError(); hideCheck();
  resetWorld(); missionLoaded(); syncToolbox(); showEmpty(); controlsKey = ""; renderLive();
}
function layout() { let y = 24; for (const b of BK.ws.getTopBlocks(true)) { const p = b.getRelativeToSurfaceXY(); b.moveBy(28 - p.x, y - p.y); y += b.getHeightWidth().height + 34; } viewStart(); }
/** keepWords: loaded again because another window has saved it. Words that are not blocks yet stay. */
async function openProgram(name, { stop = true, keepWords = false } = {}) {
  if (!(await mayLeave())) return;
  if (stop) await stopForAnother();
  try {
    const data = await api("/api/blocks/program?" + qs({ name })), disk = JSON.stringify(data), { unknown, reset } = splitKnown(data);
    if (!unknown.length && !reset?.length) { const typed = keepWords && BK.name === name && BK.wordsEdited; loadProgram(name, data, false); BK.disk = disk; BK.wordsEdited = BK.wordsOld = typed; return; }
    const copy = await freeName([...name].slice(0, 50).join("") + " (copy)"); loadProgram(copy, data, false); await saveProgram();
    toast("Made with a newer version", `This program uses ${unknown.length ? (unknown.length === 1 ? "a block" : unknown.length + " blocks") : "a choice in a block"} this version doesn't know. I opened a copy without ${unknown.length > 1 ? "them" : "it"}. Your original is untouched.`, { type: "warn", timeout: 12000 });
  } catch (e) {
    if (e.data?.last_good) return toast("This program file is damaged", "An earlier version is still fine.", { type: "error", timeout: 0, actions: [{ label: "Open the last good version", run: async () => { try { const d = await api("/api/blocks/version?" + qs({ name, id: e.data.last_good })); await settleProgram(); loadProgram(await freeName([...name].slice(0, 50).join("") + " (repaired)"), d, false); await saveProgram(); if (!blocksActive()) await showScreen("program"); } catch (x) { toastErr(x); } } }] });
    toastErr(e, "Could not open it");
  }
}
function changed(reason) {
  if (BK.readOnly) return;
  if (reason) BK.reason = reason;
  clearTimeout(BK.saveTimer); showSaved("saving…"); BK.saveTimer = setTimeout(saveProgram, 700); refreshAll();
}
function showSaved(t) { const e = $("#bkSaved"); e.textContent = t; e.classList.toggle("bad", t === "not saved"); }
async function saveProgram(reason) {
  clearTimeout(BK.saveTimer); BK.saveTimer = 0; if (BK.readOnly || !BK.name) return;
  reason = reason || BK.reason || undefined; BK.reason = ""; const name = BK.name;
  try { const data = bkSave(); BK.disk = ""; await post("/api/blocks/program", { name, data, reason }); showSaved("saved"); if (BK.name === name) { BK.unsaved = false; BK.disk = JSON.stringify(data); } programsChanged(); } catch (e) { showSaved("not saved"); if (BK.name === name) BK.unsaved = true; toastErr(e, "Could not save"); }
}
/** Another window saved the open program since it was loaded or saved here (BK.disk: the file as this window knows it, "" while that is not sure). */
async function changedElsewhere() {
  const had = BK.disk, idle = () => had && BK.disk === had && !BK.saveTimer && !BK.unsaved && !programBusy(); if (!idle()) return false;
  try { return JSON.stringify(await api("/api/blocks/program?" + qs({ name: BK.name }))) !== had && !!idle(); } catch (e) { return false; }
}
/** Before another program comes on the screen. false: the last changes could not be saved, and the user wants to keep them. */
async function mayLeave() {
  if (BK.saveTimer || BK.unsaved) await saveProgram();
  if (BK.unsaved && !(await confirmModal("This program could not be saved", "If you go on, your last changes are lost.", { okLabel: "Go on", danger: true }))) return false;
  BK.unsaved = false; return true;
}
let refreshT = 0;
function refreshAll() { clearTimeout(refreshT); refreshT = setTimeout(() => { if (!BK.ws) return; markLoose(); refreshCheck(); if (BK.tab === "words" && !BK.wordsEdited) refreshWords(); if (BK.tab === "live") renderControls(); }, 120); }
function refreshDependent(id, name) { const b = BK.ws.getBlockById(id); if (b?.type === "topic_val" && name === "T") { const o = smartOptions("field", b); if (!o.some((x) => x[1] === b.getFieldValue("F"))) b.setFieldValue(o[0][1], "F"); } if (b && (b.type === "when_sensor" || b.type === "sense_is") && name === "Q") limitFor(b); if (b?.type === "sense" && name === "Q") b.setFieldValue("auto", "SRC"); }
function markLoose() {   // stacks that are not under a "when" block don't run: show that
  const tops = BK.ws.getTopBlocks(false), hats = tops.some((b) => DEF[b.type]?.hat);
  for (const b of tops) b.getSvgRoot().classList.toggle("bk-loose", !!DEF[b.type] && !DEF[b.type].hat && (hats || !!DEF[b.type].out));
}
async function freeName(base) { const r = await api("/api/blocks/programs"), key = (n) => r.caseless ? n.toUpperCase() : n, have = new Set(r.programs.map((p) => key(p.name))); let n = base, i = 2; while (have.has(key(n))) n = `${base} ${i++}`; return n; }
function programMenu(btn) {
  menuFor(btn, [{ label: "New program", icon: "plus", kbd: inWindow ? "Ctrl N" : "", action: () => gallery(false) }, { label: "Open another", icon: "folderOpen", kbd: inWindow ? "Ctrl O" : "", action: () => openFinder({ only: "programs" }) }, { label: "Add another program to this one", icon: "plus", action: joinProgram }, "-",
    { label: "Rename", icon: "edit", kbd: "F2", action: editName }, { label: "Make a copy", icon: "copy", action: () => copyProgram() }, { label: "Tidy up the blocks", icon: "broom", action: layout }, { label: "Earlier versions", icon: "clock", action: showHistory }, { label: "Save as a file", icon: "download", action: () => exportProgram() }, { label: "Saved measurements", icon: "list", action: () => showTable() }, "-",
    autostartItem(BK.name), "-", { label: "Move to the bin", icon: "trash", danger: true, action: () => deleteProgram() }], { label: "Program menu" });
}
/** Puts all stacks of another program, or of an example, below the open one, as one step. */
async function joinProgram() {
  let list = []; try { list = (await api("/api/blocks/programs")).programs.filter((p) => p.name !== BK.name).sort((a, b) => b.changed - a.changed); } catch (e) { return toastErr(e); }
  const add = async (name, get) => { try { const p = await get(); addStacks(p.blocks?.blocks || []); toast(`${name} is now part of ${BK.name}`, "", { type: "success", timeout: 6000, actions: [{ label: "Undo", run: () => BK.ws.undo(false) }] }); } catch (e) { toastErr(e, "Could not add it"); } };
  quickPick({ placeholder: "Which program should be added?", label: "Add another program", getItems: (q) => { const all = [...list.map((p) => ({ label: p.name, tile: plainTile("blocks"), group: "Programs", act: "Add", run: () => add(p.name, () => programData(p.name)) })), ...BLOCK_EXAMPLES.map((e) => ({ label: e.title, words: e.about, tile: groupTile(e.cat), group: "Examples", act: "Add", run: () => add(e.title, async () => LangProgram(e.text)) }))]; return q.trim() ? fitting(all, q) : all; } });
}
function addStacks(blocks) {
  const ws = BK.ws, bare = (b) => JSON.parse(JSON.stringify(b, (k, v) => (k === "id" ? undefined : v))); Blockly.Events.setGroup(true);
  try { let y = ws.getTopBlocks(false).length ? ws.getBlocksBoundingBox().bottom + 48 : 24; for (const b of blocks) { const n = Blockly.serialization.blocks.append({ ...bare(b), x: 28, y }, ws, { recordUndo: true }); y = n.getRelativeToSurfaceXY().y + n.getHeightWidth().height + 48; } changed(); setTimeout(showAll, 60); } finally { Blockly.Events.setGroup(false); }
}
/** Two stacks that touch look like one: the lower one moves down a little. */
function keepApart() {
  const l = BK.ws.getTopBlocks(false).map((b) => ({ b, r: b.getBoundingRectangle() })).sort((a, b) => a.r.top - b.r.top);
  for (let i = 0; i < l.length; i++) for (let j = i + 1; j < l.length; j++) { const a = l[i].r, c = l[j]; if (c.r.left < a.right && c.r.right > a.left && c.r.top < a.bottom + 20 && c.r.top >= a.top) { const d = a.bottom + 36 - c.r.top; c.b.moveBy(0, d); c.r = c.b.getBoundingRectangle(); } }
}
/** The switch "Start with Robbie" of both program menus; false without a robot. */
function autostartItem(name) {
  const now = BK.inv?.autostart; return S.connected && !!BK.inv && { label: `Start with ${robotLabel()}`, icon: "power", on: now === name, sub: now && now !== name ? `Instead of ${now}` : "", action: () => toggleAutostart(name) };
}
/** The blocks of a program by name; the open one as it is on the screen. */
async function programData(name = BK.name) {
  if (name === BK.name && BK.ws) return bkSave();
  const { program, unknown } = splitKnown(await api("/api/blocks/program?" + qs({ name }))); if (unknown.length) throw new Error("It was made with a newer version of the app. Open it first."); return program;
}

/* ---------- the name, in place ---------- */
/** The name field is as wide as its text. */
function fitName() { const el = $("#bkName"), f = getComputedStyle(el), c = (fitName.c ||= document.createElement("canvas").getContext("2d")); c.font = `${f.fontWeight} ${f.fontSize} ${f.fontFamily}`; el.style.width = Math.ceil(c.measureText(el.value || "Name").width) + 24 + "px"; }
function showName() { $("#bkName").value = BK.name; nameError(""); fitName(); }
function editName() { const el = $("#bkName"); el.focus(); el.select(); }
function nameError(msg) {
  const el = $("#bkName"); let e = $("#bkNameWhy"); if (!msg) { e?.remove(); el.removeAttribute("aria-invalid"); return; }
  if (!e) { e = document.createElement("div"); e.id = "bkNameWhy"; e.setAttribute("role", "alert"); $("#blocks").append(e); } e.textContent = msg; el.setAttribute("aria-invalid", "true");
}
function initName() {
  const el = $("#bkName"); let busy = false;
  const keep = async () => {
    const to = el.value.trim(), from = BK.name; if (busy) return; if (to === from) return showName(); if (!to) return nameError("Please type a name.");
    busy = true; try { await renameTo(from, to); if (BK.name === to) showName(); } catch (e) { nameError(e.status === 409 ? "You already have a program called that." : e.message); } finally { busy = false; }
  };
  el.oninput = () => { nameError(""); fitName(); }; el.onblur = keep; window.addEventListener("resize", fitName);
  el.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); keep(); } else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); showName(); el.blur(); } };
}
async function renameTo(from, to) {
  if (from === BK.name) await saveProgram();
  await post("/api/blocks/op", { op: "rename", name: from, to }); if (from === BK.name) { BK.name = to; store.set("bkLast", to); showName(); }
  if (autoRuns() === from) setAuto(to); if (BK.runName === from) { BK.runName = to; updateStop(); } if (S.connected && BK.inv?.autostart === from) { BK.inv.autostart = to; RP.oldAt = 0; } programsChanged();      // the server tells the robot the new name
}

/* ---------- what can be done with a program. name: the open one when it is left out ---------- */
async function renameProgram(name = BK.name) {
  await formModal({ title: "Rename program", icon: "edit", submitLabel: "Rename", fields: [{ key: "n", label: "Name", value: name }], onSubmit: async (v) => { if (v.n !== name) await renameTo(name, v.n); } });
}
/** The open program continues as the copy; from another screen the copy only appears in the list. */
async function copyProgram(name = BK.name) {
  try { if (name === BK.name) await saveProgram(); const n = await freeName([...name].slice(0, 50).join("") + " copy"); await post("/api/blocks/program", { name: n, data: await programData(name) }); if (name === BK.name && blocksActive()) await openProgram(n); programsChanged(); return n; }
  catch (e) { toastErr(e, "Could not copy it"); }
}
/** Into the bin, without a question, because the message brings it back. Only when the robot starts it by itself, or something that is not here any more (maybe this program under an older name), it asks. */
async function deleteProgram(name = BK.name) {
  const start = S.connected && BK.inv?.autostart, mine = name === BK.name, robot = robotLabel(); let auto = !!start && start === name;
  if (auto && !(await confirmModal(`${name} starts with ${robot}`, "Stop that and move it to the bin?", { okLabel: "Move to the bin", danger: true }))) return;
  try {
    if (start && !auto && !(await api("/api/blocks/programs")).programs.some((p) => p.name === start)) {
      const v = await modal({ icon: "warn", title: `${robot} still starts “${start}” by itself`, body: `<p>There is no program called “${esc(start)}” here. Maybe “${esc(name)}” had that name before.</p>`, actions: [{ label: "Cancel", value: null }, { label: "Only move to the bin", value: "bin" }, { label: "Stop that, move to the bin", primary: true, value: "stop" }] });
      if (!v) return; auto = v === "stop";
    }
    if (mine) { if (programBusy()) await stopProgram(); clearTimeout(BK.saveTimer); BK.saveTimer = 0; await saveProgram(); }
    if (auto && !(await autostartOff())) return;
    await post("/api/blocks/op", { op: "delete", name });
  } catch (e) { return toastErr(e, "Could not move it to the bin"); }
  if (mine) { BK.name = ""; BK.unsaved = false; if (blocksActive()) await openLast(); } programsChanged();
  toast(`${name} is in the bin`, "", { timeout: 12000, actions: [{ label: "Undo", run: async () => {
    try { const f = (await api("/api/blocks/bin")).files.find((x) => x.name === name); if (!f) throw new Error("It is not in the bin any more."); const back = (await post("/api/blocks/op", { op: "undelete", file: f.file })).name || name, open = mine && blocksActive() && !programBusy(); if (open) await openProgram(back); programsChanged();
      if (auto) toast(`${back} is back`, `It does not start with ${robot} any more.`); else if (!open && blocksActive()) toast(`${back} is back in your programs`); }
    catch (e) { toastErr(e, "Could not bring it back"); }
  } }] });
}
async function autostartOff() {
  try { await post("/api/blocks/autostart", { on: false }); if (BK.inv) BK.inv.autostart = ""; setAuto(""); refreshPage(); return true; } catch (e) { toastErr(e, "That didn't work"); return false; }
}
/** Resolves with true when the program starts with the robot now. */
async function toggleAutostart(name = BK.name) {
  const on = BK.inv?.autostart !== name; if (!on) return !(await autostartOff());      // needs no blocks: the program may be damaged
  try { const r = await post("/api/blocks/autostart", { name, code: pythonOf(await programData(name), "robot"), on }); if (BK.inv) { BK.inv.autostart = r.name; BK.inv.autostart_hash = r.hash || ""; } refreshPage(); return on; }
  catch (e) { toastErr(e, "That didn't work"); return !on; }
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
/** What an example needs that this robot does not have: words, or "". */
function lacksFor(e, inv = BK.inv) {
  if (!S.connected || !inv) return ""; let p; try { p = LangProgram(e.text); } catch (x) { return ""; }
  const l = [...programNeeds(p).needs].filter((n) => (n === "wheels" ? !hasWheels(p, inv) : NEED_WORDS[n] ? !NEED_WORDS[n][1](inv) : n.startsWith("q:") && !BOARD_Q.includes(n.slice(2)) && !inv.sources[n.slice(2)]?.length)); return l.length ? (l[0] === "wheels" ? "wheels" : NEED_WORDS[l[0]] ? NEED_WORDS[l[0]][0].replace(/\..*/, "") : `a sensor for ${qInfo(l[0].slice(2))[0]}`) : "";
}
async function makeStation() {
  const text = stationText(); if (!text) return; await ensureEditor({ open: false }); if (!(await mayLeave())) return; await stopForAnother();
  loadProgram(await freeName("My sensors"), LangProgram(text)); setTimeout(saveProgram, 80); if (!blocksActive()) await showScreen("program");
}
async function gallery(first) {
  const body = document.createElement("div"); body.className = "bk-gallery"; const known = S.connected && !!BK.inv, lack = new Map(BLOCK_EXAMPLES.map((e) => [e.id, lacksFor(e)])), special = (e) => [...programNeeds(LangProgram(e.text)).needs].some((n) => n !== "pins" && n !== "wheels" && !BOARD_Q.includes(n.slice(2))), ready = known ? BLOCK_EXAMPLES.filter((e) => !lack.get(e.id)).map((e) => [e, special(e)]).sort((a, b) => b[1] - a[1]).map((x) => x[0]) : [], rest = BLOCK_EXAMPLES.filter((e) => !ready.includes(e));
  const others = [known ? "Robots that drive, and more" : "Robots that drive, and more", rest.filter((e) => !e.still)], sensors = ["Only sensors, no wheels needed", rest.filter((e) => e.still)], still = noWheels();      // a robot without wheels sees the sensors first
  const card = (e) => `<button data-ex="${e.id}">${groupTile(e.cat).replace(/<svg.*<\/svg>/s, ic(e.icon || CATS.find((c) => c[0] === e.cat)?.[3] || "blocks"))}<b>${esc(e.title)}</b><span>${esc(e.about)}${lack.get(e.id) ? `<em>Needs ${esc(lack.get(e.id))}. You can practice it on the screen.</em>` : ""}</span></button>`;
  body.innerHTML = `<button data-ex="">${plainTile("plus")}<b>Empty program</b><span>Start from nothing.</span></button>${known ? `<button data-ex="__show">${plainTile("sparkle")}<b>Show me</b><span>Show ${esc(robotLabel())} what to notice. It finds the sensor and the limit by itself.</span></button>${stationText() ? `<button data-ex="__station">${plainTile("list")}<b>All my sensors</b><span>Shows what they measure, saves it in a table and warns you. Made for what ${esc(robotLabel())} has.</span></button>` : ""}` : ""}` + [...(ready.length ? [[`Works with ${esc(robotLabel())}`, ready]] : []), ...(still ? [sensors, others] : [others, sensors])].filter(([, l]) => l.length).map(([name, list]) => `<h3>${name}</h3>` + list.map(card).join("")).join("");
  const done = modal({ icon: "puzzle", title: first ? "What should your robot do?" : "New program", subtitle: "Pick one and press Run. You can change everything.", wide: "more", body, actions: [{ label: "Learn with missions", value: "__missions", left: true, ghost: true }, { label: "Open a file", value: "__file", ghost: true }, { label: first ? "Skip" : "Cancel", value: null }], onOpen: (ctl) => $$("button", body).forEach((b) => b.onclick = () => ctl.close(b.dataset.ex)) });
  const id = await done; if (id === null) return; if (id === "__missions") return missionsDialog(); if (id === "__file") return pickFile(); if (id === "__show") return showMe(); if (id === "__station") return makeStation();
  await ensureEditor({ open: false });
  if (!(await mayLeave())) return; await stopForAnother();
  const e = BLOCK_EXAMPLES.find((x) => x.id === id);
  loadProgram(await freeName(e ? e.title : "My program"), LangProgram(e ? e.text : "when the program starts")); setTimeout(saveProgram, 80); if (!blocksActive()) await showScreen("program");
}

/* =====================================================================
   Running
   ===================================================================== */
const NEED_WORDS = { switch: ["an on/off sensor. Add it on the Robot page", (i) => i.switches?.length], camera: ["a camera", (i) => i.cameras.length], lidar: ["a laser scanner (LiDAR)", (i) => i.lidars.length], analog: ["an analog input", (i) => i.analog.length], display: ["a small display", (i) => i.displays.length],
  serial: ["an Arduino or other USB device that sends values", (i) => i.serial.some((s) => ["values", "serial"].includes(s.kind))], ...Object.fromEntries([["gesture", "a gesture sensor"], ["voice", "a voice recognition sensor"], ["husky", "a HUSKYLENS camera"], ["card", "a card reader"], ["touchpad", "a touch sensor with pads"], ["knob", "a turning knob with lamps"], ["lightning", "a lightning sensor"]].map(([k, words]) => [k, [words, (i) => i.extras?.[k]?.length]])),
  ros: ["ROS 2", (i) => i.ros], pins: ["the pin header", (i) => i.pins.length] };
const NEED_PKG = { camera: "python3-opencv", display: "python3-pil", speech: "espeak-ng" };
/** Reads what the robot has before a run; Stop works meanwhile. false: Stop was pressed, or another mode, program or robot came. */
async function lookToRun(announce) {
  const name = BK.name, stops = BK.stops, robot = S.board?.id, turn = (stops || 0) + 1; if (BK.starting === turn) return false;      // a Run after Stop counts again
  BK.starting = turn; runButton();
  try { await loadInventory(announce); } finally { if (BK.starting === turn) BK.starting = 0; runButton(); }
  return S.connected && S.board?.id === robot && BK.mode === "robot" && BK.name === name && BK.stops === stops;
}
/** program: other blocks than the open ones ("Try only this"). btn: the pressed button, where it asks for the robot. */
async function runProgram(program = null, btn = $("#bkRun")) {
  const stops = BK.stops; await ensureEditor(); if (BK.stops !== stops) return; hideError(); hideMenu();
  if (!program && BK.tab === "words" && BK.wordsEdited && !(await wordsToBlocks(true))) return;      // the typed words are the program
  if (BK.mode === "robot" && !S.connected) return whereToRun(btn, () => runProgram(program, btn));
  let p = program || bkSave();
  if (!(p.blocks?.blocks || []).length) return toast("Nothing to run yet", "Drag a block in from the left, or type what the robot should do.", { type: "warn" });
  if (BK.mode === "robot") {
    if (!BK.inv) {
      if (!(await lookToRun())) return;
      if (!program) p = bkSave();          // the blocks may have been edited meanwhile
    }
    const { needs } = programNeeds(p), inv = BK.inv;
    if (inv) {
      const pkgs = [...needs].map((n) => NEED_PKG[n]).filter((x) => x && inv.missing.includes(x));
      if (pkgs.length) { const v = await modal({ icon: "download", title: "Two minutes of setup first", body: `<p>These blocks need a free helper on the robot: <b>${esc(pkgs.join(", "))}</b>. Install it now?</p>`, actions: [{ label: "Cancel", value: null }, { label: "Install", primary: true, icon: "download", value: 1 }] }); if (v) installHelpers(pkgs, true); return; }
      const lack = [...needs].filter((n) => (NEED_WORDS[n] ? !NEED_WORDS[n][1](inv) : n.startsWith("q:") && !BOARD_Q.includes(n.slice(2)) && !inv.sources[n.slice(2)]?.length)).map((n) => (NEED_WORDS[n] ? NEED_WORDS[n][0] : `a sensor for ${qInfo(n.slice(2))[0]}`));
      const lost = needs.has("wheels") && !hasWheels(p, inv), never = lost && noWheels(inv); if (lost) lack.push(never ? "wheels" : "wheels: I don't know yet how your robot drives");
      if (lack.length) {
        const v = await modal({ icon: "warn", ...(never && lack.length === 1 ? { title: `${robotLabel()} has no wheels`, body: "<p>This program drives. Try it on the screen, or take the blue blocks out.</p>" } : lost && lack.length === 1 ? { title: "How does your robot drive?", body: "<p>Tell me once how it drives, or try the program on the screen.</p>" }
          : { title: "Something isn't connected", body: `<p>Your program uses:</p><ul>${lack.map((x) => `<li>${esc(x)}</li>`).join("")}</ul><p class="muted">${lost ? "Set up your robot" : "Plug it in and press “Look again”"}, or try the program on the screen, where it is pretended.</p>` }),
          actions: [{ label: "Run anyway", value: "go", left: true }, { label: "Practice on the screen", value: "practice" }, lost ? { label: "Set up my robot", primary: true, value: "setup" } : { label: "Look again", primary: true, value: "scan" }] });
        if (v === "setup") return robotWizard();
        if (v === "scan") return (await lookToRun(true)) ? runProgram(program, btn) : undefined;
        if (v === "practice") await setMode("practice", true); else if (v !== "go") return;
      }
    }
  }
  if (BK.mode === "robot" && !(await safeToDrive(p, program))) return;
  $("#bkLog").innerHTML = ""; BK.values.clear(); BK.hist.clear(); BK.hitBlock = null; BK.ending = null; BK.waitTold = false; BK.trail = []; BK.robot = null; $("#bkCam").hidden = true; blocksTab("live");
  BK.launching = (BK.launching || 0) + 1; runButton();      // Stop works while it is still starting
  BK.partial = !!program; BK.ran = p;      // "try only this" is no attempt at a mission
  try { await post("/api/blocks/run", { name: BK.name, mode: BK.mode, code: pythonOf(p), ...(BK.mode === "practice" ? { world: { ...currentWorld(), fakes: { ...(currentWorld().fakes || {}), ...(BK.meta.fakes || {}) } } } : {}) }); }
  catch (e) { toastErr(e, "Could not start"); }
  finally { BK.launching--; runButton(); }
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
/** all: the user pressed Stop, see stopNow(). Resolves with true when the server has done it. */
async function stopProgram(all = false) {
  BK.stops = (BK.stops || 0) + 1; if (BK.connecting || BK.starting) { BK.connecting = BK.starting = 0; runButton(); }      // what waits for the robot sees the new number and does not start
  try { await post("/api/blocks/stop", all === true ? { all } : {}); return true; } catch (e) { toastErr(e); return false; }
}
/** Another program comes on the screen: the one that runs ends, and the user is told. */
async function stopForAnother() { if (!BK.running && !BK.launching) return; const ran = BK.running && runningName(); if (await stopProgram() && ran) toast(`${ran} was stopped`, ""); }
function tryBlock(block) {
  const j = Blockly.serialization.blocks.save(block, { addNextBlocks: false }); delete j.x; delete j.y;
  const d = DEF[block.type], motors = robotOf()?.drive && robotOf().drive.kind !== "none" ? [] : wheelBlocks(bkSave()).map(({ next, ...x }) => x),
    defs = (b) => (JSON.stringify(b).includes('"call"') ? (bkSave().blocks?.blocks || []).filter((x) => x.type === "def") : []),      // its own blocks belong to it
    start = (b) => ({ blocks: { languageVersion: 0, blocks: [{ type: "when_start", id: block.id, inputs: { DO: { block: ["motor_pins", "top_speed"].includes(b.type) ? b : motors.reduceRight((n, m) => ({ ...m, next: { block: n } }), b) } } }, ...defs(b)] } });
  if (d.hat) return j.inputs?.DO ? runProgram(start(j.inputs.DO.block)) : null;
  runProgram(d.out ? start({ type: "for_time", id: "t", inputs: { N: { shadow: { type: "num", fields: { NUM: 20 } } }, DO: { block: { type: "show", id: block.id, inputs: { X: { block: j }, L: { shadow: { type: "txt", fields: { TEXT: "result" } } } } } } } }) : start(j));
}
/** Run, Stop and "Runs on" show what is going on. */
function runButton() { $("#bkRun").disabled = programBusy(); $("#bkRun span:last-child").textContent = BK.starting ? "Looking…" : "Run"; updateStop(); updateBkChip(); refreshPage(); }
function setRunning(on) {
  BK.running = on; $("#blocks").classList.toggle("is-running", on); runButton();
  if (!on) { glow([]); BK.robotMoving = false; clearTimeout(BK.waitT); refreshCheck(); refreshAll(); } else hideCheck(); runningNote(); renderLive();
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
  else if (BK.runMode === "robot") add("Practice on the screen", async () => { await setMode("practice", true); runProgram(); });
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
  const loose = checkNow().find((x) => x.rule === "loose"); if (e.reason === "done" && !hit && loose && !(e.seconds >= 2) && !(e.cm >= 1)) { $("#bkLog .l-end")?.remove(); return logHint("Nothing happened: these blocks are not under a start block.", [["Show the block", () => showBlock(loose.block)], ...(loose.fix ? [[loose.fix.label, () => fixNote(loose)]] : [])]); }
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
  if (m.t === "starting") { if (!BK.running && !BK.launching) waitForStart({ starting: m.name, mode: m.mode }); return; }      // by another window
  if (m.t === "run" && m.mode === "robot") setAuto("");      // it has ended the one that started with the robot
  if (!BK.ws) { if (m.t === "run") syncRunning(); else if (m.t === "ended") setRunning(false); return; }      // started from another window
  if (["world", "robot", "bump", "brake", "log"].includes(m.t)) worldEvent(m);
  missionEvent(m);
  ({
    run() { $("#bkLog").innerHTML = ""; BK.scan = null; BK.scanRange = 0; drawScan(); BK.file = null; fileRow(); BK.runMode = m.mode; BK.runName = m.name; BK.failed = false; BK.ending = null; BK.startTh = null; BK.since = Date.now(); setRunning(true); }, active() { glow(m.blocks); watchWaiting(m.blocks); },
    bump() { BK.hitBlock = (m.blocks || [])[m.blocks.length - 1] || null; }, brake() { if (m.text) logLine(m.text, "warn"); }, notify() { toast(m.text, "", { timeout: 8000 }); logLine(m.text, "msg"); },
    robot() { BK.startTh ??= m.th; }, scan() { BK.scan = m; drawScan(); if (m.who !== undefined) drawMap(); },
    live() { for (const [k, [v, u]] of Object.entries(m.values)) { BK.values.set(k, { v, u }); if (typeof v === "number") { const h = BK.hist.get(k) || [], t = Date.now(), p = h[h.length - 2]; if (p && t - p[0] < (h.length < 90 ? 150 : 900)) h[h.length - 1] = [t, v]; else h.push([t, v]); if (h.length > 700) h.shift(); BK.hist.set(k, h); } } renderValues(); },
    log() { logLine(m.text, m.level); }, camera() { const c = $("#bkCam"); c.hidden = false; c.src = "data:image/jpeg;base64," + m.jpg; }, speak() { speakers.say(m.text); }, beep() { speakers.beep(m.freq, m.seconds); },
    file() { BK.file = { name: m.name, lines: m.lines, mode: BK.runMode }; fileRow(); },
    error() { BK.failed = true; showError(m.message, m.block); }, stopped() { BK.ending = m; const t = endLine(m); if (t && !(missionActive() && (MissionView.state?.won || MissionView.state?.failed))) logLine(t, "end"); },
    ended() { const ran = BK.ran; BK.ran = null; if (BK.runMode === "robot" && ran) setTimeout(() => rememberMotors(ran), 300); const lost = BK.running && !BK.ending && !BK.failed && BK.runMode === "robot" && !m.stderr; setRunning(false); if (lost) logLine(ENDINGS.link.replace("stopped", "stops"), "warn"); afterRun(); if (typeof WZ === "undefined" || !WZ) checkAutostartCopy().catch(() => {}); if (m.stderr && !BK.failed && m.code) showError("Something unexpected happened. The details may help to find out why.", null, m.stderr); },
  })[m.t]?.();
});

/* =====================================================================
   Live panel
   ===================================================================== */
function renderLive() {
  if (!BK.ws) return;
  const sim = BK.mode === "practice", m = $(".bk-main"), still = sim && !missionActive() && isStill(), room = !still || BK.showRoom, big = sim && room && store.get("bigMap", false); $("#bkMap").hidden = $("#bkRooms").hidden = !sim || !room; $(".bk-tab[data-tab=live]").classList.toggle("still", still);
  const f = $("#bkRoomFold"); f.hidden = !still; f.innerHTML = `${ic("screen")}<span class="grow">${esc(currentWorld().name || "The room")}</span>${ic("chevdown")}`; f.setAttribute("aria-expanded", String(!!BK.showRoom)); f.onclick = () => { BK.showRoom = !BK.showRoom; renderLive(); };
  if (m.classList.contains("big") !== big) { m.classList.toggle("big", big); Blockly.svgResize(BK.ws); roomBar(); }      // the bigger map belongs to Practice
  if (sim) drawMap();
  $("#bkValues").classList.toggle("old", !sim && !S.connected);      // the connection is gone: the last values, in grey
  $("#bkIdle").hidden = !sim || BK.running || BK.values.size > 0 || !!$("#bkLog").children.length || !!missionActive();
  $("#bkIdle").innerHTML = `You are practicing on the screen. Press Run and watch.<button class="btn line">${ic("robot")}Use my robot instead</button>`; $("#bkIdle button").onclick = () => setMode("robot", true);
  renderNoRobot(); renderParts();
  renderControls(); renderValues(); drawScan();
}
/** The program only measures and never drives: its values matter, not the room. */
const isStill = () => { const n = programNeeds(bkSave()); return !n.needs.has("wheels") && !n.types.has("cam_sees") && n.needs.size > 0; };
const qIcon = (q) => Q_ICONS[q] || (BOARD_Q.includes(q) ? "cpu" : "activity");
/** What the robot has, for the side panel: [icon, name, small line, block, its fields] */
function usableParts(inv) {
  const d = inv.robot?.drive, speed = d?.measured ? `${Math.round(d.top_cm_s)} cm per second` : "speed not measured yet", first = (l) => (l || []).slice(0, 1);
  return [...robotThings(inv).filter((t) => t.qs?.length || t.says || t.more).map((t) => [t.icon, t.title, t.label, "", {}, t.uses]),
    ...first(inv.cameras).map(() => ["camera", "Camera", "colours, faces, movement", "cam_sees", {}]), ...first(inv.lidars).map((x) => ["radar", "Laser scanner", x.label, "lidar", {}]), ...first(inv.pads).map((x) => ["gamepad", "Controller", x.label, "pad_drive", {}]),
    ...first(inv.displays).map((x) => ["screen", "Display", x.label, "display", {}]), ...inv.serial.filter((x) => x.kind === "values").flatMap((x) => x.names.map((n) => ["usb", n, x.label, "serial", { V: n, P: x.path }])), ...first(inv.servos).map((x) => ["cpu", "Servo board", x.label, "servo", { P: x.id }]),
    d && d.kind !== "none" && ["wheel", "Wheels", speed, "drive_cm", {}], ...(inv.robot?.parts || []).filter((x) => +x.pin > 0).map((x) => ["power", cap(x.name), `pin ${x.pin}`, "pin_set", { P: String(x.pin) }])].filter(Boolean);
}
const Parts = { all: false, pins: false };
/** "What Robbie has", while nothing runs. + puts a block into the program. */
function renderParts() {
  const box = $("#bkParts"), inv = BK.inv; box.hidden = !(BK.mode === "robot" && S.connected && !BK.running); if (box.hidden) return;
  redraw(box, () => {
    box.innerHTML = `<div class="cap"><h3>What ${esc(robotLabel())} has</h3></div>`; if (!inv) return box.append(html("hint", invBusy ? spin("Looking at what it has") : "I could not see what it has."), ...(invBusy ? [] : [again()]));
    const parts = usableParts(inv), short = parts.length > 9 && !Parts.all, free = freePins(inv).length;
    for (const [i, name, sub, id, fields, uses] of short ? parts.slice(0, 8) : parts) {
      const row = html("bk-val", `${ic(i)}<span class="grow">${esc(name)}<small>${esc(sub)}</small></span><button class="icon-btn" data-keep="use-${esc(name)}" aria-label="Use ${esc(name)} in the program" title="Use it in the program">${ic("plus")}</button>`); $("button", row).onclick = (e) => (uses ? menuFor(e.currentTarget, useMenu(uses), { title: name }) : useBlock(id, fields)); box.append(row);
    }
    if (!parts.some((p) => p[3] !== "drive_cm" && p[3] !== "pin_set")) box.append(html("hint", "No sensors found. Plug one in, then look again."), again());
    { const l = html("bk-links", ""), b = html("link", `${ic("plus")}Add a sensor`, "button"); b.dataset.keep = "addsensor"; b.onclick = () => addSensor(); l.append(b);
      if (short) { const all = html("link", `Show all ${parts.length}`, "button"); all.dataset.keep = "all"; all.onclick = () => { Parts.all = true; renderParts(); }; l.append(all); } box.append(l); }
    if (!inv.robot) { const row = html("bk-val", `${ic("wheel")}<span class="grow">Wheels<small>not set up yet</small></span><button class="btn sm" data-keep="setup">Set up</button>`); $("button", row).onclick = () => robotWizard(); box.append(row); }
    if (inv.pins.length) {
      const f = html("bk-val fold", `${ic("cpu")}<span class="grow">Pins</span><small>${free} free</small>${ic("chevdown")}`, "button"); f.dataset.keep = "pins"; f.setAttribute("aria-expanded", String(Parts.pins)); f.onclick = () => { Parts.pins = !Parts.pins; renderParts(); }; box.append(f);
      if (Parts.pins) { const m = html("bk-pins", pinFacts(inv).map((p) => { const w = p.kind === "power", off = w || p.kind === "taken", say = `Pin ${p.n}: ${p.text}`; return `<button data-keep="pin-${p.n}" title="${esc(say)}" aria-label="${esc(say)}" ${off ? 'disabled class="pw"' : `data-pin="${p.n}"${p.kind === "free" ? "" : ` class="mine" style="background:${catColor(p.kind)}"`}`}><b>${p.n}</b>${w ? `<small>${esc(p.text)}</small>` : ""}</button>`; }).join("")); $$("[data-pin]", m).forEach((b) => b.onclick = () => pinMenu(b, +b.dataset.pin)); box.append(m); }
    }
    if (parts.length) box.append(html("hint", "Press + to use it in your program.", "p"));
  });
  function again() { const b = html("btn line", `${ic("refresh")}Look again`, "button"); b.dataset.keep = "again"; b.disabled = !!invBusy; b.onclick = () => scanHardware().then(() => loadInventory(true)); return b; }
}
/** The side panel without a robot: the saved ones with Connect. */
function renderNoRobot() {
  const box = $("#bkNoRobot"), off = BK.mode === "robot" && !S.connected; box.hidden = !off; if (!off) return;
  const list = savedRobots(), lost = !!S.board && S.retrying;
  redraw(box, () => {
    box.innerHTML = `<div class="lone">${robotFace()}<h2>${lost ? `Reconnecting to ${esc(robotLabel())}` : "No robot connected"}</h2><p>Keep building. Your program is saved here.</p></div>`; if (lost) return;
    if (!list.length) { const b = html("btn line", `${ic("plug")}Connect a robot`, "button"); b.style.width = "100%"; b.onclick = addRobot; return box.append(b); }
    box.append(...list.map((b, i) => robotRow(b, { primary: !i, sub: b.id === S.cfg.last ? "Last used" : "" })), addRobotRow());
  });
}
/** A button that does something for as long as it is held. */
function holdButton(b, fn) {
  let on = false, since = 0, late = 0; const least = +b.dataset.least || 0, set = (x) => {
    clearTimeout(late); late = 0; if (!x && on && Date.now() - since < least) { late = setTimeout(() => set(false), least - (Date.now() - since)); return; }      // a short click counts for as long as it takes to notice it
    if (on === x) { if (x) since = Date.now(); return; } on = x; since = Date.now(); b.classList.toggle("held", x); fn(x); };
  b.onpointerdown = (e) => { if (b.disabled) return; b.setPointerCapture(e.pointerId); set(true); }; b.onpointerup = b.onpointercancel = b.onlostpointercapture = b.onblur = () => set(false);
  b.onkeydown = (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat) set(true); } }; b.onkeyup = (e) => { if (e.key === " " || e.key === "Enter") set(false); };
}
/** The values of a field of all blocks of some kinds. */
const blockFields = (types, k) => BK.ws.getAllBlocks(false).filter((b) => types.includes(b.type) && b.isEnabled()).map((b) => b.getFieldValue(k));
/** The plain numbers in an input of all blocks of some kinds. */
const blockNumbers = (types, k) => [...new Set(BK.ws.getAllBlocks(false).filter((b) => types.includes(b.type) && b.isEnabled()).map((b) => b.getInputTargetBlock(k)).filter((n) => n?.type === "num").map((n) => Math.round(+n.getFieldValue("NUM"))))].sort((a, b) => a - b);
/** Pretend values: kept with the program, so they are there from the first moment of the next run. */
function setFake(k, value) { const f = { ...(BK.meta.fakes || {}) }; if (value === null) delete f[k]; else f[k] = value; if (Object.keys(f).length) BK.meta.fakes = f; else delete BK.meta.fakes; bkSend({ fake: k, value }); changed(); }
let controlsKey = "";
/* practice: lowest, highest and usual value of a pretended sensor */
const FAKE_RANGE = { temperature: [-10, 60, 24], humidity: [0, 100, 45], light: [0, 1000, 300], tilt_fb: [-90, 90, 0], tilt_lr: [-90, 90, 0], shake: [0, 200, 0], pressure: [950, 1050, 1013], voltage: [0, 14, 11.8], current: [0, 2000, 450], battery: [0, 100, 80], voltage2: [0, 14, 5], current2: [0, 2000, 200], voltage3: [0, 14, 3.3], current3: [0, 2000, 100],
  people: [0, 3, 0], person_dist: [20, 600, 150], breath: [0, 40, 15], heart: [0, 200, 70], co2: [400, 3000, 650], tvoc: [0, 2000, 120], dust: [0, 200, 8], hottest: [0, 80, 31], moisture: [0, 100, 60], level: [0, 100, 50], sound: [30, 120, 45], gas: [0, 100, 5], uv: [0, 12, 3], wind: [0, 30, 2], angle: [0, 360, 90], ph: [0, 14, 7], tds: [0, 1500, 250], turbidity: [0, 3000, 100], ec: [0, 20, 1.4], water_o2: [0, 15, 8], orp: [-500, 800, 250], water_press: [0, 1000, 200],
  voc_index: [1, 500, 100], o2: [0, 25, 20.9], co: [0, 1000, 0], o3: [0, 1000, 20], no2: [0, 20, 0], nh3: [0, 100, 0], h2s: [0, 100, 0], h2: [0, 1000, 0], so2: [0, 20, 0], cl2: [0, 20, 0], hcl: [0, 10, 0], hf: [0, 10, 0], ph3: [0, 10, 0],
  person_dir: [-90, 90, 0], person_speed: [-150, 150, 0], analog: [0, 100, 60], spo2: [70, 100, 98], weight: [0, 1000, 100], rain: [0, 50, 2.5], rain_hour: [0, 50, 0.5],
  "husky x": [-100, 100, 30], "husky y": [-100, 100, 0], "husky size": [0, 100, 10], "husky turn": [-90, 90, 0], "husky count": [0, 5, 1], storm: [1, 40, 12] };
/* pretended things that are no measurement of a block: name, unit */
const FAKE_NAME = { analog: ["analog input", "%"], "husky x": ["HUSKYLENS: left/right", ""], "husky y": ["HUSKYLENS: height", ""], "husky size": ["HUSKYLENS: size", "%"], "husky turn": ["HUSKYLENS: direction", "°"], "husky count": ["HUSKYLENS: things", ""], storm: ["distance of the storm", "km"] };

function renderControls() {
  const sim = BK.mode === "practice", n = programNeeds(bkSave()), fakes = sim ? [...n.needs].filter((x) => x.startsWith("q:") && !["distance", "heading", "turn_rate", "color", ...BOARD_Q].includes(x.slice(2))).map((x) => x.slice(2)) : [];
  const gestures = sim && ["when_motion", "motion_is", "side_up"].some((x) => n.types.has(x)) ? [["shaken", "Shake it"], ["tapped", "Tap it"], ["dropped", "Drop it"], ["turned over", "Turn it over"], ["moved", "Move it"]] : [];
  const flags = sim ? [["motion", "something moves", "cam_move"], ["faces", "a face is visible", "cam_faces"]].filter((x) => n.types.has(x[2])) : [];
  if (sim && n.needs.has("analog")) fakes.push("analog");
  if (sim && n.types.has("husky_where")) fakes.push(...new Set(blockFields(["husky_where"], "W").filter((w) => w !== "id").map((w) => "husky " + w)));
  if (sim && n.types.has("husky_count")) fakes.push("husky count"); if (sim && n.types.has("storm_km")) fakes.push("storm");
  if (sim) flags.push(...blockNumbers(["husky_sees"], "N").map((x) => ["husky " + x, `HUSKYLENS sees number ${x}`]));
  const some = (types, k, usual) => { const l = [...new Set(blockFields(types, k))]; return l.length ? l : usual; };
  const holds = !sim ? [] : [...(n.needs.has("gesture") ? some(["when_gesture"], "G", ["left", "right"]).map((x) => ["hand", x, `Gesture: ${x}`]) : []), ...(n.needs.has("voice") ? some(["when_heard"], "C", ["turn on the light"]).map((x) => ["heard", x, `Say “${x}”`]) : []),
    ...(n.needs.has("card") ? [["card", "04A1B2C3", "Show a card"], ["card", "7F3D5E21", "Show another card"]] : []), ...blockNumbers(["when_touch", "pad_touched"], "N").map((x) => ["pad " + x, 1, `Touch pad ${x}`]), ...(n.types.has("when_knob") ? [["pressed", 1, "Press the knob"]] : []), ...(n.types.has("when_lightning") ? [["lightning", 1, "Lightning"]] : [])];
  const noticed = sim && ["when_notice", "notice"].some((x) => n.types.has(x)) ? [...new Set(blockFields(["when_notice", "notice"], "S"))].map((id) => [id === "auto" ? "notice" : "notice " + id, cap(ownOf(id) ? `${ownOf(id).name}: ${entryOf(ownOf(id))?.says || "notices something"}` : "the on/off sensor notices something")]) : [];
  if (sim && ["q:magnet", "q:mag_x", "q:mag_y", "q:mag_z"].some((x) => n.needs.has(x))) flags.push(["a magnet", "a magnet is near"]);
  const key = JSON.stringify([BK.name, BK.running, sim, n.buttons, n.sliders, n.pins, fakes, flags, gestures, holds, noticed, n.needs.has("pad")]); if (key === controlsKey) return; controlsKey = key;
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
  if (fakes.some((q) => FAKE_RANGE[q]) || n.pins.length && sim || flags.length || gestures.length || holds.length || noticed.length) {
    const g = group("Pretend sensors"); if (BK.running && !programNeeds(bkSave()).needs.has("wheels")) g.append(html("hint", "Move something here, and see what the program does.", "p"));
    if (gestures.length) { const row = document.createElement("div"); row.className = "bk-btns"; for (const [value, name] of gestures) { const b = document.createElement("button"); b.className = "btn"; b.textContent = name; b.disabled = off; b.dataset.least = { shaken: 1200, dropped: 500, tapped: 200 }[value] || 900; hold(b, (on) => bkSend({ fake: "gesture", value: on ? value : null })); row.appendChild(b); } g.appendChild(row); }
    if (holds.length) { const row = document.createElement("div"); row.className = "bk-btns"; for (const [fake, value, name] of holds) { const b = document.createElement("button"); b.className = "btn"; b.textContent = name; b.disabled = off; b.dataset.least = 300; hold(b, (on) => bkSend({ fake, value: on ? value : null })); row.appendChild(b); } g.appendChild(row); }
    const R = FAKE_RANGE;
    for (const q of fakes) if (R[q]) {
      const mine = BK.meta.fakes?.[q], l = slider(g, FAKE_NAME[q]?.[0] || qInfo(q)[0], R[q][0], R[q][1], mine ?? R[q][2], FAKE_NAME[q] ? FAKE_NAME[q][1] : qInfo(q)[2], (value) => { l.classList.remove("auto"); setFake(q, value); }, true);
      l.dataset.fake = q; l.classList.toggle("auto", mine == null); l.title = "Move it to pretend a value. Double click: it changes by itself again."; l.ondblclick = () => { l.classList.add("auto"); setFake(q, null); };
    }
    for (const [k, name] of [...n.pins.map((p) => ["pin " + p, "pin " + p]), ...flags, ...noticed]) { const l = document.createElement("label"); l.className = "check"; l.innerHTML = `<input type="checkbox" ${BK.meta.fakes?.[k] ? "checked" : ""}><span></span>`; $("span", l).textContent = name; $("input", l).onchange = (e) => setFake(k, e.target.checked ? 1 : 0); g.appendChild(l); }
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
/** The limits a program compares a measurement with: {"temperature": [[">", 30]]} */
function limitsUsed() {
  const out = {}, add = (q, op, n) => { const v = n?.type === "num" ? +n.getFieldValue("NUM") : NaN; if (Number.isFinite(v)) (out[qInfo(q)[0]] ||= []).push([op, v]); };
  for (const b of BK.ws?.getAllBlocks(false) || []) { if (b.type === "when_sensor" || b.type === "sense_is") add(b.getFieldValue("Q"), b.getFieldValue("OP"), b.getInputTargetBlock("N")); if (b.type === "compare") { const a = b.getInputTargetBlock("A"); if (a?.type === "sense") add(a.getFieldValue("Q"), b.getFieldValue("OP"), b.getInputTargetBlock("B")); } } return out;
}
/** The big graph under a value: highest, lowest, the time, and the limit of the program. */
function bigGraph(k, h, unit) {
  const W = 300, H = 110, lim = (limitsUsed()[k] || []).map((x) => x[1]), v = h.map((x) => x[1]), lo0 = Math.min(...v), hi0 = Math.max(...v), near = lim.filter((x) => x >= lo0 - (hi0 - lo0 || 1) * 3 && x <= hi0 + (hi0 - lo0 || 1) * 3), lo = Math.min(lo0, ...near), hi = Math.max(hi0, ...near), t0 = h[0][0], dt = h[h.length - 1][0] - t0 || 1, y = (x) => (hi === lo ? H / 2 : H - 6 - ((x - lo) / (hi - lo)) * (H - 12)), ago = Math.round(dt / 1000), u = unit ? " " + unit : "";
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${near.map((x) => `<line class="lim" x1="0" x2="${W}" y1="${y(x).toFixed(1)}" y2="${y(x).toFixed(1)}"/>`).join("")}<polyline points="${h.map((p) => `${(((p[0] - t0) / dt) * W).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ")}"/></svg><div class="ax"><span>${ago >= 120 ? Math.round(ago / 60) + " minutes ago" : ago + " seconds ago"}</span><span>now</span></div><div class="ax b"><span>lowest ${text2(lo0)}${esc(u)}</span><span>highest ${text2(hi0)}${esc(u)}</span>${lim.length ? `<span class="lim">limit ${lim.map(text2).join(", ")}</span>` : ""}</div>`;
}
/** The unit of a value. One that the program shows under a name of its own keeps the unit of its sensor. null: it is no measurement */
const unitOf = (k, v, u) => { if (typeof v !== "number") return null; if (u === "show") { const q = quantityOf(k); return q ? qInfo(q)[2] : null; } return ["var", "list", "pin", "sent"].includes(u) ? null : u || ""; };
const valueNumber = (v, u) => (u === null ? text2(v) : text2(u === "cm" || Math.abs(v) >= 100 ? Math.round(v) : Math.round(v * 10) / 10));
const valueText = (k, v, u0) => { const u = unitOf(k, v, u0); return `${valueNumber(v, u)} ${u || ""}`.trim(); };
/** The names in the order of the program, all others after them */
function valueOrder() { const l = (BK.ws?.getBlocksByType("show", true) || []).map((b) => b.getInputTargetBlock("L")).filter((l) => l?.type === "txt").map((l) => l.getFieldValue("TEXT")); return (k) => { const i = l.indexOf(k); return i < 0 ? l.length : i; }; }
/** What is behind a value: its name is a measurement, or the program shows one under this name. "" for all others. */
function quantityOf(k) {
  const q = QUANTITIES.find((x) => x[0].toLowerCase() === k.toLowerCase()); if (q) return q[1];
  for (const b of BK.ws?.getBlocksByType("show", false) || []) { const x = b.getInputTargetBlock("X"), l = b.getInputTargetBlock("L"); if (x?.type === "sense" && l?.type === "txt" && l.getFieldValue("TEXT") === k) return x.getFieldValue("Q"); } return "";
}
let valuesT = 0;
function renderValues() {
  if (valuesT) return;
  valuesT = setTimeout(() => { valuesT = 0;
    const box = $("#bkValues"), wall = $("#bkWall"); wall.hidden = !BK.values.size || !isStill(); if (!wall.hidden && !wall.firstChild) { wall.innerHTML = `${ic("maximize")}<span class="grow">Show them in large</span>`; wall.onclick = valueWall; } drawWall();
    if (!BK.values.size) { box.innerHTML = ""; return; }
    const order = valueOrder(); for (const el of [...box.children]) if (!BK.values.has(el.dataset.k) || (el.className === "bk-graph" && BK.graph !== el.dataset.k)) el.remove();
    for (const l of $$("#bkControls .auto[data-fake]")) { const x = BK.values.get(qInfo(l.dataset.fake)[0])?.v; if (typeof x === "number") l.follow(x); }
    for (const [k, { v, u }] of BK.values) {
      let el = [...box.children].find((x) => x.dataset.k === k && x.className !== "bk-graph");
      if (!el) { el = document.createElement("div"); el.className = "bk-val"; el.dataset.k = k; const q = QUANTITIES.find((x) => x[0] === k), known = q ? qIcon(q[1]) : /^(pin|servo) /.test(k) ? "power" : u === "var" || u === "list" ? "box" : k === "driving" ? "move" : new RegExp(`\\b(${COLORS.map((c) => c[0]).join("|")}|faces?)\\b`).test(k) ? "camera" : ""; el.innerHTML = `${ic(known || "activity")}<span class="grow"></span><em></em><b></b>`; el.onclick = () => { if ((BK.hist.get(k)?.length || 0) < 3) return; BK.graph = BK.graph === k ? "" : k; $$(".bk-graph", box).forEach((x) => x.remove()); renderValues(); }; $(".grow", el).textContent = known && known !== "box" ? cap(k) : k; $(".grow", el).title = k; const at = order(k); box.insertBefore(el, [...box.children].find((x) => x.className !== "bk-graph" && order(x.dataset.k) > at) || null); }
      const mean = meanHtml(quantityOf(k), v); $("b", el).textContent = valueText(k, v, u); if ((el.mean || "") !== mean) { el.mean = mean; $(".mean", el)?.remove(); $(".grow", el).insertAdjacentHTML("beforeend", mean); }
      const h = BK.hist.get(k), pin = /^pin \d+$/.test(k), servo = /^servo /.test(k) && typeof v === "number"; el.classList.toggle("lit", pin && (v === "on" || v === true || v > 0));
      $("em", el).innerHTML = pin ? '<i class="led"></i>' : servo ? `<svg class="servo" viewBox="0 0 60 34" aria-hidden="true"><path d="M6 30a24 24 0 0 1 48 0"/><line x1="30" y1="30" x2="${(30 - 22 * Math.cos((v * Math.PI) / 180)).toFixed(1)}" y2="${(30 - 22 * Math.sin((v * Math.PI) / 180)).toFixed(1)}"/></svg>` : h && h.length > 2 ? spark(h) : ""; el.classList.toggle("can", !!h && h.length > 2 && !servo);
      if (BK.graph === k && h?.length > 2) { const g = $(".bk-graph", el.parentNode) || html("bk-graph", ""); if (el.nextSibling !== g) el.after(g); g.dataset.k = k; g.innerHTML = bigGraph(k, h, unitOf(k, v, u) || ""); }
    }
    $("#bkIdle").hidden = true;
  }, 120);
}
/** A program for the sensors that are there: shows them, saves them, and warns where a limit is known. "": there are none. */
function stationText(inv = BK.inv) {
  const have = QUANTITIES.map((x) => x[1]).filter((q) => inv?.sources?.[q]?.some((s) => !String(s.id).startsWith("topic:")) && !BOARD_Q.includes(q) && !AXIS_Q.includes(q)), quick = ["turn_rate", "shake", "gforce", "tilt_fb", "tilt_lr", "person_dir", "person_speed"], calm = have.filter((q) => !quick.includes(q)), n = (q) => qInfo(q)[0];
  const warn = { co2: ["above 1200", "Open a window"], tvoc: ["above 750", "Open a window"], voc_index: ["above 250", "Open a window"], dust: ["above 35", "The air is dusty"], moisture: ["below 30", "The plant is thirsty"], humidity: ["above 70", "It is too damp"], uv: ["above 6", "Stay in the shade"] };
  const l = (calm.length ? calm : have).flatMap((q) => { const s = inv.sources[q].filter((x) => !String(x.id).startsWith("topic:")); return s.length < 2 ? [{ q, x: n(q), name: n(q) }] : s.map((x, i) => ({ q, x: `${n(q)} from "${x.id}"`, many: 1, name: `${n(q)}, ${s.some((y) => y !== x && y.label === x.label) ? `${i + 1}: ` : ""}${x.label.replace(/"/g, "")}` })); });
  return l.length ? [`every 2 seconds\n${l.map((r) => `    show ${r.x} as "${r.name}"`).join("\n")}`, `every 60 seconds\n${l.map((r) => `    save ${r.x} to file "my sensors"`).join("\n")}`, ...l.filter((r) => warn[r.q]).map(({ q, x, many, name }) => (many ? `when ${x} is ${warn[q][0].replace("above", "greater than").replace("below", "less than")}\n    pop up "${name}: ${warn[q][1]}"` : `when ${x} goes ${warn[q][0]}\n    pop up "${warn[q][1]}"`))].join("\n\n") : "";
}
/** What the program has saved: how much, and a button that shows it. */
function fileRow() {
  const box = $("#bkFile"), f = BK.file; box.hidden = !f; if (!f) return;
  box.innerHTML = `${ic("list")}<span class="grow">${esc(f.name)}<small>${f.lines ? `${f.lines} ${f.lines === 1 ? "line" : "lines"} saved` : "Saving"}</small></span><button class="btn sm">Show</button>`; $("button", box).onclick = () => showTable(f.name, f.mode);
}
function logLine(t, level = "say") {
  const box = $("#bkLog"), d = document.createElement("div"); d.className = "l-" + level; d.textContent = t; box.appendChild(d); while (box.children.length > 200) box.firstChild.remove(); box.scrollTop = box.scrollHeight; $("#bkIdle").hidden = true;
}
/* =====================================================================
   What is connected (shown on the Robot page)
   ===================================================================== */
let invBusy = null;
/** ask: somebody is adding a sensor, so questions are allowed that an Arduino could take for an order. */
async function loadInventory(announce = false, ask = false) {
  if (!S.connected) return null; if (invBusy) return invBusy;
  invBusy = (async () => {
    const before = BK.inv ? new Set(connectedQuantities()) : null; refreshPage();
    try {
      const no = autoNo; BK.inv = BK.lastInv = await api("/api/blocks/inventory" + (ask ? "?ask=1" : "")); setAuto(BK.inv.autostart_running, no); rememberFace(BK.inv); refreshAll(); checkAutostartCopy().catch(() => {}); offerSetup();
      const fresh = before ? connectedQuantities().filter((q) => !before.has(q) && !BOARD_Q.includes(q)) : [];
      if (fresh.length) toast(`New: ${fresh.map((q) => qInfo(q)[0]).join(", ")}`, `Found ${BK.inv.sources[fresh[0]][0].label}. Its blocks are under “My robot”.`, { type: "success", actions: [{ label: "Show the blocks", run: showMyRobot }] });
      else if (announce) toast("Looked again", connectedQuantities().length ? `Connected: ${connectedQuantities().map((q) => qInfo(q)[0]).join(", ")}.` : "No new sensors. Check the wires and that the sensor has power.", { type: "success" });
      if (BK.ws) { BK.ws.refreshToolboxSelection(); BK.ws.getAllBlocks(false).forEach((b) => { for (const f of b.getFields()) if (SmartField && f instanceof SmartField) f.forceRerender(); if (b.type === "sense") showSource(b); }); }
    } catch (e) { if (S.connected) toastErr(e, "Could not look at the robot's devices"); }
    finally { invBusy = null; linkChanged(); }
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
async function showMyRobot() { await showScreen("program"); const t = BK.ws.getToolbox(), it = t.getToolboxItems().find((x) => x.getName?.() === MY_ROBOT[1]); if (it) t.setSelectedItem(it); }
document.addEventListener("studio:connected", () => { BK.inv = null; syncToolbox(); renderLive(); linkChanged(); setTimeout(() => loadInventory(), 2600); });
onEvent("hardware", (m) => { if ((m.added?.length || m.removed?.length) && !(BK.running && BK.runMode === "robot")) setTimeout(() => loadInventory(), 800); renderDevices(); });
onEvent("status", () => { if (S.connected) return; if (BK.inv) { BK.inv = null; syncToolbox(); refreshAll(); } renderLive(); });      // the place to run stays the robot
document.addEventListener("studio:exit", (e) => { if (["blocks_deps", "install_ros"].includes(e.detail.kind) && e.detail.code === 0) loadInventory(); });
async function installHelpers(packages, thenRun) {
  if (installBusy()) return; S.installing = true; let j; try { j = await startJob({ kind: "blocks_deps", packages }); } finally { S.installing = false; } if (!j) return;
  const r = await waitForJob(j.id); if (r.code === 0) { await loadInventory(); toast("Helpers installed", "", { type: "success", actions: thenRun ? [{ label: "Run the program", run: () => runProgram() }] : undefined }); }
}
/* =====================================================================
   Type what the robot should do
   ===================================================================== */
/** A row for a sensor of the catalogue. */
const sensorRow = (s) => ({ do: () => addSensor("", { sensor: s }), t: s.name, hint: numbersOf(s)[0] || "sensor", icon: sensorIcon(s) });
const INTO_GAP = "Drop it into a gap of another block";
/** Put a block where it makes sense: under the selected block, else at the end of the start stack. A value waits below everything. */
function addNode(json) {
  const d = DEF[json.type], ws = BK.ws; Blockly.Events.setGroup(true);
  try {
    const m = ws.getMetricsManager().getViewMetrics(true), low = ws.getTopBlocks(false).length ? ws.getBlocksBoundingBox().bottom + 36 : 24, b = Blockly.serialization.blocks.append({ ...json, x: d.hat || d.out ? 28 : m.left + m.width / 3, y: d.hat || d.out ? low : m.top + m.height / 3 }, ws, { recordUndo: true });
    if (!d.hat && !d.out) {
      let sel = Blockly.getSelected(); sel = sel && sel.type && DEF[sel.type] && sel.workspace === ws && sel !== b ? sel : null; while (sel && DEF[sel.type].out) sel = sel.getParent();
      let c = null;
      const deepest = (con) => { while (con?.targetBlock()) { const t = con.targetBlock(); if (!t.nextConnection) return null; con = t.nextConnection; } return con; };
      if (sel && sel !== b) { const inp = sel.getInput("DO"); c = inp && (DEF[sel.type].hat || !inp.connection.targetBlock()) ? deepest(inp.connection) : sel.nextConnection; }
      if (!c) { let hat = ws.getTopBlocks(true).find((x) => x.type === "when_start"); if (!hat) hat = Blockly.serialization.blocks.append({ type: "when_start", x: 28, y: 24 + (ws.getTopBlocks(false).length > 1 ? ws.getBlocksBoundingBox().bottom : 0) }, ws, { recordUndo: true }); c = deepest(hat.getInput("DO").connection); }
      if (c) c.connect(b.previousConnection);
    }
    keepApart(); Blockly.common?.setSelected ? Blockly.common.setSelected(b) : b.select?.(); setTimeout(() => ws.centerOnBlock(b.id, true), 40);
    changed();      // now: the canvas tells it when the page is drawn, and until then another program may be open
    if (d.out && blocksActive()) toast(INTO_GAP, "", { timeout: 5000 }); return b;
  } catch (e) { toastErr(e, "Could not add that block"); } finally { Blockly.Events.setGroup(false); }
}
const chainWords = (n) => { const out = []; for (let b = n; b; b = b.next?.block) out.push(oneLine(toWords({ blocks: { blocks: [{ ...b, next: undefined }] } }))); return out.join("  +  "); };
const oneLine = (w) => w.trim().replace(/\b(then|else)\n\s*/g, "$1 ").replace(/\n\s*/g, "  ›  ");
/** The blocks somebody may mean, best first. #bkSay and the search both use it, so they give the same answers.
    {sure, head: a line above the list, node: what the whole sentence says or null, list: [{n: the block, t: its words, cat: its group}]} */
function ideasFor(q) {
  q = q.trim(); if (!q) return { sure: false, head: "", node: null, list: [] };
  const u = Lang.understand(q, langOpts()), list = [], add = (n, t) => { if (!list.some((x) => x.t === t)) list.push({ n, t, cat: DEF[n.type]?.cat }); };
  const quick = speedIdea(q); if (quick) return { sure: false, head: "", node: null, list: [quick] };
  const m = Lang.quantity(q, true); if (m && !(u.sure && /\s/.test(q) && DEF[u.node.type].out !== "num")) { for (const [t, n] of usesFor(m)) list.push({ n, t: cap(t), cat: DEF[n.type]?.cat }); return { sure: false, head: "", node: null, list }; }      // one measurement: what people do with it
  if (u.node) add(u.node, chainWords(u.node)); for (const x of (u.ideas || []).slice(0, 6)) add(x.node, oneLine(x.words));
  if (u.sure && !/\s/.test(q)) for (const d of Lang.search(q)) if (list.length < 5 && !d.op && !d.hideWords && !["def", "call", "motor_pins"].includes(d.id)) { const n = newBlock(d.id); add(n, chainWords(n)); }      // one word: show what else there is
  const head = u.node ? [u.sure ? "" : u.readAs ? "I read this as" : "I'm not sure. Did you mean", u.note].filter(Boolean).join(". ") : "I'm not sure. Did you mean";
  return { sure: !!(u.node && u.sure), head: list.length && head ? head + (/[.?!]$/.test(head) ? "" : ":") : "", node: u.node || null, list };
}
/** "go faster", "speed 80": changes the speed in the program that is open. A row with do() instead of a block, or null. */
function speedIdea(q) {
  const t = q.toLowerCase().trim(), m = t.match(/^(?:please )?(?:make it |go |drive |be |a bit |much |robot )*(faster|slower|fast|slow)(?: please)?$|^(speed up|slow down)$|^(?:set |change )?(?:the )?speed(?: to)? (\d{1,3})(?: ?%)?$/); if (!m || !BK.ws) return null;
  const of = (b) => { const x = b.getInput("S") && WHEEL_SPEED.has(b.type) && b.getInputTargetBlock("S"); return x?.type === "num" ? x : null; }, sel = Blockly.getSelected(), all = (sel && of(sel) ? [sel] : BK.ws.getAllBlocks(false)).map(of).filter(Boolean); if (!all.length) return null;
  const now = Math.round(+all[0].getFieldValue("NUM")), up = /fast|up/.test(m[1] || m[2] || ""), to = m[3] ? Math.min(100, +m[3]) : up ? Math.min(100, now + 20) : Math.max(10, now - 20); if (to === now) return null;
  return { t: `Change the speed: ${now} % to ${to} %`, cat: "move", do: () => { Blockly.Events.setGroup(true); for (const x of all) x.setFieldValue(String(m[3] ? to : Math.max(10, Math.min(100, Math.round(+x.getFieldValue("NUM")) + to - now))), "NUM"); Blockly.Events.setGroup(false); changed(); toast(`Speed: ${to} %`, "", { timeout: 2500 }); } };
}
const WHEEL_SPEED = new Set(DEFS.filter((d) => (d.cat === "move" || d.wheels) && d.args.S && /\{S\} %/.test(d.text)).map((d) => d.id));
/** Three sentences this robot can do, for the empty field. */
function trySentences() {
  const inv = BK.mode === "robot" ? BK.inv : null, wheels = !inv || (inv.robot ? inv.robot.drive?.kind !== "none" : inv.ros), has = (q) => !inv || !!inv.sources[q]?.length;
  return [wheels && "drive forward 30 cm", has("distance") && (wheels ? "if distance is less than 20 then stop driving" : 'if distance is less than 20 then say "Stop"'), 'say "Hello"', has("temperature") && "show temperature", (!inv || inv.cameras.length) && "wait until the camera sees red", `turn pin ${freePins(inv)[0] || 11} on`, "beep"].filter(Boolean).slice(0, 3);
}
function initQuick() {
  const inp = $("#bkSay"), box = $("#bkIdeas"); let ideas = [], sel = 0;
  const row = (x, i) => {
    const d = document.createElement("button"); d.dataset.i = i; d.id = "bkIdea" + i; d.className = "mi" + (i === sel ? " on" : ""); d.setAttribute("role", "option"); d.tabIndex = -1;
    d.innerHTML = `${x.n || x.cat ? groupTile(x.cat) : plainTile(x.icon || (x.ex ? "blocks" : "puzzle"))}<span class="grow t"></span><small></small>`; $(".t", d).textContent = x.t; $("small", d).textContent = x.hint; d.onmousedown = (e) => { e.preventDefault(); take(x); }; box.appendChild(d);
  };
  const show = () => {
    const q = inp.value.trim(), a = ideasFor(q); ideas = a.list.map((x, i) => ({ ...x, hint: !i && a.sure ? "Enter adds it" : CATS.find((c) => c[0] === x.cat)?.[1] || "" })); sel = a.sure ? 0 : -1; let head = a.head;
    if (!q) { ideas = trySentences().map((t) => { const n = Lang.understand(t, langOpts()).node; return n && { n, t, cat: DEF[n.type]?.cat, hint: "" }; }).filter(Boolean); head = "Try"; }
    else {
      const parts = !a.sure || looksLikeNumber(q) ? findSensors(q) : [], numbered = looksLikeNumber(q); if (numbered && (parts.length || /^(?:sen|dfr)/i.test(q))) { ideas = parts.slice(0, 4).map(sensorRow); if (!ideas.length) ideas = [{ do: () => addSensor(q), t: `I don’t know ${q}. Tell me what it is`, hint: "Add a sensor", icon: "plus" }]; head = ""; } else if (!a.sure) ideas.push(...parts.slice(0, 2).map(sensorRow));
      const ex = BLOCK_EXAMPLES.find((e) => q.length > 3 && e.title.toLowerCase().includes(q.toLowerCase())); if (ex) ideas.splice(a.node ? 1 : 0, 0, { ex, t: ex.title, hint: "example program" });
      if (!a.node && !numbered && !ideas.some((x) => x.do || x.n) && /^[a-z][\w ]{1,20}$/i.test(q) && q.split(" ").length <= 3 && okName(q)) ideas.push({ make: q, t: `Make a new block called “${q}”`, hint: "My blocks" });
    }
    box.hidden = false; box.innerHTML = !ideas.length ? `<div class="none">I don't know that yet. Try words like drive, turn, wait, if, distance, camera, pin.</div>` : head ? `<div class="none">${esc(head)}</div>` : "";
    ideas.forEach(row); if (q && q.split(/\s+/).length < 3) box.insertAdjacentHTML("beforeend", '<div class="none">Or a whole sentence: if distance is less than 20 then stop</div>'); mark();
  };
  const hide = () => { box.hidden = true; ideas = []; sel = -1; mark(); };
  const mark = () => { for (const c of $$("button", box)) { const on = +c.dataset.i === sel; c.classList.toggle("on", on); c.setAttribute("aria-selected", String(on)); if (on) c.scrollIntoView({ block: "nearest" }); } inp.setAttribute("aria-expanded", String(!box.hidden)); sel >= 0 ? inp.setAttribute("aria-activedescendant", "bkIdea" + sel) : inp.removeAttribute("aria-activedescendant"); };
  const take = (x) => { if (x.do) x.do(); else if (x.ex) loadExample(x.ex); else if (x.make) { addNode({ type: "def", fields: { F: x.make } }); addNode(newBlock("call", { F: x.make })); } else addNode(x.n); inp.value = ""; inp.focus(); hide(); };
  const loadExample = async (ex) => { if (!(await mayLeave())) return; if (BK.running || BK.launching) await stopProgram(); loadProgram(await freeName(ex.title), LangProgram(ex.text)); setTimeout(saveProgram, 80); };
  inp.setAttribute("role", "combobox"); inp.setAttribute("aria-controls", "bkIdeas"); inp.setAttribute("aria-autocomplete", "list"); box.setAttribute("role", "listbox"); box.setAttribute("aria-label", "Ideas");
  const wide = (on) => { inp.closest(".bk-quick").classList.toggle("open", on); inp.placeholder = on ? "Find a block, or say what the robot should do" : "Find or say it"; };
  inp.oninput = show; inp.onfocus = () => { wide(true); show(); }; inp.onblur = () => { hide(); wide(false); };
  inp.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); if (ideas[sel]) take(ideas[sel]); else if (ideas.length) { sel = 0; mark(); box.classList.remove("nudge"); void box.offsetWidth; box.classList.add("nudge"); } } else if (e.key === "Escape") { inp.value = ""; inp.blur(); } else if (["ArrowDown", "ArrowUp"].includes(e.key)) { e.preventDefault(); if (box.hidden) show(); if (!ideas.length) return; sel = sel < 0 ? (e.key === "ArrowDown" ? 0 : ideas.length - 1) : (sel + (e.key === "ArrowDown" ? 1 : ideas.length - 1)) % ideas.length; mark(); } };
}

/* ---------- the program in words ---------- */
function refreshWords() { BK.wordsEdited = BK.wordsOld = false; $("#bkToBlocks").disabled = true; $("#bkWordErrors").innerHTML = ""; $("#bkWords").value = toWords(bkSave()); }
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
  const old = bkSave(), sx = BK.ws.scrollX, sy = BK.ws.scrollY; exchanging(); Blockly.Events.setGroup(true);
  try { Blockly.serialization.workspaces.load(program, BK.ws, { recordUndo: true }); if (tidyUp) layout(); else BK.ws.scroll(sx, sy); }
  catch (e) { Blockly.serialization.workspaces.load(old, BK.ws); toastErr(e, "Could not change the blocks"); return false; } finally { Blockly.Events.setGroup(false); }
  changed(reason); return true;
}

/* ---------- program check: usual mistakes, with one-click fixes ---------- */
const noteKey = (n) => `${n.rule}:${n.block || ""}`;
function checkNow(p = bkSave()) { try { const real = BK.mode === "robot" && !!BK.inv; return check(p, { inv: real ? BK.inv : null, mode: real ? "robot" : "practice", world: currentWorld(), brake: brakeFor() }).filter((n) => n.level === "danger" || !(BK.meta.hush || []).includes(noteKey(n))); } catch (e) { console.error(e); return []; } }
function refreshCheck() {
  if (!BK.ws || BK.running || BK.ws.isDragging()) return;
  for (const n of BK.notes) BK.ws.getBlockById(n.block)?.setWarningText(null, "check");
  const empty = !BK.ws.getAllBlocks(false).length; BK.notes = empty ? [] : checkNow();
  const real = BK.notes.filter((n) => n.level !== "tip"), b = $("#bkCheck");
  for (const n of real) BK.ws.getBlockById(n.block)?.setWarningText(n.text, "check");
  for (const n of real) { const i = BK.ws.getBlockById(n.block)?.getIcon(Blockly.icons.IconType.WARNING); if (i) i.onClick = () => { $("#bkNotes").hidden = false; BK.noteFirst = n.block; renderNotes(); }; }      // the notes have the button that repairs it
  const bad = BK.notes.filter((n) => n.level === "danger").length, fix = real.length - bad, t = !BK.notes.length ? "Looks good" : bad ? `${bad} problem${bad === 1 ? "" : "s"}` : fix ? `${fix} thing${fix === 1 ? "" : "s"} to fix` : `${BK.notes.length} tip${BK.notes.length === 1 ? "" : "s"}`;
  b.disabled = false; b.setAttribute("aria-label", t); b.className = (bad ? "warn bad" : real.length ? "warn" : BK.notes.length ? "tips" : "ok"); b.innerHTML = `${ic(real.length ? "warn" : BK.notes.length ? "bulb" : "checkCircle")}<span>${t}</span>`; b.hidden = empty;
  if (!$("#bkNotes").hidden) renderNotes();
}
/** While it runs the same place says so, with the time from the first minute on. */
function runningNote() {
  const b = $("#bkCheck"); clearInterval(BK.clock); if (!BK.running) return;
  const show = () => { const s = BK.since ? Math.floor((Date.now() - BK.since) / 1000) : 0, t = "Running" + (s >= 60 ? ` ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` : ""); $("span + span", b).textContent = t; b.setAttribute("aria-label", t); };
  b.className = "run"; b.hidden = false; b.disabled = true; b.innerHTML = '<span class="spinner go"></span><span></span>'; show(); BK.clock = setInterval(show, 1000);
}
function toggleCheck() { const b = $("#bkNotes"); if (!b.hidden) return hideCheck(); b.hidden = false; renderNotes(); }
function hideCheck() { $("#bkNotes").hidden = true; }
function renderNotes() {
  const box = $("#bkNotes"); box.innerHTML = `<div class="row"><b class="grow">${BK.notes.length ? "I looked at your program" : "I looked at your program and found no mistakes."}</b><button class="icon-btn sm" title="Close" aria-label="Close">${icon("x")}</button></div>`; $(".icon-btn", box).onclick = hideCheck;
  const first = BK.noteFirst; BK.noteFirst = "";
  for (const n of [...BK.notes].sort((a, b) => (b.block === first && !!first) - (a.block === first && !!first))) {
    const d = document.createElement("div"); d.className = "bk-note " + n.level; d.innerHTML = `${ic(n.level === "tip" ? "bulb" : "warn")}<div><p></p><div class="row gap"></div></div>`; $("p", d).textContent = n.text;
    const add = (l, fn, cls = "") => { const b = document.createElement("button"); b.className = "btn sm " + cls; b.textContent = l; b.onclick = fn; $(".row", d).appendChild(b); };
    if (n.fix) add(n.fix.label, () => fixNote(n), "primary"); if (n.block) add("Show", () => showBlock(n.block)); if (n.level !== "danger") add("Leave it", () => { BK.meta.hush = [...(BK.meta.hush || []), noteKey(n)]; changed(); }, "ghost"); box.appendChild(d);
  }
}
function fixNote(n) {
  if (!checkNow().some((x) => noteKey(x) === noteKey(n))) return toast("That is already done", "The program has changed since then.");      // a second click, or an old line in the log
  if (replaceTree(applyFix(bkSave(), n.fix.ops), "fix")) { hideError(); setTimeout(() => showBlock(n.block), 60); }
}

/** Resolves with true when the blocks are what the words say. */
async function wordsToBlocks(toRun = false) {
  const r = checkWords(); if (r.errors.length) { const d = $("#bkWordErrors .bk-werr"); d.scrollIntoView({ block: "center" }); d.classList.remove("nudge"); void d.offsetWidth; d.classList.add("nudge"); return false; }
  if (BK.wordsOld && !(await confirmModal("Replace the newer blocks?", "This program was changed in another window. Your text does not have those changes. The blocks you replace are kept under Earlier versions.", { okLabel: "Replace" }))) return;
  if (!replaceTree(r.program, "words", true)) return false; refreshWords(); if (toRun !== true || r.notes?.length) toast("Turned into blocks", (r.notes || []).join(" "), { type: "success", timeout: r.notes?.length ? 7000 : 1800 });
  return true;
}
function showPython() { modal({ icon: "fileCode", title: "The Python behind your blocks", subtitle: "For the curious. The blocks write this for you.", wide: true, body: `<pre class="bk-pre">${esc(pythonOf(bkSave()).replace(/^ *at\(.*\)\n/gm, ""))}</pre>`, actions: [{ label: "Close", primary: true, value: 1 }] }); }

/* ---------- background tasks (installing, building) while on the blocks screen ---------- */
const taskText = {};
onEvent("start", (m) => { if (blocksActive()) showTask(m.job, "starting…"); });
onEvent("out", (m) => { if (!blocksActive()) return; const j = S.jobs.get(m.job); if (!j) return; const l = stripAnsi(new TextDecoder().decode(unb64(m.data))).split("\n").map((x) => x.trim()).filter(Boolean).pop(); if (l) { taskText[j.id] = l; showTask(j, l); } });
document.addEventListener("studio:exit", (e) => { const j = e.detail, b = $("#bkTask"); if (b.dataset.id !== String(j.id)) return; if (j.code === 0) setTimeout(() => { if (b.dataset.id === String(j.id)) b.hidden = true; }, 2500); showTask(j, j.code === 0 ? "Done" : "It didn't work: " + (S.hintsByJob.get(j.id)?.[0]?.text || taskText[j.id] || `code ${j.code}`), true); });
function showTask(j, line, ended) {
  const b = $("#bkTask"); b.hidden = false; b.dataset.id = j.id; b.innerHTML = `${ended ? ic(j.code === 0 ? "checkCircle" : "alert", "ic", `color:var(--${j.code === 0 ? "good" : "bad"})`) : '<span class="spinner"></span>'}<div><b></b><span></span></div><button class="btn sm ghost" data-a="d">Details</button><button class="icon-btn sm" data-a="x" title="Hide" aria-label="Hide">${icon("x")}</button>`;
  $("b", b).textContent = j.title; $("div span", b).textContent = line; $("[data-a=x]", b).onclick = () => b.hidden = true; $("[data-a=d]", b).onclick = () => { selectJob(j.id); showScreen("tools"); showPanel("output"); };
}

/** Keys of this screen, called by the key handler in shell.js. Returns what to do, or nothing. */
function programKey(e, typing) {
  if (e.key === "F5") return () => { if (!e.repeat) runProgram(); };      // a held key is one Run
  if (e.key === "F2") return editName;
  if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey) return () => $("#bkSay").focus();
}
