/* node tests/lang.test.js - pseudocode -> blocks -> words -> Python */
const assert = require("assert"), fs = require("fs"), os = require("os"), path = require("path"), { spawnSync } = require("child_process");
const D = require("../static/blocks_defs.js"), L = require("../static/blocks_lang.js"), { BLOCK_EXAMPLES } = require("../static/blocks_examples.js");
let bad = 0; const check = (name, fn) => { try { fn(); } catch (e) { bad++; console.log("FAIL", name, "\n   ", e.message.split("\n").slice(0, 12).join("\n    ")); } };
const one = (s, vars) => { const n = L.sentence(s, { vars }); return n ? D.toWords({ blocks: { blocks: [n] } }).trim() : null; };
const say = (s, want, vars) => check(s, () => assert.strictEqual(one(s, vars), want));

say("go forward", "drive forward at 50 %");
say("Move back for 2 sec.", "drive backward at 50 % for 2 seconds");
say("drive 20cm forward", "drive forward 20 cm at 50 %");
say("turn left 90°", "turn left 90 degrees");
say("stop", "stop driving");
say("print hello world", 'say "hello world"');
say("blink the led on pin 7", "blink pin 7 5 times, 0.5 seconds each");
say("turn on pin 12", "turn pin 12 on");
say("wait 1,5 s", "wait 1.5 seconds");
say("avoid obstacles", "drive around at 50 % and avoid things closer than 30 cm");
say("follow the red ball", "follow the red thing at 50 %");
say("if distance < 20 then stop", "if distance is less than 20 then\n    stop driving");
say("if the distance is below 20 cm stop", "if distance is less than 20 then\n    stop driving");
say("if distance < 20 then stop and turn left else go forward", "if distance is less than 20 then\n    stop driving\n    turn left 90 degrees\nelse\n    drive forward at 50 %");
say("every 2 seconds say temperature", "every 2 seconds\n    say temperature");
say("when i see blue, beep", "when the camera sees blue\n    beep at 660 Hz for 0.2 seconds");
say("when temperature goes above 30 pop up \"hot, really\"", "when temperature goes above 30\n    pop up \"hot, really\"");
say("repeat 3 times drive forward 10 cm then turn right", "repeat 3 times\n    drive forward 10 cm at 50 %\n    turn right 90 degrees");
say("set speed to 40 + 2 * 3", "set speed to (40 + (2 × 3))", ["speed"]);
say("if button on pin 16 is pressed and not (light > 100) then stop", "if button on pin 16 is pressed and (not (light is greater than 100)) then\n    stop driving");
say("wait until distance > 50", "wait until distance is greater than 50");
say("make me a sandwich", null);

