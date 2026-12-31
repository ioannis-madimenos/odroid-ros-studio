/* node tests/check.test.js - the program check, its repairs, safe opening, and what the brake and the default pins look like in Python */
"use strict";
const assert = require("assert"), fs = require("fs"), os = require("os"), path = require("path"), { spawn, spawnSync } = require("child_process");
const D = require("../static/blocks_defs.js"), L = require("../static/blocks_lang.js"), C = require("../static/blocks_check.js"), { BLOCK_EXAMPLES } = require("../static/blocks_examples.js"), Blockly = require("../static/vendor/blockly/blockly_compressed.js");
let bad = 0; const fail = (name, e) => { bad++; console.log("FAIL", name, "\n   ", String(e.message || e).split("\n").slice(0, 14).join("\n    ")); };
const test = (name, fn) => { try { fn(); } catch (e) { fail(name, e); } };
const PY = process.env.PYTHON || "python3", ROOT = path.join(__dirname, ".."), tmp = fs.mkdtempSync(path.join(os.tmpdir(), "chk")), files = [];
const prog = (t) => { const r = L.program(t); assert.deepStrictEqual(r.errors, [], t); return r.program; };
const copy = (x) => JSON.parse(JSON.stringify(x));
const start = (t) => prog("when the program starts\n" + t.split("\n").map((l) => "    " + l).join("\n"));
const words = (p) => D.toWords(p).trim();
const num = (n) => ({ shadow: { type: "num", fields: { NUM: n } } });
const tops = (...b) => ({ blocks: { languageVersion: 0, blocks: b } });
const chain = (...l) => l.reduceRight((n, b) => ({ ...b, ...(n ? { next: { block: n } } : {}) }), null);
const saved = (p, name) => { const f = path.join(tmp, name + ".py"); fs.writeFileSync(f, D.toPython(p, { brake: 15 })); files.push(f); };

/* the same shapes as in the editor, to see that Blockly really accepts a repaired program */
const el = () => ({ setAttribute() {}, appendChild() {}, hasAttribute: () => false, childNodes: [], children: [] });      // Blockly keeps an XML copy of every shadow block that nobody reads here
Blockly.utils.xml.injectDependencies({ document: { createElementNS: el, createTextNode: el }, DOMParser: class {}, XMLSerializer: class {} });
for (const d of D.DEFS) Blockly.Blocks[d.id] = { init() {
  for (const [k, a] of Object.entries(d.args)) {
    if (a.k === "do") this.appendStatementInput(k);
    else if (["num", "any", "txt", "bool"].includes(a.k)) this.appendValueInput(k).setCheck(a.k === "bool" ? "Boolean" : a.k === "any" ? null : ["Number", "String"]);
    else this.appendDummyInput().appendField(new Blockly.FieldTextInput(String(a.d), (v) => (a.k !== "opt" || a.opts.some((o) => String(o[1]) === v) ? v : null)), k);
  }
  if (d.out) this.setOutput(true, d.out === "bool" ? "Boolean" : d.out === "txt" ? "String" : ["Number", "String"]);
  else if (!d.hat) { this.setPreviousStatement(true); if (d.id !== "stop_all") this.setNextStatement(true); }
} };
/** Through the editor and back: the blocks get ids, as in the app. */
const edited = (p) => { const ws = new Blockly.Workspace(); try { Blockly.serialization.workspaces.load(copy(p), ws); return copy(Blockly.serialization.workspaces.save(ws)); } finally { ws.dispose(); } };

/* =====================================================================
   Safe opening
   ===================================================================== */
