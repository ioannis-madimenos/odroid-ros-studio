/* ODROID Studio - the practice room on the screen: drawing it, and moving things in it with the mouse.
   A room is plain data (see worlds.js): centimetres and degrees, y points down, 0 degrees is to the right.
   The first part is pure and also runs in Node (tests/missions.test.js). */
"use strict";

const ROOM_COLORS = { red: "#f2555a", orange: "#f28c28", yellow: "#f2cc3c", green: "#3fb950", blue: "#4c8dff", purple: "#a371f7" };
const ROBOT_R = 11, BALL_R = 7, TURN_AT = 30;      // cm: robot, ball, and how far in front of the robot its turning handle sits
const roomColor = (c) => (Object.hasOwn(ROOM_COLORS, c) ? ROOM_COLORS[c] : /^#[0-9a-f]{6}$/i.test(c) ? c : ROOM_COLORS.blue);

/* =====================================================================
   The room as data
   ===================================================================== */
const inRange = (x, lo, hi) => typeof x === "number" && x >= lo && x <= hi;      // false for NaN and text
/** A room that is safe to draw and to run, or null. Rooms also come from files of other people. */
function goodWorld(w) {
  if (!w || typeof w !== "object" || !inRange(w.w, 100, 1000) || !inRange(w.h, 100, 1000)) return null;
  const list = (a, n) => (Array.isArray(a) && a.length <= n ? a : null), four = (b) => Array.isArray(b) && b.length === 4 && inRange(b[0], 0, w.w) && inRange(b[1], 0, w.h) && inRange(b[2], 1, w.w) && inRange(b[3], 1, w.h);
  const boxes = list(w.boxes || [], 80), zones = list(w.zones || [], 12), balls = Object.entries(w.balls || {}), s = w.start;
  if (!boxes?.every(four) || !zones?.every((z) => z && four([z.x, z.y, z.w, z.h])) || balls.length > 6) return null;
  if (!balls.every(([c, p]) => Object.hasOwn(ROOM_COLORS, c) && Array.isArray(p) && inRange(p[0], 0, w.w) && inRange(p[1], 0, w.h))) return null;
  if (!Array.isArray(s) || !inRange(s[0], 0, w.w) || !inRange(s[1], 0, w.h) || !inRange(s[2] ?? 0, -3600, 3600)) return null;
  return { v: 1, id: String(w.id || "own").slice(0, 24), name: String(w.name || "My room").slice(0, 40), w: w.w, h: w.h, start: [s[0], s[1], s[2] ?? 0], boxes: boxes.map((b) => [...b]),
    balls: Object.fromEntries(balls.map(([c, p]) => [c, [p[0], p[1]]])), zones: zones.map((z) => ({ id: String(z.id ?? ""), name: String(z.name ?? "").slice(0, 24), x: z.x, y: z.y, w: z.w, h: z.h, color: String(z.color || "blue") })) };
}
/** Same furniture, balls, zones and start? (the name does not matter) */
function sameWorld(a, b) { const k = (w) => { const g = goodWorld(w); return g && JSON.stringify([g.w, g.h, g.start, g.boxes, Object.entries(g.balls).sort(), g.zones]); }; return k(a) === k(b); }

/** Would the robot touch a wall or a box here? (as in SimWorld) */
function robotBlocked(w, x, y, r = ROBOT_R) { return !(r <= x && x <= w.w - r && r <= y && y <= w.h - r) || w.boxes.some(([bx, by, bw, bh]) => bx - r < x && x < bx + bw + r && by - r < y && y < by + bh + r); }
/** Way in cm from a point in a direction (radians) to the first box or wall. grow makes the boxes bigger and the room smaller. */
function rayLength(w, x, y, a, grow = 0) {
  const dx = Math.cos(a), dy = -Math.sin(a); let best = 1e9;
  for (const [edge, p, d] of [[grow, x, dx], [w.w - grow, x, dx], [grow, y, dy], [w.h - grow, y, dy]]) if (Math.abs(d) > 1e-9 && (edge - p) / d > 0) best = Math.min(best, (edge - p) / d);
  for (const [bx, by, bw, bh] of w.boxes) {
    let t0 = -1e9, t1 = 1e9;
    for (const [p, d, lo, hi] of [[x, dx, bx - grow, bx + bw + grow], [y, dy, by - grow, by + bh + grow]]) {
      if (Math.abs(d) < 1e-9) { if (p < lo || p > hi) t0 = 1e9; continue; }
      const a0 = (lo - p) / d, a1 = (hi - p) / d; t0 = Math.max(t0, Math.min(a0, a1)); t1 = Math.min(t1, Math.max(a0, a1));
    }
    if (t0 > 0 && t0 <= t1) best = Math.min(best, t0);
  }
  return best;
}

/** What is under the mouse: "turn", "robot", "ball:red", "box:0" or null. near = how many cm beside it still count. */
function thingAt(w, pose, x, y, near = 12, handle = true) {
  const far = (ax, ay) => Math.hypot(x - ax, y - ay), h = handleOf(pose);
  if (handle && far(h.x, h.y) <= Math.max(7, near * 0.75) && far(h.x, h.y) < far(pose.x, pose.y)) return "turn";
  if (far(pose.x, pose.y) <= ROBOT_R + near / 3) return "robot";
  let best = null, d = BALL_R + near;
  for (const [c, [bx, by]] of Object.entries(w.balls)) if (far(bx, by) < d) { d = far(bx, by); best = "ball:" + c; }
  if (best && d <= BALL_R + 2) return best;
  const box = (g) => w.boxes.findLastIndex(([bx, by, bw, bh]) => x >= bx - g && x <= bx + bw + g && y >= by - g && y <= by + bh + g);
  const i = box(0); if (i >= 0) return "box:" + i;          // right on a box: the box, also when a ball is close
  if (best) return best;
  const j = box(near / 2); return j >= 0 ? "box:" + j : null;
}
const handleOf = (p) => ({ x: p.x + Math.cos(p.th) * TURN_AT, y: p.y - Math.sin(p.th) * TURN_AT });

/** The room after moving something, or null where it may not be (into a box, onto the robot). x, y: its middle, for a box its corner. */
function moveThing(w, what, x, y, pose) {
  const [kind, id] = what.split(":"), keep = (v, lo, hi) => Math.round(Math.max(lo, Math.min(hi, v)));
  if (kind === "robot") {
    x = keep(x, ROBOT_R, w.w - ROBOT_R); y = keep(y, ROBOT_R, w.h - ROBOT_R);
    return robotBlocked(w, x, y) ? null : { ...w, start: [x, y, w.start[2]] };
  }
  if (kind === "ball") {
    x = keep(x, BALL_R, w.w - BALL_R); y = keep(y, BALL_R, w.h - BALL_R);
    return robotBlocked({ ...w, w: 1e4, h: 1e4 }, x + 1e-6, y + 1e-6, 0) ? null : { ...w, balls: { ...w.balls, [id]: [x, y] } };
  }
  const [, , bw, bh] = w.boxes[+id]; x = keep(x, 0, w.w - bw); y = keep(y, 0, w.h - bh);
  const boxes = w.boxes.map((b, i) => (i === +id ? [x, y, bw, bh] : b)), only = { ...w, boxes: [boxes[+id]] };
  if (robotBlocked(only, pose.x, pose.y) && !robotBlocked({ ...w, boxes: [] }, pose.x, pose.y)) return null;
  return Object.values(w.balls).some(([ax, ay]) => ax > x && ax < x + bw && ay > y && ay < y + bh) ? null : { ...w, boxes };
}
/** "150 cm away, 37° to the left" : what to type into the blocks to get there. */
function wayTo(pose, x, y) {
  const d = Math.hypot(x - pose.x, y - pose.y); let a = Math.round((Math.atan2(pose.y - y, x - pose.x) - pose.th) * 180 / Math.PI); a = ((a % 360) + 540) % 360 - 180;
  return `${Math.round(d)} cm${Math.abs(a) < 3 ? " straight ahead" : Math.abs(a) > 177 ? " behind it" : `, ${Math.abs(a)}° to the ${a > 0 ? "left" : "right"}`}`;
}

/* =====================================================================
   Which room, and what is happening in it
   ===================================================================== */
const WorldView = { say: null, flash: null, brake: false, dark: false, done: new Set(), drag: null, hover: null, from: null, lastS: 0, sent: 0, frame: 0,
  idle: () => !(BK.running && BK.runMode === "practice"),      // nothing drives in the room: dragging changes the saved room
  fixed: () => typeof missionActive === "function" && !!missionActive() };     // the room of a mission is the same for everybody
const roomMemo = new WeakMap();
/** The room the program runs in. Without the pretended sensor values: those belong to the program, not to the room. */
function currentWorld() {
  const w = BK.meta?.world; if (!w || typeof w !== "object") return WORLDS.living;
  if (!roomMemo.has(w)) roomMemo.set(w, goodWorld(w)); return roomMemo.get(w) || WORLDS.living;
}
const shownWorld = () => (WorldView.idle() ? currentWorld() : goodRunning(BK.world) || currentWorld());
function goodRunning(m) { if (!m) return null; if (!roomMemo.has(m)) roomMemo.set(m, goodWorld({ start: currentWorld().start, ...m })); return roomMemo.get(m); }
const startPose = (w = shownWorld()) => ({ x: w.start[0], y: w.start[1], th: w.start[2] * Math.PI / 180 });
const robotPose = () => (BK.robot ? { x: BK.robot.x, y: BK.robot.y, th: BK.robot.th, d: BK.robot.d } : startPose());
/** Keep this room in the program. The living room is the normal case and is not stored. */
function keepWorld(w) {
  BK.meta ||= {}; if (sameWorld(w, WORLDS.living)) delete BK.meta.world; else BK.meta.world = w;
  roomBar(); changed(); drawMap();
}
/** Back to start: the robot stands where it begins, the line it drew is gone. */
function resetWorld() {
  BK.robot = null; BK.trail = []; Object.assign(WorldView, { say: null, flash: null, brake: false, dark: false, from: null, lastS: 0 }); WorldView.done.clear();
  if (WorldView.idle()) BK.world = null; else bkSend({ place: ["robot", ...currentWorld().start] });
  roomBar(); drawMap();
}

function worldEvent(m) {
  const v = WorldView, now = performance.now();
  if (m.t === "world") { if (v.drag && BK.world) return; BK.world = m; }      // while something is dragged the page knows best
  else if (m.t === "robot") {
    if ((m.s ?? 0) < v.lastS) { v.brake = false; v.done.clear(); } v.lastS = m.s ?? 0;
    if (v.drag?.what === "robot" || v.drag?.what === "turn") return;
    const old = BK.robot; v.from = old && Math.hypot(old.x - m.x, old.y - m.y) < 40 ? { ...shownPose(), at: now } : null; BK.robot = m;
    if (old && !v.from) BK.trail = [];                        // put somewhere else: no line across the room
    const t = BK.trail, l = t[t.length - 1]; if (!l || Math.hypot(l[0] - m.x, l[1] - m.y) > 3) { t.push([m.x, m.y]); if (t.length > 600) t.shift(); }
  } else if (m.t === "bump") { v.flash = { x: m.x, y: m.y, at: now }; markBump(m.blocks || []); }
  else if (m.t === "brake") v.brake = !!m.on;
  else if (m.t === "log") { if (m.level !== "say" || !String(m.text ?? "").trim()) return; v.say = { text: String(m.text), at: now }; }
  drawMap();
}
/** The block that drove when it bumped gets a red frame for a moment. */
function markBump(ids) {
  const all = ids.map((id) => BK.ws?.getBlockById(id)).filter(Boolean), moves = (l) => l.filter((b) => ["move", "smart"].includes(DEF[b.type]?.cat)), going = (BK.ws?.getAllBlocks(false) || []).filter((b) => ["drive", "steer"].includes(b.type));
  const drives = moves(all).length || going.length !== 1 ? moves(all) : going;      // "drive forward" is over at once, but the wheels go on
  for (const b of drives.length ? drives : all) { const s = b.getSvgRoot(); s.classList.add("bk-bumped"); setTimeout(() => s.classList.remove("bk-bumped"), 2600); }
}
/** Positions come ten times a second: slide between them so that driving looks smooth. */
function shownPose() {
  const p = robotPose(), f = WorldView.from; if (!f) return p;
  const k = Math.min(1, (performance.now() - f.at) / 110); let a = p.th - f.th; a = Math.atan2(Math.sin(a), Math.cos(a));
  return { ...p, x: f.x + (p.x - f.x) * k, y: f.y + (p.y - f.y) * k, th: f.th + a * k };
}

/* =====================================================================
   Drawing. Everything is in cm; px is the size of one screen pixel in cm, so that text stays readable at every size.
   ===================================================================== */
const softShadow = (g, k, on = true) => { g.shadowColor = on ? "rgba(0,0,0,.5)" : "transparent"; g.shadowBlur = on ? 9 * k : 0; g.shadowOffsetY = on ? 3.5 * k : 0; };
const roomFont = (g, size, px, weight = 600) => { g.font = `${weight} ${size * px}px Inter, "Segoe UI", system-ui, sans-serif`; };
function starPath(g, x, y, r) { g.beginPath(); for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, q = i % 2 ? r * 0.45 : r; g.lineTo(x + Math.cos(a) * q, y + Math.sin(a) * q); } g.closePath(); }
function haloText(g, t, x, y, px, color = "#dfe6f5") { g.lineJoin = "round"; g.lineWidth = 3.5 * px; g.strokeStyle = "rgba(10,14,22,.85)"; g.strokeText(t, x, y); g.fillStyle = color; g.fillText(t, x, y); }

