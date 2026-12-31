/* ODROID ROS Studio - the Robot page: what the robot has, how it is set up, its pins.
   One click listener for the page: buttons carry data-a, what they do stands in RP_DO. */
"use strict";

const TRY_NAME = "Trying the sensors";      // the "run" event brings it back, also after a reload
/** sig: what the page shows now. old: name of the program whose copy on the robot is older. job: {id, title, line, ended, code} of what is being installed or fixed. */
const RP = { sig: "", old: "", oldAt: 0, job: null, since: 0, trying: false, why: "", saving: false };
const tryingSensors = () => RP.trying || (BK.running && BK.runMode === "robot" && BK.runName === TRY_NAME);
/** A program runs on the robot, or starts there: it takes no new settings then. */
const robotLocked = () => programBusy() && (BK.running ? BK.runMode : BK.mode) === "robot" || tryingSensors();
const lockAttr = (off = robotLocked()) => (off ? 'disabled title="Stop the program first."' : "");

/* =====================================================================
   What the robot has
   ===================================================================== */
const Q_ICONS = { distance: "ruler", temperature: "thermo", light: "bulb", battery: "power", voltage: "power", current: "power", voltage2: "power", current2: "power", voltage3: "power", current3: "power", latitude: "pin", heading: "compass", magnet: "magnet", people: "person", person_dist: "person", person_dir: "person", person_speed: "person", hottest: "thermo", co2: "cloud", tvoc: "cloud", dust: "cloud", gas: "cloud", gforce: "move", moisture: "drop", ph: "drop", tds: "drop", turbidity: "drop", ec: "drop", water_o2: "drop", orp: "drop", water_press: "drop", sound: "sound", wind: "wind", uv: "bulb", angle: "loop", level: "activity", breath: "wind", heart: "activity", spo2: "activity", weight: "box", rain: "drop", rain_hour: "drop", voc_index: "cloud", ...Object.fromEntries(GAS_Q.map((q) => [q, "cloud"])) };
const qName = (q) => (q === "color" ? "colour" : qInfo(q)[0]);
/** A short name for a device by what it measures. */
function thingTitle(qs, says) {
  const has = (...l) => l.every((q) => qs.includes(q)), gas = qs.find((q) => GAS_Q.includes(q)); if (says) return "Yes or no"; if (gas) return cap(qName(gas));
  return has("gforce") ? (has("heading") ? "Movement, tilt and compass" : "Movement and tilt") : has("people") ? "People" : has("latitude") ? "Place (GPS)" : has("heading") ? (has("magnet") ? "Compass and magnets" : has("tilt_fb") ? "Tilt and compass" : "Compass") : has("co2", "tvoc") ? "Air quality" : has("temperature", "humidity") && qs.length < 4 ? (has("pressure") ? "Weather" : "Temperature and humidity") : has("voltage", "current") ? "Voltage and current" : cap(qs.slice(0, 3).map(qName).join(", "));
}
/** What people do with a device: [[label, node]]. Complete pieces of a program first. */
function thingUses(t) {
  const many = (q) => (BK.inv?.sources?.[q] || []).length > 1, src = (q) => (many(q) ? t.src : "auto"), say = (type, fields, text) => ({ type, fields, inputs: { DO: { block: newBlock("say", {}, { X: { shadow: { type: "txt", fields: { TEXT: text } } } }) } } }), show = (q) => usesFor(q, src(q))[0], qs = t.qs.filter((q) => !AXIS_Q.includes(q));
  if (t.qs.includes("grav_x")) return [["When it gets shaken", say("when_motion", { E: "shaken" }, "Hey!")], ["When it gets moved", say("when_motion", { E: "moved" }, "Somebody moves me.")], ["When it is turned over", say("when_motion", { E: "turned over" }, "Help!")], show("tilt_fb"), show("tilt_lr"), ...(qs.includes("heading") ? [show("heading")] : []), ["Is it standing still?", { type: "motion_is", fields: { E: "still" } }]];
  if (qs.includes("people")) return [["When somebody comes", say("when_person", { E: "comes" }, "Hello!")], ["When somebody leaves", say("when_person", { E: "leaves" }, "Goodbye!")], show("people"), ...["person_dist", "heart", "breath"].filter((q) => qs.includes(q)).map(show), ["Is somebody here?", { type: "person_here" }]];
  if (qs.includes("magnet")) return [["When a magnet comes near", say("when_magnet", { E: "near" }, "A magnet!")], ...(qs.includes("heading") ? [show("heading"), ["The compass point (north, east …)", { type: "compass_point" }]] : [])];
  return qs.length === 1 ? usesFor(qs[0], src(qs[0]), t.own ? t.label : "") : [...qs.slice(0, 4).flatMap((q) => usesFor(q, src(q)).slice(0, qs.length > 2 ? 1 : 2)), ...(qs.length > 2 ? qs.slice(0, 3).map((q) => usesFor(q, src(q))[1]) : [])];
}
/** What people do with the sensors that think: need -> {icon, does, uses} */
const EXTRA_USES = Object.fromEntries([["gesture", "activity", "gestures", ["When a gesture is made", "when_gesture"], ["The last gesture", "last_gesture"]], ["voice", "sound", "spoken commands", ["When it hears a command", "when_heard"], ["The last spoken command", "last_heard"]],
  ["husky", "camera", "faces, lines, colours, objects, tags", ["Choose what it looks for", "husky_look"], ["Does it see number 1?", "husky_sees"], ["Where is it?", "husky_where"]], ["card", "key", "cards", ["When a card is shown", "when_card"], ["The number of the card", "card_no"]],
  ["touchpad", "power", "touch pads", ["When a pad is touched", "when_touch"], ["Is a pad touched?", "pad_touched"]], ["knob", "power", "a press", ["When the knob is pressed", "when_knob"]], ["lightning", "warn", "lightning", ["When lightning strikes", "when_lightning"], ["How far away is the storm?", "storm_km"]]]
  .map(([need, icon, does, ...uses]) => [need, { icon, does, uses }]));