const wait = { type: "wait", id: "w", inputs: { N: num(1) } }, stop = { type: "stop", id: "s" };
test("unknown blocks are taken out, the rest stays connected", () => {
  const given = tops({ type: "when_start", id: "h", x: 1, y: 2, inputs: { DO: { block: chain(wait, { type: "future_block", id: "f", inputs: { X: num(3) } }, stop) } } }, { type: "when_every", id: "e", x: 5, y: 90, inputs: { N: num(2), DO: { block: { type: "beep", id: "b", inputs: { F: num(660), N: num(0.2) } } } } });
  const before = copy(given), r = D.splitKnown(given);
  assert.deepStrictEqual(r.unknown, ["future_block"]);
  assert.deepStrictEqual(r.program, tops({ type: "when_start", id: "h", x: 1, y: 2, inputs: { DO: { block: chain(wait, stop) } } }, given.blocks.blocks[1]));
  assert.deepStrictEqual(given, before);
});
test("unknown values give way to what is behind them", () => {
  const say = (i) => tops({ type: "say", inputs: { X: i } });
  assert.deepStrictEqual(D.splitKnown(say({ shadow: { type: "txt", fields: { TEXT: "a" } }, block: { type: "future_value" } })), { program: say({ shadow: { type: "txt", fields: { TEXT: "a" } } }), unknown: ["future_value"], reset: [] });
  assert.deepStrictEqual(D.splitKnown(say({ shadow: { type: "future_shadow" } })).program, say({ shadow: { type: "txt", fields: { TEXT: "Hello!" } } }));
  assert.deepStrictEqual(D.splitKnown(tops({ type: "if", inputs: { C: { block: { type: "future_question" } } } })).program, tops({ type: "if", inputs: {} }));
});
test("unknown at the edges", () => {
  const f = (type, x) => ({ type, ...x });
  let r = D.splitKnown(tops({ ...chain(f("future_a", { x: 10, y: 20 }), f("future_b"), stop) }, f("future_c", { inputs: { DO: { block: chain(wait, f("future_d")) } } })));
  assert.deepStrictEqual(r, { program: tops({ ...stop, x: 10, y: 20 }), unknown: ["future_a", "future_b", "future_c", "future_d"], reset: [] });
  r = D.splitKnown(tops({ type: "forever", inputs: { DO: { block: chain(f("future_a"), wait, f("future_b")) } } }));
  assert.deepStrictEqual(r.program, tops({ type: "forever", inputs: { DO: { block: wait } } }));
  assert.deepStrictEqual(D.splitKnown(tops(f("constructor"), f("__proto__"), f("toString"))), { program: tops(), unknown: ["constructor", "__proto__", "toString"], reset: [] });
});
test("choices that don't exist are set back", () => {
  const r = D.splitKnown(tops({ type: "drive", id: "d", fields: { W: "up", hasOwnProperty: 1 }, inputs: { S: num(50), Z: { block: { type: "future" } } } }, { type: "pin_set", id: "p", fields: { P: "11; import os", S: { a: 1 } } }));
  assert.deepStrictEqual(r.program, tops({ type: "drive", id: "d", fields: { W: "forward" }, inputs: { S: num(50) } }, { type: "pin_set", id: "p", fields: { P: "11", S: "True" } }));
  assert.deepStrictEqual([r.unknown, r.reset.map((x) => x.block + x.field)], [["future"], ["dW", "dhasOwnProperty", "dZ", "pP", "pS"]]);
});
test("nonsense instead of a program", () => { for (const x of [null, 5, "x", [], {}, { blocks: 1 }, { blocks: { blocks: {} } }, tops(null, 3, [], { type: 7 }, { type: "wait", inputs: 3, fields: [] })]) { const r = D.splitKnown(x); D.toPython(r.program, { brake: 15 }); D.toWords(r.program); C.check(r.program); assert.deepStrictEqual(D.splitKnown(r.program), { program: r.program, unknown: [], reset: [] }); } });
test("known programs stay exactly as they are", () => {
  for (const e of BLOCK_EXAMPLES) { const p = { ...edited(prog(e.text)), studio: { format: 1, hush: ["x:y"] } }; assert.deepStrictEqual(D.splitKnown(p), { program: p, unknown: [], reset: [] }); }
  const all = edited(tops(...D.DEFS.map((d) => ({ type: d.id })))); assert.deepStrictEqual(D.splitKnown(all), { program: all, unknown: [], reset: [] });
});
test("a very long stack", () => { const l = Array.from({ length: 20000 }, () => ({ type: "stop" })), top = l[0]; l.forEach((b, i) => { if (l[i + 1]) b.next = { block: l[i + 1] }; }); assert.deepStrictEqual(D.splitKnown(tops(top)).unknown, []); });

test("a crafted choice never becomes Python", () => {
  const evil = 'True); import os; print(1', p = tops({ type: "when_start", id: "h", inputs: { DO: { block: chain(
    { type: "pin_set", id: "a", fields: { P: "11); import os", S: evil } }, { type: "drive", id: "b", fields: { W: 'x"); import os' }, inputs: { S: { shadow: { type: "num", fields: { NUM: "1e999" } } } } },
    { type: "if", id: "c", inputs: { C: { block: { type: "logic", id: "l", fields: { OP: "or __import__('os') or" }, inputs: { A: { block: { type: "yesno", fields: { V: "__import__('os')" } } }, B: { block: { type: "yesno", fields: { V: { toString: 1 } } } } } } } } },
    { type: 'say', id: '"); import os #', inputs: { X: { block: { type: "txt", fields: { TEXT: '"\n); import os' } } } } }) } } });
  const py = D.toPython(p, { brake: "15); import os" });
  assert.ok(!/^[^"]*(import os|__import__)/m.test(py.replace(/"(?:[^"\\\n]|\\.)*"/g, '""')), py);
  assert.ok(/set_pin\(11, True\)/.test(py) && /drive\("forward", 0\)/.test(py) && /\(True and True\)/.test(py), py);
  assert.ok(!/import|undefined/.test(D.toWords(p).replace(/^.*say .*$|^\).*$/gm, "")));
  const f = path.join(tmp, "evil.py"); fs.writeFileSync(f, py); files.push(f); saved(D.splitKnown(p).program, "evil2");
});

/* =====================================================================
   The brake line and the default pins
   ===================================================================== */
