/* node tests/robot.test.js - my robot, the set-up and program files */
const assert = require("assert"), fs = require("fs"), os = require("os"), path = require("path"), { spawnSync, spawn } = require("child_process");
const D = require("../static/blocks_defs.js"), L = require("../static/blocks_lang.js"), R = require("../static/robot.js"), W = require("../static/setup.js"), P = require("../static/programs.js"), { BLOCK_EXAMPLES } = require("../static/blocks_examples.js");
const PY = process.env.PYTHON || "python3", ROOT = path.join(__dirname, ".."), tmp = fs.mkdtempSync(path.join(os.tmpdir(), "robot-"));
let bad = 0; const fail = (name, e) => { bad++; console.log("FAIL", name, "\n   ", String(e.message).split("\n").slice(0, 12).join("\n    ")); };
const check = (name, fn) => { try { fn(); } catch (e) { fail(name, e); } };
const same = assert.deepStrictEqual, copy = (x) => JSON.parse(JSON.stringify(x)), prog = (t) => { const r = L.program(t); same(r.errors, [], t); return r.program; };
const pinsRobot = { v: 1, name: "R", drive: { kind: "pins", left: [29, 31, 32], right: [35, 36, 26], topic: "/cmd_vel", top_cm_s: 62, top_deg_s: 200, measured: true }, front: "ultra:13:15", ultra: { trig: 13, echo: 15 }, parts: [{ name: "Lamp", pin: 11 }], sensors: [{ id: "s1", kind: "soil", name: "plant", at: "i2c:1:0x48:0", supply: 3.3, divide: 1, cal: { dry: 2.5, wet: 1.2 } }, { id: "s2", kind: "pir", name: "door", pin: 22 }], brake_cm: 15 };

/* ---------- which wheel is which ---------- */
check("all 8 wirings end with both wheels forward", () => {
  const pins = { left: [1, 2, 3], right: [4, 5, 6] }; let n = 0;
  for (const swapped of [false, true]) for (const revL of [false, true]) for (const revR of [false, true]) {
    // the real robot: which wheel hangs on these two pins, and does it go forward when the first pin is on?
    const wheel = (p) => { const first = p[0] < 4, w = first !== swapped ? "left" : "right", rev = w === "left" ? revL : revR, straight = p[0] < p[1]; return { wheel: w, dir: straight !== rev ? "forward" : "backward", en: p[2] }; };
    const r = R.solveWheels(pins, [wheel(pins.left), wheel(pins.right)]); assert.ok(r.ok);
    same([wheel(r.left).wheel, wheel(r.left).dir], ["left", "forward"]); same([wheel(r.right).wheel, wheel(r.right).dir], ["right", "forward"]);
    for (const p of [r.left, r.right]) assert.ok((p[0] < 4) === (p[2] === 3), "the speed pin stays with its motor");
    assert.strictEqual(/swapped/.test(r.text), swapped); assert.strictEqual(/backward/.test(r.text), revL || revR); n++;
  }
  same([n, pins], [8, { left: [1, 2, 3], right: [4, 5, 6] }]);
});
check("answers that can't be right ask again", () => {
  const p = R.ROBOT_MOTORS, one = { wheel: "left", dir: "forward" };
  const twice = R.solveWheels(p, [one, one]); same([twice.ok, twice.again], [false, 0]); assert.match(twice.text, /both times/);
  const none = R.solveWheels(p, [one, { wheel: "none" }]); same([none.ok, none.again], [false, 1]); assert.match(none.check.join(" "), /own power.*GND.*jumper/); assert.ok(!none.left);
  assert.ok(!R.solveWheels(p, [one]).ok);
});