/** One entry per device: {icon, name, small, uses: [[label, block, fields] or [label, node]] (what + offers), qs (what it measures), title (short), label (its own name), own (its id in robot.sensors), says (an on/off sensor), reads (see sensorsCode()), wire (it hangs on the I2C pins), part (its place in the named pins), setup (the key of a small board)} */
function robotThings(inv = BK.inv) {
  const out = [], by = new Map(), ahead = frontId(inv), have = inv.sources || {}, found = {};
  const read = (q, s) => {      // one key for each: two sensors can measure the same
    const base = have[q].length > 1 ? `${qName(q)}, ${s.label}` : qName(q); found[base] = (found[base] || 0) + 1;
    return { key: found[base] > 1 ? `${base} ${found[base]}` : base, q, id: s.id, unit: q === "color" ? "" : qInfo(q)[2] };
  };
  for (const q of [...QUANTITIES.map((x) => x[1]).filter((x) => !BOARD_Q.includes(x)), "color"]) for (const s of have[q] || []) {
    if (String(s.id).startsWith("lidar:")) continue; const k = String(s.id).split("#")[0] + "|" + s.label, wire = k.startsWith("i2c:");
    if (!by.has(k)) { by.set(k, { icon: Q_ICONS[q] || "activity", names: [], small: s.label, label: s.label, wire, uses: [], reads: [], qs: [], src: s.id, ...(k.startsWith("own:") ? { own: k.split("|")[0].slice(4) } : {}) }); out.push(by.get(k)); }
    const t = by.get(k); t.qs.push(q); if (GAS_Q.includes(q)) t.icon = Q_ICONS[q]; if (!AXIS_Q.includes(q)) { t.names.push(qName(q)); t.reads.push(read(q, s)); } if (s.id === ahead) t.small += ", looks ahead";
  }
  for (const [need, l] of Object.entries(inv.extras || {})) for (const s of l) {      // things that are no measurement: gestures, spoken words, cards ...
    const x = EXTRA_USES[need]; if (!x) continue; let t = out.find((y) => y.src === s.id);
    if (!t) out.push(t = { icon: x.icon, names: [], small: s.label, label: s.label, wire: String(s.id).startsWith("i2c:"), uses: [], reads: [], qs: [], src: s.id });
    t.names.push(x.does); t.more = [...(t.more || []), ...x.uses];
  }
  for (const x of inv.switches || []) { const says = SENSOR["pin:" + x.kind]?.says || "it notices something", o = ownOf(x.id); out.push({ icon: sensorIcon({ how: "pin", says }), names: [`notices when ${says}`], small: x.label, label: x.label, qs: [], says, own: x.id.slice(4), uses: usesForSwitch(x.id, says), reads: [{ key: x.label, sw: x.id }], place: o ? placeOf(o) : "" }); }
  for (const t of out) { t.name = cap(t.names.join(", ")); t.title = t.says ? t.label : t.qs.length ? thingTitle(t.qs) : cap(t.names[0]); if (t.own && !t.says) t.place = ownOf("own:" + t.own) ? placeOf(ownOf("own:" + t.own)) : ""; if (t.place) t.small += `, ${t.place}`; if (!t.says) t.uses = [...(t.more || []), ...(t.qs.length ? thingUses(t) : [])]; }
  const more = (list, fn) => (list || []).forEach((x) => out.push({ uses: [], reads: [], ...fn(x) })), many = (list, x, words) => (list.length > 1 ? `${x.label}, ${words}` : words);
  more(inv.cameras, (x) => ({ icon: "camera", name: "Camera", small: many(inv.cameras, x, "colours, faces, movement"), uses: [["sees a colour", "cam_sees"], ["number of faces", "cam_faces"], ["sees movement", "cam_move"], ["follow a colour", "follow_color"]] }));
  more(inv.lidars, (x) => {
    const id = "lidar:" + x.id, s = (have.distance || []).find((y) => y.id === id);
    return { icon: "radar", name: "Laser scanner", small: many(inv.lidars, x, "distance all around") + (id === ahead ? ", looks ahead" : ""), uses: [["distance", "lidar"], ["drive around and avoid things", "explore"], ["follow the wall", "follow_wall"]], reads: s ? [read("distance", s)] : [] };
  });
  more(inv.pads, (x) => ({ icon: "gamepad", name: "Controller", small: x.label, uses: [["drive with it", "pad_drive"], ["when a button is pressed", "when_pad"], ["how far a stick is moved", "pad_axis"]] }));
  more(inv.displays, (x) => ({ icon: "screen", name: "Display", small: x.label, wire: true, uses: [["write", "display"]] }));
  if (inv.servos?.length) more([inv.servos], (l) => ({ icon: "cpu", name: "Servo board", wire: true, small: `${l.length} servos`, uses: [["move a servo", "servo", { P: l[0].id }]] }));
  const boards = inv.boards || [], pathOf = (b) => S.hw?.devices?.find((d) => d.key === b.key)?.path;
  for (const s of (inv.serial || []).filter((x) => !["lidar", "gps", "microros", "radar", "tof", "air", "smart"].includes(x.kind))) {
    const known = Object.values(have).flat().map((x) => String(x.id)), names = (s.names || []).filter((n) => !known.includes(`serial:${s.path}#${n}`));      // the others are rows of their own
    if (s.kind === "values" ? !names.length : boards.some((b) => pathOf(b) === s.path)) continue;
    more([s], () => ({ icon: "usb", name: s.label, small: s.kind === "values" ? names.join(", ") : s.kind === "busy" ? "Used by another program right now." : "Quiet. Let it print lines like temp:21.5 and they become blocks.",
      ...(s.kind === "values" ? { uses: names.map((n) => [n, "serial", { V: n, P: s.path }]), reads: names.map((n) => ({ key: n, port: s.path, name: n })) } : {}) }));
  }
  more(boards.filter((b) => b.microros || !(inv.serial || []).some((s) => s.kind === "values" && s.path === pathOf(b))), (b) => ({ icon: "cpu", name: b.label, setup: b.microros ? "" : b.key,
    small: b.microros ? `Part of ROS${b.microros.node ? ` as “${b.microros.node}”` : ""}. Its values are under “My robot”.` : b.group === "mcu" ? "Can become part of the robot with micro-ROS." : "Can send its sensor values as blocks." }));
  const sensors = out.length; more((inv.robot?.parts || []).map((x, part) => ({ ...x, part })), (x) => ({ icon: "power", name: cap(x.name), small: `pin ${+x.pin}`, part: x.part, uses: [["turn it on or off", "pin_set", { P: String(x.pin) }]] }));
  out.empty = !sensors; return out;
}

