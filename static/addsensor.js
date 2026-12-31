/* ODROID Studio - "Add a sensor": find it by its name or number, see where each wire goes, test it, calibrate it, use it.
   And "Show me": the app finds the sensor and the limit for something you show it. */
"use strict";

const HOW_WORDS = { i2c: "four wires, found by itself", named: "four wires", usb: "USB, found by itself", analog: "analog input", pin: "one pin" };
const HOW_ICON = { i2c: "cpu", usb: "usb", analog: "activity", pin: "power" };
const sensorIcon = (s) => (s.q === "lidar" ? "radar" : s.how === "pin" ? (/somebody|something moves/.test(s.says) ? "person" : /magnet/.test(s.says) ? "magnet" : "power") : Q_ICONS[s.q] || HOW_ICON[s.how]);
/** What it measures or notices, in plain words. */
const sensorDoes = (s) => (s.does ? `${cap(s.does)}.` : s.how === "pin" ? `Notices when ${s.says}.` : s.q === "lidar" ? "Measures the distance all around." : s.q === "analog" ? "Gives the robot four analog inputs." : s.q === "color" ? "Recognizes colours." : `Measures ${qInfo(s.q)[0]}.`);
const ownSensors = () => BK.inv?.robot?.sensors || [];
const ownOf = (id) => ownSensors().find((x) => "own:" + x.id === id);
const entryOf = (x) => SENSOR["analog:" + x.kind] || SENSOR["pin:" + x.kind] || SENSOR["i2c:" + x.kind];
/** Is this chip with analog inputs there? The inputs of the hat say its kind at the end. */
const adcHere = (s) => ["ads1115", "dfr0566"].includes(s.kind) && (BK.inv?.analog || []).some((a) => a.id.startsWith("i2c:") && a.id.endsWith(":dfr0566") === (s.kind === "dfr0566"));
/** Where a picked sensor is connected, for people: "input A0", "pin 16" */
const placeOf = (x) => (x.pin ? `pin ${x.pin}` : entryOf(x)?.how === "i2c" ? "four wires" : (BK.inv?.analog || []).find((a) => a.id === x.at)?.label.replace(/^ADS1115 /, "") || "not connected");
/** The analog inputs nothing is connected to yet. */
const freeInputs = () => (BK.inv?.analog || []).filter((a) => !ownSensors().some((x) => x.at === a.id));
const inputTakes = (a) => (/^iio:/.test(a?.id || "") ? 1.8 : 3.3);

/** The first six pins of the header with the ones that are needed, for the picture. */
function pinPicture(s, pin = 0) {
  const five = (s.v || 3.3) === 5, want = { ...(s.v > 5 ? {} : { [five ? 2 : 1]: "red" }), 6: "black", ...(s.how === "i2c" ? { 3: "green", 5: "blue" } : pin ? { [pin]: "green" } : {}) }, last = Math.max(6, pin + (pin % 2)), rows = last / 2, y = (n) => 14 + Math.floor((n - 1) / 2) * 17;
  const dot = (n) => { const x = n % 2 ? 60 : 78, c = want[n], text = { 1: "3.3 V", 2: "5 V", 3: "data", 5: "clock", 6: "GND" }[n] || `pin ${n}`; return `<rect x="${x - 6}" y="${y(n) - 6}" width="12" height="12" rx="2.500" class="${c ? "w " + c : ""}"/>${c ? `<text x="${n % 2 ? 48 : 90}" y="${y(n) + 4}" text-anchor="${n % 2 ? "end" : "start"}">${n} ${text}</text>` : ""}`; };
  return `<svg class="as-pins" viewBox="0 0 138 ${rows * 17 + 12}" role="img" aria-label="The first pins of the header. Pin 1 is at the corner with the mark."><rect class="hd" x="50" y="4" width="38" height="${rows * 17 + 3}" rx="4"/>${Array.from({ length: last }, (_, i) => dot(i + 1)).join("")}</svg>`;
}