const brakes = (p, brake = 15) => /\nbrake_before\(15\)\nrun\(\)\n$/.test(D.toPython(p, { brake }));
test("laser blocks that don't look ahead leave the brake on", () => {
  const drive = { type: "drive", inputs: { S: num(50) } }, say = (b) => ({ type: "say", inputs: { X: { block: b } } }), p = (...l) => tops({ type: "when_start", inputs: { DO: { block: chain(...l) } } });
  for (const b of [{ type: "lidar_turn", inputs: { A: num(180) } }, say({ type: "lidar_at", inputs: { A: num(90) } }), say({ type: "lidar_near", fields: { W: "direction" } }), say({ type: "lidar_zone", inputs: { A: num(150), B: num(210), D: num(50) } })]) assert(brakes(p(b, drive)), JSON.stringify(b));
  for (const b of [say({ type: "lidar_at", inputs: { A: num(350) } }), say({ type: "lidar_near", fields: { W: "distance" } }), say({ type: "lidar_zone", inputs: { A: num(-30), B: num(30), D: num(50) } })]) assert(!brakes(p(b, drive)), JSON.stringify(b));
  assert(C.check(p({ type: "lidar_turn", inputs: { A: num(180) } }, { type: "drive", fields: { W: "backward" }, inputs: { S: num(50) } })).some((n) => n.rule === "neverends"));
});
test("counting people is exact", () => { assert(!C.check(start("forever\n    if number of people = 0 then\n        beep at 660 Hz for 0.2 seconds")).some((n) => n.rule === "exact"));
  assert(!C.check(tops({ type: "when_start", inputs: { DO: { block: { type: "forever", inputs: { DO: { block: { type: "if", inputs: { C: { block: { type: "sense_is", fields: { Q: "people", OP: "=" }, inputs: { N: num(0) } } }, DO: { block: stop } } } } } } } } })).some((n) => n.rule === "exact")); });
test("a program's own names win over the names of sensors", () => {
  for (const v of ["people", "dust", "CO2", "force", "distance"]) { const p = tops(chain({ type: "var_set", fields: { V: v }, inputs: { X: num(0) } }, { type: "say", inputs: { X: { block: { type: "var_get", fields: { V: v } } } } })), t = words(p), r = L.program(t, { vars: [v] }); assert.deepStrictEqual([r.errors, words(r.program)], [[], t]); }
});
test("a sensor and a name that are called the same", () => {
  const p = tops(chain({ type: "var_set", fields: { V: "temperature" }, inputs: { X: { block: { type: "sense", fields: { Q: "temperature", SRC: "auto" } } } } }, { type: "say", inputs: { X: { block: { type: "var_get", fields: { V: "temperature" } } } } })), t = words(p), r = L.program(t, { vars: ["temperature"] });
  assert.strictEqual(t, "set temperature to temperature from auto\nsay temperature"); assert.deepStrictEqual(r.errors, []); assert.strictEqual(D.toPython(r.program), D.toPython(p));
  const ok = (n) => L.sentence(`set ${n} to 1`, { vars: [n], given: [] })?.type === "var_set"; assert.deepStrictEqual(["temperature", "distance", "timer", "people", "score"].map(ok), [false, false, false, true, true]);
});
test("the picture of a radar that only knows yes or no", () => { const S = require("../static/scan.js"), m = { people: [[null, null, null]] }; assert.strictEqual(S.scanWords(m), "One person, somewhere near"); assert.strictEqual(S.scanRange(m), 200); assert(!/0 cm/.test(S.scanSvg(m, 200))); });
test("brake: only for programs that drive without watching the distance", () => {
  const want = { avoid: false, avoid2: false, follow: true, square: true, blink: false, remote: true, alarm: false, parking: false, logger: false, servo: false,
    guard: false, presence: false, radar: false, zone: false, counter: false, shake: false, spirit: false, compass: false, door: false, air: false, plant: false, station: false, motion: false, learn: false, strange: false, voicelamp: false, face: false, wave: false, card: false, kitchen: false };
  for (const e of BLOCK_EXAMPLES) { const p = prog(e.text); assert.strictEqual(brakes(p), want[e.id], e.id); assert.ok(!/brake_before/.test(D.toPython(p) + D.toPython(p, { brake: 0 }) + D.toPython(p, { brake: -3 }) + D.toPython(p, { brake: NaN })), e.id); }
  for (const t of ["wait until distance is less than 10", "say (laser distance on the front)", "say (ultrasonic distance with trigger pin 13 and echo pin 15)", "follow the wall on the left"]) assert.ok(!brakes(start("drive forward\n" + t)), t);
  assert.ok(brakes(start("drive forward\nwait until temperature is greater than 30")));
  for (const t of ["remember the room with the laser", "say (number of things closer than 100 cm)", "wait until something new is in the room", "say (how often something passed closer than 60 cm)", "wait until somebody is here"]) assert.ok(brakes(start("drive forward\n" + t)), t);
  assert.ok(!brakes(start("drive forward\nwait until laser sees something between -30 and 30 degrees closer than 50 cm")));
});
test("brake: a loose or switched-off block doesn't switch it off", () => {
  const p = start("drive forward at 50 %\nwait 2 seconds"); p.blocks.blocks.push({ type: "sense", fields: { Q: "distance" } }, { type: "explore" }); assert.ok(brakes(p));
  p.blocks.blocks.push({ type: "when_start", disabledReasons: ["MANUALLY_DISABLED"], inputs: { DO: { block: { type: "explore" } } } }); assert.ok(brakes(p));
  p.blocks.blocks[0].inputs.DO.block.next.block.next = { block: { type: "explore", enabled: false } }; assert.ok(brakes(p));
});
test("... for N seconds needs somebody who looks again", () => {
  const once = (t) => C.check(prog(t)).filter((n) => n.rule === "once").length;
  assert.strictEqual(once('when screen button "Go" is pressed\n    if pin 16 is on for 3 seconds then\n        beep'), 1); assert.strictEqual(once("when the program starts\n    forever\n        if pin 16 is on for 3 seconds then\n            beep"), 0); assert.strictEqual(once("every 1 seconds\n    if pin 16 is on for 3 seconds then\n        beep"), 0);
});
test("a knock sensor measures up to 100 g", () => assert.deepStrictEqual(C.check(prog("when g-force goes above 50\n    beep")).filter((n) => n.rule === "reach"), []));
test("default pins never collide", () => {
  const all = {}; for (const [id, keys] of Object.entries({ motor_pins: "ABCDEF", ultra: "TE", pin_set: "P", pin_button: "P", servo: "P", buzzer: "P", regulate: "P" })) for (const k of keys) { const n = D.DEF[id].args[k].d; assert.ok(!all[n], `pin ${n}: ${id} and ${all[n]}`); all[n] = id; assert.ok([7, 11, 12, 13, 15, 16, 18, 19, 21, 22, 23, 24, 26, 29, 31, 32, 33, 35, 36].includes(+n)); }
  assert.deepStrictEqual("ABCDEF".split("").map((k) => +D.DEF.motor_pins.args[k].d), [29, 31, 32, 35, 36, 26]);
  assert.deepStrictEqual([D.DEF.ultra.args.T.d, D.DEF.ultra.args.E.d, D.DEF.buzzer.args.P.d, D.DEF.regulate.args.P.d, D.DEF.pin_set.args.P.d, D.DEF.pin_button.args.P.d, D.DEF.servo.args.P.d], ["13", "15", "22", "18", "11", "16", "33"]);
  const fresh = tops({ type: "when_start", inputs: { DO: { block: chain(...["motor_pins", "pin_set", "servo", "buzzer", "regulate"].map((type) => ({ type })), { type: "say", inputs: { X: { block: { type: "ultra" } } } }) } } }, { type: "when_pinbutton", inputs: { DO: { block: { type: "beep" } } } });
  assert.deepStrictEqual(C.check(fresh).filter((n) => n.rule === "pins"), []);
});
test("attributes", () => {
  const of = (k) => D.DEFS.filter((d) => d[k]).map((d) => d.id).sort().join(" ");
  assert.strictEqual(of("endless"), "explore follow_color follow_wall forever keep_distance pad_drive regulate"); assert.strictEqual(of("keeps"), "drive steer");
  assert.strictEqual(of("wheels"), "drive drive_cm drive_for explore face follow_color follow_wall keep_distance pad_drive steer stop turn");
});