/** Adds a block to the open program, from any screen. */
async function useBlock(id, fields = {}) {
  await freshEditor({ quiet: true }); addNode(newBlock(id, fields));
  if (screenNow() !== "program") toast(`Added to ${BK.name}`, DEF[id].out ? "Pull it into another block." : "", { timeout: 5000, actions: [{ label: "Show", run: () => showScreen("program") }] });
}
const useMenu = (uses) => uses.map(([label, id, fields]) => ({ label: cap(label), icon: "blocks", action: () => (typeof id === "object" ? useNode(id) : useBlock(id, fields)) }));

/** Runs a small program for a minute that only reads. No wheel and no pin is touched. The rows show what it says. */
async function trySensors() {
  if (!S.connected || tryingSensors()) return; if (programBusy()) return toast("A program is running", "Stop it first.", { type: "warn" });
  if (!BK.inv) await loadInventory(); const reads = BK.inv ? robotThings().flatMap((t) => t.reads) : []; if (!S.connected || programBusy()) return;
  if (!reads.length) return toast("No sensors found", "Plug one in, then press Look again.", { type: "warn" });
  RP.trying = true; RP.why = ""; BK.launching = (BK.launching || 0) + 1; const stops = BK.stops; runButton();
  try { const quiet = BK.noGallery; BK.noGallery = true; try { await ensureEditor(); } finally { BK.noGallery = quiet; } BK.values.clear(); BK.hist.clear(); if (BK.stops === stops) { await runCode(sensorsCode(reads), { name: TRY_NAME }); if (BK.stops !== stops) await stopProgram(); } }
  catch (e) { RP.why = e.message; }
  finally { BK.launching--; RP.trying = false; runButton(); }
}
let rpValuesT = 0;
function drawValues() {
  if (!tryingSensors()) return; const things = robotThings();
  const say = (r) => { const v = BK.values.get(r.key)?.v; return typeof v !== "number" ? (v === undefined ? "…" : text2(v)) : (["latitude", "longitude"].includes(r.q) ? v.toFixed(5) : String(Math.abs(v) >= 100 ? Math.round(v) : Math.round(v * 10) / 10)) + (r.unit ? " " + r.unit : ""); };
  for (const el of $$("#bkDevices .rp-vals")) el.innerHTML = (things[+el.dataset.i]?.reads || []).map((r, i, l) => `<span title="${esc(cap(r.key))}">${l.length > 1 ? `<small>${esc(cap(qName(r.q) || r.key))}</small>` : ""}<b>${esc(say(r))}</b>${meanHtml(r.q, BK.values.get(r.key)?.v)}</span>`).join("");
}
onEvent("blk", (m) => {
  if (m.t === "live" && !rpValuesT && screenNow() === "robot") rpValuesT = setTimeout(() => { rpValuesT = 0; drawValues(); }, 200);
  if (m.t === "error" && BK.runName === TRY_NAME) { RP.why = m.message; renderDevices(); }
});

/* =====================================================================
   Pins
   ===================================================================== */