/** Complete blocks for a measurement: they do something at once. src: the id of the sensor when there are several. */
function usesFor(q, src = "auto", name = "") {
  const value = q === "color" ? { type: "color_is" } : { type: "sense", fields: { Q: q, SRC: src } }, l = LIMITS[q] || [">", 10], label = q === "color" ? "colour" : qInfo(q)[0], num = (n) => ({ shadow: { type: "num", fields: { NUM: n } } }), text = (t) => ({ shadow: { type: "txt", fields: { TEXT: t } } });
  if (q === "color") return [["When it sees red", { type: "when_true", inputs: { C: { block: value }, DO: { block: newBlock("say", {}, { X: text("Red!") }) } } }], ["Only the question", value]];
  const words = cap(label), op = l[0] === "<" ? "below" : "above", unit = qInfo(q)[2], when = src === "auto" ? { type: "when_sensor", fields: { Q: q, OP: l[0] }, inputs: { N: num(l[1]), DO: { block: newBlock("say", {}, { X: text(`${words} is ${op} ${l[1]}${unit ? " " + unit : ""}`) }) } } }
    : { type: "when_true", inputs: { C: { block: { type: "compare", fields: { OP: l[0] }, inputs: { A: { block: value }, B: num(l[1]) } } }, DO: { block: newBlock("say", {}, { X: text(`${words} is ${op} ${l[1]}${unit ? " " + unit : ""}`) }) } } };
  return [[`Show ${label} on the screen`, { type: "when_every", inputs: { N: num(1), DO: { block: { type: "show", inputs: { X: { shadow: { type: "num", fields: { NUM: 0 } }, block: value }, L: text(name || label) } } } } }],
    [`When ${label} goes ${op} ${l[1]}${unit ? " " + unit : ""}`, when],
    [`Save ${label} to a file`, { type: "when_every", inputs: { N: num(10), DO: { block: { type: "save", inputs: { X: { shadow: { type: "num", fields: { NUM: 0 } }, block: value }, F: text("measurements") } } } } }],
    ["Only the value", value]];
}
function usesForSwitch(id, says) {
  return [[`When ${says}`, { type: "when_notice", fields: { S: id, E: "yes" }, inputs: { DO: { block: newBlock("say", {}, { X: { shadow: { type: "txt", fields: { TEXT: cap(says) + "!" } } } }) } } }], ["When it is over", { type: "when_notice", fields: { S: id, E: "no" }, inputs: { DO: { block: newBlock("say", {}, { X: { shadow: { type: "txt", fields: { TEXT: "It is over." } } } }) } } }], ["Only the question", { type: "notice", fields: { S: id } }]];
}
/** Adds complete blocks to the open program, from any screen. */
async function useNode(node) {
  await freshEditor({ quiet: true }); const b = addNode(JSON.parse(JSON.stringify(node))); if (screenNow() !== "program") toast(`Added to ${BK.name}`, "", { timeout: 6000, actions: [{ label: "Show", run: () => showScreen("program") }] }); return b;
}
const nodeMenu = (uses) => uses.map(([label, node]) => ({ label: cap(label), icon: "blocks", action: () => useNode(node) }));

/* =====================================================================
   The dialog
   ===================================================================== */