/** Floor, zones, boxes and balls. k = device pixels per cm (shadows are not scaled by the canvas). */
function paintRoom(g, W, { px, k, done = new Set(), names = true, active = "" }) {
  const floor = g.createLinearGradient(0, 0, W.w * 0.4, W.h); floor.addColorStop(0, "#1c2538"); floor.addColorStop(1, "#141b29"); softShadow(g, k, false); g.fillStyle = floor; g.fillRect(0, 0, W.w, W.h);
  g.strokeStyle = "rgba(255,255,255,.075)"; g.lineWidth = px; g.beginPath();
  for (let x = 50; x < W.w; x += 50) { g.moveTo(x, 0); g.lineTo(x, W.h); } for (let y = 50; y < W.h; y += 50) { g.moveTo(0, y); g.lineTo(W.w, y); } g.stroke();
  for (const z of W.zones || []) {
    const c = roomColor(z.color), ok = done.has(z.id), r = Math.min(9, z.w / 4, z.h / 4), mx = z.x + z.w / 2, my = z.y + z.h / 2, star = z.id === "star";
    g.beginPath(); g.roundRect(z.x, z.y, z.w, z.h, r); g.globalAlpha = ok ? 0.42 : 0.17; g.fillStyle = c; g.fill(); g.globalAlpha = 0.85; g.strokeStyle = c; g.lineWidth = 1.6 * px; g.setLineDash(ok ? [] : [5 * px, 4 * px]); g.stroke(); g.setLineDash([]); g.globalAlpha = 1;
    if (star) { starPath(g, mx, my, Math.min(z.w, z.h) * 0.3); softShadow(g, k); g.fillStyle = c; g.fill(); softShadow(g, k, false); }
    if (!names || !z.name) continue;
    g.textAlign = "center"; g.textBaseline = "middle"; const text = (ok ? "✓ " : "") + z.name; let size = z.name.length < 3 ? Math.max(14, Math.min(26, z.h / px * 0.42)) : 12.5; roomFont(g, size, px); const wide = g.measureText(text).width; if (wide > z.w * 1.5) size = Math.max(9.5, size * z.w * 1.5 / wide); roomFont(g, size, px);
    const half = g.measureText(text).width / 2 + 3 * px;      // a name longer than its zone may stick out, but never leaves the map
    haloText(g, text, Math.max(half, Math.min(W.w - half, mx)), star ? Math.min(W.h - 8 * px, z.y + z.h + 9 * px) : my, px);
  }
  W.boxes.forEach(([x, y, w, h], i) => {
    const c = g.createLinearGradient(x, y, x, y + h), r = Math.min(5, w / 3, h / 3); c.addColorStop(0, "#5a6a8d"); c.addColorStop(1, "#3c4967");
    softShadow(g, k); g.fillStyle = c; g.beginPath(); g.roundRect(x, y, w, h, r); g.fill(); softShadow(g, k, false);
    g.strokeStyle = active === "box:" + i ? "#fff" : "rgba(255,255,255,.16)"; g.lineWidth = (active === "box:" + i ? 1.8 : 1) * px; g.stroke();
  });
  for (const [n, [x, y]] of Object.entries(W.balls)) {
    const c = roomColor(n); softShadow(g, k); g.fillStyle = c; g.beginPath(); g.arc(x, y, BALL_R, 0, 7); g.fill(); softShadow(g, k, false);
    const s = g.createRadialGradient(x - 2.4, y - 2.8, 0.4, x, y, BALL_R); s.addColorStop(0, "rgba(255,255,255,.75)"); s.addColorStop(0.45, "rgba(255,255,255,.05)"); s.addColorStop(1, "rgba(0,0,0,.28)"); g.fillStyle = s; g.fill();
    if (active === "ball:" + n) { g.strokeStyle = "#fff"; g.lineWidth = 1.8 * px; g.stroke(); }
  }
  g.strokeStyle = "#33405c"; g.lineWidth = 4; g.strokeRect(0, 0, W.w, W.h);
}
/** The area the distance sensor looks at, exactly up to the first thing in front. */
function paintCone(g, W, p, brake) {
  const pts = []; let far = 0; for (let a = -16; a <= 16; a += 2) { const d = rayLength(W, p.x, p.y, p.th + a * Math.PI / 180); far = Math.max(far, d); pts.push([p.x + Math.cos(p.th + a * Math.PI / 180) * d, p.y - Math.sin(p.th + a * Math.PI / 180) * d]); }
  const rgb = brake ? "248,113,113" : "34,211,238", c = g.createRadialGradient(p.x, p.y, ROBOT_R, p.x, p.y, Math.max(ROBOT_R + 1, far)); c.addColorStop(0, `rgba(${rgb},${brake ? 0.55 : 0.34})`); c.addColorStop(1, `rgba(${rgb},${brake ? 0.22 : 0.06})`);
  g.fillStyle = c; g.beginPath(); g.moveTo(p.x, p.y); pts.forEach(([x, y]) => g.lineTo(x, y)); g.closePath(); g.fill();
}
function paintRobot(g, p, { k = 1, bumped = false, lamp = false }) {
  if (lamp) { const c = g.createRadialGradient(p.x, p.y, 4, p.x, p.y, 62); c.addColorStop(0, "rgba(255,214,102,.75)"); c.addColorStop(0.35, "rgba(255,200,80,.26)"); c.addColorStop(1, "rgba(255,190,60,0)"); g.fillStyle = c; g.beginPath(); g.arc(p.x, p.y, 62, 0, 7); g.fill(); }
  g.save(); g.translate(p.x, p.y); g.rotate(-p.th);
  softShadow(g, k); g.fillStyle = "#0a0d14"; g.beginPath(); g.roundRect(-7, -ROBOT_R - 1.4, 14, 5, 2); g.roundRect(-7, ROBOT_R - 3.6, 14, 5, 2); g.fill();
  const b = g.createRadialGradient(-3, -4, 1, 0, 0, ROBOT_R); b.addColorStop(0, bumped ? "#ffb4b4" : "#8af0ff"); b.addColorStop(1, bumped ? "#ef4444" : "#12a8c4"); g.fillStyle = b; g.beginPath(); g.arc(0, 0, ROBOT_R - 1, 0, 7); g.fill(); softShadow(g, k, false);
  g.strokeStyle = "#f4fbff"; g.lineWidth = 2.4; g.lineCap = "round"; g.beginPath(); g.arc(0, 0, ROBOT_R - 1.2, -0.75, 0.75); g.stroke();      // bumper: this is the front
  for (const y of [-3.7, 3.7]) { g.fillStyle = "#fff"; g.beginPath(); g.arc(3.6, y, 2.7, 0, 7); g.fill(); g.fillStyle = "#06222a"; g.beginPath(); g.arc(4.6, y, 1.35, 0, 7); g.fill(); }
  if (lamp) { g.fillStyle = "#ffe08a"; g.beginPath(); g.arc(-5, 0, 2.6, 0, 7); g.fill(); }
  g.restore();
}
function paintBubble(g, W, p, text, px, alpha) {
  const words = [...text.replace(/\s+/g, " ").trim()].slice(0, 90).join("").split(" "), lines = [""], max = Math.min(170 * px, W.w * 0.6); roomFont(g, 12.5, px);
  for (let w of words) { while (g.measureText(w).width > max && w.length > 1) w = w.slice(0, -2) + "…"; const l = lines[lines.length - 1], n = l ? l + " " + w : w; if (g.measureText(n).width > max && l) lines.push(w); else lines[lines.length - 1] = n; }
  if (lines.length > 3) { lines.length = 3; lines[2] += " …"; }
  const lh = 16 * px, bw = Math.max(...lines.map((l) => g.measureText(l).width)) + 20 * px, bh = lines.length * lh + 11 * px, edge = 4 * px, up = p.y - ROBOT_R - bh - 11 * px > edge;
  const x = Math.max(edge, Math.min(W.w - bw - edge, p.x - bw * 0.3)), y = up ? p.y - ROBOT_R - bh - 11 * px : p.y + ROBOT_R + 11 * px, tip = Math.max(x + 14 * px, Math.min(x + bw - 14 * px, p.x)), base = up ? y + bh : y;
  g.globalAlpha = alpha; softShadow(g, 1 / px); g.fillStyle = "#f6f8fd"; g.beginPath(); g.roundRect(x, y, bw, bh, 9 * px); g.fill(); softShadow(g, 1, false);
  g.beginPath(); g.moveTo(tip - 6 * px, base + (up ? -1 : 1) * px); g.lineTo(p.x, up ? base + 9 * px : base - 9 * px); g.lineTo(tip + 6 * px, base + (up ? -1 : 1) * px); g.fill();
  g.fillStyle = "#121826"; g.textAlign = "left"; g.textBaseline = "middle"; lines.forEach((l, i) => g.fillText(l, x + 10 * px, y + 5.5 * px + lh * (i + 0.5))); g.globalAlpha = 1;
}