const catColor = (id) => CATS.find((c) => c[0] === id)[2];
/** What every pin of the header is (also for the side panel of the Program screen): {n, kind: "power" | "taken" | "free" | "move" | "sense" | "camera" | "pins", text}. The last four are block groups, so they have a colour. */
function pinFacts(inv = BK.inv) {
  const r = inv.robot, notes = pinNotes(r), motors = r?.drive?.kind === "pins" ? [...(r.drive.left || []), ...(r.drive.right || [])].map(Number) : [], ultra = r?.ultra ? [+r.ultra.trig, +r.ultra.echo] : [];
  const buses = [...new Set((inv.i2c || []).map((d) => d.bus % 100))].sort((a, b) => a - b), wire = {}; [[3, 5], [27, 28]].forEach((two, i) => { const names = (inv.i2c || []).filter((d) => d.bus % 100 === buses[i]).map((d) => d.label); if (names.length) for (const n of two) wire[n] = [...new Set(names)].join(", "); });
  return Array.from({ length: 40 }, (_, i) => {
    const n = i + 1, p = (inv.pins || []).find((x) => +x.n === n);
    if (HEADER[n]) return { n, kind: "power", text: HEADER[n] === "AIN" ? "analog input, up to 1.8 V" : HEADER[n] };
    if (notes[n]) return { n, kind: motors.includes(n) ? "move" : ultra.includes(n) ? "sense" : "pins", text: notes[n] };
    if (wire[n]) return { n, kind: "camera", text: wire[n] };
    return !p || p.used ? { n, kind: "taken", text: SPECIAL_WORDS[n] || (p ? "in use" : "not usable") } : { n, kind: "free", text: p.note || "free" };
  });
}
function pinGrid(inv = BK.inv) {
  const all = pinFacts(inv), of = (k) => all.filter((p) => p.kind === k), words = (k) => [...new Set(of(k).map((p) => p.text))].join(", ");
  const key = [["move", "wheels"], ["sense", "distance"], ["camera", words("camera")], ["pins", words("pins")]].filter(([k]) => of(k).length).map(([k, t]) => `<span><i style="background:${catColor(k)}"></i>${esc(t)}</span>`);
  return `<div class="pins" role="group" aria-label="The 40 pins, pin 1 is at the top left">${all.map((p) => { const off = ["power", "taken"].includes(p.kind), say = `Pin ${p.n}: ${p.text}`; return `<button data-a="pin" data-pin="${p.n}" data-keep="pin-${p.n}" title="${esc(say)}" aria-label="${esc(say)}" ${off ? 'disabled class="pw"' : p.kind === "free" ? "" : `class="mine" style="background:${catColor(p.kind)}"`}>${p.kind === "power" ? (/^analog/.test(p.text) ? "AIN" : p.text) : SPECIAL_WORDS[p.n] && p.kind === "taken" ? (p.n === 3 ? "SDA" : "SCL") : p.n}</button>`; }).join("")}</div>
    <div class="key">${key.join("")}${of("free").length ? '<span><i class="free"></i>free</span>' : ""}<span><i class="off"></i>power, or taken</span></div>`;
}
const PIN_USES = [["Turn it on or off", "pin_set"], ["Blink it", "pin_blink"], ["Dim it", "pin_dim"], ["Servo", "servo"], ["Buzzer", "buzzer"], ["Button is pressed", "pin_button"], ["When the button is pressed", "when_pinbutton"]], SPECIAL_WORDS = { 3: "I2C data (SDA)", 5: "I2C clock (SCL)" };
/** Change and remove the name of a pin. i: its place in the list of named pins. */
const partItems = (i, off = robotLocked()) => [{ label: "Change the name", icon: "edit", disabled: off, action: () => editPart(i) }, { label: "Remove the name", icon: "x", disabled: off, action: () => robotChange({ parts: BK.inv.robot.parts.filter((_, k) => k !== i) }) }];
/** What can be done with a pin. Also used by the side panel of the Program screen. */
function pinMenu(btn, n) {
  const kind = pinFacts().find((p) => p.n === n)?.kind, part = (BK.inv?.robot?.parts || []).findIndex((x) => +x.pin === n), off = robotLocked(), wizard = (label, icon_, step) => ({ label, icon: icon_, disabled: off, action: () => robotWizard({ step }) });
  const uses = PIN_USES.map(([label, id]) => ({ label, icon: "blocks", action: () => useBlock(id, { P: String(n) }) }));
  const own = ownSensors().find((x) => +x.pin === n), items = own ? [...useMenu(usesForSwitch("own:" + own.id, entryOf(own)?.says || "")), "-", { label: "Change or remove the sensor", icon: "edit", disabled: off, action: () => addSensor("", { edit: own.id }) }] : kind === "move" ? [wizard("Test the wheels", "wheel", "wheels"), wizard("Change the pins", "edit", "pins")]
    : kind === "sense" ? [{ label: "Use the distance", icon: "blocks", action: () => useBlock("sense", { Q: "distance" }) }, "-", wizard("Change the pins", "edit", "sensor")]
    : kind === "camera" ? useMenu(robotThings().filter((t) => t.wire).flatMap((t) => t.uses)).slice(0, 10)
    : [...(part >= 0 ? partItems(part) : [{ label: "Give it a name", icon: "edit", disabled: off, action: () => editPart(-1, n) }]), "-", { label: "A sensor is connected here", icon: "plus", disabled: off, action: () => addSensor("", { how: "pin" }) }, ...uses];
  menuFor(btn, items, { title: `Pin ${n}`, label: `Pin ${n}` });
}

/* =====================================================================
   The page
   ===================================================================== */
