/* ODROID Studio - the program check: finds the usual mistakes in a block program and repairs them.
   Pure functions on the saved tree (blocks_defs.js knows the blocks), for the browser and for Node. */
"use strict";

/* check(program, {inv, mode, world, brake}) -> [{rule, level: "danger" | "warn" | "tip", block: id, text, fix?: {label, ops}}]
   applyFix(program, ops)                    -> a new program
   pinRolesOf(program)                       -> [{pin, role, block: id, field, what}]
   Texts may contain names typed by the user: escape them before they go into HTML. */
const { check, applyFix, pinRolesOf } = (() => {
  const D = typeof module !== "undefined" ? require("./blocks_defs.js") : { DEF, QUANTITIES, segments, programNeeds, runningStacks, wantsBrake, isOff, inner, field, optLabel, notAhead };
  const HEADER_PINS = [7, 11, 12, 13, 15, 16, 18, 19, 21, 22, 23, 24, 26, 29, 31, 32, 33, 35, 36];      // when the board has not told us its pins
  const num = (n) => ({ shadow: { type: "num", fields: { NUM: n } } });
  const kids = (b) => Object.values(b.inputs || {}).flatMap((i) => [i?.block, i?.shadow]).filter(Boolean);
  const clone = (x) => JSON.parse(JSON.stringify(x));
  const lit = (b, k) => { const i = D.inner(b, k); return i?.type === "num" ? Number(D.field(i, "NUM")) : null; };      // a plain number, or null

  /** Names for all blocks. A program that never was in the editor has no ids: its blocks are called #1, #2 ... in reading order. */
  function idsOf(program) {
    const ids = new Map(); let n = 0;
    const walk = (b) => { for (; b; b = b.next?.block) { ids.set(b, b.id || `#${++n}`); kids(b).forEach(walk); } };
    (program.blocks?.blocks || []).forEach(walk);
    return ids;
  }
  /** Every block that is switched on: {b, d, top, runs, timed (inside "for ... seconds"), next (the step after it)} */
  function listAll(program) {
    const out = [], live = new Set(D.runningStacks(program));
    const on = (b) => { while (b && (!D.DEF[b.type] || D.isOff(b))) b = b.next?.block; return b || null; };
    for (const top of program.blocks?.blocks || []) {
      if (D.isOff(top)) continue;
      const value = (b, timed) => { const d = b && D.DEF[b.type]; if (!d) return; out.push({ b, d, top, runs: live.has(top), timed, next: null }); for (const [k, a] of Object.entries(d.args)) if (a.k !== "do") value(D.inner(b, k), timed); };
      const stack = (b, timed) => {
        for (b = on(b); b;) {
          const d = D.DEF[b.type], next = on(b.next?.block); out.push({ b, d, top, runs: live.has(top), timed, next });
          for (const [k, a] of Object.entries(d.args)) a.k === "do" ? stack(D.inner(b, k), timed || b.type === "for_time") : value(D.inner(b, k), timed);
          b = next;
        }
      };
      D.DEF[top.type]?.out ? value(top, false) : stack(top, false);
    }
    return out;
  }
  const steps = (b) => { const l = []; for (; b; b = b.next?.block) if (D.DEF[b.type] && !D.isOff(b)) l.push(b); return l; };
  const within = (b, test) => !!b && !!D.DEF[b.type] && (test(b) || Object.entries(D.DEF[b.type].args).some(([k, a]) => a.k !== "do" && within(D.inner(b, k), test)));
  const needsOf = (b) => { const d = D.DEF[b.type]; return typeof d.needs === "function" ? d.needs(Object.fromEntries(Object.keys(d.args).map((k) => [k, D.field(b, k)]))) : d.needs || []; };

  /* ---------- pins ---------- */
  const RANK = { motor: 6, trigger: 5, echo: 4, servo: 3, input: 2, output: 1 };      // who keeps the pin when two want it
  const TRIG = "the trigger of the distance sensor", ECHO = "the echo of the distance sensor", LEFT = "the left motor", RIGHT = "the right motor";
  const PIN_JOBS = {
    motor_pins: { A: ["motor", LEFT], B: ["motor", LEFT], C: ["motor", LEFT], D: ["motor", RIGHT], E: ["motor", RIGHT], F: ["motor", RIGHT] },
    ultra: { T: ["trigger", TRIG], E: ["echo", ECHO] }, servo: { P: ["servo", "a servo"] }, servo_slow: { P: ["servo", "a servo"] },
    when_pinbutton: { P: ["input", "a button"] }, pin_button: { P: ["input", "a button"] }, pin_read: { P: ["input", "an input"] },
    pin_set: { P: ["output", "switched on and off"] }, pin_toggle: { P: ["output", "switched on and off"] }, pin_blink: { P: ["output", "a blinking light"] }, pin_dim: { P: ["output", "dimmed"] },
    buzzer: { P: ["output", "a buzzer"] }, regulate: { P: ["output", "switched to keep a measurement steady"] } };
  const jobsOf = (b, id) => Object.entries(PIN_JOBS[b.type] || {}).map(([k, [role, what]]) => ({ pin: /^\d+$/.test(D.field(b, k)) ? parseInt(D.field(b, k), 10) : 0, role, block: id, field: k, what })).filter((j) => j.pin);
  function profileJobs(robot) {
    const out = [], add = (pin, role, what) => Number(pin) && out.push({ pin: Number(pin), role, what, profile: true });
    if (robot?.drive?.kind === "pins") { (robot.drive.left || []).forEach((p) => add(p, "motor", LEFT)); (robot.drive.right || []).forEach((p) => add(p, "motor", RIGHT)); }
    if (robot?.ultra) { add(robot.ultra.trig, "trigger", TRIG); add(robot.ultra.echo, "echo", ECHO); }
    return out;
  }
  function pinRoles(program) { const ids = idsOf(program); return listAll(program).flatMap((e) => jobsOf(e.b, ids.get(e.b))); }

  /* ---------- the words ---------- */
  const NEVER = { forever: "“forever”", explore: "avoiding obstacles", follow_color: "following a colour", keep_distance: "keeping the distance", follow_wall: "following the wall", pad_drive: "driving with the controller", regulate: "keeping a measurement steady" };
  const PERCENT = {};      // block -> its inputs in %, read from the sentences
  for (const d of Object.values(D.DEF)) if (!d.out) { const s = D.segments(d.text), l = s.filter((x, i) => x.arg && /^%/.test(s[i + 1] || "")).map((x) => x.arg); if (l.length) PERCENT[d.id] = l; }
  const limitsOf = (type) => (type === "servo" || type === "servo_slow" ? { args: ["N"], lo: 0, hi: 180 } : PERCENT[type] ? { args: PERCENT[type], lo: type === "steer" ? -100 : 0, hi: 100 } : null);
  const quantity = (q) => (D.QUANTITIES.find((x) => x[1] === q) || [q])[0];
  /** A number that is measured, so it hardly ever hits a value exactly. Things that count or that you set yourself don't belong here. */
  const COUNTS = new Set(["satellites", "people"]);
  const measured = (b) => !!b && (["ultra", "lidar", "analog", "cam_light", "freest", "timer"].includes(b.type) || (b.type === "cam_pos" && D.field(b, "W") === "position") || (b.type === "sense" && !COUNTS.has(D.field(b, "Q"))) || (b.type === "smooth" && measured(D.inner(b, "X"))));
  const isDistance = (b) => ["ultra", "lidar"].includes(b.type) || (b.type === "sense" && D.field(b, "Q") === "distance") || (b.type === "smooth" && isDistance(D.inner(b, "X")));

  const cap1 = (t) => t.charAt(0).toUpperCase() + t.slice(1);
  /* lowest and highest value of a measurement, and a limit that makes sense */
  const REACH = { co2: [400, 40000, 1000, ">"], humidity: [0, 100, 60, ">"], moisture: [0, 100, 30, "<"], distance: [0, 4000, 20, "<"], light: [0, 200000, 50, "<"], dust: [0, 1000, 35, ">"], tvoc: [0, 60000, 500, ">"], sound: [25, 135, 70, ">"], gas: [0, 100, 30, ">"], uv: [0, 20, 5, ">"], wind: [0, 60, 8, ">"], heading: [0, 360, 180, ">"], gforce: [0, 170, 1.5, ">"], pressure: [300, 1100, 1000, "<"], battery: [0, 100, 20, "<"], ph: [0, 14, 6, "<"], people: [0, 10, 0, ">"], temperature: [-60, 400, 30, ">"], hottest: [-40, 400, 32, ">"] };
  function check(program, { inv = null, mode = "practice", world = null, brake = 0 } = {}) {
    const notes = [], ids = idsOf(program), all = listAll(program), live = all.filter((e) => e.runs), id = (b) => ids.get(b);
    const say = (rule, level, b, text, label, ops) => notes.push({ rule, level, block: id(b), text, ...(label ? { fix: { label, ops } } : {}) });
    const running = D.runningStacks(program), body = (t) => (D.DEF[t.type].hat ? D.inner(t, "DO") : t), starts = running.filter((t) => t.type === "when_start" || !D.DEF[t.type].hat);
    const { needs, types } = D.programNeeds({ blocks: { blocks: running } }), has = (...l) => l.some((t) => types.has(t));
    const moves = (b) => (b.type === "steer" ? lit(b, "F") !== 0 || lit(b, "R") !== 0 : !(lit(b, "S") !== null && lit(b, "S") <= 0));      // "drive at 0 %" stands still

    // 1 brief: driving is over before it began
    for (const { b, d, next } of live) if (d.keeps && next && moves(b) && (D.DEF[next.type].wheels || next.type === "stop_all")) {
      const turns = b.type === "drive" && ["left", "right"].includes(D.field(b, "W"));
      say("brief", "warn", b, `The robot stops ${turns ? "turning" : "driving"} right after it starts, because the next step follows at once.`, `${turns ? "Turn" : "Drive"} for 1 second`,
        b.type === "drive" ? [{ op: "type", block: id(b), type: "drive_for", inputs: { N: num(1) } }] : [{ op: "after", block: id(b), node: { type: "wait", inputs: { N: num(1) } } }]);
    }

    // 3 unreachable: steps after something that never ends
    const timedDefs = new Set();      // own blocks that are used inside "for ... seconds": the time limit counts in there too
    for (let n = -1; n !== timedDefs.size;) { n = timedDefs.size; for (const e of live) if (e.b.type === "call" && (e.timed || (e.top.type === "def" && timedDefs.has(D.field(e.top, "F"))))) timedDefs.add(D.field(e.b, "F")); }
    const cut = new Set();
    for (const { b, d, top, timed, next } of live) {
      if (!d.endless || !next) continue;
      if (b.type !== "forever" && (timed || (top.type === "def" && timedDefs.has(D.field(top, "F"))) || (d.wheels && live.some((e) => e.b.type === "stop" && e.top !== top)))) continue;
      cut.add(top);
      say("unreachable", "warn", b, `The steps below are never reached, because ${NEVER[b.type]} never ends.`, ...(b.type === "forever" ? ["Repeat it 10 times", [{ op: "type", block: id(b), type: "repeat", inputs: { N: num(10) } }]]
        : ["Limit it to 20 seconds", [{ op: "wrap", block: id(b), node: { type: "for_time", inputs: { N: num(20) } } }]]));
    }

    // 2 neverends: the program ends, the robot drives on
    const sees = mode !== "robot" || !inv || !!(inv.sources?.distance?.length || inv.lidars?.length || inv.robot?.ultra), brakes = Number(brake) > 0 && sees && D.wantsBrake(program);
    const ahead = D.programNeeds({ blocks: { blocks: running } }, D.notAhead).needs, watched = has("stop", "stop_all", "wait_until", "ultra") || ["q:distance", "lidar"].some((x) => ahead.has(x));
    for (const t of starts) {
      const b = steps(body(t)).pop(), d = b && D.DEF[b.type]; if (!d?.keeps || !moves(b) || watched || cut.has(t)) continue;
      const ahead = b.type === "drive" ? D.field(b, "W").startsWith("forward") : lit(b, "F") === null || lit(b, "F") > 0; if (brakes && ahead) continue;      // the brake only helps forward
      say("neverends", "tip", b, "Nothing tells the robot to stop here: it goes on until you press Stop.", "Only for 1 second",
        b.type === "drive" ? [{ op: "type", block: id(b), type: "drive_for", inputs: { N: num(1) } }] : [{ op: "after", block: id(b), node: { type: "wait", inputs: { N: num(1) }, next: { block: { type: "stop" } } } }]);
    }

    // 4 once: looks at a sensor a single time, right at the start
    const looks = (x) => !!D.DEF[x.type].out && (needsOf(x).length > 0 || ["scr_button", "scr_slider"].includes(x.type));
    for (const t of starts) {
      const l = steps(body(t)), b = l[0]; if (!b || !["if", "ifelse"].includes(b.type) || !within(D.inner(b, "C"), looks) || l.some((x) => D.DEF[x.type].endless)) continue;
      say("once", "warn", b, "This is checked only once, right after the start. Later changes are not noticed.", "Check it again and again", [{ op: "wrap", block: id(b), node: { type: "forever" }, ...(l.length > 1 ? { rest: true } : {}) }]);
    }

    // 4b lasting: "for 3 seconds" is always no at the first look, so somebody has to look again and again
    const LOOPS = ["forever", "while", "until", "repeat", "for_time"], once = new Set(), dig = (b, loop) => { for (; b; b = b.next?.block) { const d = D.DEF[b.type]; if (!d || D.isOff(b)) continue; if (!loop && ["if", "ifelse", "while"].includes(b.type) && within(D.inner(b, "C"), (x) => x.type === "lasting")) once.add(b); for (const [k, a] of Object.entries(d.args)) if (a.k === "do") dig(D.inner(b, k), loop || LOOPS.includes(b.type)); } };
    for (const t of running) if (!["when_every", "def"].includes(t.type)) dig(t, false);
    for (const b of once) if (!notes.some((n) => n.rule === "once" && n.block === id(b))) say("once", "warn", b, "This is looked at only once, so it can't know how long it has been so: these steps are never done.", ...(b.type === "while" ? [] : ["Check it again and again", [{ op: "wrap", block: id(b), node: { type: "forever" } }]]));

    // 5 exact: a measurement is hardly ever exactly 20
    for (const { b } of live) {
      if (!["sense_is", "compare"].includes(b.type) || D.field(b, "OP") !== "=") continue;
      let near, flip = false;
      if (b.type === "sense_is") { if (lit(b, "N") === null || COUNTS.has(D.field(b, "Q"))) continue; near = D.field(b, "Q") === "distance"; }
      else { const l = D.inner(b, "A"), r = D.inner(b, "B"), m = measured(l) && lit(b, "B") !== null ? l : measured(r) && lit(b, "A") !== null ? r : null; if (!m) continue; near = isDistance(m); flip = m === r; }
      const op = near !== flip ? "<=" : ">=";
      say("exact", "warn", b, "A measurement is almost never exactly this number, so this will hardly ever be true.", `Use “${D.optLabel(D.DEF[b.type].args.OP, op)}”`, [{ op: "set", block: id(b), field: "OP", value: op }]);
    }

    // 6 twodrivers: two stacks fight for the wheels
    const defs = new Map(running.filter((t) => t.type === "def").map((t) => [D.field(t, "F"), t])), byTop = new Map(running.map((t) => [t, []])); for (const e of live) byTop.get(e.top).push(e);
    const drives = (t, seen = new Set()) => !seen.has(t) && !!seen.add(t) && byTop.get(t).some((e) => (e.d.wheels && e.b.type !== "stop") || (e.b.type === "call" && defs.has(D.field(e.b, "F")) && drives(defs.get(D.field(e.b, "F")), seen)));
    const drivers = running.filter((t) => (starts.includes(t) || t.type === "when_every") && drives(t));
    if (drivers.length > 1) say("twodrivers", "tip", drivers[1], "Two stacks drive the robot at the same time, so they get in each other's way. Put the driving into one stack.");

    // 7 pins: one pin, two jobs
    const jobs = [...profileJobs(inv?.robot), ...live.flatMap((e) => jobsOf(e.b, id(e.b)).map((j) => ({ ...j, b: e.b })))], used = new Set([...jobs.map((j) => j.pin), ...pinRoles(program).map((j) => j.pin), ...(inv?.robot?.parts || []).map((p) => Number(p.pin))]);
    const free = (inv?.pins?.length ? inv.pins.filter((p) => !p.used && !p.note).map((p) => Number(p.n)) : HEADER_PINS).filter((p) => !used.has(p));
    const clash = (pin, keep, lose) => { const p = free.shift(); say("pins", "danger", lose[0].b, `Pin ${pin} is ${keep.what} and also ${lose[0].what}. One pin can do only one job.${p ? ` If you use pin ${p}, move the wire there too.` : ""}`, ...(p ? [`Use pin ${p}`, lose.map((j) => ({ op: "set", block: j.block, field: j.field, value: String(p) }))] : [])); };
    for (const pin of new Set(jobs.map((j) => j.pin))) {
      const here = jobs.filter((j) => j.pin === pin), weight = (role) => RANK[role] + (here.some((j) => j.role === role && j.profile) ? 10 : 0), roles = [...new Set(here.map((j) => j.role))].sort((a, b) => weight(b) - weight(a));
      const keep = here.find((j) => j.role === roles[0]);
      for (const role of roles.slice(1)) {
        const lose = here.filter((j) => j.role === role); if (lose.some((j) => j.profile)) continue;
        if (roles[0] === "input" && role === "output" && here.every((j) => j.role !== "input" || j.b?.type === "pin_read")) continue;      // asking whether your own LED is on is fine
        clash(pin, keep, lose);
      }
    }
    for (const { b } of live) if (b.type === "motor_pins") {      // the same pin twice for the motors; one shared speed pin is a normal way to wire it
      const l = jobsOf(b, id(b)).map((j) => ({ ...j, b })); l.forEach((j, i) => { const first = l.slice(0, i).find((x) => x.pin === j.pin && !(x.field === "C" && j.field === "F")); if (first) clash(j.pin, { what: `used for ${first.what}` }, [{ ...j, what: first.what === j.what ? "used a second time for it" : `for ${j.what}` }]); });
    }

    // 8 loose: a stack nobody starts
    for (const t of program.blocks?.blocks || []) if (D.DEF[t.type] && !D.DEF[t.type].out && !D.isOff(t) && !running.includes(t)) say("loose", "warn", t, "These blocks don't run, because they are not under a start block.", "Run them at the start", [{ op: "attach", block: id(t) }]);

    // 9 empty: something is still missing
    for (const { b, d } of live) {
      if (d.args.C?.k === "bool" && !D.inner(b, "C")) say("empty", "tip", b, `The yes/no part is still missing here, so ${["until", "wait_until"].includes(b.type) ? "this never ends" : "this never happens"}. Drag in a block like “distance is less than 20”.`);
      else if (((d.hat && b.type !== "def") || ["forever", "repeat", "while", "until", "for_time", "count"].includes(b.type)) && !steps(D.inner(b, "DO")).length) say("empty", "tip", b, "There are no steps in here yet. Drag some blocks into it.");
    }

    // 10 names: only one end of the line is there
    const low = (s) => s.toLowerCase(), named = (list, type, k) => list.filter((e) => type.includes(e.b.type)).map((e) => [D.field(e.b, k), e.b]), seen = new Set();
    const one = (kind, name, b, text) => { if (!seen.has(kind + name)) { seen.add(kind + name); say("names", "tip", b, text); } };
    const sent = new Set(named(all, ["send_msg"], "M").map((x) => low(x[0]))), heard = new Set(named(all, ["when_msg"], "M").map((x) => low(x[0]))), set = new Set(named(all, ["var_set", "var_change", "count"], "V").map((x) => x[0]));
    for (const [n, b] of named(live, ["send_msg"], "M")) if (!heard.has(low(n))) one("s", low(n), b, `Nothing listens to the message “${n}”. Add a block “when I receive message ${n}”.`);
    for (const [n, b] of named(live, ["when_msg"], "M")) if (!sent.has(low(n))) one("r", low(n), b, `The message “${n}” is never sent, so these steps never run.`);
    for (const [n, b] of named(live, ["var_get"], "V")) if (!set.has(n)) one("v", n, b, `“${n}” never gets a value, so it is always 0. Add a block “set ${n} to …”.`);

    // 11 range: more than everything
    for (const { b } of live) {
      const r = limitsOf(b.type); if (!r) continue;
      const bad = r.args.map((k) => [k, lit(b, k)]).filter(([, v]) => v !== null && (v < r.lo || v > r.hi)).map(([k, v]) => [k, v, Math.min(r.hi, Math.max(r.lo, v))]); if (!bad.length) continue;
      say("range", "warn", b, `${bad.map((x) => x[1]).join(" and ")} ${bad.length > 1 ? "are" : "is"} not possible here. Choose ${bad.length > 1 ? "numbers" : "a number"} from ${r.lo} to ${r.hi}${r.hi === 180 ? " degrees" : " %"}.`, `Use ${bad.map((x) => x[2]).join(" and ")}`, bad.map(([k, , v]) => ({ op: "num", block: id(b), input: k, value: v })));
    }

    // 13 reach: a limit that the measurement never gets to
    for (const { b } of live) {
      const direct = b.type === "when_sensor" || b.type === "sense_is", a = b.type === "compare" ? D.inner(b, "A") : null; if (!direct && a?.type !== "sense") continue;
      const q = D.field(direct ? b : a, "Q"), r = REACH[q], k = direct ? "N" : "B", v = lit(b, k), op = D.field(b, "OP"); if (!r || v === null) continue;
      const low = v <= r[0] && op === "<" || v < r[0] && op === "<=", high = v >= r[1] && op === ">" || v > r[1] && op === ">="; if (!low && !high) continue;
      say("reach", "warn", b, `${cap1(quantity(q))} is never ${low ? "below" : "above"} ${v}. Usual limits are around ${r[2]}.`, `Use ${r[3] === ">" ? "above" : "below"} ${r[2]}`, [{ op: "set", block: id(b), field: "OP", value: r[3] }, { op: "num", block: id(b), input: k, value: r[2] }]);
    }
    // 14 nowheels: the user has said that this robot can't drive
    if (mode === "robot" && inv?.robot?.drive?.kind === "none" && !live.some((e) => e.b.type === "motor_pins")) { const w = live.filter((e) => e.d.wheels && e.b.type !== "stop"); if (w.length) say("nowheels", "warn", w[0].b, `${inv.robot.name || "This robot"} has no wheels, so it can't drive.`, w.length > 1 ? "Remove these blocks" : "Remove this block", live.filter((e) => e.d.wheels).map((e) => ({ op: "remove", block: id(e.b) }))); }
    // 15 savedwords: "temperature and CO2" as a text
    for (const { b } of live) if (b.type === "save") { const x = D.inner(b, "X"), l = x?.type === "txt" ? D.field(x, "TEXT").split(/\s*,\s*|\s+and\s+/i).filter(Boolean).map((t) => D.QUANTITIES.find((y) => y[0].toLowerCase() === t.trim().toLowerCase())?.[1]) : []; if (l.length && l.every(Boolean)) say("savedwords", "warn", b, "This saves the words, not the measured values.", "Save the values", [{ op: "input", block: id(b), input: "X", node: { type: "sense", fields: { Q: l[0], SRC: "auto" } } }, ...l.slice(1).reverse().map((q) => ({ op: "after", block: id(b), node: { type: "save", fields: { ...(b.fields || {}) }, inputs: { X: { block: { type: "sense", fields: { Q: q, SRC: "auto" } } }, F: clone(b.inputs?.F || {}) } } }))]); }

    // 12 missing: chosen by hand, but not there
    if (mode === "robot" && inv) for (const { b } of live) {
      const auto = (k) => ["Choose automatically", [{ op: "set", block: id(b), field: k, value: "auto" }]], short = (v) => v.split("/").pop(), gone = (k, list, key) => { const v = D.field(b, k); return v !== "auto" && !(list || []).some((x) => x[key] === v) && v; };
      let v;
      if (b.type === "sense" && (v = gone("SRC", inv.sources?.[D.field(b, "Q")], "id"))) say("missing", "warn", b, `The sensor chosen for ${quantity(D.field(b, "Q"))} (${short(v)}) is not connected.`, ...auto("SRC"));
      else if (["serial", "serial_send"].includes(b.type) && (v = gone("P", inv.serial, "path"))) say("missing", "warn", b, `The USB device ${short(v)} is not connected.`, ...auto("P"));
      else if (b.type === "analog" && (v = gone("A", inv.analog, "id"))) say("missing", "warn", b, `The analog input ${short(v)} is not there.`, ...auto("A"));
      else if (["servo", "servo_slow"].includes(b.type) && (v = gone("P", inv.servos, "id")) && !/^\d+$/.test(v)) say("missing", "warn", b, "The servo board chosen here is not connected.");
      else if (b.type === "topic_val" && (v = gone("T", inv.topics, "name"))) say("missing", "tip", b, `Nothing sends the topic ${v} right now.`);
    } else if (mode !== "robot" && world?.balls) {
      const told = new Set();
      for (const { b } of live) if (["follow_color", "when_color", "cam_sees", "cam_pos"].includes(b.type)) { const c = D.field(b, "C"); if (!world.balls[c] && !told.has(c)) { told.add(c); say("missing", "tip", b, `There is nothing ${c} in this practice room, so the robot can't find it here.`); } }
    }

    const order = { danger: 0, warn: 1, tip: 2 }, place = new Map(all.map((e, i) => [id(e.b), i]));
    return notes.sort((a, b) => order[a.level] - order[b.level] || place.get(a.block) - place.get(b.block));
  }

  /* ---------- repairs ---------- */
  function applyFix(program, ops) {
    const p = clone(program), ids = idsOf(p), fresh = (n) => clone(n);
    const find = (id) => {      // -> {b, at, key}: the block and the place it hangs on
      let hit = null;
      const walk = (at, key) => { for (let b = at[key]; b && !hit; at = b.next, key = "block", b = at?.block) { if (ids.get(b) === id) { hit = { b, at, key }; return; } for (const i of Object.values(b.inputs || {})) { if (i?.block) walk(i, "block"); if (!hit && i?.shadow) walk(i, "shadow"); } } };
      const tops = p.blocks?.blocks || []; for (let i = 0; i < tops.length && !hit; i++) walk(tops, i);
      return hit;
    };
    const lift = (from, to) => { for (const k of ["x", "y"]) if (from[k] !== undefined) { to[k] = from[k]; delete from[k]; } };
    const end = (b) => { while (b.next?.block) b = b.next.block; return b; };
    const DO = {
      set({ b }, o) { if (D.DEF[b.type]?.args[o.field]) b.fields = { ...b.fields, [o.field]: o.value }; },
      num({ b }, o) { const i = D.inner(b, o.input); if (i?.type === "num") i.fields = { ...i.fields, NUM: o.value }; else b.inputs = { ...b.inputs, [o.input]: num(o.value) }; },
      type({ b }, o) {
        const was = D.DEF[b.type]?.args || {}, args = D.DEF[o.type]?.args; if (!args) return;
        const keep = (x) => Object.fromEntries(Object.entries(x || {}).filter(([k]) => args[k] && args[k].k === was[k]?.k)), f = keep(b.fields), i = { ...keep(b.inputs), ...fresh(o.inputs || {}) };
        for (const [k, a] of Object.entries(args)) { if (a.k === "opt" && f[k] !== undefined && !a.opts.some((x) => String(x[1]) === String(f[k]))) f[k] = a.d; if (["num", "any", "txt"].includes(a.k) && !i[k]) i[k] = typeof a.d === "string" ? { shadow: { type: "txt", fields: { TEXT: a.d } } } : num(a.d ?? 0); }
        b.type = o.type; b.fields = f; b.inputs = i;
      },
      after({ b }, o) { const n = fresh(o.node), rest = b.next?.block; if (rest) end(n).next = { block: rest }; b.next = { block: n }; },
      /* puts a block, or with rest: true everything from there on, inside another one */
      wrap({ b, at, key }, o) { const w = fresh(o.node); lift(b, w); if (!o.rest && b.next) { w.next = b.next; delete b.next; } w.inputs = { ...w.inputs, DO: { block: b } }; at[key] = w; },
      input({ b }, o) { b.inputs = { ...b.inputs, [o.input]: { ...(b.inputs?.[o.input]?.shadow ? {} : {}), shadow: num(0).shadow, block: fresh(o.node) } }; },
      remove({ b, at, key }) { const rest = b.next?.block; if (Array.isArray(at)) { if (rest) { lift(b, rest); at[key] = rest; } else at.splice(key, 1); } else if (rest) at[key] = rest; else delete at[key]; },
      attach({ b, at, key }) {
        const tops = p.blocks.blocks; if (at !== tops) return;
        const host = tops.find((t) => t.type === "when_start" && !D.isOff(t)), first = host && D.inner(host, "DO"), blocked = steps(first).some((x) => D.DEF[x.type].endless) || (first && end(first).type === "stop_all");
        if (!host || blocked) { const hat = { type: "when_start" }; lift(b, hat); hat.inputs = { DO: { block: b } }; tops[key] = hat; return; }      // behind something endless it would never run: give it its own start
        delete b.x; delete b.y; tops.splice(key, 1);
        if (first) end(first).next = { block: b }; else host.inputs = { ...host.inputs, DO: { block: b } };
      },
    };
    for (const o of ops || []) { const hit = find(o.block); if (hit && Object.prototype.hasOwnProperty.call(DO, o.op)) DO[o.op](hit, o); }
    return p;
  }
  return { check, applyFix, pinRolesOf: pinRoles };
})();

if (typeof module !== "undefined") module.exports = { check, applyFix, pinRolesOf };