/* ---------- the profile ---------- */
check("pin notes and names", () => {
  same(R.pinNotes(pinsRobot), { 11: "Lamp", 13: "ultrasonic trigger", 15: "ultrasonic echo", 22: "door", 26: "right motor", 29: "left motor", 31: "left motor", 32: "left motor", 35: "right motor", 36: "right motor" });
  same(R.partNames(pinsRobot), { lamp: 11 }); same([R.pinNotes(null), R.partNames(null), R.partNames({})], [{}, {}, {}]);
  assert.ok(!R.pinNotes({ ...pinsRobot, drive: { kind: "ros", left: [29, 31, 0] } })[29]); assert.ok(!(0 in R.pinNotes({ ...pinsRobot, drive: { kind: "pins", left: [1, 2, 0], right: [3, 4, 0] } })));
});
check("free pins", () => {
  const inv = { robot: pinsRobot, pins: [{ n: 24, note: "SPI" }, { n: 12, used: true }, { n: 11 }, { n: 18 }, { n: 16 }, { n: 29 }] };
  same(R.freePins(inv, [18]), [16, 24]); same(R.freePins(inv, new Set(["16"])), [18, 24]); assert.ok(R.freePins(null, []).includes(11)); assert.ok(!R.freePins({ robot: pinsRobot }, []).includes(11));
});
check("suggested pins", () => {
  same(R.suggestMotors({}, null), R.ROBOT_MOTORS); same(R.suggestMotors({ robot: pinsRobot }, null).left, [29, 31, 32]);
  const mine = prog("when the program starts\n    my robot's motors: left pins 7 12 speed 33 , right pins 16 18 speed 22"); same(R.suggestMotors({}, mine), { left: [7, 12, 33], right: [16, 18, 22] });
  const few = R.suggestMotors({ pins: [7, 11, 12, 13, 15, 16, 29].map((n) => ({ n, used: n === 29 })) }, null); same(few, { left: [7, 11, 12], right: [13, 15, 16] });
  same(R.suggestUltra({}, []), { trig: 13, echo: 15 }); same(R.suggestUltra({ robot: pinsRobot }, []), { trig: 13, echo: 15 }); assert.ok(![13, 15].includes(R.suggestUltra({ robot: pinsRobot }, [13]).trig));
});
check("the usual pins are those of the blocks, and nothing overlaps", () => {
  const a = D.DEF.motor_pins.args, m = ["A", "B", "C", "D", "E", "F"].map((k) => +a[k].d); same(m, [...R.ROBOT_MOTORS.left, ...R.ROBOT_MOTORS.right]);
  const u = D.DEF.ultra.args; same([+u.T.d, +u.E.d], [R.ROBOT_ULTRA.trig, R.ROBOT_ULTRA.echo]);
  const all = [...m, +u.T.d, +u.E.d, ...["pin_set", "pin_button", "servo", "buzzer", "regulate"].map((id) => +D.DEF[id].args.P.d)]; same(new Set(all).size, all.length);
});
check("changing the profile", () => {
  const before = copy(pinsRobot), r = R.mergeRobot(pinsRobot, { ultra: { trig: 16, echo: 18 } }); same(r.front, "ultra:16:18"); same(R.mergeRobot(pinsRobot, { ultra: null }).front, "auto"); same(pinsRobot, before);
  same(R.mergeRobot(pinsRobot, { drive: { kind: "pins", left: [31, 29, 32] } }).drive, { ...pinsRobot.drive, left: [31, 29, 32] });
  const ros = R.mergeRobot(pinsRobot, { drive: { kind: "ros" } }).drive; same(ros, { kind: "ros", topic: "/cmd_vel", top_cm_s: 40, top_deg_s: 103, measured: false });
  same([R.defaultRobot("x", { ros: true }).drive.kind, R.defaultRobot("x").drive.kind, R.defaultRobot('a"b\\' + "z".repeat(40)).name.length], ["ros", "none", 24]);
});
check("the ultrasonic sensor is there exactly once, in front", () => {
  const inv = { sources: { distance: [{ id: "topic:/a", label: "a" }], light: [{ id: "l", label: "l" }] } }, one = R.withRobot(inv, pinsRobot), two = R.withRobot(one, pinsRobot);
  same(two.sources.distance.map((s) => s.id), ["ultra:13:15", "topic:/a"]); same(R.withRobot(two, { ...pinsRobot, ultra: null }).sources.distance.map((s) => s.id), ["topic:/a"]);
  assert.ok(!("distance" in R.withRobot(R.withRobot({ sources: {} }, pinsRobot), null).sources));
});
check("wheels", () => {
  for (const e of BLOCK_EXAMPLES) assert.ok(R.hasWheels(prog(e.text), { robot: pinsRobot, ros: false }), e.id);
  const plain = prog("when the program starts\n    drive forward"), own = prog("when the program starts\n    repeat 2 times\n        my robot's motors: left pins 7 12 speed 33 , right pins 16 18 speed 22\n        my robot's top speed is 55 cm per second");
  const kind = (k) => ({ ...pinsRobot, drive: { kind: k } });
  same([[null, true], [null, false], [kind("ros"), true], [kind("ros"), false], [kind("none"), true]].map(([robot, ros]) => R.hasWheels(plain, { robot, ros })), [true, false, true, false, false]); same(R.hasWheels(plain, null), false);
  assert.ok(R.hasWheels(own, { robot: kind("none") })); const w = R.wheelBlocks(own); same(w.map((b) => b.type), ["motor_pins", "top_speed"]); assert.ok(w.every((b) => !b.next));
  own.blocks.blocks[0].inputs.DO.block.enabled = false; same(R.wheelBlocks(own), []); same(R.wheelBlocks({}), []);
  same(R.blockMotors(prog("when the program starts\n    my robot's motors: left pins 7 7 speed 33 , right pins 16 18 speed 22")), null);
});
check("names for pins", () => {
  for (const n of ["lamp", "red LED 2", "Λάμπα"]) same(R.partProblem(n), ""); for (const n of ["", "3", 'a"b', "pin", "x".repeat(25), "<b>"]) assert.ok(R.partProblem(n), n); assert.ok(R.partProblem("LAMP", pinsRobot.parts));
});

