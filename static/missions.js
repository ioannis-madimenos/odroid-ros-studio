/* ODROID Studio - missions: small challenges in the practice room that check themselves.
   The first part is pure and also runs in Node: judge() starts watching a run, feed() takes one event of the program
   (the same events the page gets) and says what is reached. Time is always the program's own clock, the "s" of its events. */
"use strict";

const MissionKit = typeof module !== "undefined" ? { DEF: require("./blocks_defs.js").DEF, rooms: () => require("./worlds.js").WORLDS, esc: (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`) }
  : { DEF, rooms: () => WORLDS, esc };

/* win: what has to happen. Every condition has a short "tick" for the card.
   said | beep | reach zone | order zones | end_near min max (cm in front, standing still) | no_bump | alive s cm | near ball cm | pin pin on light (steady at this light) | uses any why
   script: what happens to the pretended sensors during the run, by the program's clock. */
const MISSIONS = [
  { id: "wake", icon: "❝", title: "Wake up", goal: "Let the robot say something, then beep.",
    world: { w: 300, h: 180, start: [70, 105, 0], boxes: [[215, 30, 50, 34], [225, 120, 34, 34]], balls: { yellow: [150, 40] } }, tools: ["start", "show"], blocks: 3,
    start: "when the program starts", win: [{ k: "said", tick: "Says something" }, { k: "beep", tick: "Beeps" }],
    hints: ["Open “Show & sound” on the left and drag “say” under “when the program starts”.", "Snap “beep” right below it. Then press Run.", "This is the block for the sound:"], suggest: "beep at 660 Hz for 0.2 seconds",
    solution: `when the program starts\n    say "Hello!"\n    beep at 660 Hz for 0.2 seconds`, wrong: `when the program starts\n    say "Hello!"` },
  { id: "star", icon: "★", title: "Reach the star", goal: "Drive to the star. One square on the floor is 50 cm.",
    world: { w: 300, h: 180, start: [50, 90, 0], boxes: [[110, 15, 60, 30], [120, 138, 44, 28]], balls: {}, zones: [{ id: "star", name: "Star", x: 178, y: 68, w: 44, h: 44, color: "yellow" }] }, tools: ["start", "move"], blocks: 2,
    start: "when the program starts\n    drive forward 50 cm at 80 %", win: [{ k: "reach", zone: "star", tick: "Reaches the star" }],
    hints: ["The robot stops too early. Which number in the block is the distance?", "Move the mouse over the star: the map tells you how far away it is.", "This is how far it has to go:"], suggest: "drive forward 150 cm at 80 %",
    solution: "when the program starts\n    drive forward 150 cm at 80 %", wrong: "when the program starts\n    turn left 90 degrees\n    drive forward 50 cm at 80 %" },
  { id: "corner", icon: "⤴", title: "Around the corner", goal: "Drive around the box to the flag, without touching anything.",
    world: { w: 300, h: 240, start: [50, 200, 0], boxes: [[90, 55, 76, 105]], balls: {}, zones: [{ id: "flag", name: "Flag", x: 188, y: 58, w: 44, h: 44, color: "green" }] }, tools: ["start", "move"], blocks: 4,
    start: "when the program starts\n    drive forward 100 cm at 80 %", win: [{ k: "reach", zone: "flag", tick: "Reaches the flag" }, { k: "no_bump", tick: "Touches nothing" }],
    hints: ["It takes three moves: forward, turn, forward.", "Drive until the robot is right below the flag, about 160 cm. Then turn left 90 degrees.", "After driving past the box, turn like this:"], suggest: "turn left 90 degrees",
    solution: "when the program starts\n    drive forward 160 cm at 80 %\n    turn left 90 degrees\n    drive forward 120 cm at 80 %", wrong: "when the program starts\n    drive forward 160 cm at 80 %\n    turn right 90 degrees\n    drive forward 25 cm at 80 %" },
  { id: "square", icon: "↻", title: "Four corners", goal: "Visit corner 1, 2, 3 and 4 in this order. Let “repeat” do the work.",
    world: { w: 260, h: 200, start: [90, 140, 0], boxes: [], balls: {}, zones: [["1", 170, 140, "blue"], ["2", 170, 60, "purple"], ["3", 90, 60, "orange"], ["4", 90, 140, "green"]].map(([id, x, y, color]) => ({ id, name: id, x: x - 19, y: y - 19, w: 38, h: 38, color })) }, tools: ["start", "control", "move"], blocks: 4,
    start: "when the program starts\n    drive forward 80 cm at 100 %\n    turn left 90 degrees", win: [{ k: "order", zones: ["1", "2", "3", "4"], tick: "Corners 1, 2, 3, 4" }, { k: "uses", any: ["repeat", "forever", "while", "until", "for_time", "count"], tick: "Uses repeat", why: "All four corners! Now try it with “repeat”, then you need far fewer blocks." }],
    hints: ["The two blocks already drive one side and turn. How often does the robot have to do that?", "Drag “repeat” from “Control” and put both blocks inside.", "This block does things several times:"], suggest: "repeat 4 times",
    solution: "when the program starts\n    repeat 4 times\n        drive forward 80 cm at 100 %\n        turn left 90 degrees", wrong: "when the program starts\n    repeat 2 times\n        drive forward 80 cm at 100 %\n        turn left 90 degrees" },
  { id: "wall", icon: "◉", title: "Stop before the wall", goal: "Stop 5 to 20 cm before the wall. Let the distance sensor decide when.",
    world: { w: 280, h: 160, start: [45, 80, 0], boxes: [[210, 18, 24, 124]], balls: {} }, box: "the wall", tools: ["start", "control", "move", "sense"], blocks: 4,
    start: "when the program starts\n    drive forward at 50 %", win: [{ k: "end_near", min: 5, max: 20, tick: "Stops in time" }, { k: "no_bump", tick: "Touches nothing" }, { k: "uses", any: ["sense_is", "sense", "when_sensor", "lidar", "keep_distance"], tick: "Uses the sensor", why: "Good stop! Now let the distance sensor decide, for any wall." }],
    hints: ["“Drive forward” goes on until another block stops it.", "Below it, wait until the distance is small enough. Then stop driving.", "This block waits for the right moment. Put “stop driving” after it:"], suggest: "wait until distance is less than 15",
    solution: "when the program starts\n    drive forward at 50 %\n    wait until distance is less than 15\n    stop driving", wrong: "when the program starts\n    drive forward at 50 %\n    wait until distance is less than 60\n    stop driving" },
  { id: "alive", icon: "✦", title: "Twenty seconds", goal: "Drive around for 20 seconds without touching anything. Keep moving!",
    world: "living", tools: ["start", "control", "smart", "move", "sense"], blocks: 2,
    start: "when the program starts\n    drive forward at 50 %", win: [{ k: "alive", s: 20, cm: 150, tick: "Drives for 20 seconds" }, { k: "no_bump", tick: "Touches nothing" }],
    hints: ["The robot has to look where it goes, again and again.", "The “Smart” blocks already know how to avoid things.", "This one block does it all:"], suggest: "drive around at 60 % and avoid things closer than 30 cm",
    solution: "when the program starts\n    drive around at 60 % and avoid things closer than 30 cm", wrong: "when the program starts\n    drive forward 60 cm at 60 %" },
  { id: "ball", icon: "▣", title: "Find the blue ball", goal: "Let the camera find the blue ball and drive to it.",
    world: "living", tools: ["start", "control", "smart", "move", "camera"], blocks: 2,
    start: `when the program starts\n    say "Where is the blue ball?"`, win: [{ k: "near", ball: "blue", cm: 45, tick: "Reaches the blue ball" }, { k: "uses", any: ["follow_color", "cam_sees", "cam_pos", "when_color"], tick: "Uses the camera", why: "At the ball! Now let the camera find it, wherever it lies." }],
    hints: ["The robot can see colours with its camera.", "Look at the “Smart” blocks. One of them follows a colour.", "Choose the right colour in this block:"], suggest: "follow the blue thing at 60 %",
    solution: "when the program starts\n    follow the blue thing at 60 %", wrong: "when the program starts\n    follow the red thing at 60 %" },
  { id: "night", icon: "☾", title: "Night light", goal: "Soon it gets dark. The lamp on pin 11 should shine only in the dark.",
    world: { w: 260, h: 160, start: [130, 85, 0], boxes: [[15, 15, 70, 30], [200, 100, 42, 42]], balls: {} }, tools: ["start", "control", "sense", "pins"], blocks: 5,
    start: "when the program starts\n    turn pin 11 on", win: [{ k: "pin", pin: 11, on: true, light: 20, tick: "On in the dark", why: "It got dark, but the lamp stayed off." }, { k: "pin", pin: 11, on: false, light: 400, tick: "Off in the light", why: "It is light again, but the lamp is still on." }],
    script: [{ s: 0, send: { fake: "light", value: 400 } }, { s: 3, send: { fake: "light", value: 20 } }, { s: 7, send: { fake: "light", value: 400 } }],
    hints: ["Look at the light sensor again and again: that is a job for “forever”.", "Inside it use “if … then … else”: less than 50 is dark. Turn the pin on, else off.", "Start with this. Then put an “if” with the light inside:"], suggest: "forever",
    solution: "when the program starts\n    forever\n        if light is less than 50 then\n            turn pin 11 on\n        else\n            turn pin 11 off", wrong: "when the program starts\n    forever\n        if light is less than 50 then\n            turn pin 11 on" },
];
const missionById = (id) => MISSIONS.find((m) => m.id === id) || null;
const missionNo = (m) => MISSIONS.indexOf(m) + 1;
const missionName = (m) => `Mission ${missionNo(m)}: ${m.title}`;
/** The room of a mission, complete and as a fresh copy. */
function missionWorld(m) {
  const w = typeof m.world === "string" ? MissionKit.rooms()[m.world] : { v: 1, id: "mission-" + m.id, name: m.title, zones: [], ...m.world };
  return JSON.parse(JSON.stringify(w));
}

/** The blocks that run, as a list of types. Values (the round ones) are marked: they don't count as a block. */
function missionBlocks(program) {
  const D = MissionKit.DEF, tops = (program?.blocks?.blocks || []).filter((b) => D[b.type]), hat = tops.some((b) => D[b.type].hat), out = [];
  const walk = (b) => { for (; b; b = b.next?.block) { if (b.enabled === false || b.disabledReasons?.length) continue; const d = D[b.type]; if (d) out.push({ id: b.id, type: b.type, value: !!d.out }); Object.values(b.inputs || {}).forEach((i) => walk(i.block)); } };
  tops.filter((b) => (hat ? D[b.type].hat : !D[b.type].out)).forEach(walk); return out;
}

const STAND_S = 1, STEADY_S = 1.2, LATE_S = 4, LIMIT_S = 60, INSIDE = 8;      // seconds: standing still, a steady lamp, too late, nobody waits longer than this. cm: how far inside a zone the robot has to be
/** Start watching a run of this program. */
function judge(mission, program) {
  const list = missionBlocks(program), types = new Set(list.map((b) => b.type));
  return { id: mission.id, ticks: mission.win.map((w) => w.k === "uses" && w.any.some((t) => types.has(t))), won: false, failed: false, why: "", block: "", stars: 0, count: list.filter((b) => !b.value).length,
    drives: list.filter((b) => ["move", "smart"].includes(MissionKit.DEF[b.type].cat)).map((b) => b.id), drove: "", s: 0, cm: 0, at: null, still: 0, next: 0, pins: {}, played: 0, light: null, lightAt: 0, send: [] };
}
/** One event of the running program. Returns the new state; "send" holds what the room does now (mission 8: it gets dark). */
function feed(state, ev) {
  if (!state || state.won || state.failed) return state?.send.length ? { ...state, send: [] } : state;
  const m = missionById(state.id), W = missionRoom(m), st = { ...state, ticks: [...state.ticks], send: [] };
  const each = (k, fn) => m.win.forEach((w, i) => { if (w.k === k && !st.ticks[i] && fn(w, i)) st.ticks[i] = true; });
  const fail = (why, block = "") => { st.failed = true; st.why = why; st.block = block || ""; return st; };
  const needs = (k) => m.win.some((w) => w.k === k);
  if (ev.t === "log" && ev.level === "say" && String(ev.text ?? "").trim() || ev.t === "speak") each("said", () => true);
  else if (ev.t === "beep") each("beep", () => true);
  else if (ev.t === "live") { for (const [k, v] of Object.entries(ev.values || {})) if (/^pin \d+$/.test(k)) { const x = Array.isArray(v) ? v[0] : v, on = x === "on" || x === true || parseFloat(x) > 0, p = +k.slice(4); if ((st.pins[p]?.on ?? false) !== on) st.pins = { ...st.pins, [p]: { on, s: st.s } }; } }
  else if (ev.t === "active") st.drove = (ev.blocks || []).find((b) => st.drives.includes(b)) || st.drove;
  else if (ev.t === "bump" && needs("no_bump")) {
    const wall = Math.min(ev.x, ev.y, W.w - ev.x, W.h - ev.y) < 14, ids = ev.blocks || [];
    return fail(`The robot touched ${wall ? "a wall" : m.box || "a box"} after ${missionSeconds(st.s)}.`, ids.find((b) => st.drives.includes(b)) || st.drove || st.drives[0] || ids[0]);      // "drive forward" is over at once but the wheels go on
  } else if (ev.t === "robot") {
    const old = st.at, way = old ? Math.hypot(ev.x - old.x, ev.y - old.y) : 0; if (typeof ev.s === "number") st.s = ev.s;
    st.at = { x: ev.x, y: ev.y, th: ev.th, d: ev.d }; if (way < 40) st.cm += way;
    if (!old || way > 0.3 || Math.abs(ev.th - old.th) > 0.01) st.still = st.s;
    for (; m.script?.[st.played] && st.s >= m.script[st.played].s; st.played++) { const x = m.script[st.played].send; st.send.push(x); if (x.fake === "light") { st.light = x.value; st.lightAt = st.s; } }
    const inside = (id) => { const z = W.zones.find((x) => x.id === id); return z && Math.abs(ev.x - z.x - z.w / 2) <= z.w / 2 - INSIDE && Math.abs(ev.y - z.y - z.h / 2) <= z.h / 2 - INSIDE; };
    each("reach", (w) => inside(w.zone));
    each("order", (w) => { if (inside(w.zones[st.next])) st.next++; return st.next >= w.zones.length; });
    each("near", (w) => { const b = W.balls[w.ball]; return b && Math.hypot(ev.x - b[0], ev.y - b[1]) <= w.cm; });
    each("alive", (w) => st.s >= w.s && st.cm >= w.cm);
    each("end_near", (w) => st.s - st.still >= STAND_S && missionStopped(st, w));
    for (const [i, w] of m.win.entries()) if (w.k === "pin" && !st.ticks[i] && st.light === w.light && m.win.slice(0, i).every((x, j) => x.k !== "pin" || st.ticks[j])) {
      const p = st.pins[w.pin] || { on: false, s: 0 }; st.ticks[i] = p.on === w.on && st.s - Math.max(p.s, st.lightAt) >= STEADY_S;
      if (!st.ticks[i] && (st.s - st.lightAt > LATE_S || m.script[st.played]?.s - st.s < 0.15)) return fail(w.why, "");
    }
  } else if (ev.t === "error") return fail("The program stopped because something in it didn't work.", ev.block);
  const over = ev.t === "stopped" || ev.t === "ended", reason = ev.reason || (ev.finished ? "done" : "stop");
  if (ev.t === "stopped" && reason === "done") { st.s = Math.max(st.s, ev.seconds || 0); each("end_near", (w) => missionStopped(st, w)); }
  const open = m.win.map((w, i) => (st.ticks[i] || w.k === "no_bump" ? null : w)).filter(Boolean);
  if (!open.length) { st.ticks = st.ticks.map(() => true); st.won = true; st.stars = st.count <= m.blocks ? 2 : 1; return st; }
  if (open.every((w) => w.k === "uses")) return fail(open[0].why);
  if (over || st.s > LIMIT_S) return fail((reason === "stop" && ev.t === "stopped" ? "You stopped the program. " : "") + missionMissing(st, open.find((w) => w.k !== "uses"), W), "");
  return st;
}
const missionRooms = new Map();
const missionRoom = (m) => missionRooms.get(m.id) || missionRooms.set(m.id, missionWorld(m)).get(m.id);
const missionStopped = (st, w) => !!st.at && st.cm > 2 && st.at.d >= w.min && st.at.d <= w.max;
const missionSeconds = (s) => { const n = Math.max(1, Math.round(s)); return n === 1 ? "1 second" : n + " seconds"; };
/** Why it is not solved yet, in one kind sentence. */
function missionMissing(st, w, W) {
  const at = st.at || { x: W.start[0], y: W.start[1] }, cm = (n) => Math.max(1, Math.round(n)) + " cm";
  if (w.k === "said") return "The robot didn't say anything yet.";
  if (w.k === "beep") return "The robot didn't beep yet.";
  if (w.k === "reach") { const z = W.zones.find((x) => x.id === w.zone); return `The robot is still ${cm(Math.hypot(at.x - z.x - z.w / 2, at.y - z.y - z.h / 2))} away from the ${z.name.toLowerCase()}.`; }
  if (w.k === "order") return st.next ? `The robot reached ${st.next} of ${w.zones.length} corners. Number ${w.zones[st.next]} comes next.` : `The robot has to reach corner ${w.zones[0]} first.`;
  if (w.k === "near") { const b = W.balls[w.ball]; return `The robot is still ${cm(Math.hypot(at.x - b[0], at.y - b[1]))} away from the ${w.ball} ball.`; }
  if (w.k === "alive") return st.s < w.s - 0.5 ? `That was only ${missionSeconds(st.s)}. Keep driving for ${w.s} seconds.` : `The robot drove only ${cm(st.cm)}. Keep moving all the time.`;
  if (w.k === "end_near") return st.cm <= 2 ? "The robot didn't drive yet." : `The robot is ${cm(st.at.d)} before the wall, not ${w.min} to ${w.max}.`;
  return st.light === w.light ? w.why : "That was too short. The lamp has to look after itself until it is light again.";
}
/** Live words behind a tick, for example "12 of 20 s". */
function missionProgress(w, st) {
  if (!st || st.won || st.failed) return "";
  if (w.k === "alive") return `${Math.min(w.s, Math.floor(st.s))} of ${w.s} s`;
  return w.k === "order" && st.next && st.next < w.zones.length ? `${st.next} of ${w.zones.length}` : "";
}
const missionStars = (n) => `<span class="ms-stars" role="img" aria-label="${n} of 2 stars">${[1, 2].map((i) => `<i class="${i <= n ? "on" : ""}">★</i>`).join("")}</span>`;
const missionTicks = (m, st) => m.win.map((w, i) => { const p = missionProgress(w, st); return `<li class="${st?.ticks[i] ? "ok" : st?.failed && w.k === "no_bump" && /touched/.test(st.why) ? "no" : ""}"><span>${MissionKit.esc(w.tick)}</span>${p ? `<em>${p}</em>` : ""}</li>`; }).join("");
/** The card as HTML. v: {best: stars so far, tries, tools: only some block groups are shown} */
function missionCard(m, st, v = {}) {
  const e = MissionKit.esc, b = (a, t, cls = "ghost") => `<button class="btn sm ${cls}" data-m="${a}">${t}</button>`, last = m === MISSIONS[MISSIONS.length - 1], n = st?.count || 0;
  let mid = `<p class="ms-goal">${e(m.goal)}</p>`, acts = b("hint", "Hint", "") + (v.tries >= 2 ? b("solution", "Show me a solution") : "");
  if (st?.won) {
    mid = `<p class="ms-verdict" role="status"><b>Done in ${missionSeconds(st.s)} with ${n} block${n === 1 ? "" : "s"}.</b>${st.stars < 2 ? ` For two stars use at most ${m.blocks}.` : ""}</p>`;
    acts = b(last ? "robot" : "next", last ? "Now your real robot" : "Next mission", "primary");
  } else if (st?.failed) mid = `<p class="ms-verdict" role="status">${e(st.why)}</p>` + (st.block ? b("block", "Show the block", "") : "");
  return `<div class="ms-card ${st?.won ? "won" : st?.failed ? "failed" : ""}" role="group" aria-label="Mission"><div class="ms-top"><span class="ms-no">${missionNo(m)}</span><b>${e(m.title)}</b>${missionStars(st?.won ? Math.max(st.stars, v.best || 0) : v.best || 0)}</div>
    ${mid}<ul class="ms-ticks">${missionTicks(m, st)}</ul><div class="ms-hint" hidden></div><div class="ms-acts">${acts}${v.tools ? b("tools", "Show all blocks") : ""}<i class="grow"></i>${b("leave", "Leave the mission")}</div></div>`;
}

/* =====================================================================
   The page
   ===================================================================== */
const MissionView = { id: "", state: null, tries: {}, hint: 0, allTools: false, shown: "", ticks: "" };
const missionOpen = () => missionById(BK.meta?.mission);
/** The mission that is being played, or null. Only in Practice: the real robot has no judge. */
function missionActive() { return BK.mode === "robot" ? null : missionOpen(); }
const missionBest = (id) => (S.ui?.missions && Object.hasOwn(S.ui.missions, id) ? Math.max(0, Math.min(2, +S.ui.missions[id] || 0)) : 0);
/** The first one that is not solved yet, after the given number. */
const missionNext = (after = 0) => [...MISSIONS.slice(after), ...MISSIONS.slice(0, after)].find((m) => !missionBest(m.id)) || null;

/** After opening a program: show its card, or hide it when it is no mission. */
function missionLoaded() {
  const m = missionOpen(), v = MissionView; Object.assign(v, { state: null, hint: 0, allTools: false, shown: "" }); if (m && v.id !== m.id) v.tries[m.id] = 0; v.id = m?.id || "";
  if (m) { v.held ||= BK.wantMode !== "practice"; BK.wantMode = "practice"; if (BK.mode === "robot" && !BK.running) setMode("practice"); }
  else if (v.held) { v.held = false; BK.wantMode = ""; }      // Practice was the mission's choice, not the user's
  missionShow();
}
/** Brings the card, the block groups and the map in line with the mission. Safe to call at any time, also after a change of mode. */
function missionShow() {
  const m = missionActive(), v = MissionView, box = $("#bkMission"); if (!box) return;
  box.hidden = !m; if (typeof setToolboxCats === "function") { const cats = m && !v.allTools ? m.tools : null, key = String(cats); if (v.cats !== key) { v.cats = key; setToolboxCats(cats); } }
  WorldView.dark = !!v.state && v.state.light !== null && v.state.light < 50 && BK.running; WorldView.done = missionZones(m, v.state);
  if (!m) { if (v.shown) { box.innerHTML = ""; v.shown = ""; } roomBar(); return drawMap(); }
  const html = missionCard(m, v.state && (v.state.won || v.state.failed) ? v.state : null, { best: missionBest(m.id), tries: v.tries[m.id] || 0, tools: !v.allTools }), ticks = missionTicks(m, v.state);
  if (v.shown !== html) { v.shown = html; v.ticks = ""; box.innerHTML = html; $$("[data-m]", box).forEach((b) => b.onclick = () => missionAct(b.dataset.m, m)); if (v.hint && !v.state?.won) missionHint(m); roomBar(); }
  if (v.ticks !== ticks) { v.ticks = ticks; $(".ms-ticks", box).innerHTML = ticks; }      // only this part changes while it runs, so that the buttons stay clickable
  drawMap();
}
/** The zones that are reached, they light up on the map. */
function missionZones(m, st) { const s = new Set(); if (m && st) m.win.forEach((w, i) => { if (w.k === "reach" && st.ticks[i]) s.add(w.zone); if (w.k === "order") w.zones.slice(0, st.next).forEach((z) => s.add(z)); }); return s; }

/** Every event of the running program. */
function missionEvent(m) {
  const v = MissionView, mission = missionActive(); if (!mission) return;
  if (m.t === "run") { v.state = m.mode === "practice" && !BK.partial && (!m.name || m.name === BK.name) ? judge(mission, bkSave()) : null; return missionShow(); }      // "Try only this" is no attempt
  if (!v.state) return;
  const before = v.state; v.state = feed(before, m); if (v.state === before) return;
  v.state.send.forEach(bkSend);
  if (!before.won && v.state.won) missionWon(mission, v.state);
  if (!before.failed && v.state.failed) { v.tries[mission.id] = (v.tries[mission.id] || 0) + 1; if (BK.running && !["stopped", "ended", "error"].includes(m.t)) stopProgram(); }
  missionShow();
}
function missionWon(m, st) {
  if (st.stars > missionBest(m.id)) { S.ui ||= {}; S.ui.missions = { ...(S.ui.missions || {}), [m.id]: st.stars }; post("/api/ui", { missions: S.ui.missions }).catch((e) => toastErr(e, "Could not save your star")); }
  if (BK.running) stopProgram();                              // also ends a program that would go on forever
}

function missionAct(what, m) {
  const v = MissionView;
  if (what === "hint") { v.hint = Math.min(m.hints.length, v.hint + 1); missionHint(m); }
  else if (what === "tools") { v.allTools = true; missionShow(); }
  else if (what === "leave") leaveMission();
  else if (what === "solution") missionSolution(m);
  else if (what === "block") { const b = BK.ws.getBlockById(v.state?.block); if (b) { BK.ws.centerOnBlock(b.id); Blockly.common?.setSelected?.(b); } else toast("That block is gone", "You changed the program since then."); }
  else if (what === "next") startMission(MISSIONS[missionNo(m)]?.id);
  else if (what === "robot") { if (S.connected && typeof robotWizard === "function") robotWizard(); else goHome(); }
}
function missionHint(m) {
  const v = MissionView, box = $("#bkMission .ms-hint"), n = v.hint, last = n >= m.hints.length; if (!box || !n) return; box.hidden = false;
  box.innerHTML = `<span></span>${last ? `<button class="chip-b" title="Add this block"></button>` : ""}`; $("span", box).textContent = m.hints[n - 1];
  if (last) { const b = $("button", box); b.textContent = "+ " + m.suggest; b.onclick = () => { const node = Lang.sentence(m.suggest); if (node) addNode(node); }; }
  const btn = $("#bkMission [data-m=hint]"); if (btn) { btn.textContent = last ? "Hint" : "Next hint"; btn.hidden = last; }
}
async function missionSolution(m) {
  const v = await modal({ icon: "bulb", title: "One way to solve it", subtitle: "There are others. Yours may be better.", body: `<pre class="bk-pre">${esc(m.solution)}</pre>`, actions: [{ label: "I'll try again", value: null }, { label: "Put it into my program", primary: true, value: 1 }] });
  if (!v || missionOpen() !== m) return;
  if (BK.running || BK.launching) await stopProgram();
  if (!(await mayLeave())) return; loadProgram(BK.name, { ...LangProgram(m.solution), studio: { ...BK.meta } }); setTimeout(() => saveProgram("mission"), 80);      // the version before stays under "Earlier versions"
}

/** The list of all missions. Also works on the start screen. */
async function missionsDialog() {
  const body = document.createElement("div"), next = missionNext(), solved = MISSIONS.filter((m) => missionBest(m.id)).length; body.className = "ms-list";
  for (const m of MISSIONS) {
    const b = document.createElement("button"), best = missionBest(m.id); b.dataset.id = m.id; b.className = m === next ? "on" : "";
    b.append(roomPicture(missionWorld(m), 96)); b.insertAdjacentHTML("beforeend", `<div><b>${missionNo(m)}. ${esc(m.title)}</b><span>${esc(m.goal)}</span></div>${missionStars(best)}`); body.appendChild(b);
  }
  const id = await modal({ icon: "rocket", title: "Missions", subtitle: solved ? `${solved} of ${MISSIONS.length} solved.${next ? "" : " You did them all!"}` : "Eight small challenges in the practice room. They check themselves.", wide: true, body, actions: [{ label: "Close", value: null }], onOpen: (ctl) => $$("button", body).forEach((b) => b.onclick = () => ctl.close(b.dataset.id)) });
  if (id) await startMission(id);
}
/** Opens a mission: your own attempt if there is one, else a new program with the first blocks. */
async function startMission(id) {
  const m = missionById(id); if (!m) return;
  try {
    if ($("#blocks").hidden) { BK.noGallery = true; try { await enterBlocks(); } finally { BK.noGallery = false; } }
    if (!(await mayLeave())) return;
    if (BK.running || BK.launching) await stopProgram();
    if (BK.mode === "robot") { BK.wantMode = "practice"; setMode("practice"); }
    const name = missionName(m), { programs } = await api("/api/blocks/programs");
    for (const p of programs.filter((x) => x.name.startsWith(name) && /^( \d+)?$/.test(x.name.slice(name.length)))) {      // the newest attempt comes first
      const old = await api("/api/blocks/program?" + qs({ name: p.name })).catch(() => null);      // damaged: begin a new one
      if (old?.studio?.mission === id) { await openProgram(p.name); blocksTab("live"); return toast("Welcome back", "This is your program from last time.", { actions: [{ label: "Start over", run: () => missionBegin(m) }] }); }
    }
    await missionBegin(m);
  } catch (e) { toastErr(e, "Could not open the mission"); }
}
async function missionBegin(m) {
  try {
    if (BK.running || BK.launching) await stopProgram(); if (!(await mayLeave())) return;
    loadProgram(await freeName(missionName(m)), { ...LangProgram(m.start), studio: { mission: m.id, world: missionWorld(m) } }); setTimeout(() => saveProgram("mission"), 80); blocksTab("live");
  } catch (e) { toastErr(e, "Could not open the mission"); }
}
/** The program stays, with its room, and becomes a normal one. */
function leaveMission() {
  if (!missionOpen()) return; if (BK.running || BK.launching) stopProgram();
  delete BK.meta.mission; missionLoaded(); changed("mission");
  toast("You left the mission", "The program is still yours. Missions are in the menu next to its name.");
}

if (typeof module !== "undefined") module.exports = { MISSIONS, judge, feed, missionById, missionName, missionWorld, missionBlocks, missionCard, missionMissing };