/* =====================================================================
   The twelve rules: [rule, options, program with the mistake, the note is about, words after the repair (null: nothing to repair), similar programs without it]
   ===================================================================== */
const PINS = [7, 11, 12, 13, 15, 16, 18, 19, 21, 22].map((n) => ({ n, used: n === 7, note: n === 12 ? "special" : "" }));
const inv = (x) => ({ sources: { distance: [{ id: "i2c:1:0x29:vl53l0x", label: "laser" }] }, serial: [], servos: [], analog: [], topics: [], lidars: [], pins: PINS, ...x });
const robot = { drive: { kind: "pins", left: [29, 31, 32], right: [35, 36, 26] }, ultra: { trig: 13, echo: 15 }, parts: [{ name: "lamp", pin: 11 }] };
const W = "when the program starts\n    ", R = { mode: "robot" };
const CASES = [
  ["brief", {}, W + "drive forward at 50 %\n    turn left 90 degrees", "drive", W + "drive forward at 50 % for 1 seconds\n    turn left 90 degrees", [W + "drive forward at 50 %\n    wait 1 seconds\n    turn left 90 degrees", W + "drive forward at 50 % for 1 seconds\n    turn left 90 degrees", W + "drive forward at 0 %\n    turn left 90 degrees"]],
  ["brief", {}, W + "repeat 4 times\n        drive forward-left at (screen slider \"speed\") %\n        stop driving", "drive", W + "repeat 4 times\n        drive forward-left at (screen slider \"speed\") % for 1 seconds\n        stop driving".replace("(screen slider \"speed\")", "screen slider \"speed\""), []],
  ["brief", {}, W + "steer: forward 50 % and right 20 %\n    stop the program", "steer", W + "steer: forward 50 % and right 20 %\n    wait 1 seconds\n    stop the program", [W + "steer: forward 0 % and right 0 %\n    stop the program"]],
  ["neverends", {}, W + "say \"go\"\n    drive forward at 50 %", "drive", W + "say \"go\"\n    drive forward at 50 % for 1 seconds",
    [W + "drive forward at 50 %\n    wait 2 seconds", W + "drive forward at 50 %\n\nwhen screen button \"Go\" is pressed\n    stop driving", W + "drive forward at 50 %\n\nwhen distance goes below 20\n    beep at 660 Hz for 0.2 seconds", W + "for 5 seconds keep doing\n        drive forward at 50 %"]],
  ["neverends", {}, W + "steer: forward 40 % and right 40 %", "steer", W + "steer: forward 40 % and right 40 %\n    wait 1 seconds\n    stop driving", []],
  ["neverends", { brake: 15 }, W + "drive backward at 50 %", "drive", W + "drive backward at 50 % for 1 seconds", []],
  ["neverends", { brake: 15, ...R, inv: inv({ sources: {} }) }, W + "drive forward at 50 %", "drive", W + "drive forward at 50 % for 1 seconds", []],
  ["unreachable", {}, W + "drive around at 50 % and avoid things closer than 30 cm\n    say \"done\"", "explore", W + "for 20 seconds keep doing\n        drive around at 50 % and avoid things closer than 30 cm\n    say \"done\"",
    [W + "for 5 seconds keep doing\n        drive around at 50 % and avoid things closer than 30 cm\n    say \"done\"", W + "for 5 seconds keep doing\n        drive around at 50 % and avoid things closer than 30 cm\n        say \"done\"",
      W + "drive around at 50 % and avoid things closer than 30 cm\n    say \"done\"\n\nwhen screen button \"Go\" is pressed\n    stop driving", "to roam do\n    drive around at 50 % and avoid things closer than 30 cm\n    beep at 660 Hz for 0.2 seconds\n\nto twice do\n    do \"roam\"\n\n" + W + "for 5 seconds keep doing\n        do \"twice\""]],
  ["unreachable", {}, W + "forever\n        beep at 660 Hz for 0.2 seconds\n    say \"done\"\n\nwhen screen button \"Go\" is pressed\n    stop driving", "forever", W + "repeat 10 times\n        beep at 660 Hz for 0.2 seconds\n    say \"done\"\n\nwhen screen button \"Go\" is pressed\n    stop driving", [W + "forever\n        beep at 660 Hz for 0.2 seconds"]],
  ["unreachable", {}, W + "keep temperature near 25 with pin 18 which lowers it\n    say \"done\"\n\nwhen screen button \"Go\" is pressed\n    stop driving", "regulate", W + "for 20 seconds keep doing\n        keep temperature near 25 with pin 18 which lowers it\n    say \"done\"\n\nwhen screen button \"Go\" is pressed\n    stop driving", []],
  ["once", {}, W + "if button on pin 16 is pressed then\n        beep at 660 Hz for 0.2 seconds", "if", W + "forever\n        if button on pin 16 is pressed then\n            beep at 660 Hz for 0.2 seconds",
    [W + "forever\n        if button on pin 16 is pressed then\n            beep at 660 Hz for 0.2 seconds", W + "set x to 1\n    if x is less than 3 then\n        say \"hi\"", W + "wait 2 seconds\n    if temperature is less than 3 then\n        say \"hi\"", W + "if temperature is less than 3 then\n        say \"cold\"\n    forever\n        beep at 660 Hz for 0.2 seconds"]],
  ["once", {}, W + "if (screen button \"Go\" is held) and (not (camera sees red)) then\n        say \"a\"\n    else\n        say \"b\"\n    wait 1 seconds", "ifelse", null, []],
  ["exact", {}, W + "wait until distance equals 20", "sense_is|compare", W + "wait until distance is at most 20", [W + "wait until distance is at most 20", W + "wait until (current hour) equals 7", W + "wait until colour sensor sees red", W + "wait until number of faces equals 2"]],
  ["exact", {}, W + "wait until 30 equals temperature", "compare", W + "wait until 30 is at most temperature", []],
  ["exact", {}, W + "wait until 30 equals (laser distance on the front)", "compare", W + "wait until 30 is at least laser distance on the front", []],
  ["twodrivers", {}, W + "drive forward 30 cm at 50 %\n\nevery 5 seconds\n    turn left 90 degrees", "when_every", undefined, [W + "drive forward 30 cm at 50 %\n\nevery 5 seconds\n    stop driving", W + "drive forward 30 cm at 50 %\n\nwhen distance goes below 20\n    turn left 90 degrees", W + "drive forward 30 cm at 50 %\n\nevery 5 seconds\n    say \"hi\""]],
  ["twodrivers", {}, "to dance do\n    turn left 90 degrees\n\n" + W + "do \"dance\"\n\nevery 5 seconds\n    do \"dance\"", "when_every", undefined, []],
  ["pins", { ...R, inv: inv() }, W + "my robot's motors: left pins 29 31 speed 32, right pins 16 18 speed 26\n\nwhen the button on pin 16 is pressed\n    stop driving", "when_pinbutton", W + "my robot's motors: left pins 29 31 speed 32, right pins 16 18 speed 26\n\nwhen the button on pin 11 is pressed\n    stop driving", [W + "my robot's motors: left pins 29 31 speed 32, right pins 35 36 speed 26\n\nwhen the button on pin 16 is pressed\n    stop driving", W + "my robot's motors: left pins 29 31 speed 32, right pins 35 36 speed 32", W + "turn pin 11 on\n    if pin 11 is on then\n        blink pin 11 5 times, 0.5 seconds each"]],
  ["pins", { ...R, inv: inv({ robot }) }, W + "turn pin 29 on\n    wait 1 seconds\n    turn pin 29 off", "pin_set", W + "turn pin 16 on\n    wait 1 seconds\n    turn pin 16 off", [W + "turn pin 11 on", W + "say (ultrasonic distance with trigger pin 13 and echo pin 15)", W + "my robot's motors: left pins 31 29 speed 32, right pins 35 36 speed 26"]],
  ["pins", {}, W + "my robot's motors: left pins 29 31 speed 32, right pins 29 36 speed 26", "motor_pins", W + "my robot's motors: left pins 29 31 speed 32, right pins 7 36 speed 26", [W + "my robot's motors: left pins 29 31 speed 0, right pins 35 36 speed 0"]],
  ["loose", {}, "say \"loose\"\nwait 1 seconds\n\n" + W + "say \"hi\"", "say", W + "say \"hi\"\n    say \"loose\"\n    wait 1 seconds", ["say \"loose\"\nwait 1 seconds"]],
  ["loose", {}, "say \"loose\"\n\n" + W + "forever\n        say \"hi\"", "say", W + "say \"loose\"\n\n" + W + "forever\n        say \"hi\"", []],
  ["loose", {}, "say \"loose\"\n\nevery 2 seconds\n    say \"hi\"", "say", W + "say \"loose\"\n\nevery 2 seconds\n    say \"hi\"", []],
  ["empty", {}, W + "forever", "forever", undefined, [W + "forever\n        say \"hi\""]],
  ["empty", {}, "every 2 seconds", "when_every", undefined, []],
  ["empty", {}, tops({ type: "when_start", inputs: { DO: { block: { type: "if", inputs: { DO: { block: { type: "beep" } } } } } } }), "if", undefined, []],
  ["names", {}, W + "send message \"go\"\n    wait 1 seconds\n    send message \"go\"", "send_msg", undefined, [W + "send message \"go\"\n\nwhen I receive message \"Go\"\n    beep at 660 Hz for 0.2 seconds"]],
  ["names", {}, "when I receive message \"go\"\n    beep at 660 Hz for 0.2 seconds", "when_msg", undefined, []],
  ["names", {}, tops({ type: "when_start", inputs: { DO: { block: { type: "say", inputs: { X: { block: { type: "var_get", fields: { V: "speed" } } } } } } } }), "var_get", undefined, [W + "change speed by 1\n    say speed", W + "count i from 1 to 5\n        say i"]],
  ["range", {}, W + "drive forward at 150 % for 2 seconds", "drive_for", W + "drive forward at 100 % for 2 seconds", [W + "drive forward at 100 % for 2 seconds", W + "steer: forward -100 % and right -20 %\n    wait 1 seconds"]],
  ["range", {}, W + "steer: forward -150 % and right 120 %\n    wait 1 seconds", "steer", W + "steer: forward -100 % and right 100 %\n    wait 1 seconds", []],
  ["range", {}, W + "move servo 33 to 270 degrees", "servo", W + "move servo 33 to 180 degrees", [W + "move servo 33 to 180 degrees", W + "turn left 270 degrees", W + "wait 200 seconds"]],
  ["missing", { ...R, inv: inv() }, W + "say (distance from \"i2c:1:0x99:gone\")", "sense", W + "say distance", [W + "say distance", W + "say (distance from \"i2c:1:0x29:vl53l0x\")"]],
  ["missing", { ...R, inv: inv() }, W + "send \"LED:1\" to USB device \"/dev/ttyUSB7\"", "serial_send", W + "send \"LED:1\" to USB device auto", []],
  ["missing", { ...R, inv: inv() }, W + "say (value data of topic /nobody)", "topic_val", undefined, []],
  ["missing", { world: { balls: { red: [1, 1] } } }, W + "follow the purple thing at 50 %\n\nwhen the camera sees purple\n    beep at 660 Hz for 0.2 seconds", "follow_color", undefined, [W + "follow the red thing at 50 %"]],
];
const typeOf = (p, id) => { let t; const walk = (b) => { for (; b; b = b.next?.block) { if (b.id === id) t = b.type; Object.values(b.inputs || {}).forEach((i) => { walk(i.block); walk(i.shadow); }); } }; p.blocks.blocks.forEach(walk); return t; };
CASES.forEach(([rule, opt, text, about, after, clean], i) => test(`${i} ${rule}`, () => {
  const raw = typeof text === "string" ? prog(text) : text, p = edited(raw), before = copy(p), notes = C.check(p, opt);
  assert.deepStrictEqual(notes.map((n) => n.rule), [rule], JSON.stringify(notes));
  assert.deepStrictEqual(C.check(raw, opt).map((n) => [n.rule, n.text]), notes.map((n) => [n.rule, n.text]), "without ids");
  const [n] = notes; if (process.env.SHOW) console.log(`${n.rule} (${n.level}): ${n.text}${n.fix ? `  [${n.fix.label}]` : ""}`); assert.ok(about.split("|").includes(typeOf(p, n.block)), typeOf(p, n.block)); assert.ok(["danger", "warn", "tip"].includes(n.level)); assert.ok(/^[-A-Z0-9“].*[.”]$/.test(n.text) && !/undefined|null|NaN/.test(n.text), n.text);
  assert.strictEqual(!!n.fix, after !== undefined, "a repair is offered");
  if (n.fix) for (const q of [p, raw]) {
    const was = copy(q), f = C.applyFix(q, C.check(q, opt)[0].fix.ops); assert.deepStrictEqual(q, was, "the program that came in was changed");
    assert.deepStrictEqual(C.check(f, opt), [], "the repaired program still has notes"); assert.deepStrictEqual(D.splitKnown(f), { program: f, unknown: [], reset: [] });
    if (after) assert.strictEqual(words(f), after); assert.strictEqual(words(edited(f)), words(f), "Blockly loads something else"); saved(f, `fix${i}${q === p ? "a" : "b"}`);
  }
  assert.deepStrictEqual(p, before);
  for (const c of clean) assert.deepStrictEqual(C.check(prog(c), opt), [], c);
}));
test("all twelve rules are here", () => assert.strictEqual(new Set(CASES.map((c) => c[0])).size, 12));
test("words of the repair", () => {
  const n = C.check(start("drive forward at 50 %\nturn left 90 degrees"))[0]; assert.deepStrictEqual([n.level, n.fix.label], ["warn", "Drive for 1 second"]);
  const p = C.check(start("my robot's motors: left pins 29 31 speed 32, right pins 16 18 speed 26\nif button on pin 16 is pressed then\n    beep"), { ...R, inv: inv() }).find((x) => x.rule === "pins"); assert.ok(p.level === "danger" && p.text.startsWith("Pin 16 is the right motor and also a button."), p.text); assert.strictEqual(p.fix.label, "Use pin 11");
});
test("once: the steps behind it come along into the loop", () => { const p = start("if button on pin 16 is pressed then\n    turn pin 11 on\nif not (button on pin 16 is pressed) then\n    turn pin 11 off"), n = C.check(p); assert.deepStrictEqual(n.map((x) => x.rule), ["once"]); const f = C.applyFix(p, n[0].fix.ops); assert.deepStrictEqual(C.check(f), []); assert.ok(/^when the program starts\n {4}forever\n {8}if [^\n]*\n {12}turn pin 11 on\n {8}if [^\n]*\n {12}turn pin 11 off$/.test(words(f)), words(f)); });
test("neverends: the brake stops a robot that drives forward", () => { const p = start("drive forward at 50 %"); for (const o of [{}, { ...R, inv: inv() }, { ...R, inv: inv({ sources: {}, robot: { ultra: { trig: 13, echo: 15 } } }) }]) { assert.deepStrictEqual(C.check(p, { ...o, brake: 15 }), []); assert.strictEqual(C.check(p, { ...o, brake: 0 }).length, 1); } });
test("two pin conflicts get two different pins", () => {
  const p = start("my robot's motors: left pins 11 13 speed 0, right pins 16 18 speed 0\nturn pin 11 on\nbuzz pin 13 at 880 Hz for 0.3 seconds"), n = C.check(p, { inv: inv() }); assert.strictEqual(n.length, 2); assert.notStrictEqual(n[0].fix.label, n[1].fix.label);
  assert.deepStrictEqual(C.check(C.applyFix(p, n.flatMap((x) => x.fix.ops)), { inv: inv() }), []);
  assert.ok(C.check(p, { inv: inv({ pins: [{ n: 11 }, { n: 13 }] }) }).every((x) => x.level === "danger" && !x.fix), "no free pin: no repair, but still a warning");
});
test("switched-off blocks are ignored", () => { const p = start("drive forward at 50 %\nturn left 90 degrees"); p.blocks.blocks[0].disabledReasons = ["MANUALLY_DISABLED"]; assert.deepStrictEqual(C.check(p), []); });
test("a repair for a block that is gone changes nothing", () => { const p = start("say \"hi\""); for (const op of ["set", "num", "type", "after", "wrap", "attach", "constructor"]) assert.deepStrictEqual(C.applyFix(p, [{ op, block: "gone", node: { type: "wait" } }]), p); assert.deepStrictEqual(C.applyFix(p, [{ op: "constructor", block: "#1" }]), p); });
test("repairs keep the rest of the file and the place on the screen", () => {
  const p = { ...tops({ type: "drive", id: "a", x: 40, y: 50, fields: { W: "left" }, inputs: { S: num(150) } }), studio: { mission: "star" } };
  const f = C.applyFix(p, [{ op: "num", block: "a", input: "S", value: 100 }, { op: "wrap", block: "a", node: { type: "for_time", inputs: { N: num(20) } } }]);
  assert.deepStrictEqual(f, { ...tops({ type: "for_time", x: 40, y: 50, inputs: { N: num(20), DO: { block: { type: "drive", id: "a", fields: { W: "left" }, inputs: { S: num(100) } } } } }), studio: { mission: "star" } });
});
test("pinRolesOf", () => {
  const p = edited(start("my robot's motors: left pins 29 31 speed 0, right pins 35 36 speed 26\nsay (ultrasonic distance with trigger pin 13 and echo pin 15)\nmove servo i2c:1:0x40:3 to 90 degrees\nmove servo 33 to 90 degrees\nturn pin 11 on\nif pin 16 is on then\n    beep"));
  assert.deepStrictEqual(C.pinRolesOf(p).map((x) => `${x.pin} ${x.role} ${typeOf(p, x.block)}`), ["29 motor motor_pins", "31 motor motor_pins", "35 motor motor_pins", "36 motor motor_pins", "26 motor motor_pins", "13 trigger ultra", "15 echo ultra", "33 servo servo", "11 output pin_set", "16 input pin_read"]);
  assert.deepStrictEqual(C.pinRolesOf({}), []);
});
test("no notes for the examples", () => { const world = { balls: { red: [1, 1] } }; for (const e of BLOCK_EXAMPLES) for (const o of [{}, { brake: 15, world }, { ...R, brake: 15, inv: inv({ robot }) }]) assert.deepStrictEqual(C.check(prog(e.text), o), [], e.id); });
test("300 blocks in less than 20 ms", () => {
  const some = ["drive forward at 50 %\nturn left 90 degrees", "repeat 3 times\n    if distance equals 20 then\n        move servo 33 to 270 degrees", "set x to (x + 1)\nturn pin 11 on"].join("\n"), p = edited(prog(Array(23).fill(W + some.replace(/\n/g, "\n    ")).join("\n\n")));
  const size = JSON.stringify(p).match(/"type":/g).length; assert.ok(size > 300, String(size)); C.check(p, { inv: inv({ robot }) });
  let best = 1e9; for (let i = 0; i < 5; i++) { const t = process.hrtime.bigint(); assert.ok(C.check(p, { inv: inv({ robot }) }).length > 20); best = Math.min(best, Number(process.hrtime.bigint() - t) / 1e6); } assert.ok(best < 20, best + " ms");
});
test("all scripts of the page can live together", () => {      // plain scripts share their names: the same const twice stops the whole page
  const html = fs.readFileSync(path.join(ROOT, "static/index.html"), "utf8"), own = [...html.matchAll(/src="\/static\/([\w-]+\.js)"/g)].map((m) => path.join(ROOT, "static", m[1])).filter((f) => fs.existsSync(f));
  assert.ok(own.length > 5); new (require("vm").Script)(own.map((f) => fs.readFileSync(f, "utf8")).join("\n;\n"));
});