/** Draws the page. Safe to call at any time; it does nothing when it already shows this. */
function renderRobotPage() {
  const page = $("#robotPage"); if (page.hidden) return;
  const b = myRobot(), head = $("#rpHead"), box = $("#bkDevices"); head.hidden = !b;
  if (!b) {      // no robot yet: the search of the first start
    RP.sig = ""; if (!HM.scan) startScan(true);
    if ($("#modalRoot .finding") && $(".first", box)) return;      // the same search is open as a dialog
    redraw(page, () => { head.innerHTML = ""; box.className = "rp-find"; box.replaceChildren(findRobot(false)); });
    if (HM.host && !HM.busy && document.activeElement === document.body) $("[name=password]", box)?.focus(); return;      // the button that was pressed is gone
  }
  const state = linkOf(b), top = headHtml(b, state), body = S.connected ? devicesHtml() : `<div class="card list rp-off">${rpRow({ a: "address", icon: "plug", name: "Change address or user", small: `${b.user || ""}@${b.host || ""}` })}</div>`, sig = [state, S.link?.text, top, body].join("|");
  if (sig !== RP.sig) {
    const at = MENU.open && page.contains(MENU.btn) ? MENU.btn.dataset.keep : "";
    redraw(page, () => { head.innerHTML = top; if (state === "ask") $(".rp-link", head).append(askPassword(b)); box.className = ""; box.innerHTML = body; });
    if (at) { const btn = $(`[data-keep="${CSS.escape(at)}"]`, page); if (btn) { MENU.btn = btn; btn.setAttribute("aria-expanded", "true"); btn.classList.add("on"); } }      // the open menu belongs to the new button
    RP.sig = sig; if (state === "ask" && document.activeElement === document.body && !$("#modalRoot").firstChild) $(".rp-link input", head)?.focus();      // the button that was pressed is gone
  }
  drawValues(); lookForOldCopy();
}
/** Everything below the header. Does nothing while another screen is shown. */
const renderDevices = () => renderRobotPage();