function drawMap() { if (!WorldView.frame) WorldView.frame = requestAnimationFrame(() => { WorldView.frame = 0; paintMap(); }); }
function paintMap() {
  const c = $("#bkMap"), box = c?.parentElement; if (!c || c.hidden || !box.clientWidth || typeof WORLDS === "undefined") return;
  const v = WorldView, now = performance.now(), W = shownWorld(), dpr = devicePixelRatio || 1, room = box.clientWidth - parseFloat(getComputedStyle(box).paddingLeft) - parseFloat(getComputedStyle(box).paddingRight);
  const w = Math.max(120, Math.min(room, Math.max(260, innerHeight * 0.68) * W.w / W.h)), h = w * W.h / W.w; c.style.width = w + "px"; c.style.height = h + "px";
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  const g = c.getContext("2d"), k = c.width / W.w, px = W.w / w, p = shownPose(), idle = v.idle(), fixed = v.fixed(); g.setTransform(k, 0, 0, k, 0, 0);
  const lamp = !idle && [...(BK.values || [])].some(([n, x]) => /^pin \d+$/.test(n) && (x.v === "on" || x.v > 0)), bump = v.flash ? (now - v.flash.at) / 700 : 1;
  paintRoom(g, W, { px, k, done: v.done, active: v.drag?.what || v.hover?.what || "" });
  const T = BK.trail || []; g.lineCap = "butt"; g.lineJoin = "round"; g.lineWidth = 2.2;
  for (let i = 0, n = 12, step = Math.max(1, Math.ceil(T.length / n)); i < T.length - 1; i += step) {      // the way driven, fading away
    g.strokeStyle = `rgba(34,211,238,${(0.12 + 0.43 * (i + step) / (T.length + step)).toFixed(2)})`; g.beginPath(); g.moveTo(...T[i]); for (let j = i + 1; j <= Math.min(T.length - 1, i + step); j++) g.lineTo(...T[j]); g.stroke();
  }
  if (v.dark) { g.fillStyle = "rgba(3,5,12,.62)"; g.fillRect(0, 0, W.w, W.h); }
  if (v.hover && idle && !v.drag && !v.hover.what) { g.strokeStyle = "rgba(255,255,255,.35)"; g.lineWidth = px; g.setLineDash([4 * px, 4 * px]); g.beginPath(); g.moveTo(p.x, p.y); g.lineTo(v.hover.x, v.hover.y); g.stroke(); g.setLineDash([]); }
  paintCone(g, W, p, !idle && v.brake);
  if (!fixed && (idle || v.hover || v.drag)) {                 // the little handle that turns the robot
    const q = handleOf(p), on = v.drag?.what === "turn" || v.hover?.what === "turn"; g.strokeStyle = "rgba(255,255,255,.4)"; g.lineWidth = 1.3 * px; g.beginPath(); g.moveTo(p.x + Math.cos(p.th) * ROBOT_R, p.y - Math.sin(p.th) * ROBOT_R); g.lineTo(q.x, q.y); g.stroke();
    g.fillStyle = on ? "#22d3ee" : "#f4f7ff"; g.strokeStyle = "rgba(10,14,22,.7)"; g.beginPath(); g.arc(q.x, q.y, Math.max(4, 5.5 * px), 0, 7); g.fill(); g.stroke();
  }
  if (!idle && BK.scan?.who) { const [x, y] = BK.scan.who; softShadow(g, k); g.fillStyle = "#56cf95"; g.beginPath(); g.ellipse(x, y, 14, 8.5, 0, 0, 7); g.fill(); softShadow(g, k, false); g.fillStyle = "#f3d3b5"; g.beginPath(); g.arc(x, y, 6, 0, 7); g.fill(); }      // the visitor, from above
  paintRobot(g, p, { k, bumped: bump < 1, lamp });
  g.textBaseline = "middle"; roomFont(g, 11, px);
  if (!idle && typeof p.d === "number") { const s = Math.sin(p.th), d = ROBOT_R + 24 * px, x = p.x + Math.cos(p.th) * d + s * 15 * px, y = p.y - s * d + Math.cos(p.th) * 15 * px; g.textAlign = "center"; haloText(g, `${Math.round(p.d)} cm`, Math.max(24 * px, Math.min(W.w - 24 * px, x)), Math.max(10 * px, Math.min(W.h - 10 * px, y)), px, v.brake ? "#ff9b9b" : "#a5eefb"); }
  if (idle) { g.textAlign = "right"; const t = v.drag ? (v.drag.what === "turn" ? `${Math.round(((p.th * 180 / Math.PI) % 360 + 360) % 360)}°` : "") : v.hover && !v.hover.what ? wayTo(p, v.hover.x, v.hover.y) : ""; g.globalAlpha = t ? 1 : 0.6; haloText(g, t || "1 square = 50 cm", W.w - 8 * px, W.h - 11 * px, px, t ? "#fff" : "#8f9bb3"); g.globalAlpha = 1; }
  if (bump < 1) {
    g.strokeStyle = `rgba(255,80,80,${1 - bump})`; g.lineWidth = 3 + 5 * (1 - bump); g.strokeRect(0, 0, W.w, W.h); g.lineWidth = 3; g.beginPath(); g.arc(v.flash.x, v.flash.y, ROBOT_R + 4 + bump * 22, 0, 7); g.stroke();
  } else v.flash = null;
  const said = v.say ? now - v.say.at : 1e9; if (said < 2500) paintBubble(g, W, p, v.say.text, px, Math.min(1, said / 120, (2500 - said) / 350)); else v.say = null;
  const label = `Map of the practice room “${W.name}”. The robot is ${Math.round(p.x / 10) * 10} cm from the left and ${Math.round(p.y / 10) * 10} cm from the top.`; if (idle && c.getAttribute("aria-label") !== label) c.setAttribute("aria-label", label);
  if (v.flash || v.say || (v.from && now - v.from.at < 130)) drawMap(); else v.from = null;
}
/** A small picture of a room, for lists. */
function roomPicture(world, width = 150) {
  const c = document.createElement("canvas"), dpr = devicePixelRatio || 1, W = goodWorld(world), k = width * dpr / W.w; c.className = "rm-pic"; c.width = width * dpr; c.height = W.h * k; c.style.aspectRatio = `${W.w} / ${W.h}`;
  const g = c.getContext("2d"), px = W.w / width; g.setTransform(k, 0, 0, k, 0, 0); paintRoom(g, W, { px, k, names: false }); paintRobot(g, startPose(W), { k }); return c;
}

