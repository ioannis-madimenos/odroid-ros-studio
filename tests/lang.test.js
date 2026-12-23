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
const r = spawnSync("python3", ["-m", "py_compile", ...files], { encoding: "utf8" }); if (r.status) { bad++; console.log("FAIL python", r.stderr.slice(0, 1500)); }
fs.rmSync(tmp, { recursive: true });
check("search", () => { for (const [q, id] of [["led", "pin_set"], ["obstacle", "explore"], ["servo", "servo"], ["temperature", null], ["graph", "show"]]) { const f = L.search(q); assert.ok(f.length, q); if (id) assert.strictEqual(f[0].id, id, q + " -> " + f[0].id); } });
console.log(bad ? `${bad} failed` : "all language tests pass"); process.exit(bad ? 1 : 0);
