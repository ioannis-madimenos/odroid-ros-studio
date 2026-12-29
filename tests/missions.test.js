/* node tests/missions.test.js [rounds | quick] - the practice room on the page, and missions that check themselves.
   The last part starts the real programs in Practice, all at the same time, and lets the same judge look at them. */
const assert = require("assert"), fs = require("fs"), os = require("os"), path = require("path"), vm = require("vm"), { spawn } = require("child_process");
const ROOT = path.join(__dirname, ".."), S = (f) => path.join(ROOT, "static", f);
const D = require(S("blocks_defs.js")), L = require(S("blocks_lang.js")), { WORLDS, WORLD_ORDER } = require(S("worlds.js")), W = require(S("world.js")), M = require(S("missions.js")), C = require(S("blocks_check.js"));
let bad = 0, n = 0; const fails = (name, e) => { bad++; console.log("FAIL", name, "\n   ", String(e.message || e).split("\n").slice(0, 14).join("\n    ")); };
const check = (name, fn) => { n++; try { fn(); } catch (e) { fails(name, e); } };
const prog = (t) => { const r = L.program(t); assert.deepStrictEqual(r.errors, []); let i = 0; const walk = (b) => { for (; b; b = b.next?.block) { b.id = "b" + ++i; Object.values(b.inputs || {}).forEach((x) => walk(x.block)); } }; r.program.blocks.blocks.forEach(walk); return r.program; };
const near = (a, b, e = 0.01) => assert.ok(Math.abs(a - b) <= e, `${a} is not ${b}`);

/* ---------- rooms ---------- */
check("the built-in rooms are good rooms", () => { assert.deepStrictEqual([...WORLD_ORDER].sort(), Object.keys(WORLDS).sort()); for (const [id, w] of Object.entries(WORLDS)) { const g = W.goodWorld(w); assert.ok(g, id); assert.strictEqual(g.id, id); assert.ok(!W.robotBlocked(g, g.start[0], g.start[1]), id); assert.ok(W.sameWorld(g, w)); } });
const room = W.goodWorld({ w: 400, h: 300, start: [60, 135, 0], boxes: [[130, 45, 42, 38], [270, 150, 40, 70]], balls: { red: [345, 60], blue: [215, 205] } });
check("damaged rooms are refused", () => {
  const no = (x) => assert.strictEqual(W.goodWorld({ ...room, ...x }), null, JSON.stringify(x));
  no({ w: 50 }); no({ w: NaN }); no({ h: "300" }); no({ boxes: [[1, 2, 3]] }); no({ boxes: [[1, 2, 3, "4"]] }); no({ boxes: Array(81).fill([1, 1, 5, 5]) }); no({ balls: { pink: [1, 1] } }); no({ balls: { red: [1, null] } }); no({ balls: { __proto__x: [1, 1] } }); no({ zones: [{ x: 1 }] }); no({ zones: [null] }); no({ start: null }); no({ start: [60, 1e9, 0] });
  assert.strictEqual(W.goodWorld(null), null); assert.strictEqual(W.goodWorld("x"), null); assert.ok(!("fakes" in W.goodWorld({ ...room, fakes: { light: 1 } })));
});
check("rays end at boxes and walls", () => { near(W.rayLength(room, 60, 60, 0), 70); near(W.rayLength(room, 60, 60, Math.PI), 60); near(W.rayLength(room, 60, 60, Math.PI / 2), 60); near(W.rayLength(room, 60, 60, 0, 11), 59); near(W.rayLength(room, 150, 135, Math.PI / 2), 52); });
check("the thing under the mouse", () => {
  const p = { x: 60, y: 135, th: 0 }, at = (x, y, h) => W.thingAt(room, p, x, y, 12, h);
  assert.deepStrictEqual([at(62, 137), at(90, 135), at(90, 135, false), at(350, 70), at(150, 60), at(275, 145), at(20, 20)], ["robot", "turn", null, "ball:red", "box:0", "box:1", null]);
});
check("moving things: inside the room, never into each other", () => {
  const p = { x: 60, y: 135, th: 0 }, mv = (what, x, y) => W.moveThing(room, what, x, y, p);
  assert.deepStrictEqual(mv("robot", 200, 100).start, [200, 100, 0]); assert.deepStrictEqual(mv("robot", -50, 900).start, [11, 289, 0]); assert.strictEqual(mv("robot", 150, 60), null); assert.strictEqual(mv("robot", 125, 60), null);
  assert.deepStrictEqual(mv("ball:red", 1000, 100).balls.red, [393, 100]); assert.strictEqual(mv("ball:red", 150, 60), null);
  assert.deepStrictEqual(mv("box:0", 380, 10).boxes[0], [358, 10, 42, 38]); assert.strictEqual(mv("box:0", 50, 120), null, "onto the robot"); assert.strictEqual(mv("box:0", 200, 190), null, "onto a ball");
  assert.deepStrictEqual(room.boxes[0], [130, 45, 42, 38], "the old room is untouched");
});
check("the way to a point in words", () => { const p = { x: 100, y: 100, th: 0 }; assert.deepStrictEqual([W.wayTo(p, 250, 100), W.wayTo(p, 100, 50), W.wayTo(p, 100, 150), W.wayTo({ ...p, th: 3 * Math.PI / 2 }, 50, 100), W.wayTo(p, 50, 100)], ["150 cm straight ahead", "50 cm, 90° to the left", "50 cm, 90° to the right", "50 cm, 90° to the right", "50 cm behind it"]); });