/* ---------- the set-up ---------- */
check("measuring", () => {
  same([W.speedFrom(62), W.speedFrom(3), W.speedFrom(300)], [62, 3, 300]); for (const x of [0, -5, NaN, 2.9, 301]) assert.throws(() => W.speedFrom(x), /\w/);
  same(W.turnFrom(139.05), 103); for (const x of [0, 13, 2100, NaN]) assert.throws(() => W.turnFrom(x)); assert.ok(W.turnFrom(1080) < 1500);
  same([W.speedToKeep("ros", "top_cm_s", 90), W.speedToKeep("ros", "top_cm_s", 30), W.speedToKeep("pins", "top_cm_s", 90)], [40, 30, 90]);
});
check("the dial", () => {
  same([[0, -1], [-1, 0], [0, 1], [1, 0]].map(([x, y]) => Math.round(W.dialAngle(x, y))), [0, 90, 180, 270]);
  same(W.dialMove(0, 270, false), 270); same(W.dialMove(350, 10, true), 370); same(W.dialMove(5, 350, true), 0); same(W.dialMove(1075, 20, true), 1080); same(W.dialMove(1070, 40, false), 760);
  let t = 0; for (let a = 0; a <= 1080; a += 15) t = W.dialMove(t, a % 360, true); same(t, 1080); same([90, 360, 730].map(W.turnWords), ["90°", "1 turn", "2 turns and 10°"]);
});
check("steps", () => { same(W.wizardSteps("pins").length, 5); assert.ok(!W.wizardSteps("ros").includes("wheels")); same(W.wizardSteps("none"), ["move", "sensor"]); });
const codes = { wheels: W.wheelTestCode(pinsRobot.drive), nospeed: W.wheelTestCode({ left: [29, 31, 0], right: [35, 36, 0] }), sensor: W.sensorTestCode(pinsRobot.ultra), drive: W.measureCode("drive", pinsRobot.drive), turn: W.measureCode("turn", pinsRobot.drive), ros: W.measureCode("drive", { kind: "ros", topic: "/cmd_vel" }), rosturn: W.measureCode("turn", { kind: "ros" }) };
check("the small programs are valid and only use what the runtime has", () => {
  const files = Object.entries(codes).map(([k, c]) => { const f = path.join(tmp, k + ".py"); fs.writeFileSync(f, c); return f; }), r = spawnSync(PY, ["-m", "py_compile", ...files], { encoding: "utf8" }); same(r.status, 0, r.stderr);
  const rt = fs.readFileSync(path.join(ROOT, "blocks_runtime.py"), "utf8"); for (const c of Object.values(codes)) for (const m of c.matchAll(/(?<!def )\b([a-z_]\w*)\(/g)) assert.match(rt, new RegExp(`^def ${m[1]}\\(`, "m"), "missing in the runtime: " + m[1]);
  assert.match(codes.wheels, /motor_pins\(29, 31, 32, 35, 36, 26\)/); assert.ok(!/drive/.test(codes.wheels.replace(/^#.*/gm, ""))); assert.match(codes.drive, /brake_before\(25\)/); assert.ok(!/motor_pins/.test(codes.ros)); assert.match(codes.ros, /top_speed\(40\)/);
});
const oddName = 'x"; import os #\n\\', tryCode = R.sensorsCode([{ key: "distance", q: "distance", id: "ultra:13:15", unit: "cm" }, { key: oddName, q: "temperature", id: oddName, unit: "°C" }, { key: "temp", port: "/dev/x", name: "t" }]);
check("trying the sensors only reads", () => { assert.ok(!/drive|pin_set|motor|servo/.test(tryCode)); assert.match(tryCode, /doing_for\(60\)/); assert.match(tryCode, /except BlockError/); });
check("the sensor in front is the one the runtime takes", () => {
  const inv = (front, lidars, distance) => ({ robot: { front }, lidars: lidars.map((id) => ({ id })), sources: { distance: distance.map((id) => ({ id })) } });
  same([["auto", [], []], ["auto", [], ["ultra:13:15"]], ["auto", ["a"], ["ultra:13:15", "lidar:a"]], ["a", ["a"], ["lidar:a"]], ["ultra:13:15", ["a"], ["ultra:13:15"]], ["gone", [], ["i2c:1"]]].map((x) => R.frontId(inv(...x))), ["", "ultra:13:15", "lidar:a", "lidar:a", "ultra:13:15", ""]); same(R.frontId(null), "");
});
check("nothing but pin numbers gets into the Python", () => { for (const p of ["1); import os; print(1", 41, -1, 2.5, "x", undefined]) { assert.throws(() => W.sensorTestCode({ trig: p, echo: 15 })); assert.throws(() => W.wheelTestCode({ left: [p, 31, 32], right: [35, 36, 26] })); } });
check("the server takes the profiles the page makes", () => {
  const list = [pinsRobot, R.defaultRobot("Bot"), R.defaultRobot("Bot", { ros: true }), R.mergeRobot(R.defaultRobot("B"), { drive: { kind: "pins", left: [29, 31, 0], right: [35, 36, 0] } }), R.mergeRobot(pinsRobot, { drive: { kind: "ros", topic: "/a/cmd_vel" } }), R.mergeRobot(pinsRobot, { ultra: null, brake_cm: 0 })];
  const r = spawnSync(PY, ["-c", "import json,sys\ntry:\n    import aiohttp\nexcept ImportError:\n    print('skip'); sys.exit()\nimport blocks_api as b\nprint(json.dumps([b.clean_robot(x) for x in json.load(sys.stdin)]))"], { cwd: ROOT, input: JSON.stringify(list), encoding: "utf8", env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" } });
  same(r.status, 0, r.stderr); if (r.stdout.trim() === "skip") return; JSON.parse(r.stdout).forEach((x, i) => { const { updated, ...y } = x, { updated: _, ...want } = list[i]; same(y, want); });
});

/* ---------- program files ---------- */
check("export and import give the same program", () => {
  for (const e of BLOCK_EXAMPLES) { const data = { ...prog(e.text), studio: { format: 1, app: "3.1.0", hush: ["brief:x"], fakes: { light: 20 }, mission: "star", world: { v: 1, id: "a", name: "A", w: 400, h: 300, start: [60, 135, 0], boxes: [[1, 2, 3, 4]], balls: { red: [1, 2] }, zones: [{ id: "z", name: "Z", x: 1, y: 2, w: 3, h: 4, color: "red" }] } } }, r = P.fromExchange(P.toExchange(e.title, data, "3.1.0")); same(r, { name: e.title, data, unknown: [] }, e.id); }
  const d = JSON.parse(P.toExchange("A", prog("when the program starts\n    beep"), "3.1.0")); same([d.kind, d.format, d.app, d.name], ["odroid-studio-program", 1, "3.1.0", "A"]); assert.match(d.words, /beep/);
});
check("files that are not right are refused in plain words", () => {
  const ok = JSON.parse(P.toExchange("A", prog("when the program starts\n    beep"), "3.1.0")), not = (x, re) => assert.throws(() => P.fromExchange(typeof x === "string" ? x : JSON.stringify(x)), re);
  for (const x of ["", "{", "[]", "null", "7", { ...ok, kind: "x" }, { ...ok, format: "1" }, { ...ok, data: null }, { ...ok, data: { blocks: { blocks: {} } } }]) not(x, /not a program|damaged/); not({ ...ok, format: 2 }, /newer version/);
  let deep = { type: "beep" }; for (let i = 0; i < 20000; i++) deep = { type: "beep", next: { block: deep } }; const text = (() => { try { return JSON.stringify(deep); } catch (e) { return null; } })(); if (text) { try { P.fromExchange(JSON.stringify({ ...ok, data: { blocks: { blocks: [deep] } } })); } catch (e) { assert.match(e.message, /nested|damaged/); } }
});
check("what is unknown or strange is left out", () => {
  const p = prog("when the program starts\n    wait 1 seconds\n    beep\n    stop driving"), s = p.blocks.blocks[0].inputs.DO.block; s.next.block.type = "future"; const x = { ...p, python: "import os", studio: { world: { w: 1e9 }, hush: 7, fakes: { a: {} }, mission: "<img>", evil: 1, format: 1 } };
  const r = P.fromExchange(P.toExchange("../../x\u0000/y", x, "")); same(r.unknown, ["future"]); assert.match(D.toWords(r.data), /wait 1 seconds\n +stop driving/); same(Object.keys(r.data), ["blocks", "studio"]); same(r.data.studio, { format: 1 }); assert.match(r.name, /^[^/\\\0.][^/\\\0]{0,59}$/);
  const c = JSON.parse(P.toExchange("c", prog("when the program starts\n    beep"), "")); c.data.blocks.blocks[0].inputs.DO.block.type = "constructor"; same(P.fromExchange(JSON.stringify(c)).unknown, ["constructor"]);
  for (const n of ["", null, "...", "/", "x".repeat(200)]) assert.match(P.fileSafeName(n), /^[^/\\\0.][^/\\\0]{0,49}$/);
});
check("earlier versions in words", () => {
  same(P.markLines("a\n  b\n  b\nc\n", "a\nb").map((l) => l.other), [false, false, true, true]);
  const now = new Date(2026, 2, 5, 16, 0), at = (...a) => new Date(...a).getTime() / 1000;
  same(P.versionLine({ time: at(2026, 2, 5, 14, 32), blocks: 12, reason: "words" }, now), "Today 14:32 · 12 blocks · before “Turn into blocks”"); same(P.versionLine({ time: at(2026, 2, 4, 9, 5), blocks: 1, reason: "" }, now), "Yesterday 9:05 · 1 block"); assert.match(P.whenWords(at(2025, 11, 24, 9, 5), now), /24 Dec 2025 9:05/);
});

/* ---------- against the real runtime: a practice robot that is faster and turns slower than it thinks ---------- */
const sim = (name, code, world) => new Promise((done, no) => {
  const dir = fs.mkdtempSync(path.join(tmp, "sim-")), ev = []; fs.writeFileSync(path.join(dir, "p.py"), code); fs.writeFileSync(path.join(dir, "world.json"), JSON.stringify(world));
  const p = spawn(PY, ["-u", "p.py", "--sim", "--world", "world.json"], { cwd: dir, env: { ...process.env, PYTHONPATH: ROOT, PYTHONIOENCODING: "utf-8", PYTHONDONTWRITEBYTECODE: "1" } }); let out = "", err = "";
  const t = setTimeout(() => p.kill(), 20000); p.stdout.on("data", (d) => out += d); p.stderr.on("data", (d) => err += d);
  p.on("close", () => { clearTimeout(t); for (const l of out.split("\n")) if (l[0] === "\x1e") ev.push(JSON.parse(l.slice(1))); const r = ev.filter((e) => e.t === "robot"); r.length && ev.some((e) => e.t === "stopped" && e.finished) ? done(Object.assign(r, { ev })) : no(new Error(name + ": " + err.slice(-600) + ev.map((e) => e.t + (e.message || "")).slice(-5))); });
});
const world = { v: 1, id: "t", name: "T", w: 900, h: 600, start: [100, 300, 0], boxes: [], balls: {}, zones: [], real: { lin: 1.4, ang: 0.7 } };
const turned = (r) => { let a = 0; for (let i = 1; i < r.length; i++) { let d = r[i].th - r[i - 1].th; while (d > Math.PI) d -= 2 * Math.PI; while (d < -Math.PI) d += 2 * Math.PI; a += d; } return Math.abs(a) * 180 / Math.PI; };
(async () => {
  try {
    const head = "from blocks_runtime import *\n", [a, b] = await Promise.all([sim("drive", W.measureCode("drive", pinsRobot.drive), world), sim("turn", W.measureCode("turn", pinsRobot.drive), world)]);
    const cm = Math.hypot(a.at(-1).x - 100, a.at(-1).y - 300), top = W.speedFrom(cm), spin = W.turnFrom(turned(b));
    const [c, d] = await Promise.all([sim("40 cm", `${head}robot.top_lin = ${top / 100}\n@when_started\ndef s():\n    drive_cm("forward", 40, 50)\nrun()\n`, world), sim("90 degrees", `${head}robot.top_ang = ${spin * Math.PI / 180}\n@when_started\ndef s():\n    turn_deg("left", 90)\nrun()\n`, world)]);
    const drove = Math.hypot(c.at(-1).x - 100, c.at(-1).y - 300), t = turned(d); assert.ok(Math.abs(drove - 40) <= 2, `40 cm became ${drove}`); assert.ok(Math.abs(t - 90) <= 5, `90 degrees became ${t}`);
  } catch (e) { fail("measured speeds make distances right", e); }
  try {      // the first sensor does not answer
    const { ev } = await sim("sensors", tryCode.replace("doing_for(60)", "doing_for(0.7)").replace('sense("distance"', 'sense("nonsense"').replace("except BlockError", "except KeyError"), world), live = Object.assign({}, ...ev.filter((e) => e.t === "live").map((e) => e.values));
    same(live.distance, [null, "cm"]); same([typeof live[oddName][0], live[oddName][1], typeof live.temp[0]], ["number", "°C", "number"]);
  } catch (e) { fail("a silent sensor does not stop the others", e); }
  fs.rmSync(tmp, { recursive: true, force: true }); console.log(bad ? `${bad} failed` : "all robot tests pass"); process.exit(bad ? 1 : 0);
})();