/* =====================================================================
   Mouse, and the line above the map
   ===================================================================== */
function initWorld() {
  const c = $("#bkMap"), v = WorldView; if (!c || c.dataset.ready) return; c.dataset.ready = "1"; c.setAttribute("role", "img");
  const at = (e) => { const r = c.getBoundingClientRect(), s = shownWorld().w / r.width; return [(e.clientX - r.left) * s, (e.clientY - r.top) * s, s]; };
  const find = (x, y, s) => (v.fixed() ? null : thingAt(shownWorld(), robotPose(), x, y, Math.max(12 * s * 0.75, 6), v.idle() || !!v.hover));
  c.onpointermove = (e) => {
    const [x, y, s] = at(e);
    if (v.drag) return dragTo(x, y);
    if (e.pointerType === "touch") return;
    const what = find(x, y, s); v.hover = { x, y, what }; c.style.cursor = what ? "grab" : v.idle() ? "crosshair" : ""; drawMap();
  };
  c.onpointerleave = () => { v.hover = null; drawMap(); };
  c.onpointerdown = (e) => {
    if (e.button) return; const [x, y, s] = at(e), what = find(x, y, s);
    if (!what) { if (v.fixed() && !v.toldFixed && thingAt(shownWorld(), robotPose(), x, y, 6, false)) { v.toldFixed = true; toast("The room stays as it is", "In a mission everything has its place. In your own programs you can move the robot, the balls and the boxes."); } return; }
    e.preventDefault(); c.setPointerCapture(e.pointerId); c.style.cursor = "grabbing"; const W = shownWorld(), p = robotPose(), [kind, id] = what.split(":"), o = kind === "ball" ? W.balls[id] : kind === "box" ? W.boxes[+id] : [p.x, p.y];
    v.drag = { what, dx: o[0] - x, dy: o[1] - y, moved: false, idle: v.idle() };
  };
  c.onpointerup = c.onpointercancel = () => { if (v.drag) dropIt(); c.style.cursor = ""; };
  new ResizeObserver(drawMap).observe(c.parentElement);
  roomBar();
}
function dragTo(x, y) {
  const v = WorldView, D = v.drag, p = robotPose(), idle = v.idle(); if (D.idle !== idle) return;      // started or ended meanwhile: let go first
  let W = shownWorld();
  if (D.what === "turn") { let a = Math.round(Math.atan2(p.y - y, x - p.x) * 180 / Math.PI); if (Math.abs(a - Math.round(a / 45) * 45) < 5) a = Math.round(a / 45) * 45; W = { ...W, start: [p.x, p.y, a] }; }
  else { if (!D.moved && D.what === "robot") W = { ...W, start: [p.x, p.y, p.th * 180 / Math.PI] }; W = moveThing(W, D.what, x + D.dx, y + D.dy, p); if (!W) return; }
  D.moved = true; v.from = null;
  const isRobot = D.what === "turn" || D.what === "robot"; if (isRobot) { BK.trail = []; BK.robot = idle ? null : { ...BK.robot, x: W.start[0], y: W.start[1], th: W.start[2] * Math.PI / 180 }; }
  if (idle) { BK.meta ||= {}; BK.meta.world = W; if (isRobot) BK.trail = []; else if (BK.robot) BK.robot = { ...BK.robot, d: undefined }; }
  else { BK.world = { ...BK.world, ...W, t: "world" }; const [kind, id] = D.what.split(":"); D.place = isRobot ? ["robot", ...W.start] : [D.what, ...(kind === "ball" ? W.balls[id] : W.boxes[+id].slice(0, 2))]; if (Date.now() - v.sent >= 60) sendPlace(D); }
  drawMap();
}
function sendPlace(D) { WorldView.sent = Date.now(); bkSend({ place: D.place }); D.place = null; }
function dropIt() {
  const v = WorldView, D = v.drag, W = BK.world; v.drag = null; if (!D.moved) return drawMap();
  if (D.idle) return keepWorld(currentWorld());
  if (D.place && !v.idle()) sendPlace(D);
  if (/^(ball|box):/.test(D.what) && W) { const now = currentWorld(); keepWorld({ ...now, boxes: W.boxes, balls: W.balls }); }      // also there after Restart
  drawMap();
}