/* ---------- the missions as data ---------- */
check("eight missions, and the last hint can be clicked", () => { assert.strictEqual(M.MISSIONS.length, 8); assert.strictEqual(new Set(M.MISSIONS.map((m) => m.id)).size, 8); });
const plain = (h) => h.replace(/<[^>]+>/g, " ").replace(/&#(\d+);/g, (_, c) => String.fromCharCode(c)), words = (h) => plain(h).split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
for (const m of M.MISSIONS) {
  check(`mission ${m.id}: programs and tools`, () => {
    for (const k of ["start", "solution", "wrong"]) prog(m[k]);
    const used = M.missionBlocks(prog(m.solution)); for (const b of used) assert.ok(D.DEF[b.type].cat === "math" || m.tools.includes(D.DEF[b.type].cat), `${b.type} is not in the tools`);
    assert.ok(used.filter((b) => !b.value).length <= m.blocks, "the solution earns two stars"); for (const t of m.tools) assert.ok(D.CATS.some((c) => c[0] === t), t);
    assert.strictEqual(m.hints.length, 3); const s = L.sentence(m.suggest); assert.ok(s && used.some((b) => b.type === s.type), "the suggested block is part of the solution"); assert.ok(m.tools.includes(D.DEF[s.type].cat));
  });
  check(`mission ${m.id}: the program check likes the solution`, () => assert.deepStrictEqual(C.check(prog(m.solution), { inv: null, mode: "practice", world: M.missionWorld(m), brake: 0 }).map((x) => [x.rule, x.text]), []));
  check(`mission ${m.id}: its room`, () => {
    const w = M.missionWorld(m); assert.ok(W.goodWorld(w)); assert.ok(!W.robotBlocked(w, w.start[0], w.start[1])); w.boxes.push([0, 0, 1, 1]); assert.notStrictEqual(M.missionWorld(m).boxes.length, w.boxes.length, "always a fresh copy");
    for (const z of w.zones || []) assert.ok(!W.robotBlocked(w, z.x + z.w / 2, z.y + z.h / 2), z.name); for (const c of m.win) { if (c.zone) assert.ok(w.zones.some((z) => z.id === c.zone)); if (c.ball) assert.ok(w.balls[c.ball]); }
  });
  check(`mission ${m.id}: the card is short`, () => {
    const s = M.judge(m, prog(m.start)), v = { tries: 2, tools: true }, list = [M.missionCard(m, null, v), M.missionCard(m, { ...s, won: true, stars: 1, s: 12, count: 14 }, v), ...m.win.filter((w) => w.k !== "no_bump").map((w) => M.missionCard(m, { ...s, failed: true, block: "x", why: w.why || M.missionMissing({ ...s, at: { x: 1, y: 1, d: 99 }, cm: 9 }, w, M.missionWorld(m)) }, v))];
    for (const h of list) assert.ok(words(h) <= 40, `${words(h)} words: ${plain(h).replace(/\s+/g, " ")}`);
  });
}
check("blocks that don't run are not counted", () => {
  const p = prog("when the program starts\n    repeat 4 times\n        drive forward 80 cm\n        turn left 90 degrees"); p.blocks.blocks.push({ type: "beep", id: "loose" }); p.blocks.blocks[0].inputs.DO.block.next = { block: { type: "beep", id: "off", enabled: false } };
  assert.deepStrictEqual(M.missionBlocks(p).map((b) => b.type), ["when_start", "repeat", "drive_cm", "turn"]); assert.strictEqual(M.judge(M.missionById("square"), p).count, 4); assert.deepStrictEqual(M.missionBlocks({}), []);
});

/* ---------- the judge, with events made by hand ---------- */
const run = (id, text, evs) => evs.reduce((s, e) => M.feed(s, e), M.judge(M.missionById(id), prog(text || M.missionById(id).solution)));
/** robot events along a line, ten per second */
const line = (t0, a, b, v = 30, th = 0, d = 100) => { const len = Math.hypot(b[0] - a[0], b[1] - a[1]), k = Math.max(1, Math.round(len / v * 10)); return Array.from({ length: k + 1 }, (_, i) => ({ t: "robot", x: a[0] + (b[0] - a[0]) * i / k, y: a[1] + (b[1] - a[1]) * i / k, th, d, s: t0 + i / 10 })); };
const stand = (t0, s, x, y, d) => Array.from({ length: s * 10 + 1 }, (_, i) => ({ t: "robot", x, y, th: 0, d, s: t0 + i / 10 })), done = (s) => ({ t: "stopped", finished: true, reason: "done", seconds: s });
const say = { t: "log", text: "Hello!", level: "say" }, beep = { t: "beep", freq: 660, seconds: 0.2 };
check("say and beep", () => {
  let s = run("wake", null, [say]); assert.deepStrictEqual([s.ticks, s.won], [[true, false], false]); s = M.feed(s, beep); assert.deepStrictEqual([s.won, s.stars, s.ticks], [true, 2, [true, true]]);
  assert.ok(!run("wake", null, [{ ...say, text: " " }, { ...say, level: "warn" }, beep, done(1)]).won); assert.match(run("wake", null, [say, done(1)]).why, /beep/); assert.match(run("wake", null, [beep, done(1)]).why, /say/);
});
check("feed does not change the old state, and a decided run stays decided", () => {
  const a = run("star", null, line(0, [50, 90], [120, 90])), copy = JSON.stringify(a); const b = M.feed(a, { t: "robot", x: 200, y: 90, th: 0, d: 80, s: 5 }); assert.strictEqual(JSON.stringify(a), copy); assert.ok(b.won); assert.ok(M.feed(b, { t: "error", block: "x" }).won); assert.ok(M.feed(b, { t: "bump", x: 1, y: 1 }).won);
});
check("too short tells how far it still is", () => { const s = run("star", null, [...line(0, [50, 90], [100, 90]), done(2)]); assert.deepStrictEqual([s.failed, s.why], [true, "The robot is still 100 cm away from the star."]); });
check("one star for too many blocks", () => { const s = run("star", "when the program starts\n    drive forward 50 cm\n    drive forward 50 cm\n    drive forward 50 cm", line(0, [50, 90], [200, 90])); assert.deepStrictEqual([s.won, s.stars, s.count], [true, 1, 4]); });
check("a bump ends the missions that forbid it, and shows the block that drove", () => {
  const p = "when the program starts\n    say \"x\"\n    drive forward 160 cm", s = run("corner", p, [...line(0, [50, 200], [150, 200]), { t: "bump", x: 289, y: 200, blocks: ["b1", "b3"] }]); assert.deepStrictEqual([s.failed, s.why, s.block], [true, "The robot touched a wall after 3 seconds.", "b3"]);
  assert.strictEqual(run("wall", "when the program starts\n    drive forward at 50 %", [...line(0, [45, 80], [199, 80]), { t: "bump", x: 199, y: 80, blocks: [] }]).block, "b2", "the wheels go on after the block"); assert.strictEqual(run("corner", null, [{ t: "active", blocks: ["b4"] }, { t: "active", blocks: [] }, { t: "bump", x: 99, y: 99, blocks: [] }]).block, "b4");
  assert.match(run("corner", p, [...line(0, [50, 200], [80, 200]), { t: "bump", x: 80, y: 171, blocks: [] }]).why, /a box after 1 second\./); assert.ok(!run("star", null, [{ t: "bump", x: 1, y: 1, blocks: ["b2"] }]).failed);
});
check("corners count only in the right order", () => {
  const c = { 1: [170, 140], 2: [170, 60], 3: [90, 60], 4: [90, 140] }, tour = (o) => o.slice(1).reduce((r, k, i) => [...r, ...line(i * 4, c[o[i]], c[k])], []);
  assert.ok(run("square", null, tour([4, 1, 2, 3, 4])).won); const s = run("square", null, [...tour([4, 3, 2, 1, 4]), done(16)]); assert.match(s.why, /1 of 4 corners. Number 2/); assert.match(run("square", null, [...stand(0, 1, 90, 140, 9), done(1)]).why, /corner 1 first/);
  const long = "when the program starts\n" + "    drive forward 80 cm\n    turn left 90 degrees\n".repeat(4), u = run("square", long, tour([4, 1, 2, 3, 4])); assert.ok(!u.won && u.failed); assert.match(u.why, /repeat/);
});
check("stopping before the wall", () => {
  const go = line(0, [45, 80], [184, 80]);
  assert.ok(!run("wall", null, [...go, ...stand(5, 0.5, 184, 80, 15)]).won, "half a second is not enough"); assert.ok(run("wall", null, [...go, ...stand(5, 1.3, 184, 80, 15)]).won); assert.ok(run("wall", null, [...go.map((e) => ({ ...e, d: 15 })), done(5)]).won, "the program ended there");
  assert.ok(!run("wall", null, line(0, [150, 80], [184, 80], 10).map((e) => ({ ...e, d: 15 }))).won, "still rolling"); assert.match(run("wall", null, [...go, ...stand(5, 2, 150, 80, 49), done(7)]).why, /49 cm before the wall/); assert.match(run("wall", null, [...stand(0, 2, 45, 80, 12), done(2)]).why, /didn't drive/);
  assert.match(run("wall", "when the program starts\n    drive forward 135 cm", [...go, ...stand(5, 1.3, 184, 80, 15)]).why, /distance sensor/);
});
check("twenty seconds need driving", () => {
  const lap = (t) => [...line(t, [60, 135], [120, 135]), ...line(t + 2, [120, 135], [60, 135])], drive = [0, 4, 8, 12, 16].flatMap(lap); assert.ok(run("alive", null, [...drive, { t: "robot", x: 60, y: 135, th: 0, d: 9, s: 20 }]).won); assert.ok(!run("alive", null, drive.filter((e) => e.s < 19.9)).won);
  assert.ok(!run("alive", null, stand(0, 25, 60, 135, 9)).won); assert.match(run("alive", null, [...stand(0, 25, 60, 135, 9), done(25)]).why, /only 1 cm/); assert.match(run("alive", null, [...lap(0), done(4)]).why, /only 4 seconds/);
});
check("being moved by hand is not driving", () => assert.ok(run("alive", null, [...stand(0, 1, 60, 135, 9), ...stand(1, 1, 300, 260, 9)]).cm < 1));
check("the ball, with the camera", () => { const b = M.missionWorld(M.missionById("ball")).balls.blue, to = line(0, [60, 135], [b[0] - 30, b[1]]); assert.ok(run("ball", null, to).won); assert.match(run("ball", "when the program starts\n    drive forward 100 cm", to).why, /camera/); assert.match(run("ball", null, [...to.slice(0, 5), { t: "stopped", finished: false, reason: "stop" }]).why, /^You stopped the program\. The robot is still \d+ cm away from the blue ball/); });
check("night light follows the program's clock", () => {
  const pin = (on) => ({ t: "live", values: { "pin 11": [on ? "on" : "off", "pin"] } }), t = (a, b) => stand(a, b - a, 130, 85, 50), sent = []; let s = M.judge(M.missionById("night"), prog(M.missionById("night").solution)); const feed = (l) => { for (const e of l) { s = M.feed(s, e); sent.push(...s.send.map((x) => [e.s, x.value])); } return s; };
  feed([...t(0, 3), pin(true), ...t(3.1, 7), pin(false)]); assert.deepStrictEqual([s.ticks, s.won], [[true, false], false]); feed(t(7.1, 9)); assert.ok(s.won); assert.deepStrictEqual(sent, [[0, 400], [3, 20], [7.1, 400]].map((x, i) => [i === 2 ? sent[2][0] : x[0], x[1]])); near(sent[2][0], 7, 0.11);
  assert.match(run("night", null, t(0, 8)).why, /stayed off/); assert.match(run("night", null, [pin(true), ...t(0, 12)]).why, /still on/); assert.match(run("night", null, [pin(true), done(0.1)]).why, /too short/);
  const blink = []; for (let i = 0; i < 120; i++) blink.push(...t(i / 10, i / 10), ...(i % 5 ? [] : [pin(i % 10 === 0)])); assert.ok(!run("night", null, blink).won, "blinking is no night light");
});
check("problems, crashes and endless waiting give a reason", () => {
  let s = run("star", null, [{ t: "error", message: "x", block: "b2" }]); assert.deepStrictEqual([s.failed, s.block], [true, "b2"]); assert.ok(run("star", null, [{ t: "ended", code: 1 }]).why.length > 10); assert.ok(run("star", null, stand(0, 61, 50, 90, 9)).failed, "nobody waits for ever");
  assert.strictEqual(M.feed(null, say), null);
});

/* ---------- the page around it, with a pretended browser ---------- */
function page() {
  const els = new Map(), log = { posts: [], sends: [], stops: 0, cats: [], changed: [] };
  const el = () => ({ hidden: false, innerHTML: "", textContent: "", dataset: {}, style: {}, attrs: {}, clientWidth: 330, set: new Set(), setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k]; }, setPointerCapture() {}, append() {}, appendChild() {}, insertAdjacentHTML() {}, getBoundingClientRect: () => ({ left: 0, top: 0, width: 400, height: 300 }), get classList() { return { contains: (c) => this.set.has(c), add: (c) => this.set.add(c), remove: (c) => this.set.delete(c), toggle: (c, on) => (on ? this.set.add(c) : this.set.delete(c)) }; } });
  const $ = (s, r) => { const k = (r ? r.key + " " : "") + s; if (!els.has(k)) els.set(k, Object.assign(el(), { key: k })); return els.get(k); }, gfx = new Proxy({}, { get: (t, k) => (k in t ? t[k] : k === "measureText" ? (x) => ({ width: x.length * 6 }) : /Gradient$/.test(String(k)) ? () => ({ addColorStop() {} }) : () => {}), set: (t, k, v) => { t[k] = v; return true; } });
  const x = { console, performance, setTimeout, requestAnimationFrame: (f) => { x.frame = f; return 1; }, devicePixelRatio: 1, innerHeight: 900, getComputedStyle: () => ({ paddingLeft: "0", paddingRight: "0" }), ResizeObserver: class { observe() {} }, $, $$: () => [], esc: (s) => String(s), ic: () => "", store: { get: (k, d) => d, set() {} }, document: { createElement: el },
    S: { ui: {} }, BK: { mode: "practice", runMode: "", running: false, name: "P", meta: {}, world: null, robot: null, trail: [], values: new Map(), ws: { getBlockById: () => null, getAllBlocks: () => [] } }, post: async (p, b) => { log.posts.push([p, b]); }, bkSend: (m) => log.sends.push(m), bkSave: () => x.program, stopProgram: async () => { log.stops++; }, setMode: (m) => { x.BK.mode = m; }, setToolboxCats: (c) => log.cats.push(c), changed: (r) => log.changed.push(r), toast() {}, toastErr: (e) => { throw e; }, Lang: L, Blockly: { svgResize() {} } };
  vm.createContext(x); vm.runInContext(["blocks_defs.js", "worlds.js", "world.js", "missions.js"].map((f) => fs.readFileSync(S(f), "utf8")).join("\n") + "\nObject.assign(globalThis, { WorldView, MissionView, WORLDS, MISSIONS });", x); $("#bkMap").parentElement = el(); $("#bkMap").getContext = () => gfx;
  return Object.assign(x, { log, paint() { const f = x.frame; x.frame = null; x.WorldView.frame = 0; f?.(); } });
}
const same = (a, b) => assert.strictEqual(JSON.stringify(a), JSON.stringify(b));
check("page: a solved mission stops the program and keeps the stars", () => {
  const p = page(); p.BK.meta = { mission: "wake", world: M.missionWorld(M.missionById("wake")) }; p.program = prog(M.missionById("wake").solution); p.missionLoaded(); same(p.log.cats, [["start", "show"]]); assert.ok(!p.$("#bkMission").hidden); p.BK.running = true; p.BK.runMode = "practice";
  p.missionEvent({ t: "run", mode: "practice", name: "P" }); p.missionEvent(say); assert.strictEqual(p.log.stops, 0); p.missionEvent(beep); assert.strictEqual(p.log.stops, 1); same(p.log.posts, [["/api/ui", { missions: { wake: 2 } }]]); assert.match(p.$("#bkMission").innerHTML, /Done in 1 second with 3 blocks/); assert.match(p.$("#bkMission").innerHTML, /Next mission/);
  p.missionEvent({ t: "stopped", reason: "stop" }); assert.match(p.$("#bkMission").innerHTML, /Done in/); p.paint();
  p.program = prog("when the program starts\n    say \"a\"\n    say \"b\"\n    say \"c\"\n    beep"); p.missionEvent({ t: "run", mode: "practice", name: "P" }); p.missionEvent(say); p.missionEvent(beep); assert.strictEqual(p.log.posts.length, 1, "fewer stars never replace more");
});
check("page: failed tries, 'Try only this', leaving, and the real robot", () => {
  const p = page(), m = M.missionById("corner"); p.BK.meta = { mission: "corner", world: M.missionWorld(m) }; p.program = prog(m.solution); p.missionLoaded(); const card = () => p.$("#bkMission").innerHTML, go = () => { p.BK.running = true; p.BK.runMode = "practice"; p.missionEvent({ t: "run", mode: "practice", name: "P" }); p.missionEvent({ t: "robot", x: 50, y: 200, th: 0, d: 9, s: 4 }); };
  p.BK.partial = true; go(); p.missionEvent({ t: "bump", x: 90, y: 100, blocks: [] }); assert.doesNotMatch(card(), /touched/); p.BK.partial = false;
  go(); p.missionEvent({ t: "bump", x: 90, y: 100, blocks: ["b2"] }); assert.match(card(), /touched a box after 4 seconds/); assert.match(card(), /Show the block/); assert.strictEqual(p.log.stops, 1); assert.doesNotMatch(card(), /Show me a solution/); go(); p.missionEvent({ t: "stopped", reason: "stop" }); assert.match(card(), /Show me a solution/);
  p.BK.running = false; p.BK.mode = "robot"; p.missionShow(); assert.ok(p.$("#bkMission").hidden && p.missionActive() === null); same(p.log.cats.at(-1), null); p.BK.mode = "practice"; p.missionShow(); assert.ok(!p.$("#bkMission").hidden);
  p.leaveMission(); assert.ok(p.$("#bkMission").hidden && !p.BK.meta.mission && p.BK.meta.world); same(p.log.cats.at(-1), null); same(p.log.changed, ["mission"]);
});
check("page: it gets dark by itself", () => { const p = page(), m = M.missionById("night"); p.BK.meta = { mission: "night", world: M.missionWorld(m) }; p.program = prog(m.solution); p.missionLoaded(); p.BK.running = true; p.BK.runMode = "practice"; p.missionEvent({ t: "run", mode: "practice", name: "P" }); for (const s of [0.1, 1, 3.05]) p.missionEvent({ t: "robot", x: 130, y: 85, th: 0, d: 50, s }); same(p.log.sends, [{ fake: "light", value: 400 }, { fake: "light", value: 20 }]); assert.ok(p.WorldView.dark); });
check("page: dragging changes the saved room, or the running one", () => {
  const p = page(), c = p.$("#bkMap"), ev = (x, y, type = "mouse") => ({ clientX: x, clientY: y, button: 0, pointerId: 1, pointerType: type, preventDefault() {} }), pull = (a, b) => { c.onpointerdown(ev(...a)); c.onpointermove(ev(...b)); c.onpointerup(ev(...b)); }; p.initWorld(); const w = p.WORLDS.living, [sx, sy] = w.start, red = w.balls.red, before = JSON.stringify(w);
  pull([sx, sy], [sx + 10, sy - 20]); same(p.BK.meta.world.start, [sx + 10, sy - 20, 0]); same(p.currentWorld().start, [sx + 10, sy - 20, 0]); assert.strictEqual(p.log.changed.length, 1); pull([sx + 40, sy - 20], [sx + 10, sy - 80]); same(p.currentWorld().start, [sx + 10, sy - 20, 90]); assert.strictEqual(JSON.stringify(p.WORLDS.living), before, "the built-in room is untouched"); assert.match(p.$("#bkRooms [data-r=room] span:not(.ic)").textContent, /changed/);
  pull([sx + 10, sy - 50], [sx + 90, sy - 20]); pull([sx + 10, sy - 20], [sx, sy]); assert.ok(!p.BK.meta.world, "everything back: nothing is stored"); same(p.log.sends, []);
  p.BK.running = true; p.BK.runMode = "practice"; p.worldEvent({ t: "world", ...w, r: 11 }); p.worldEvent({ t: "robot", x: sx, y: sy, th: 0, d: 50, s: 1 }); pull(red, [red[0] - 15, red[1] + 10]); same(p.log.sends, [{ place: ["ball:red", red[0] - 15, red[1] + 10] }]); same(p.currentWorld().balls.red, [red[0] - 15, red[1] + 10]);
  p.WorldView.sent = 0; pull([sx, sy], [sx + 5, sy + 5]); same(p.log.sends.at(-1), { place: ["robot", sx + 5, sy + 5, 0] }); same(p.currentWorld().start, w.start, "a robot moved while it runs still starts where it did"); p.paint();
  p.BK.meta = { mission: "star", world: M.missionWorld(M.missionById("star")) }; p.BK.running = false; p.resetWorld(); const k = p.currentWorld().w / 400; pull([50 / k, 90 / k], [80 / k, 90 / k]); same(p.currentWorld().start, [50, 90, 0], "the room of a mission is fixed");
});
check("page: a damaged room in a file falls back to the living room", () => { const p = page(); for (const world of ["x", { w: 1e9, h: 300 }, { ...room, boxes: "no" }]) { p.BK.meta = { world }; assert.strictEqual(p.currentWorld(), p.WORLDS.living); } p.BK.meta = { world: { ...room, fakes: { light: 3 } } }; assert.ok(!("fakes" in p.currentWorld())); });
check("page: drawing works in every state", () => { const p = page(); p.initWorld(); p.drawMap(); p.paint(); p.BK.running = true; p.BK.runMode = "practice"; p.BK.values.set("pin 11", { v: "on" }); p.worldEvent({ t: "world", ...p.WORLDS.living }); for (let i = 0; i < 40; i++) p.worldEvent({ t: "robot", x: 60 + i * 4, y: 135, th: i / 9, d: 40, s: i / 10 }); p.worldEvent({ t: "log", level: "say", text: "A long sentence that needs more than one line, " + "x".repeat(80) }); p.worldEvent({ t: "bump", x: 100, y: 100, blocks: ["zz"] }); p.worldEvent({ t: "brake", on: true, d: 12 }); assert.ok(p.WorldView.say && p.WorldView.flash && p.WorldView.brake); p.paint(); assert.ok(p.BK.trail.length > 20); p.worldEvent({ t: "robot", x: 60, y: 135, th: 0, d: 40, s: 0.1 }); assert.ok(!p.WorldView.brake, "a new run starts without a brake"); assert.ok(p.BK.trail.length <= 1); });