function headHtml(b, state) {
  const others = savedRobots().some((x) => x.id !== b.id), run = BK.running && BK.runMode === "robot", words = state === "on" && run ? (tryingSensors() ? "Connected, trying the sensors" : `Connected, running <b>${esc(runningName())}</b>`) : state === "on" && autoRuns() ? `<b>${esc(autoRuns())}</b> is running. It started with ${esc(robotLabel(b))}.` : state === "busy" ? "Connecting" : state === "ask" ? "Type its password to connect." : state === "failed" ? "Does not answer" : LINK_WORDS[state];
  const link = { off: `<button class="btn primary" data-a="connect" data-keep="connect">${ic("plug")}Connect</button>`, busy: `<button class="btn primary" disabled>${spin("Connecting")}</button><button class="link q" data-a="cancel" data-keep="cancel">Cancel</button>`,
    failed: `<p class="why" title="${esc(S.link?.all || "")}">${esc(S.link?.text || "")}</p><button class="btn primary" data-a="connect" data-keep="connect">${ic("refresh")}Try again</button>`, lost: '<button class="link q" data-a="giveup" data-keep="giveup">Stop trying</button>', ask: "" }[state];
  return `${faceOf(b)}<div class="grow"><h1 data-keep="title" tabindex="-1">${esc(robotLabel(b))}</h1><div class="st" title="${esc(`${b.user || ""}@${b.host || ""}`)}">${state === "ask" ? "" : linkDot(state)}<span>${words}</span></div>${link === undefined ? "" : `<div class="rp-link">${link}</div>`}</div>
    <div class="acts"><button class="btn line" data-a="others" data-keep="others">${others ? `Other robots${ic("chevdown")}` : `${ic("plus")}Add a robot`}</button>${S.connected ? `<button class="btn line" data-a="off" data-keep="off">${ic("logout")}Disconnect</button>` : ""}<button class="icon-btn" data-a="more" data-keep="more" aria-label="More: rename, change address, forget">${ic("more")}</button></div>`;
}
/** One row. a: the whole row is a button. end: html on the right. cls: "gd" or "wn" colours the small line. nm: data-a of the name, when it can be clicked too. */
function rpRow({ a = "", icon: i, name, small = "", cls = "", end = "", off = "", nm = "", attr = "", smallHtml = "", hint = "" }) {
  const words = `<b>${esc(name)}</b>${small || smallHtml ? `<small class="${cls}">${smallHtml || esc(small)}</small>` : ""}`;
  return a ? `<button class="li" data-a="${a}" data-keep="row-${a}" ${attr} ${off}>${ic(i)}<span class="grow">${words}</span>${ic("chev", "ic end")}</button>`
    : `<div class="li" ${hint ? `title="${esc(hint)}"` : ""}>${ic(i)}${nm ? `<button class="grow nm" data-a="${nm}" ${attr}>${words}</button>` : `<span class="grow">${words}</span>`}${end}</div>`;
}
const rpBtn = (a, label, { cls = "", off = "", attr = "", keep = a } = {}) => `<button class="btn sm ${cls}" data-a="${a}" data-keep="${keep}" ${attr} ${off}>${label}</button>`;
const rpPick = (a, label, list, now) => `<select class="pick" data-a="${a}" data-keep="${a}" aria-label="${esc(label)}" ${lockAttr()}>${list.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(now) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;

function devicesHtml() {
  const inv = BK.inv, bad = setupProblems(), name = robotLabel(), alerts = [], j = RP.job;
  if (j) alerts.push(`<div class="li" id="rpJob" role="status">${j.ended ? ic(j.code === 0 ? "checkCircle" : "alert", `ic ${j.code === 0 ? "gd" : "bd"}`) : '<span class="spinner"></span>'}<span class="grow"><b>${esc(j.title)}</b><small>${esc(j.line)}</small></span>${rpBtn("details", "Details")}${j.ended ? `<button class="icon-btn" data-a="hidejob" aria-label="Hide">${ic("x")}</button>` : ""}</div>`);
  if (bad.length && !(j && !j.ended)) alerts.push(rpRow({ icon: "warn", name: `${name} needs ${bad.length === 1 ? "a small fix" : bad.length + " small fixes"}`, small: bad.map((c) => c.title).join(", "), end: rpBtn("fix", "Fix", { cls: inv && !inv.robot ? "" : "primary" }) }));
  if (inv?.missing?.length && !(j && !j.ended)) alerts.push(rpRow({ icon: "download", name: "Helpers for camera, voice and displays", small: inv.missing.join(", "), end: rpBtn("helpers", "Install") }));
  return `${alerts.map((x) => `<div class="card list rp-note">${x}</div>`).join("")}<div class="rp-grid">
    <section aria-labelledby="rpHas"><div class="sec"><h2 id="rpHas">What it has</h2>${!inv && stillLooking() ? "" : invBusy ? `<span class="st rp-busy">${spin("Looking")}</span>` : '<button class="link" data-a="again" data-keep="again">Look again</button>'}</div>${hasHtml(inv)}</section>
    <section aria-labelledby="rpSet" id="bkRobot"><div class="sec"><h2 id="rpSet">Setup</h2></div><div class="card list">${setupHtml(inv, name)}</div></section>
    ${inv && (inv.pins?.length || /N2/i.test(inv.model || "")) ? `<section class="wide" aria-labelledby="rpPins"><div class="sec"><h2 id="rpPins">Pins</h2><span class="muted small">Click one to use it or name it</span></div><div class="card">${pinGrid(inv)}</div></section>` : ""}</div>`;
}
/** The first look after connecting starts 2.6 seconds later. */
const stillLooking = () => !!invBusy || Date.now() - RP.since < 2500;
function hasHtml(inv) {
  if (!inv) return `<div class="card list">${!stillLooking() ? rpRow({ icon: "info", name: "I could not look at the robot", small: "Press Look again to try it once more." }) : `<div class="li rp-wait">${spin("Looking at what it has")}</div>`}</div>`;
  const things = robotThings(inv), on = tryingSensors(), into = BK.name || "your program", reads = things.some((t) => t.reads.length);
  const vals = (i) => `<span class="rp-vals" data-i="${i}"></span>`, end = (t, i) => (on && t.reads.length ? (t.reads.length > 1 ? "" : vals(i)) : t.setup ? rpBtn("board", "Set up", { attr: `data-key="${esc(t.setup)}"` }) : t.uses.length ? `<button class="icon-btn" data-a="use" data-i="${i}" data-keep="use-${i}" title="Use it in ${esc(into)}" aria-label="Use ${esc(t.name)} in ${esc(into)}">${ic("plus")}</button>` : "");
  const rows = things.map((t, i) => rpRow({ icon: t.icon, name: t.name, small: t.small, smallHtml: on && t.reads.length > 1 ? vals(i) : "", end: end(t, i), ...(t.own ? { nm: "own", attr: `data-own="${esc(t.own)}" data-keep="own-${esc(t.own)}" title="Change, calibrate or remove it"` } : t.part === undefined ? {} : { nm: "part", attr: `data-part="${t.part}" data-keep="part-${t.part}" title="Change or remove the name"` }) }));
  if (things.empty) rows.unshift(`<div class="li">${ic("search")}<span class="grow"><b>No sensors found</b><small>Plug one in, then press Look again. “Add a sensor” shows how to connect it.</small></span></div>`);
  if (freeInputs().length) rows.push(rpRow({ a: "inputs", icon: "activity", name: `${freeInputs().length} free analog ${freeInputs().length === 1 ? "input" : "inputs"}`, small: "Is something connected there? Tell me what it is.", off: lockAttr() }));
  rows.push(rpRow({ a: "add", icon: "plus", name: "Add a sensor", small: "Find it by its name or number, and see how to connect it" }));
  if (reads) rows.push(rpRow({ icon: "activity", name: "Try the sensors", small: RP.why && !on ? RP.why : on ? "It ends by itself after a minute" : "See what they measure right now", cls: RP.why && !on ? "wn" : "", end: on ? rpBtn("hide", "Hide", { keep: "try" }) : rpBtn("try", "Show", { off: lockAttr(programBusy()) }) }));
  if (stationText(inv)) rows.push(rpRow({ a: "station", icon: "list", name: "Make a program for all of them", small: "Shows and saves what they measure, and warns you" }));
  return `<div class="card list">${rows.join("")}</div>`;
}
function setupHtml(inv, name) {
  const r = inv?.robot, d = r?.drive || {}, off = lockAttr(), rows = [], n = setupProblems().length;
  if (inv && !r) {
    rows.push(rpRow({ icon: "wrench", name: `Set up ${name}`, small: "Tell me once how it drives and what it has. After that every program works on it.", end: rpBtn("setup", "Set up", { cls: "primary", off }) }));
    if (inv.robot_copy) rows.push(rpRow({ a: "copy", icon: "download", name: "Use the settings saved on this computer", small: "From the last time it was set up", off }));
  }
  if (r) {
    rows.push(rpRow({ icon: "wheel", name: "Wheels", small: d.kind === "none" ? "No wheels" : (d.measured ? `${Math.round(d.top_cm_s)} cm per second at full speed` : "Speed not measured yet") + (d.kind === "ros" && d.topic !== "/cmd_vel" ? `, ${d.topic}` : ""), cls: d.kind !== "none" && !d.measured ? "wn" : "",
      end: d.kind === "none" ? rpBtn("move", "Set up", { off }) : d.kind === "ros" ? rpBtn("measure", "Test", { off }) : rpBtn("wheels", "Test", { off }) }));
    const now = r.front || "auto", sensors = [...(inv.lidars || []), ...(inv.sources?.distance || []).filter((s) => !String(s.id).startsWith("lidar:") || s.id === now)].map((s) => [s.id, s.label]), known = [["auto", "automatic"], ...sensors];
    if (!known.some((x) => x[0] === now)) known.push([now, `${String(now).split("/").pop()} (not connected)`]);
    if (sensors.length > 1 || known.length > sensors.length + 1) rows.push(rpRow({ icon: "ruler", name: "Looks ahead with", small: "the sensor in front", end: rpPick("front", "Looks ahead with", known, now) }));
    const cm = +r.brake_cm || 0; if (d.kind !== "none") rows.push(rpRow({ icon: "alert", name: "Brakes by itself", small: "before it hits something", hint: "Braking helps, but it does not see stairs, thin legs or low things.", end: rpPick("brake", "Brakes by itself. It does not see stairs, thin legs or low things.", [...new Set([0, 10, 15, 20, 30, 40, cm])].sort((a, b) => a - b).map((c) => [c, c ? `${c} cm` : "off"]), cm) }));
  }
  if (inv) {
    const auto = inv.autostart, old = auto && RP.old === auto;
    rows.push(rpRow({ icon: "power", name: "Starts by itself", small: old ? `An older version of ${auto}` : auto || "Nothing", cls: old ? "wn" : "", end: RP.saving ? spin("Saving") : (old ? rpBtn("update", "Update") : "") + rpBtn("starts", "Change", { attr: 'aria-haspopup="menu"' }) }));
  }
  rows.push(rpRow({ a: "check", icon: "doctor", name: "Check the setup", smallHtml: S.checking ? spin("Checking") : "", small: !S.check ? "Not checked yet" : n ? `${n} small ${n === 1 ? "fix" : "fixes"}` : "All good", cls: S.checking || !S.check ? "" : n ? "wn" : "gd" }));
  if (r) rows.push(rpRow({ a: "setup", icon: "wrench", name: `Set up ${name} again`, small: "wheels, sensors and names", off }));
  rows.push(rpRow({ a: "ros", icon: "gear", name: "ROS settings", small: "for experts" })); return rows.join("");
}

/* =====================================================================
   What the buttons do
   ===================================================================== */
/** Sends one changed setting to the robot. When it refuses, the page shows the old value again. */
async function robotChange(patch) { try { await saveRobot(patch); } catch (e) { RP.sig = ""; renderRobotPage(); toastErr(e, "Could not change the robot"); } }
const RP_DO = {
  connect: () => connectRobot(myRobot().id), cancel: () => cancelLink(), giveup: () => disconnect(), off: () => disconnect(), address: () => editBoard(myRobot()), more: (b) => robotMenu(b, myRobot()),
  others(b) {
    if (!savedRobots().some((x) => x.id !== myRobot()?.id)) return addRobot();
    const draw = (anew) => { const at = b.isConnected ? b : $("#rpHead [data-a=others]"); if (at) menuFor(at, robotItems(() => draw(true)), { title: "Other robots", big: true, again: () => draw(true), anew }); }; draw();
  },
  fix: () => runBoardCheck({ popup: true, force: true }), check: () => runBoardCheck({ popup: true, force: true }), helpers: () => installHelpers(BK.inv.missing, false), again: () => scanHardware().then(() => loadInventory(true)), ros: openSettings,
  add: () => addSensor(), station: () => makeStation(), inputs: () => addSensor("", { how: "analog" }), own: (b) => addSensor("", { edit: b.dataset.own }),
  use(b) { const t = robotThings()[+b.dataset.i]; if (!t) return; if (t.uses.length === 1 && typeof t.uses[0][1] === "string") return useBlock(t.uses[0][1], t.uses[0][2]); menuFor(b, useMenu(t.uses), { title: t.name }); },
  part: (b) => menuFor(b, partItems(+b.dataset.part), { label: "The name of this pin" }), pin: (b) => pinMenu(b, +b.dataset.pin),
  board(b) { const d = S.hw?.devices.find((x) => x.key === b.dataset.key); if (!d) return toast("Press Look again first", "", { type: "warn" }); d.info.group === "mcu" ? microRosWizard(d) : bridgeWizard(d); },
  try: trySensors, hide: () => stopProgram(), setup: () => robotWizard(), move: () => robotWizard({ step: "move" }), wheels: () => robotWizard({ step: "wheels" }), measure: () => robotWizard({ step: "measure" }),
  copy: takeCopy, starts: startsMenu, update: sendNewCopy, hidejob() { RP.job = null; renderRobotPage(); }, details() { const j = RP.job; showScreen("tools"); if (j && S.jobs.has(j.id)) selectJob(j.id); showPanel("output"); },
};
$("#robotPage").addEventListener("click", (e) => { const b = e.target.closest("[data-a]"); if (b && b.tagName === "BUTTON" && !b.disabled) RP_DO[b.dataset.a]?.(b, e); });
$("#robotPage").addEventListener("change", (e) => { const a = e.target.dataset?.a; if (a === "front") robotChange({ front: e.target.value }); else if (a === "brake") robotChange({ brake_cm: +e.target.value }); });

function robotMenu(btn, b) {
  const on = S.connected;
  menuFor(btn, [{ label: "Rename", icon: "edit", disabled: on && robotLocked(), action: () => renameRobot(b) }, { label: "Change address or user", icon: "plug", action: () => editBoard(b) },
    on && BK.inv?.robot_copy && { label: "Use the settings saved on this computer", icon: "download", disabled: robotLocked(), action: takeCopy }, "-",
    on && { label: "Restart the robot", icon: "refresh", action: () => power("reboot") }, on && { label: "Switch the robot off", icon: "power", action: () => power("poweroff") }, "-",
    { label: "Forget this robot", icon: "trash", danger: true, action: () => forgetRobot(b) }], { label: `More for ${robotLabel(b)}` });
}
async function takeCopy() { const inv = BK.inv; try { tookRobot(inv, await post("/api/blocks/robot", { source: "computer" })); } catch (e) { toastErr(e, "Could not use them"); } }
async function forgetRobot(b) {
  if (!(await confirmModal(`Forget ${robotLabel(b)}?`, "It goes from your list. Nothing on the robot is changed.", { okLabel: "Forget", danger: true }))) return;
  if (S.connected && S.board?.id === b.id && !(await disconnect())) return;
  if (S.link?.id === b.id) S.link = null; if (S.board?.id === b.id) S.board = null; stopAutoReconnect();
  try { await api("/api/boards/" + b.id, { method: "DELETE" }); await loadConfig(); } catch (e) { toastErr(e); } linkChanged();
}

/* ---------- the program that starts with the robot ---------- */
/** While the robot is asked, the row says so. */
async function saveStart(fn) { RP.saving = true; renderRobotPage(); try { await fn(); } catch (e) { toastErr(e, "That didn't work"); } finally { RP.saving = false; RP.oldAt = 0; renderRobotPage(); } }
async function startsMenu(btn, e) {
  const byKey = e?.detail === 0; let list; try { list = (await api("/api/blocks/programs")).programs.sort((a, b) => b.changed - a.changed).map((p) => p.name); } catch (x) { return toastErr(x); }
  const now = BK.inv?.autostart || "", at = btn.isConnected ? btn : $("#robotPage [data-a=starts]"); if (!at) return;
  const pick = (name) => saveStart(() => (name ? name !== BK.inv?.autostart && toggleAutostart(name) : BK.inv?.autostart && autostartOff())), few = list.filter((n, i) => i < 7 || n === now), short = few.length > 7 ? few.filter((n, i) => i !== 6) : few;
  menuFor(at, [{ label: "Nothing", icon: "minus", checked: !now, action: () => pick("") }, ...short.map((n) => ({ label: n, icon: "blocks", checked: n === now, action: () => pick(n) })),
    list.length > short.length && { label: "Another program", icon: "search", action: () => quickPick({ placeholder: "Which program starts with the robot?", label: "Programs", getItems: (q) => rankItems(list.map((n) => ({ label: n, icon: "blocks", run: () => pick(n) })), q) }) },
    "-", { label: "What it said last time", icon: "list", action: autostartLog }], { title: "Starts by itself", byKey });
}
/** Is the copy on the robot older than the program here? Looks at most every few seconds. */
async function lookForOldCopy() {
  const inv = BK.inv, name = inv?.autostart; if (!S.connected || !name || !inv.autostart_hash) { RP.old = ""; return; }
  if (Date.now() - RP.oldAt < 4000 && RP.oldOf === inv.autostart_hash) return; RP.oldAt = Date.now(); RP.oldOf = inv.autostart_hash;
  let old = ""; try { if ((await codeHash(pythonOf(await programData(name), "robot"))) !== inv.autostart_hash) old = name; } catch (e) { /* the program is gone or damaged: nothing newer to send */ }
  if (BK.inv === inv && inv.autostart_hash === RP.oldOf && RP.old !== old) { RP.old = old; renderRobotPage(); }
}
function sendNewCopy() { return saveStart(async () => {
  const inv = BK.inv, name = inv.autostart, r = await post("/api/blocks/autostart", { name, code: pythonOf(await programData(name), "robot"), on: true }); inv.autostart_hash = r.hash || ""; RP.old = "";
}); }

/* ---------- installing and fixing: the page shows how far it is ---------- */
const RP_JOBS = ["fix", "blocks_deps", "install_ros", "mcu_flash", "microros_agent_install"];
const rpJob = (j) => { RP.job = j ? { id: j.id, title: j.title, line: "Starting", ended: false } : null; };
onEvent("start", (m) => { if (RP_JOBS.includes(m.job.kind)) { rpJob(m.job); refreshPage(); } });
onEvent("out", (m) => {
  const j = RP.job; if (!j || j.id !== m.job || j.ended) return; const l = stripAnsi(new TextDecoder().decode(unb64(m.data))).split(/[\r\n]+/).map((x) => x.trim()).filter(Boolean).pop(); if (!l) return;
  j.line = l.slice(0, 200); for (const el of $$("#rpJob small, .hm-job")) el.textContent = j.line;
});
document.addEventListener("studio:exit", (e) => {
  const j = RP.job; if (!j || j.id !== e.detail.id) return; Object.assign(j, { ended: true, code: e.detail.code, line: e.detail.code === 0 ? "Done" : e.detail.noPassword ? "Stopped. It needs the password of the robot." : "It didn't work: " + (S.hintsByJob.get(j.id)?.[0]?.text || j.line) }); refreshPage();
  if (j.code === 0) setTimeout(() => { if (RP.job === j) { RP.job = null; refreshPage(); } }, 3000);
  else if (screenNow() === "home" && !e.detail.noPassword && !S.hintsByJob.get(j.id)) toast(`${j.title}: it didn’t work`, "", { type: "error", actions: [{ label: "Details", run: RP_DO.details }] });      // with a hint app.js says it
});
document.addEventListener("studio:connected", () => { RP.since = Date.now(); Object.assign(RP, { old: "", oldAt: 0, why: "" }); rpJob([...S.jobs.values()].find((j) => j.status === "running" && RP_JOBS.includes(j.kind))); const id = RP.job?.id; if (id) waitsForSudo(id).then((x) => { if (x) askSudo(id); }); });      // one may go on from before
onEvent("status", () => { if (!S.connected) RP.trying = false; });