const r = spawnSync(PY, ["-m", "py_compile", ...files], { encoding: "utf8" }); if (r.status !== 0) fail("python", String(r.stderr || r.error).slice(0, 1500));

/* =====================================================================
   In the practice room: the repaired program really goes somewhere
   ===================================================================== */
function drive(p) {      // -> how far from the start the robot is at the end, in cm
  return new Promise((done, no) => {
    const f = path.join(tmp, `run${drive.n = (drive.n || 0) + 1}.py`); fs.writeFileSync(f, D.toPython(p));
    const c = spawn(PY, [f, "--sim"], { env: { ...process.env, PYTHONPATH: ROOT, HOME: tmp, USERPROFILE: tmp, PYTHONIOENCODING: "utf-8" }, cwd: tmp }); let out = "", err = "", first = null, last = null; const t = setTimeout(() => c.kill("SIGKILL"), 20000);
    c.stdout.on("data", (x) => { out += x; }); c.stderr.on("data", (x) => { err += x; });
    c.on("close", () => { clearTimeout(t); for (const l of out.split("\n")) { const m = l.indexOf("{"); if (m < 0) continue; let e; try { e = JSON.parse(l.slice(m)); } catch (x) { continue; } if ((e.t || e.kind) === "robot") { first ||= e; last = e; } } last ? done(Math.hypot(last.x - 60, last.y - 135)) : no(new Error("no robot events\n" + err + out.slice(0, 500))); });
  });
}
(async () => {
  try {
    const p = start("drive forward at 50 %\nturn left 90 degrees"), [a, b] = await Promise.all([drive(p), drive(C.applyFix(p, C.check(p)[0].fix.ops))]);
    assert.ok(a < 5, `before the repair it hardly moves: ${a} cm`); assert.ok(b > 15, `after the repair it moved ${b} cm`);
  } catch (e) { fail("drive in the practice room", e); }
  fs.rmSync(tmp, { recursive: true }); console.log(bad ? `${bad} failed` : "all program check tests pass"); process.exit(bad ? 1 : 0);
})();