/** q: what to look for at first. edit: the id of a sensor in robot.sensors, to change it. */
function addSensor(q = "", { edit = "", sensor = null, how = "" } = {}) {
  if ($("#modalRoot .as")) return; const A = { q, s: sensor, how, own: null, at: "", pin: 0, divide: 0, looked: "", busy: "", error: "", cal: {}, live: false }, box = html("as", ""); let ctl;
  if (edit) { A.own = ownSensors().find((x) => x.id === edit); A.s = A.own && entryOf(A.own); }
  const ids = (inv) => new Set([...Object.values(inv?.sources || {}).flat(), ...Object.values(inv?.extras || {}).flat(), ...(inv?.lidars || []).map((x) => ({ id: "lidar:" + x.id }))].map((x) => String(x.id).split("#")[0])); let first = BK.inv && ids(BK.inv);
  const isHere = () => { A.found = A.s.kind ? [...ids(BK.inv)].filter((id) => sensorOf(id, BK.inv?.serial) === A.s) : []; if (A.found.length && ["i2c", "usb"].includes(A.s.how)) A.looked = "yes"; };      // it may be connected already
  const pick = (s) => { Object.assign(A, { s, own: null, at: "", pin: 0, divide: 0, looked: "", error: "", cal: {}, name: null }); isHere(); first = BK.inv && ids(BK.inv); draw(); }, typed = () => { const n = (A.name ?? "").trim(); return A.own && n && n !== A.own.name ? n : ""; };
  /** Keeps a name that was typed. false: the robot did not take it. */
  const keepName = async () => { const name = typed(); if (A.live) await stopLive(); if (!name) return true; const o = { ...A.own, name }; await saveRobot({ sensors: ownSensors().map((x) => (x.id === o.id ? o : x)) }); A.own = o; A.name = null; return true; };
  const close = async () => { try { await keepName(); } catch (e) { A.error = e.message; draw(); return false; } ctl?.close(null); return true; };
  const stopLive = async () => { A.live = false; if (tryingSensors()) await stopProgram(); };
  const list = () => {
    const found = A.q.trim() ? findSensors(A.q) : A.how ? SENSORS.filter((s) => s.how === A.how) : [], l = A.how && !A.q.trim() ? [...found].sort((a, b) => /^other/.test(b.kind) - /^other/.test(a.kind)) : found, unknown = A.q.trim().length > 2 && !found.length, number = looksLikeNumber(A.q);
    const row = (s) => { const b = html("li", `${ic(sensorIcon(s))}<span class="grow"><b>${esc(s.name)}</b><small>${esc([sensorDoes(s), ...numbersOf(s).slice(0, 3)].join(" "))}</small></span><small class="as-how">${HOW_WORDS[s.pick === 1 ? "named" : s.how]}</small>${ic("chev", "ic end")}`, "button"); b.onclick = () => pick(s); return b; };
    const out = $(".as-list", box); out.innerHTML = "";
    if (l.length) { const c = html("card list", ""); c.append(...l.map(row)); return out.append(c); }
    const no = plainNo(A.q);
    if (/^(?:HC)?SR04$/.test(no)) { out.append(html("as-none", "<b>HC-SR04 ultrasonic sensor</b><p>It has the pins Trig and Echo. The set-up shows the wires and tests it.</p>")); const b = html("btn", "Show me the wires", "button"); b.onclick = async () => { if (await close()) robotWizard({ step: "sensor" }); }; return out.append(b); }
    if (no === "DS18B20") return out.append(html("as-none", "<b>DS18B20 temperature sensor</b><p>It uses the 1-Wire bus. When that is switched on in the system of your robot, I find the sensor by myself.</p>"));
    if (unknown) {
      out.append(html("as-none", `<b>${number ? `I don’t know the number ${esc(A.q.trim())}.` : "I don’t know a sensor with that name."}</b><p>Tell me how it is connected:</p>`)); const c = html("card list", "");
      const other = [["i2c", "It has the pins SDA and SCL (four wires)", "Connect it, then look: many are found without a name.", () => pick({ kind: "", name: "Sensor with four wires", no: "", how: "i2c", q: "", words: "" })], ["usb", "It has a USB plug, or a USB adapter", "Plug it in, then look.", () => pick({ kind: "", name: "Sensor on USB", no: "", how: "usb", q: "", words: "" })], ["analog", "It has one signal wire, marked A or AO", "More or less voltage.", () => pick(SENSOR["analog:other"])], ["pin", "It has one signal wire, marked D or DO", "Only on or off.", () => pick(SENSOR["pin:other_pin"])]];
      for (const [how, name, small, run] of other) { const b = html("li", `${ic(HOW_ICON[how])}<span class="grow"><b>${esc(name)}</b><small>${esc(small)}</small></span>${ic("chev", "ic end")}`, "button"); b.onclick = run; c.append(b); } return out.append(c);
    }
    const some = [["Plants and water", "soil"], ["People", "radar"], ["Movement", "motion sensor"], ["Distance", "distance"], ["Temperature and air", "temperature"], ["Gas and smoke", "gas"], ["Light", "light"], ["Sound", "sound"], ["Magnets and compass", "magnet"], ["Gestures", "gesture"], ["Voice", "voice"], ["Laser scanner", "lidar"], ["DFRobot", "dfrobot"]], chips = html("as-chips", "");
    for (const [name, word] of some) { const b = html("chip", esc(name), "button"); b.onclick = () => { A.q = word; $(".as-find", box).value = word; list(); }; chips.append(b); } out.append(chips);
  };
  /** "own" sensors that measure: what the robot says about them. */
  const liveText = () => { const v = BK.values.get("now"), u = BK.values.get("volts")?.v; if (!A.live) return ""; if (A.s.how === "pin") return v ? (v.v === "yes" ? cap(A.s.says) : "Nothing") : "…"; return v ? `${text2(typeof v.v === "number" ? Math.round(v.v * 10) / 10 : v.v)} ${v.u || ""}${typeof u === "number" ? `<small>${u.toFixed(2)} V</small>` : ""}` : "…"; };
  const watch = async () => {
    if (programBusy()) { A.error = "A program is running. Stop it first."; return draw(); } A.live = true; A.error = ""; BK.values.clear(); BK.hist.clear(); draw(); const id = "own:" + A.own.id;
    const code = `#!/usr/bin/env python3\n# Made by "Add a sensor" in ODROID Studio.\nfrom blocks_runtime import *  # noqa: F403\n\n\n@when_started\ndef stack_1():\n    for _t in doing_for(300):\n${A.s.how === "pin" ? `        show_live("now", "yes" if noticed(${JSON.stringify(id)}) else "no", "")\n        wait(0.1)` : `        show_live("now", sense(${JSON.stringify(A.s.q)}, ${JSON.stringify(id)}), ${JSON.stringify(qInfo(A.s.q)[2])})\n${A.s.how === "analog" ? `        show_live("volts", own_volts(${JSON.stringify(id)}), "V")\n` : ""}        wait(0.2)`}\n\nrun()\n`;
    RP.trying = true; try { await runCode(code, { name: TRY_NAME }); } catch (e) { A.live = false; A.error = e.message; } finally { RP.trying = false; draw(); }
  };
  const save = async (patch, words) => {
    A.busy = words; A.error = ""; draw();
    try { if (A.live) await stopLive(); const rest = ownSensors().filter((x) => x.id !== A.own?.id), next = A.own ? { ...A.own, ...patch, ...(typed() ? { name: typed() } : {}) } : newSensor(A.s, rest, patch); await saveRobot({ sensors: [...rest, next] }); A.own = ownSensors().find((x) => x.id === next.id) || next; A.name = null; return true; }
    catch (e) { A.error = e.message; return false; } finally { A.busy = ""; draw(); }
  };
  const look = async () => {
    A.busy = "Looking…"; A.looked = ""; draw(); const before = (first ||= ids(BK.inv));
    try { await scanHardware(); await loadInventory(false, A.s.how === "usb" || !A.s.kind || A.s.kind === "facegesture"); } catch (e) { A.error = e.message; }
    const now = ids(BK.inv), fits = (id) => (A.s.kind ? sensorOf(id, BK.inv?.serial) === A.s || adcHere(A.s) : !before.has(id)); A.found = [...now].filter(fits); A.looked = A.found.length || adcHere(A.s) ? "yes" : "no"; A.news = [...now].filter((x) => !before.has(x)); A.busy = ""; draw();
  };
  const btn = (label, run, cls = "", off = false) => { const b = html("btn " + cls, esc(label), "button"); b.disabled = off || !!A.busy; b.onclick = run; return b; };
  const use = (make) => { const row = html("as-uses", ""); for (const [n, [label]] of make().entries()) { const b = html("btn line", `${ic("plus")}<span>${esc(cap(label))}</span>`, "button"); b.onclick = async () => { if (await close()) await useNode(make()[n][1]); }; row.append(b); } return row; };
  const detail = () => {
    const s = A.s, own = A.own, on = S.connected && !!BK.inv, inputs = freeInputs().concat(own?.at ? (BK.inv?.analog || []).filter((a) => a.id === own.at) : []); if (s.how === "analog" && !A.at) A.at = own?.at || inputs[0]?.id || ""; if (s.how === "pin" && !A.pin) A.pin = own?.pin || freePins(BK.inv)[0] || 16;
    const input = (BK.inv?.analog || []).find((a) => a.id === A.at); if (s.how === "analog" || s.how === "pin") A.divide = own?.divide && !A.changed ? own.divide : dividerFor(s, s.how === "pin" ? 3.3 : inputTakes(input));
    const five = (s.v || 3.3) === 5, d = html("as-one", `<div class="as-head">${ic(sensorIcon(s))}<div><h4>${esc(own?.name || s.name)}</h4><p>${esc([s.kind || s.how === "analog" ? (s.q || s.says || s.does ? sensorDoes(s) : "") : "", ...numbersOf(s)].filter(Boolean).join(" "))}</p></div></div>`);
    if (!own || A.wires) {
      const where = html("as-where", ""); if (s.how === "analog" && on) { if (!inputs.length) where.innerHTML = `<div class="as-note">${ic("info")}<span>This sensor gives a voltage, and ${esc(robotLabel())} has no free analog input. Add an <b>ADS1115</b> module (DFRobot DFR0553): it has four.</span></div>`; else { const l = html("fld", `<label>Where do you connect its signal?</label><select>${inputs.map((a) => `<option value="${esc(a.id)}" ${a.id === A.at ? "selected" : ""}>${esc(a.label)}</option>`).join("")}</select>`); $("select", l).onchange = (e) => { A.at = e.target.value; A.changed = true; draw(); }; where.append(l); } }
      if (s.how === "pin" && on) { const l = html("fld", `<label>Which pin gets its signal?</label><select>${[...new Set([A.pin, ...freePins(BK.inv)])].map((n) => `<option value="${n}" ${n === A.pin ? "selected" : ""}>Pin ${n}</option>`).join("")}</select>`); $("select", l).onchange = (e) => { A.pin = +e.target.value; draw(); }; where.append(l); }
      d.append(where, html("as-wires", `<table>${wiresOf(s, { at: s.how === "analog" ? input?.label.replace(/^ADS1115 /, "") || "" : s.how === "pin" ? `pin ${A.pin}` : "", divide: A.divide || 1 }).map(([w, c, to]) => `<tr><td>${c ? `<i class="wire ${c}"></i>` : ""}${esc(w)}</td><td>${esc(to)}</td></tr>`).join("")}</table>${s.how === "usb" ? "" : pinPicture(s, s.how === "pin" ? A.pin : 0)}`));
      d.append(html("hint", [/^(?:SEN|DFR)/.test(s.no) ? "The colours are those of DFRobot’s cables." : "The names are printed beside the pins of the sensor.", "Switch the robot off while you connect wires.", A.divide > 1 ? `The resistors are important: this sensor gives up to ${s.max} V, and the ${s.how === "pin" ? "pin" : "input"} takes ${s.how === "pin" ? 3.3 : inputTakes(input)} V.` : "", s.how === "i2c" && five ? "" : "", s.tip || ""].filter(Boolean).join(" "), "p"));
    }
    if (!on) d.append(html("as-note", `${ic("plug")}<span>Connect your robot to add the sensor and to test it.</span>`));
    else if ((s.how === "i2c" && !own && s.pick !== 1) || s.how === "usb") {
      if (A.looked === "yes") { const srcs = Object.entries(BK.inv.sources).filter(([q, l]) => !AXIS_Q.includes(q) && l.some((x) => A.found.includes(String(x.id).split("#")[0]))), name = srcs[0]?.[1].find((x) => A.found.includes(String(x.id).split("#")[0]))?.label || s.name; d.append(html("as-note good", `${ic("checkCircle")}<span><b>Found: ${esc(name)}.</b> ${srcs.length ? `It measures ${esc(srcs.map(([q]) => qName(q)).slice(0, 5).join(", "))}.` : "It works."}</span>`)); if (srcs.length) d.append(use(() => usesFor(srcs[0][0]))); const more = Object.entries(BK.inv.extras || {}).filter(([n, l]) => EXTRA_USES[n] && l.some((x) => A.found.includes(String(x.id)))).flatMap(([n]) => EXTRA_USES[n].uses); if (more.length) d.append(use(() => more.map(([label, id, fields]) => [label, newBlock(id, fields)]))); }
      if (A.looked === "no" && !s.kind) { const l = robotThings().filter((t) => (s.how === "i2c" ? t.wire : /^(?:serial|radar|lidar|plug):/.test(t.src || ""))).map((t) => t.label); if (l.length) d.append(html("as-note", `${ic("info")}<span><b>Nothing new. I already see ${l.length === 1 ? "this" : "these"}:</b> ${esc([...new Set(l)].join(", "))}. Is it one of them?</span>`)); }
      if (A.looked === "no") d.append(html("as-note bad", `${ic("warn")}<span><b>I don’t see it yet.</b><ul>${(s.how === "i2c" ? ["Is the little lamp on the sensor on? If not: + and − first.", "Swap the data and the clock wire. That is the usual mistake.", "A small switch on the board has to stand on I2C, not on UART.", "Two sensors with the same address can’t share the wires."] : ["Pull the plug out and put it in again.", "Swap the TX and RX wires of the adapter.", "Some take a few seconds after they get power.", ...(s.uart ? ["A small switch on the board has to stand on UART, not on I2C."] : [])]).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></span>`));
    } else if (own) {
      const steps = s.cal || [], name = html("fld", `<label>Its name</label><input maxlength="24" value="${esc(A.name ?? own.name)}">`), i = $("input", name); i.oninput = () => { A.name = i.value; };
      d.append(html("as-live", `<span>It ${s.how === "pin" ? "says" : "measures"} now</span><b data-live>${A.live ? liveText() : "–"}</b>`)); if (!A.live) $(".as-live", d).append(btn("Show", watch, "sm")); d.append(name);
      if (steps.length) {
        const c = html("as-cal", `<h5>Calibrate it</h5><p>${Object.keys(own.cal || {}).length ? "It is calibrated. You can do it again." : "Every sensor is a little different. Show it once, then its numbers are right."}</p>`);
        steps.forEach(([key, words], n) => { const row = html("as-step", `<span class="no">${key in A.cal ? ic("check") : n + 1}</span><span class="grow">${esc(words)}</span>`); row.append(btn("Remember", () => { const v = BK.values.get("volts")?.v; if (typeof v !== "number") { A.error = "There is no reading yet. Check the wires."; return draw(); } A.cal[key] = Math.round(v * 1000) / 1000; A.error = ""; if (steps.every(([k]) => k in A.cal)) { const vals = Object.values(A.cal); if (vals.length > 1 && Math.abs(vals[0] - vals[1]) < 0.05) { A.cal = {}; A.error = "Both times it said the same. Is the signal wire connected?"; return draw(); } return save({ cal: { ...own.cal, ...A.cal } }, "Saving…").then((ok) => { A.cal = {}; if (ok) { A.done = true; watch(); } }); } draw(); }, "sm", !A.live)); c.append(row); });
        if (A.done && !A.busy) c.append(html("as-note good", `${ic("checkCircle")}<span>Calibrated.</span>`)); d.append(c);
      }
      if (s.how === "pin") { const f = html("check", `<input type="checkbox" ${own.flip ? "checked" : ""}><span>The other way round: it says yes when nothing happens</span>`, "label"); $("input", f).onchange = (e) => save({ flip: e.target.checked }, "Saving…").then(() => watch()); d.append(f); }
      d.append(html("h5", "Use it"), use(() => (s.how === "pin" ? usesForSwitch("own:" + own.id, s.says) : usesFor(s.q, (BK.inv.sources[s.q] || []).length > 1 ? "own:" + own.id : "auto", A.own.name))));
    }
    if (A.error) d.append(html("err", esc(A.error))); if (A.busy) d.append(html("as-busy", spin(A.busy)));
    const foot = html("as-foot", ""); foot.append(btn(own ? "Remove it" : "Back", async () => { if (own) { const o = own; A.name = null; if (A.live) await stopLive(); await saveRobot({ sensors: ownSensors().filter((x) => x.id !== o.id) }).then(() => ctl.close(null), (e) => { A.error = e.message; draw(); }); } else { A.s = null; draw(); } }, own ? "line" : "line"));
    if (own && !A.wires) foot.append(btn("How is it connected?", () => { A.wires = true; draw(); }, "line")); foot.append(html("grow", ""));
    if (!own && on && ["i2c", "usb"].includes(s.how) && s.pick !== 1) foot.append(btn(A.looked ? "Look again" : "It is connected, look for it", look, A.looked === "yes" ? "line" : "primary")); if (!own && on && s.pick && (s.pick === 1 || A.looked === "no")) foot.append(btn(s.pick === 1 ? "It is connected, add it" : "Add it by its name", () => save({}, "Adding…").then((ok) => ok && watch()), s.pick === 1 ? "primary" : "line")); if (!own && on && s.how === "analog") foot.append(btn("Add it", () => save({ at: A.at, divide: A.divide }, "Adding…").then((ok) => ok && watch()), "primary", !A.at)); if (!own && on && s.how === "pin") foot.append(btn("Add it", () => save({ pin: A.pin }, "Adding…").then((ok) => ok && watch()), "primary"));
    if (own || A.looked === "yes" || !on) foot.append(btn("Done", close, "primary")); d.append(foot); return d;
  };
  const draw = () => {
    if (!A.s) { box.innerHTML = '<input class="as-find" placeholder="soil, SEN0193, distance, people …" aria-label="Which sensor?" autocomplete="off" spellcheck="false"><div class="as-list"></div>'; const i = $(".as-find", box); i.value = A.q; i.oninput = () => { A.q = i.value; list(); }; list(); setTimeout(() => i.focus(), 30); return; }
    const f = document.activeElement, at = box.contains(f) && f.matches("input[maxlength]") ? [f.selectionStart, f.selectionEnd] : null; box.replaceChildren(detail()); const i = at && $("input[maxlength]", box); if (i) { i.focus(); i.setSelectionRange(...at); }
  };
  const tick = setInterval(() => { if (!box.isConnected && ctl) return clearInterval(tick); if (A.live && !tryingSensors() && !RP.trying) { A.live = false; return draw(); } const el = $("[data-live]", box); if (el && A.live) el.innerHTML = liveText(); }, 200);
  draw(); return modal({ title: edit ? "Sensor" : "Add a sensor", subtitle: edit ? "" : "Type its name, what it measures, or the number printed on it.", icon: "plus", wide: true, body: box, actions: [], onOpen: (c) => { ctl = c; } }).finally(() => { clearInterval(tick); if (A.live || typed()) keepName().catch((e) => toastErr(e, "Could not keep the name")); });
}