// --- found in review ---
say("wait 10 minutes", "wait 600 seconds");
say("drive forward 1.5 meters", "drive forward 150 cm at 50 %");
say("drive forward for 1.5 minutes", "drive forward at 50 % for 90 seconds");
say("if x = 5 then stop", null);
say("wait until x = 5", null);
say("count = 5", "set count to 5");
say("set pin 11 to off", "turn pin 11 off");
say("set pin 11 to 50", null);
say("set servo 33 to 90 degrees", one("turn servo 33 to 90 degrees"));
say("for 3 seconds drive forward then stop", "for 3 seconds keep doing\n    drive forward at 50 %\nstop driving");
say("set x to 10 - -5", "set x to (10 - -5)", ["x"]);
say("set x to 5 * speeed", null, ["x"]);
say("set x to -distance", null, ["x"]);
say('say "hi “there”"', 'say "hi “there”"');
say('say (join "x) y" with "z")', 'say (join "x) y" with "z")');
say("set distance to 5", null);
say("set times to times + 1", "set times to (times + 1)", ["times"]);
say("set x to 10 - times - 5", "set x to ((10 - times) - 5)", ["x", "times"]);
say("set servo angle to 90", "set servo angle to 90");
say("set x to 5 then set y to 6", "set x to 5\nset y to 6");
say("add 1 to x then stop", one("change x by 1", ["x"]) + "\nstop driving", ["x"]);
say("for 2 seconds drive forward then stop the program", "for 2 seconds keep doing\n    drive forward at 50 %\nstop the program");
say("set message to hello - world", 'set message to "hello - world"');
say("set x to (10 - my-speed)", "set x to (10 - my-speed)", ["x", "my-speed"]);
say("set ball color to 5", "set ball color to 5");
check("names are the same with and without capitals", () => assert.strictEqual(D.toWords(L.program("set Speed to 50\nchange speed by 10\ndrive forward at the speed %").program).trim(), "set Speed to 50\nchange Speed by 10\ndrive forward at Speed %"));
check("steps under 'when' without indenting", () => { const r = L.program("when the program starts\n# go\ndrive forward\nwait 2 seconds\nstop"); assert.deepStrictEqual([r.errors.length, r.program.blocks.blocks.length], [0, 1]); });
check("a device name does not swallow what follows", () => { for (const w of ["(value angle from USB device /dev/ttyACM0 but between 0 and 180)", "(value data of topic /chatter is at most 5)"]) { const b = L.sentence("say " + w)?.inputs.X.block; assert.ok(b && !["serial", "topic_val"].includes(b.type), w + JSON.stringify(b)); } });
say("if distance < 20 stop and turn left", "if distance is less than 20 then\n    stop driving\n    turn left 90 degrees");
say("repeat until distance < 20 drive forward then stop", one("repeat until distance < 20 drive forward") + "\nstop driving");
check("first step on the 'when' line, the rest under it", () => { for (const t of ["when the program starts drive forward\nwait 2 seconds\nstop", "when the program starts, drive forward\nwait 2 seconds\nstop"]) assert.ok(/drive\([\s\S]*wait\([\s\S]*stop_driving\(/.test(D.toPython(L.program(t).program)), t); });
check("ideas that don't parse end somewhere", () => { for (const t of ['show value temperature named "t"', "show value distance"]) assert.strictEqual(L.program("when the program starts\n    forever\n        " + t).errors.length, 1, t); });
check("odd names can be read back", () => { const t = "when the program starts\n    set how many times to 3\n    set time between beeps to 2\n    say how many times\n"; const r = L.program(t, { vars: ["how many times", "time between beeps"] }); assert.deepStrictEqual([r.errors, D.toWords(r.program)], [[], t]); });
check("an if inside forever may follow driving", () => assert.deepStrictEqual(L.program("when the program starts\n    forever\n        drive forward\n        if distance is less than 20 then\n            stop driving").errors, []));
const words = (t) => { const r = L.program(t); return [r.errors.length, D.toWords(r.program).trim()]; };
check("else if owns its lines", () => assert.deepStrictEqual(words("if distance < 20 then\n    stop\nelse if distance < 50 then\n    turn left 20 degrees\nelse\n    drive forward"),
  [0, "if distance is less than 20 then\n    stop driving\nelse\n    if distance is less than 50 then\n        turn left 20 degrees\n    else\n        drive forward at 50 %"]));
check("blank lines keep one stack", () => assert.strictEqual(L.program("drive forward\n\nwait 1 seconds\n\nstop").program.blocks.blocks.length, 1));
check("shapes that don't exist as blocks are reported", () => {
  assert.ok(L.program("when the program starts\n    forever\n        every 2 seconds\n            say hi").errors.length);
  assert.ok(L.program("when the program starts\n    stop the program\n    say hi").errors.length);
});
check("a name does not swallow the sum behind it", () => {
  const t = 'say (temperature from "My sensor" - 5)'; const b = L.sentence(t).inputs.X.block; assert.strictEqual(b.type, "math", JSON.stringify(b));
});
check("a disabled stack does not run", () => {
  const p = L.program("when the program starts\n    drive forward").program; p.blocks.blocks[0].disabledReasons = ["MANUALLY_DISABLED"];
  assert.ok(!/drive\(/.test(D.toPython(p)));
});
check("the chosen quantity reaches the sensor lookup", () => {
  let seen; L.sentence('say (temperature from "GPS")', { smart: (src, n, q) => { seen = [src, n, q]; return n; } }); assert.deepStrictEqual(seen, ["sense", "GPS", "temperature"]);
});

check("every block survives words -> blocks -> words", () => {
  const known = ["number", "x"];
  for (const d of D.DEFS) {
    if (d.literal || d.op || d.hideWords || ["yesno", "var_get"].includes(d.id)) continue;
    const mk = (d2) => { const fields = {}, inputs = {}; for (const [k, a] of Object.entries(d2.args)) { if (a.k === "do") continue; if (a.k === "bool") inputs[k] = { block: { type: "sense_is", fields: { Q: "distance", OP: "<" }, inputs: { N: { shadow: { type: "num", fields: { NUM: 7 } } } } } }; else if (["num", "any", "txt"].includes(a.k)) inputs[k] = { shadow: typeof a.d === "string" ? { type: "txt", fields: { TEXT: a.d } } : { type: "num", fields: { NUM: a.d } } }; else fields[k] = a.d; } return { type: d2.id, fields, inputs }; };
    let b = mk(d); if (d.out) b = d.out === "bool" ? { type: "wait_until", inputs: { C: { block: b } } } : { type: "say", inputs: { X: { block: b } } };
    const w = D.toWords({ blocks: { blocks: [b] } }), r = L.program(w, { vars: known });
    assert.deepStrictEqual([d.id, r.errors, D.toWords(r.program)], [d.id, [], w]);
  }
});
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "blk"));
const files = [];
for (const e of BLOCK_EXAMPLES) check("example " + e.id, () => {
  const r = L.program(e.text); assert.deepStrictEqual(r.errors, []);
  assert.strictEqual(D.toWords(r.program).trim(), e.text.trim());
  const f = path.join(tmp, e.id + ".py"); fs.writeFileSync(f, D.toPython(r.program)); files.push(f);
});
check("every block makes valid Python", () => {
  const all = D.DEFS.filter((d) => !d.hat && !d.out).map((d) => { const f = {}, i = {}; for (const [k, a] of Object.entries(d.args)) { if (["opt", "name", "smart"].includes(a.k)) f[k] = a.d; else if (a.k === "bool") i[k] = { block: { type: "yesno", fields: { V: "True" } } }; else if (a.k !== "do") i[k] = { shadow: { type: "num", fields: { NUM: 1 } } }; } return { type: d.id, id: d.id, fields: f, inputs: i }; });
  const outs = D.DEFS.filter((d) => d.out).map((d) => ({ type: "say", id: "s" + d.id, inputs: { X: { block: { type: d.id, id: d.id, fields: Object.fromEntries(Object.entries(d.args).filter(([, a]) => ["opt", "name", "smart", "field"].includes(a.k)).map(([k, a]) => [k, a.d])), inputs: Object.fromEntries(Object.entries(d.args).filter(([, a]) => ["num", "any", "txt"].includes(a.k)).map(([k]) => [k, { shadow: { type: "num", fields: { NUM: 1 } } }])) } } } }));
  const hats = D.DEFS.filter((d) => d.hat).map((d) => ({ type: d.id, id: d.id, fields: Object.fromEntries(Object.entries(d.args).filter(([, a]) => ["opt", "name", "smart"].includes(a.k)).map(([k, a]) => [k, a.d])), inputs: {} }));
  const link = (l) => l.reduceRight((n, b) => ({ ...b, ...(n ? { next: { block: n } } : {}) }), null);
  hats[0].inputs = { DO: { block: link([...all, ...outs]) } };
  const f = path.join(tmp, "all.py"); fs.writeFileSync(f, D.toPython({ blocks: { blocks: hats } })); files.push(f);
  // every function the blocks call must exist in the runtime
  const src = fs.readFileSync(f, "utf8"), rt = fs.readFileSync(path.join(__dirname, "../blocks_runtime.py"), "utf8");
  for (const n of new Set([...src.matchAll(/(?<![\w."])([a-z_]\w*)\(/g)].map((m) => m[1]))) if (!["range", "int", "stack_1", "forever"].includes(n) && !/^(stack_|my_|f_)/.test(n)) assert.ok(new RegExp(`^def ${n}\\(`, "m").test(rt), "missing in runtime: " + n);
});
const r = spawnSync(process.env.PYTHON || "python3", ["-m", "py_compile", ...files], { encoding: "utf8" }); if (r.status !== 0) { bad++; console.log("FAIL python", String(r.stderr || r.error).slice(0, 1500)); }
fs.rmSync(tmp, { recursive: true });
check("search", () => { for (const [q, id] of [["led", "pin_set"], ["obstacle", "explore"], ["servo", "servo"], ["temperature", null], ["graph", "show"]]) { const f = L.search(q); assert.ok(f.length, q); if (id) assert.strictEqual(f[0].id, id, q + " -> " + f[0].id); } });
// --- 3.1: how people really talk ---
const P = require("../static/blocks_phrases.js"), text = (n) => (n ? D.toWords({ blocks: { blocks: [n] } }).trim().replace(/\n */g, " / ") : null), get = (s, o) => { const u = L.understand(s, o); return u.sure ? text(u.node) : null; };
const every = (n, fn) => { for (; n; n = n.next?.block) { fn(n); Object.values(n.inputs || {}).forEach((i) => every(i.block, fn)); } };
/** Which way a program goes, from the blocks themselves. */
const ways = (n) => { const w = new Set(); every(n, (b) => { if (b.fields?.W && ["drive", "drive_for", "drive_cm", "turn", "follow_wall"].includes(b.type)) b.fields.W.split("-").forEach((x) => w.add(x)); if (b.type === "steer") { const v = (k) => b.inputs[k].shadow.fields.NUM; if (v("R")) w.add(v("R") > 0 ? "right" : "left"); if (v("F")) w.add(v("F") > 0 ? "forward" : "backward"); } }); return w; };
const sentences = fs.readFileSync(path.join(__dirname, "sentences.txt"), "utf8").split("\n").filter((l) => l && !l.startsWith("#")).map((l) => { const i = l.lastIndexOf(" => "); return [l.slice(0, i), l.slice(i + 4).trim()]; });
let sure = 0, clear = 0;
for (const [typed, want] of sentences) check("sentence: " + typed, () => {
  const u = L.understand(typed), g = u.sure ? text(u.node) : "?"; if (want !== "?") { clear++; if (u.sure) sure++; }
  assert.strictEqual(g, want); assert.ok(!u.sure || (u.node && !u.readAs && !u.ideas.length));
});
check("enough sentences, enough of them sure", () => { assert.ok(sentences.length >= 150, sentences.length); assert.ok(sure / clear >= 0.85, sure / clear); });
check("what was understood can be written and read again", () => {
  for (const [typed, want] of sentences) if (want !== "?") { const w = D.toWords({ blocks: { blocks: [L.understand(typed).node] } }), r = L.program(w, { vars: ["speed"] }); assert.deepStrictEqual([r.errors, D.toWords(r.program)], [[], w], typed); }
});
check("every sentence that worked before means the same", () => {
  for (const l of fs.readFileSync(__filename, "utf8").matchAll(/^say\("([^"\\]+)", (?:"|one)/gm)) { const vars = ["speed", "x", "times", "my-speed"], s = L.sentence(l[1], { vars }); assert.strictEqual(get(l[1], { vars }), text(s), l[1]); }
});

check("never the opposite direction, sure or suggested", () => {
  const OPP = { left: "right", right: "left", forward: "backward", backward: "forward" }, say = { left: ["left", "to the left", "to your left"], right: ["right", "to the right", "to your right"], forward: ["forward", "forwards", "ahead", "straight ahead", "fwd"], backward: ["backward", "backwards", "back", "in reverse"] };
  const turn = ["turn W", "turn W 45", "turn 45 W", "turn W 45 degrees", "turn 30 degrees W", "turn a bit W", "turn W slowly", "turn W for 2 seconds", "turn W until you see red", "turn around W", "turn W when something is close", "if you see a wall turn W", "keep turning W", "go W", "drive W", "go W 45 degrees", "trun W", "turn W 45 plese", "drive 50 cm W", "drive W 50 cm", "do not turn W", "never turn W", "drive a square W", "drive a circle W", "turn W at 30 %", "turn W and drive", "drive and turn W", "turn W 3 times", "every 5 seconds turn W", "please turn W quickly", "turn W as fast as you can", "spin W", "turn W and stop if you see red", "go to the W"];
  const move = ["drive W", "go W", "drive W 50 cm", "drive 50 cm W", "drive W slowly", "drive slowly W", "drive W a bit", "drive W fast for 2 seconds", "drive W until something is close", "drive W for 3 seconds", "drive W when i see red", "if there is no wall drive W", "driev W", "drive W 20 cn", "drive W 50", "do not drive W", "never go W", "drive W forever", "drive W and stop when you see red", "drive W and beep until something is close", "drive W 3 times", "drive W quickly to the door", "go W please", "drive W unless you see red", "drive W 20 cm for 3 seconds"];
  const typo = { left: ["lefft", "elft", "leftt"], right: ["rihgt", "rigth", "rigt", "rightt"], forward: ["forwrad", "foward", "forwrd"], backward: ["bakward", "backwrad", "bacward"] };
  let n = 0; for (const [list, dirs] of [[turn, ["left", "right"]], [move, ["forward", "backward"]]]) for (const t of list) for (const d of dirs) for (const w of [...say[d], ...typo[d]]) {
    const s = t.replace("W", w), u = L.understand(s), all = [u.node && [u.node, "node"], ...u.ideas.map((i) => [i.node, i.words])].filter(Boolean); n++;
    for (const [node, words] of all) { const g = ways(node); assert.ok(!g.has(OPP[d]) || g.has(d), `${s} -> ${words}: ${text(node)}`); }
    if (u.sure) assert.ok(ways(u.node).has(d), `${s} lost its direction: ${text(u.node)}`);
    if (/not|never/.test(t)) { assert.ok(!u.sure); for (const [node] of all) assert.ok(!ways(node).size, `${s} -> ${text(node)}`); }
  }
  assert.ok(n > 400);
});
check("a sentence with a wrong word never becomes sure, and keeps its numbers", () => {
  for (const s of ["drive forward 35 cm qwerty", "turn left 35 degrees qwerty", "qwerty wait 35 seconds", "drive forward at 35 % qwerty"]) { const u = L.understand(s); assert.ok(!u.sure && u.ideas.length && /35/.test(u.ideas[0].words), s + JSON.stringify(u.ideas.map((i) => i.words))); }
});
check("a typing mistake is repaired openly", () => {
  for (const [s, want, o] of [["trun left", "turn left 90 degrees"], ["drive forwrad", "drive forward at 50 %"], ["drive foward 20 cm", "drive forward 20 cm at 50 %"], ["drive forward at sped % for 2 seconds", "drive forward at speed % for 2 seconds", { vars: ["speed"] }], ["turn fann on", "turn pin 13 on", { parts: { fan: 13 } }]]) { const u = L.understand(s, o); assert.deepStrictEqual([u.sure, u.readAs, text(u.node)], [false, want, want], s); }
  assert.strictEqual(L.understand("say hi evry 5 seconds").readAs, 'every 5 seconds, say "hi"');
  assert.ok(L.understand("say hi evry 5 seconds").ideas.some((i) => i.words === 'say "hi evry 5 seconds"'));
});
check("no block for a song, no call of a block that does not exist", () => {
  const u = L.understand("play a song"); assert.ok(!u.sure && !u.node && u.ideas.every((i) => !/display/.test(i.words)));
  every(L.understand("do not hit anything").node, (b) => assert.strictEqual(b.type, "explore")); assert.deepStrictEqual([L.understand("make me a sandwich").node, L.understand("").ideas], [null, []]);
});
check("both readings are offered", () => {
  const has = (s, ...w) => { const i = L.understand(s).ideas.map((x) => text(x.node)); for (const x of w) assert.ok(i.includes(x), `${s}: ${x} not in ${i.join(" | ")}`); };
  has("turn 45", "turn left 45 degrees", "turn right 45 degrees"); has("drive 50", "drive forward 50 cm at 50 %", "drive forward at 50 %");
  has("drive 20 cm and turn left 4 times", "repeat 4 times / drive forward 20 cm at 50 % / turn left 90 degrees", "drive forward 20 cm at 50 % / repeat 4 times / turn left 90 degrees");
  has("drive forward and stop if you see red", "drive forward at 50 % / wait until camera sees red / stop driving"); has("turn off the fan", "turn pin 11 off"); has("do not drive", "stop driving");
});
check("named parts and own blocks", () => {
  const o = { parts: { lamp: 12, "left light": 22, fan: 13, doorbell: 16 }, funcs: ["wiggle", "dance", "big jump"] };
  assert.strictEqual(get("turn lamp on", { parts: { lamp: 11 } }), "turn pin 11 on"); assert.strictEqual(get("turn lamp on", { parts: [{ name: "lamp", pin: 11 }] }), "turn pin 11 on");
  for (const [s, w] of [["turn on the fan", "turn pin 13 on"], ["turn on the left light", "turn pin 22 on"], ["set the lamp to 30 %", "set pin 12 to 30 %"], ["blink the lamp twice", "blink pin 12 2 times, 0.5 seconds each"], ["when the doorbell is pressed beep", "when button on pin 16 is pressed becomes true / beep at 660 Hz for 0.2 seconds"], ["wiggle", 'do "wiggle"'], ["dance", 'do "dance"'], ["wiggle 3 times", 'repeat 3 times / do "wiggle"'], ["do big jump", 'do "big jump"'], ["turn on the led", null], ["turn on the pump", null]]) assert.strictEqual(get(s, o), w, s);
  assert.strictEqual(get("turn on the led", { parts: { fan: 11 } }), null); assert.ok(!L.understand("turn on the led", { parts: { fan: 11 } }).ideas.some((i) => /pin 11/.test(i.words)));
  assert.strictEqual(L.understand("turn on the led").note, "I used pin 11. Change it in the block if your LED is elsewhere."); assert.strictEqual(L.understand("turn lamp on", o).note, "");
  assert.strictEqual(get("set lamp to 30 %", { ...o, vars: ["lamp"] }), "set lamp to 30");
});
check("recipes stop the robot at the end", () => {
  const { check: inspect } = fs.existsSync(path.join(__dirname, "../static/blocks_check.js")) ? require("../static/blocks_check.js") : {};
  for (const s of ["drive a square", "drive a triangle", "drive in a circle", "dance", "patrol", "drive back and forth", "drive to the wall", "drive until something is close", "turn left until you see red", "drive forward and stop when you see red"]) {
    const u = L.understand(s); let going = false; assert.ok(u.sure, s); every(u.node, (b) => { if (["drive", "steer"].includes(b.type)) going = true; if (b.type === "stop") going = false; }); assert.ok(!going, s);
    if (inspect) { let id = 0; every(u.node, (b) => { b.id = "b" + id++; }); assert.deepStrictEqual(inspect({ blocks: { blocks: [{ type: "when_start", id: "s", inputs: { DO: { block: u.node } } }] } }, { mode: "practice" }).filter((n) => ["neverends", "brief"].includes(n.rule)), [], s); }
  }
});
check("whole programs in everyday words", () => {
  const t = (w, o) => { const r = L.program(w, o); return [r.errors.map((e) => e.line), D.toWords(r.program).trim()]; };
  assert.deepStrictEqual(t("when the program starts\n    forever\n        if you see a wall then\n            turn right 45\n        else if you see red\n            dance\n        else\n            drive slowly forward"),
    [[], "when the program starts\n    forever\n        if distance is less than 30 then\n            turn right 45 degrees\n        else\n            if camera sees red then\n                turn left 45 degrees\n                turn right 90 degrees\n                turn left 45 degrees\n                beep at 880 Hz for 0.2 seconds\n            else\n                drive forward at 30 %"]);
  assert.deepStrictEqual(t("drive until something is close\nturn around\ntake a photo every 10 seconds"), [[], "drive forward at 50 %\nwait until distance is less than 30\nstop driving\nturn left 180 degrees\n\nevery 10 seconds\n    take a photo"]);
  assert.deepStrictEqual(t("to wiggle do\n    turn left a bit\n\nwhen the program starts\n    wiggle\n    don't hit anything"), [[], 'to "wiggle" do\n    turn left 20 degrees\n\nwhen the program starts\n    do "wiggle"\n    drive around at 50 % and avoid things closer than 30 cm']);
  assert.deepStrictEqual(L.program("turn on the led").notes, ["I used pin 11. Change it in the block if your LED is elsewhere."]);
});
check("a line that is not clear stays an error, with ideas that fit there", () => {
  const src = "when the program starts\n    trun left\n    stop when you see red\n    play a song\n    turn 45", r = L.program(src); assert.deepStrictEqual(r.errors.map((e) => e.line), [2, 3, 4, 5]);
  assert.strictEqual(r.errors[0].ideas[0].words, "turn left 90 degrees"); assert.strictEqual(r.errors[1].ideas[0].words, "wait until camera sees red\nstop driving"); assert.deepStrictEqual(r.errors[3].ideas.map((i) => i.words), ["turn left 45 degrees", "turn right 45 degrees"]);
  for (const e of r.errors) for (const i of e.ideas) { const ls = src.split("\n"); ls.splice(e.line - 1, 1, ...i.words.split("\n").map((x) => "    " + x)); assert.ok(!L.program(ls.join("\n")).errors.some((x) => x.text !== r.errors.find((y) => y.text === x.text)?.text) && L.program(ls.join("\n")).errors.length === 3, i.words); }
});
check("fast enough", () => { const t = Date.now(); for (const [s] of sentences) L.understand(s); const ms = (Date.now() - t) / sentences.length; assert.ok(ms < 30, `${ms} ms`); const t2 = Date.now(); L.understand("drive forward and turn left when i see red and something is close then beep until it is dark or i press the A button and say hello ".repeat(3)); const long = Date.now() - t2; assert.ok(long < 8000, `${long} ms`); });
check("the tables only name words that exist", () => { for (const w of Object.values(P.hints)) for (const id of w.split(" ")) assert.ok(D.DEF[id], id); });
check("weight is the scale, until the program makes a name of it", () => { const q = (t) => JSON.stringify(L.program(t).program); for (const t of ["show weight as \"weight\"", "say weight"]) assert.ok(/"sense".*"weight"/.test(q("when the program starts\n    " + t)), t); assert.ok(/"var_get"/.test(q("when the program starts\n    set weight to 5\n    say weight"))); });
check("what a program calls its own values stays its own", () => {
  const words = (t) => { const r = L.program(t); assert.deepStrictEqual(r.errors, [], t); return D.toWords(r.program); };
  assert.ok(!/from auto/.test(words("when the program starts\n    set weight to 70\n    if the weight is greater than 50 then\n        stop driving"))); for (const n of ["the weight", "pulse", "oxygen", "gas", "moisture", "sound level"]) words(`when the program starts\n    set ${n} to 5\n    say ${n}`);
  assert.ok(/"Q":"heart"/.test(JSON.stringify(L.program("when pulse goes above 100\n    beep").program)));
});
check("a sensor's sentence is not changed inside what is said", () => {
  const o = { senses: { q: [], switches: [{ id: "own:s1", name: "Motion", says: "somebody moves" }], camera: false }, smart: (src, label) => (src === "switch" && label.toLowerCase() === "motion" ? "own:s1" : null) };
  for (const t of ["when somebody comes say somebody is here", "when the button on pin 16 is pressed say somebody is here"]) { const u = L.understand(t, o); assert.ok(/say "somebody is here"/.test(D.toWords({ blocks: { blocks: [u.node] } })), t + " -> " + D.toWords({ blocks: { blocks: [u.node] } })); }
});
check("a condition that has to last needs somebody who looks again", () => { assert.ok(!L.understand("while you see red for 2 seconds drive forward", {}).sure); const u = L.understand("when the plant is dry warn me", {}); assert.ok(u.sure && u.node.type === "when_sensor" && u.node.fields.Q === "moisture"); });
check("what a value means", () => {
  const M = require("../static/meaning.js"); for (const [q, l] of Object.entries(M.MEANINGS)) { assert.ok(D.QUANTITIES.some((x) => x[1] === q), q); l.forEach((x, i) => assert.ok(!i || x[0] > l[i - 1][0], q)); }
  assert.deepStrictEqual([M.meaningOf("co2", 650), M.meaningOf("co2", 1500), M.meaningOf("co2", null), M.meaningOf("co2", NaN), M.meaningOf("temperature", 20), M.meaningOf("battery", 80)], [["fresh air", false], ["open a window", true], null, null, null, null]);
  for (const q of D.GAS_Q) assert.ok(!M.MEANINGS[q], `${q}: no kind word about a gas that can hurt`);
});
console.log(bad ? `${bad} failed` : "all language tests pass"); process.exit(bad ? 1 : 0);
