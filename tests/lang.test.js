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