/* =====================================================================
   "Show me": the robot finds out by itself which sensor and which limit
   ===================================================================== */
const SHOW_S = 4;
function showMe() {
  if ($("#modalRoot .sm")) return; if (!S.connected || !BK.inv) return toast("Connect your robot first", "I need its real sensors for this.", { type: "warn" }); if (programBusy()) return toast("A program is running", "Stop it first.", { type: "warn" });
  const reads = robotThings().flatMap((t) => t.reads.map((r) => ({ ...r, thing: t.small }))).filter((r) => !["latitude", "longitude", "satellites", "color"].includes(r.q)), all = reads.length; for (let i = all; i--;) if (reads[i].sw) reads.splice(i, 1); if (all && !reads.length) return toast("This sensor needs no limit", "It only says yes or no. Use its “When …” block.", { type: "warn", actions: [{ label: "Show the block", run: showMyRobot }] }); if (!reads.length) return toast("No sensors found", "Add one on the Robot page first.", { type: "warn", actions: [{ label: "Add a sensor", run: () => addSensor() }] });
  const M = { step: 0, got: [{}, {}], left: 0, list: [], pick: 0, error: "", what: "say" }, box = html("sm", ""); let ctl, t = 0;
  const info = (key) => ({ q: reads.find((r) => r.key === key)?.q || "" }), lamp = (BK.inv.robot?.parts || []).find((p) => /lamp|light|led/i.test(p.name)) || BK.inv.robot?.parts?.[0];
  const start = async () => { RP.trying = true; M.runs = 1; BK.values.clear(); BK.hist.clear(); try { await runCode(sensorsCode(reads).replace("doing_for(60)", "doing_for(300)").replace("wait(0.3)", "wait(0.1)"), { name: TRY_NAME }); } catch (e) { M.error = e.message; } finally { RP.trying = false; draw(); } };
  const record = () => {
    const into = M.got[M.step] = {}; M.left = SHOW_S; M.error = ""; draw(); const began = Date.now();
    t = setInterval(() => {
      for (const r of reads) if (BK.values.has(r.key)) (into[r.key] ||= []).push(BK.values.get(r.key).v); const left = Math.ceil(SHOW_S - (Date.now() - began) / 1000); if (left !== M.left) { M.left = left; draw(); }
      if (left > 0) return; clearInterval(t); t = 0; M.left = 0; if (!Object.entries(into).some(([k, l]) => l.some((x) => typeof x === "number" || (x === null && /dist/.test(info(k).q))))) { M.error = "The sensors gave no reading. Try it again."; return draw(); }
      if (M.step === 0) { M.step = 1; return draw(); } M.list = findLimits(M.got[0], M.got[1], info).slice(0, 4); M.pick = 0; M.step = 2; draw();
    }, 150);
  };
  const make = async () => {
    const x = M.list[M.pick], r = reads.find((y) => y.key === x.key), many = r.q && (BK.inv.sources[r.q] || []).length > 1, num = { shadow: { type: "num", fields: { NUM: x.limit } } }, OP = x.below ? "<" : ">", say = (text) => newBlock("say", {}, { X: { shadow: { type: "txt", fields: { TEXT: text } } } });
    const then = M.what === "lamp" ? newBlock("pin_set", { P: String(lamp.pin), S: "True" }) : M.what === "popup" ? newBlock("notify", {}, { X: { shadow: { type: "txt", fields: { TEXT: "Look!" } } } }) : M.what === "beep" ? newBlock("beep") : say("I noticed it!");
    const value = r.port ? { type: "serial", fields: { V: r.name, P: r.port } } : { type: "sense", fields: { Q: r.q, SRC: many ? r.id : "auto" } }, cond = { type: "compare", fields: { OP }, inputs: { A: { block: value }, B: num } };
    const hat = (c, DO) => ({ type: "when_true", inputs: { C: { block: c }, DO: { block: DO } } }), first = !r.port && !many ? { type: "when_sensor", fields: { Q: r.q, OP }, inputs: { N: num, DO: { block: then } } } : hat(cond, then), blocks = [first]; if (M.what === "lamp") blocks.push(hat({ type: "not", inputs: { A: { block: cond } } }, newBlock("pin_set", { P: String(lamp.pin), S: "False" })));
    ctl.close(null); await newWith("Notice it", { blocks: { languageVersion: 0, blocks: blocks.map((b, i) => ({ ...b, x: 28, y: 24 + i * 150 })) } });
  };
  const words = (x) => { const r = reads.find((y) => y.key === x.key), u = r.unit ? " " + r.unit : "", v = (n) => (n == null ? "nothing in reach" : `${text2(Math.round(n * 10) / 10)}${u}`); return [`${cap(x.key)} ${x.below ? "below" : "above"} ${x.limit}${u}`, `As usual ${v(x.usual)}, now ${v(x.shown)}.`]; };
  const draw = () => {
    const live = M.left > 0, on = tryingSensors() && !RP.trying, off = !on && !RP.trying && M.runs, say = [["Leave everything as usual", "Nobody in front, nothing special. I look for a few seconds."], ["Now show me what I should notice", "Come closer, tilt it, breathe on it, water the plant … Do it now, and keep it like that."]][M.step];
    if (M.step < 2) { box.innerHTML = `<ol class="sm-steps"><li class="${M.step ? "ok" : "on"}">As usual</li><li class="${M.step ? "on" : ""}">Show me</li><li>Done</li></ol><div class="sm-main"><h4>${say[0]}</h4><p>${say[1]}</p>${live ? `<div class="sm-count" role="status">${M.left}</div>` : ""}</div>`; const b = html("btn primary", live ? "Looking …" : off ? "Switch the sensors on again" : M.step ? "I am showing it now" : "It is as usual now", "button"); b.disabled = live || !(on || off); b.onclick = off ? () => { M.error = ""; start(); draw(); } : record; $(".sm-main", box).append(b); if (!live && !on && !off) $(".sm-main", box).append(html("sm-wait", spin("Switching the sensors on"))); }
    else {
      box.innerHTML = `<ol class="sm-steps"><li class="ok">As usual</li><li class="ok">Show me</li><li class="on">Done</li></ol>`; const m = html("sm-main left", ""); box.append(m);
      if (!M.list.length) { m.innerHTML = "<h4>I did not notice a difference</h4><p>None of my sensors changed clearly. Try it once more, stronger or closer to a sensor.</p>"; const b = html("btn primary", "Try again", "button"); b.onclick = () => { M.step = 0; M.got = [{}, {}]; draw(); }; m.append(b); }
      else {
        m.innerHTML = "<h4>I found it</h4>"; const l = html("card list", ""); M.list.forEach((x, i) => { const [a, c] = words(x), r = html("li pickrow", `<input type="radio" name="sm" ${i === M.pick ? "checked" : ""}><span class="grow"><b>${esc(a)}</b><small>${esc(c)}</small></span>${i ? "" : '<small class="good">clearest</small>'}`, "label"); $("input", r).onchange = () => { M.pick = i; }; l.append(r); }); m.append(l);
        const f = html("fld", `<label>What should happen then?</label><select><option value="say">Say something</option><option value="popup">Show a message</option><option value="beep">Beep</option>${lamp ? `<option value="lamp">Switch ${esc(lamp.name)} on</option>` : ""}</select>`); $("select", f).value = M.what; $("select", f).onchange = (e) => { M.what = e.target.value; }; m.append(f); const b = html("btn primary", "Make the program", "button"); b.onclick = make; m.append(b);
      }
    }
    if (M.error) box.append(html("err", esc(M.error)));
  };
  const seen = setInterval(() => { if (M.step < 2 && !M.left && !t) { const b = $(".btn", box); const on = tryingSensors() && !RP.trying; if (on !== M.on || b?.disabled && on && BK.values.size) { M.on = on; draw(); } } }, 300);
  draw(); const p = modal({ title: "Show me", subtitle: "I find the right sensor and the right limit by myself.", icon: "sparkle", body: box, actions: [], onOpen: (c) => { ctl = c; } }); start(); return p.finally(() => { clearInterval(t); clearInterval(seen); if (tryingSensors()) stopProgram(); });
}