/** Room name, "Start again" and "Bigger". */
function roomBar() {
  const bar = $("#bkRooms"); if (!bar || typeof WORLDS === "undefined") return;
  const w = currentWorld(), base = Object.hasOwn(WORLDS, w.id) ? WORLDS[w.id] : null, big = $(".bk-main").classList.contains("big"), fixed = WorldView.fixed();
  bar.innerHTML = `<button class="btn sm line" data-r="room" ${fixed ? "disabled" : ""} title="${fixed ? "A mission has its own room" : "Choose another room, or put everything back"}"><span></span>${fixed ? "" : ic("chevdown")}</button><i class="grow"></i>
    <button class="btn sm ghost" data-r="start" title="Put the robot back to where it starts">${ic("refresh")}<span>Start again</span></button><button class="btn sm ghost" data-r="big" aria-pressed="${big}" title="${big ? "Smaller map" : "Bigger map"}">${ic(big ? "minimize" : "maximize")}<span>${big ? "Smaller" : "Bigger"}</span></button>`;
  $("[data-r=room] span:not(.ic)", bar).textContent = fixed ? "Mission room" : base && !sameWorld(base, w) ? base.name + ", changed" : w.name;
  $("[data-r=room]", bar).onclick = roomsDialog; $("[data-r=start]", bar).onclick = resetWorld; $("[data-r=big]", bar).onclick = () => bigMap(!big);
}
function bigMap(on) { $(".bk-main").classList.toggle("big", on); store.set("bigMap", on); if (BK.ws) Blockly.svgResize(BK.ws); roomBar(); drawMap(); }
async function roomsDialog() {
  const body = document.createElement("div"), now = currentWorld(), order = typeof WORLD_ORDER !== "undefined" ? WORLD_ORDER : Object.keys(WORLDS); body.className = "rm-list";
  for (const id of order) { const b = document.createElement("button"); b.dataset.room = id; b.className = sameWorld(WORLDS[id], now) ? "on" : ""; b.append(roomPicture(WORLDS[id], 190), Object.assign(document.createElement("b"), { textContent: WORLDS[id].name })); body.appendChild(b); }
  const id = await modal({ icon: "board", title: "Where should the robot practice?", subtitle: "In every room you can drag the robot, the balls and the boxes with the mouse.", wide: true, body, actions: [{ label: "Cancel", value: null }], onOpen: (ctl) => $$("button", body).forEach((b) => b.onclick = () => ctl.close(b.dataset.room)) });
  if (!id || !Object.hasOwn(WORLDS, id)) return;
  if (BK.running || BK.launching) await stopProgram();
  keepWorld(goodWorld(WORLDS[id])); resetWorld();
}

if (typeof module !== "undefined") module.exports = { ROOM_COLORS, ROBOT_R, goodWorld, sameWorld, robotBlocked, rayLength, thingAt, handleOf, moveThing, wayTo };