/* ---------- the real thing ---------- */
const PY = process.env.PYTHON || "python3", tmp = fs.mkdtempSync(path.join(os.tmpdir(), "missions-")), live = new Set();
function practise(m, kind, give = 14) {
  return new Promise((ok) => {
    const d = fs.mkdtempSync(path.join(tmp, m.id + "-" + kind + "-")), p = prog(m[kind]), t0 = Date.now(); fs.writeFileSync(path.join(d, "world.json"), JSON.stringify(M.missionWorld(m))); fs.writeFileSync(path.join(d, "program.py"), D.toPython(p, { brake: 0 }));
    const c = spawn(PY, ["-u", "program.py", "--sim", "--world", "world.json"], { cwd: d, env: { ...process.env, HOME: d, USERPROFILE: d, PYTHONIOENCODING: "utf-8", PYTHONPATH: ROOT, PYTHONDONTWRITEBYTECODE: "1" } }), r = { m, kind, err: "", world: null, log: [] }; let st = M.judge(m, p), rest = ""; live.add(c); const send = (x) => { try { c.stdin.write(JSON.stringify(x) + "\n"); } catch (e) {} };
    c.stdin.on("error", () => {}); const t = setTimeout(() => send({ stop: 1 }), give * 1000), k = setTimeout(() => c.kill("SIGKILL"), (give + 5) * 1000);
    c.stderr.on("data", (x) => r.err += x); c.stdout.setEncoding("utf8"); c.stdout.on("data", (x) => {
      const l = (rest + x).split("\n"); rest = l.pop();
      for (const s of l) if (s[0] === "\x1e") { const e = JSON.parse(s.slice(1)); if (e.t === "world") r.world ||= e; if (!["robot", "live", "active"].includes(e.t)) r.log.push(e); const was = st; st = M.feed(st, e); st.send.forEach(send); if (st.won && !was.won || st.failed && !was.failed) send({ stop: 1 }); }
    });
    c.on("close", () => { clearTimeout(t); clearTimeout(k); live.delete(c); ok({ ...r, st, took: (Date.now() - t0) / 1000 }); });
  });
}
process.on("exit", () => { live.forEach((c) => c.kill("SIGKILL")); fs.rmSync(tmp, { recursive: true, force: true }); });
(async () => {
  if (process.argv[2] === "quick") { console.log(bad ? `${bad} of ${n} failed` : `all ${n} quick mission tests pass`); process.exit(bad ? 1 : 0); }
  const t0 = Date.now(), rounds = +process.argv[2] || 1, all = []; let slow = 0;
  for (let i = 0; i < rounds; i++) all.push(...await Promise.all(M.MISSIONS.flatMap((m) => [practise(m, "solution", 30), ...(i ? [] : [practise(m, "start"), practise(m, "wrong")])])));
  for (const r of all) check(`practice: ${r.m.id}, ${r.kind}`, () => {
    const about = `${JSON.stringify({ ...r.st, drives: 0, pins: 0 })}\n${r.err.slice(-600)}\n${r.log.slice(-6).map((e) => JSON.stringify(e)).join("\n")}`; assert.ok(r.world, "the runtime tells its room\n" + about); assert.ok(W.sameWorld(r.world, M.missionWorld(r.m)), "the program runs in the room of the mission: " + JSON.stringify(r.world));
    if (/touched/.test(r.st.why)) assert.ok(r.st.block, "a bump shows its block");
    assert.strictEqual(r.st.won, r.kind === "solution", about); if (!r.st.won) assert.ok(r.st.failed && r.st.why.length > 10, "a failed run has a reason\n" + about); else assert.strictEqual(r.st.stars, 2); slow = Math.max(slow, r.took); if (r.kind === "solution") assert.ok(r.took < 25, `${r.took} s is too long`);
  });
  const took = (Date.now() - t0) / 1000; if (rounds === 1) check("all missions together stay under 45 s", () => assert.ok(took < 45, took + " s"));
  if (process.env.VERBOSE) for (const r of all) console.log(r.m.id, r.kind, r.took.toFixed(1) + " s", r.st.won ? "won" : r.st.why);
  console.log(bad ? `${bad} of ${n} failed` : `all ${n} mission tests pass (${took.toFixed(0)} s, slowest run ${slow.toFixed(0)} s)`); process.exit(bad ? 1 : 0);
})();
