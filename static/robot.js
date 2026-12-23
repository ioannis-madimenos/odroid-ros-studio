/* ODROID Studio - "My robot": what the app knows about the robot (wheels, front sensor, named pins).
   The upper half is pure and also runs in Node; the lower half draws the card in Devices. */
"use strict";

const ROBOT_PINS = [7, 11, 12, 13, 15, 16, 18, 19, 21, 22, 23, 24, 26, 29, 31, 32, 33, 35, 36];      // when the board does not name its pins
const ROBOT_MOTORS = { left: [29, 31, 32], right: [35, 36, 26] }, ROBOT_ULTRA = { trig: 13, echo: 15 };
const ROBOT_SPEED = { top_cm_s: 40, top_deg_s: 103 };        // what the runtime assumes until it is measured

/* =====================================================================
   Pure helpers
   ===================================================================== */
/** A profile to start from. Nothing is claimed about the wheels unless ROS is there to drive them. */
function defaultRobot(name = "My robot", inv = null) {
  return { v: 1, name: robotName(name), drive: { kind: inv?.ros ? "ros" : "none", topic: "/cmd_vel", ...ROBOT_SPEED, measured: false }, front: "auto", ultra: null, parts: [], brake_cm: 15 };
}
/** Names go into sentences and files: no quotes, no control characters, at most 24 letters. */
const robotName = (n) => [...String(n || "").replace(/["'“”„«»\\{}<>\u0000-\u001f]/g, "").trim()].slice(0, 24).join("").trim() || "My robot";

/** A new profile with the changes in it. `drive` is merged, everything else is replaced. */
function mergeRobot(robot, patch) {
  const r = JSON.parse(JSON.stringify(robot)), p = JSON.parse(JSON.stringify(patch || {}));
  if (p.drive) {
    if (p.drive.kind && p.drive.kind !== r.drive?.kind) r.drive = { topic: r.drive?.topic || "/cmd_vel", ...ROBOT_SPEED, measured: false };      // other wheels: the old measurement says nothing
    p.drive = { ...r.drive, ...p.drive };
  }
  const out = { ...r, ...p }, sid = (u) => (u ? `ultra:${u.trig}:${u.echo}` : "auto");
  if (String(out.front || "").startsWith("ultra:")) out.front = sid(out.ultra);        // the front sensor moved to other pins, or is gone
  return out;
}
/** The profile's ultrasonic sensor is the first distance sensor (the runtime does the same with its own list). */
function withRobot(inv, robot) {
  const sources = Object.fromEntries(Object.entries(inv.sources || {}).map(([q, l]) => [q, l.filter((s) => !String(s.id).startsWith("ultra:"))]).filter(([, l]) => l.length));
  if (robot?.ultra) sources.distance = [{ id: `ultra:${robot.ultra.trig}:${robot.ultra.echo}`, label: "ultrasonic sensor" }, ...(sources.distance || [])];
  return { ...inv, sources, robot };
}

/** {11: "lamp", 16: "right motor"} */
function pinNotes(robot) {
  const out = {}; if (!robot) return out;
  if (robot.drive?.kind === "pins") for (const side of ["left", "right"]) for (const p of robot.drive[side] || []) if (+p > 0) out[+p] = side + " motor";
  if (robot.ultra) { out[+robot.ultra.trig] = "ultrasonic trigger"; out[+robot.ultra.echo] = "ultrasonic echo"; }
  for (const x of robot.parts || []) if (+x.pin > 0) out[+x.pin] = String(x.name);
  return out;
}
/** {lamp: 11}, for the sentence box. */
const partNames = (robot) => Object.fromEntries((robot?.parts || []).filter((x) => x.name && +x.pin > 0).map((x) => [String(x.name).toLowerCase(), +x.pin]));

/** Pins nothing else uses, the ones without a second job on the board first. */
function freePins(inv, usedPins = []) {
  const used = new Set([...usedPins].map(Number)), notes = pinNotes(inv?.robot), all = inv?.pins?.length ? inv.pins : ROBOT_PINS.map((n) => ({ n, note: "" }));
  const ok = all.filter((p) => !p.used && !used.has(+p.n) && !notes[p.n]).sort((a, b) => a.n - b.n);
  return [...ok.filter((p) => !p.note), ...ok.filter((p) => p.note)].map((p) => +p.n);
}

/** The motor and top speed blocks of a program, wherever they are (one of each, without what hangs below them). */
function wheelBlocks(program) {
  const found = {}, off = (b) => b.enabled === false || b.disabledReasons?.length;
  const walk = (b) => {
    for (; b; b = b.next?.block) {
      if (!off(b) && (b.type === "motor_pins" || b.type === "top_speed") && !found[b.type]) { const { next, x, y, ...node } = b; found[b.type] = node; }
      if (!off(b)) Object.values(b.inputs || {}).forEach((i) => walk(i.block));
    }
  };
  (program?.blocks?.blocks || []).forEach(walk);
  return [found.motor_pins, found.top_speed].filter(Boolean);
}
/** Does the robot know how to drive when this program runs on it? */
function hasWheels(program, inv) {
  if (wheelBlocks(program).some((b) => b.type === "motor_pins")) return true;
  const kind = inv?.robot?.drive?.kind;
  return kind === "pins" || (kind !== "none" && !!inv?.ros);
}
/** {left, right} from a motor block, or null when a pin is missing or used twice. */
function blockMotors(program) {
  const m = wheelBlocks(program).find((b) => b.type === "motor_pins"); if (!m) return null;
  const d = [...ROBOT_MOTORS.left, ...ROBOT_MOTORS.right], p = ["A", "B", "C", "D", "E", "F"].map((k, i) => parseInt(m.fields?.[k] ?? d[i], 10) || 0), on = p.filter(Boolean);
  return new Set(on).size === on.length && [0, 1, 3, 4].every((i) => p[i]) ? { left: p.slice(0, 3), right: p.slice(3) } : null;
}
/** The pins to suggest: those of the profile, of the open program, the usual ones, or six free ones. */
function suggestMotors(inv, program) {
  const d = inv?.robot?.drive; if (d?.kind === "pins" && d.left && d.right) return { left: [...d.left], right: [...d.right] };
  const mine = program && blockMotors(program), free = freePins(inv), fits = (m) => [...m.left, ...m.right].every((p) => !p || free.includes(p));
  if (mine && fits(mine)) return mine;
  if (fits(ROBOT_MOTORS)) return { left: [...ROBOT_MOTORS.left], right: [...ROBOT_MOTORS.right] };
  return { left: [0, 1, 2].map((i) => free[i] || 0), right: [3, 4, 5].map((i) => free[i] || 0) };
}
function suggestUltra(inv, used = []) {
  const free = freePins(inv, used); const u = inv?.robot?.ultra; return u && !used.includes(+u.trig) && !used.includes(+u.echo) ? { trig: +u.trig, echo: +u.echo } : free.includes(ROBOT_ULTRA.trig) && free.includes(ROBOT_ULTRA.echo) ? { ...ROBOT_ULTRA } : { trig: free[0] || 0, echo: free[1] || 0 };
}

const NOTHING_TURNED = ["The motor driver has its own power (a battery), and it is switched on.", "GND of the driver is joined with a GND pin of the board.",
  "The speed input (ENA, ENB) has its little jumper on, or a wire to the speed pin you chose.", "The motor wires sit firmly in the screw terminals."];
/** What the wheel test found out -> pins with which "forward" is forward.
    pins {left, right} are the ones that were tested. answers: what turned for the first and the second motor. */
function solveWheels(pins, answers) {
  const [a, b] = answers || [], dead = (answers || []).findIndex((x) => !x || !["left", "right"].includes(x.wheel));
  if (dead >= 0) return { ok: false, again: dead, check: NOTHING_TURNED, text: "Nothing turned. Please check:" };
  if (!a || !b) return { ok: false, again: a ? 1 : 0, text: "" };
  if (a.wheel === b.wheel) return { ok: false, again: 0, text: `You chose the ${a.wheel} wheel both times. Let's look again: each button turns one wheel.` };
  const fix = ([p, q, en], dir) => (dir === "backward" ? [q, p, en] : [p, q, en]), out = { [a.wheel]: fix(pins.left, a.dir), [b.wheel]: fix(pins.right, b.dir) };
  const did = [], back = [a, b].filter((x) => x.dir === "backward").map((x) => x.wheel);
  if (a.wheel === "right") did.push("Left and right were swapped");
  if (back.length) did.push(back.length === 2 ? "both wheels turned backward" : `the ${back[0]} wheel turned backward`);
  const said = did.join(", and "); return { ok: true, left: out.left, right: out.right, text: said ? `Done. ${said[0].toUpperCase()}${said.slice(1)}. I corrected that.` : "Done. Both wheels are connected the right way." };
}

/** A name for a pin that also works in sentences ("turn lamp on"). Returns what is wrong with it, or "". */
function partProblem(name, parts = []) {
  const n = String(name || "").trim();
  if (!/^[\p{L}][\p{L}\p{N} _-]*$/u.test(n) || [...n].length > 24) return "Please use a short name made of letters, like “lamp”.";
  if (/^(?:pin|servo|on|off|it)$/i.test(n)) return `“${n}” already means something else. Try “my ${n}”.`;
  return parts.some((x) => String(x.name).toLowerCase() === n.toLowerCase()) ? `There is already something called “${n}”.` : "";
}

/* =====================================================================
   The card in Devices
   ===================================================================== */
/** Sends the changed profile to the robot, which keeps it. Resolves with the profile as it was stored. */
async function saveRobot(patch) {
  const inv = BK.inv; if (!inv) throw new Error("Connect the robot first.");
  const r = await post("/api/blocks/robot", mergeRobot(inv.robot || defaultRobot(S.board?.name, inv), patch)); return tookRobot(inv, r);
}
function tookRobot(inv, r) {
  const robot = r.robot || r;
  if (BK.inv === inv) {        // not another robot meanwhile
    Object.assign(inv, withRobot(inv, robot), { robot_copy: false }); renderDevices();
    if (BK.ws) { BK.ws.refreshToolboxSelection(); BK.ws.getAllBlocks(false).forEach((b) => { for (const f of b.getFields()) if (SmartField && f instanceof SmartField) f.forceRerender(); }); refreshAll(); }
  }
  return robot;
}
const driveWords = (d) => (d?.kind === "pins" ? "Motor driver on pins" : d?.kind === "ros" ? "ROS robot" : "No wheels");
function robotCard() {
  const el = document.createElement("div"), inv = BK.inv, r = inv?.robot; el.className = "rb-card"; el.id = "bkRobot";
  if (!inv) return el;
  const go = (fn) => async () => { try { await fn(); } catch (e) { toastErr(e, "Could not change the robot"); renderDevices(); } };
  if (!r) {
    el.classList.add("new");
    el.innerHTML = `<div class="rb-top">${robotSvg({ cls: "rb-pic" })}<div class="grow"><b>My robot</b><span>Tell me once how it drives and what it has. After that every program works on it.</span></div></div>
      <div class="rb-acts"><button class="btn primary" data-a="setup">Set up my robot</button>${inv.robot_copy ? `<button class="btn" data-a="copy">Use the settings saved on this computer</button>` : ""}</div>`;
    $("[data-a=setup]", el).onclick = () => robotWizard();
    if (inv.robot_copy) $("[data-a=copy]", el).onclick = go(async () => { tookRobot(inv, await post("/api/blocks/robot", { source: "computer" })); toast("Your robot is back", "The settings from this computer are on the robot again.", { type: "success" }); });
    return el;
  }
  const d = r.drive || {}, fronts = inv.sources?.distance || [], known = [["auto", "automatic"], ...[...(inv.lidars || []), ...fronts].map((s) => [s.id, s.label])].filter((x, i, l) => l.findIndex((y) => y[0] === x[0]) === i);
  if (!known.some((x) => x[0] === (r.front || "auto"))) known.push([r.front, `${String(r.front).split("/").pop()} (not connected)`]);
  const brakes = [...new Set([0, 10, 15, 20, 30, 40, +r.brake_cm || 0])].sort((a, b) => a - b), opt = (v, l, on) => `<option value="${esc(v)}" ${on ? "selected" : ""}>${esc(l)}</option>`;
  const speed = d.kind === "none" ? "" : d.measured ? `${Math.round(d.top_cm_s)} cm per second at full speed` : "Speed not measured yet, so distances are a guess";
  el.innerHTML = `<div class="rb-top">${robotSvg({ cls: "rb-pic", wheels: d.kind !== "none" })}<div class="grow"><b>${esc(r.name || "My robot")}</b><span>${driveWords(d)}${d.kind === "ros" && d.topic !== "/cmd_vel" ? ` (${esc(d.topic)})` : ""}</span>${speed ? `<span class="${d.measured ? "" : "rb-todo"}">${speed}</span>` : ""}</div><button class="btn sm" data-a="menu">Change…</button></div>
    <label class="rb-row"><span>Looks ahead with</span><select data-a="front">${known.length > 1 ? known.map(([v, l]) => opt(v, l, v === (r.front || "auto"))).join("") : opt("auto", "no distance sensor yet", true)}</select></label>
    ${d.kind === "none" ? "" : `<label class="rb-row"><span>Brakes before obstacles</span><select data-a="brake">${brakes.map((c) => opt(c, c ? `${c} cm` : "off", c === (+r.brake_cm || 0))).join("")}</select></label><p class="rb-hint">Braking helps, but it does not see stairs, thin legs or low things.</p>`}
    <div class="rb-row"><span>Named pins</span><span class="chips">${(r.parts || []).map((x, i) => `<button class="chip-b" data-part="${i}" title="Rename or remove">${esc(x.name)}: pin ${+x.pin}</button>`).join("")}<button class="chip-b" data-a="part">+ name a pin</button></span></div>`;
  $("[data-a=menu]", el).onclick = (e) => menuFor(e.currentTarget, [{ label: "Rename…", icon: "edit", action: renameRobot }, "-", ...wizardSteps(d.kind).map((s) => ({ label: WIZARD_NAMES[s], icon: { measure: "clock", sensor: "radar", wheels: "refresh" }[s] || "wrench", action: () => robotWizard({ step: s }) }))]);
  $("[data-a=front]", el).onchange = (e) => go(() => saveRobot({ front: e.target.value }))(); $("[data-a=front]", el).disabled = known.length < 2;
  if ($("[data-a=brake]", el)) $("[data-a=brake]", el).onchange = (e) => go(() => saveRobot({ brake_cm: +e.target.value }))();
  $("[data-a=part]", el).onclick = () => editPart(-1);
  $$("[data-part]", el).forEach((b) => b.onclick = () => menuFor(b, [{ label: "Change…", icon: "edit", action: () => editPart(+b.dataset.part) }, { label: "Remove this name", icon: "trash", danger: true, action: go(() => saveRobot({ parts: r.parts.filter((_, i) => i !== +b.dataset.part) })) }]));
  return el;
}
const renameRobot = () => formModal({ title: "What is your robot called?", icon: "edit", submitLabel: "OK", fields: [{ key: "n", label: "Name", value: BK.inv?.robot?.name || "" }], onSubmit: (v) => saveRobot({ name: robotName(v.n) }) });
function editPart(i) {
  const parts = BK.inv?.robot?.parts || [], old = parts[i], rest = parts.filter((_, k) => k !== i), pins = [...(old ? [+old.pin] : []), ...freePins(BK.inv)];
  if (!pins.length) return toast("No free pin", "All pins I can see are already used.", { type: "warn" });
  return formModal({ title: old ? `Change “${old.name}”` : "Name a pin", subtitle: "Then you can say “turn lamp on”, and the lists show the name.", icon: "edit", submitLabel: "OK",
    fields: [{ key: "name", label: "What is connected?", value: old?.name || "", placeholder: "lamp" }, { key: "pin", label: "Pin", type: "select", options: pins.map((n) => [String(n), `Pin ${n}`]), value: String(pins[0]) }],
    onSubmit: async (v) => { const bad = partProblem(v.name, rest); if (bad) throw new Error(bad); const part = { name: v.name.trim(), pin: +v.pin }; await saveRobot({ parts: old ? parts.map((x, k) => (k === i ? part : x)) : [...parts, part] }); } });
}

/** A program brings its own motor block and the robot has no wheels yet: offer once to keep them for every program.
    Call it when the program has ended: the robot does not take new settings while one is running. */
function rememberMotors(program) {
  if (typeof WZ !== "undefined" && WZ) return;        // the set-up is open: it asks for the pins itself
  const inv = BK.inv, m = inv && S.connected && blockMotors(program); if (!m || !["none", undefined].includes(inv.robot?.drive?.kind)) return;
  const key = "motors:" + (S.board?.id || S.info?.host || ""), seen = S.ui.seen || {}; if (seen[key]) return;
  S.ui.seen = { ...seen, [key]: 1 }; post("/api/ui", { seen: S.ui.seen }).catch(() => {});
  const top = wheelBlocks(program).find((b) => b.type === "top_speed"), n = top?.inputs?.N, cm = +(n?.block ? (n.block.type === "num" ? n.block.fields?.NUM : NaN) : n?.shadow?.fields?.NUM), speed = cm >= 3 && cm <= 300 ? { top_cm_s: cm, measured: true } : {};
  toast("Remember these motors for this robot?", "Then every program can drive, also without the motor block.", { timeout: 20000, actions: [{ label: "Remember them", run: async () => { try { await saveRobot({ drive: { kind: "pins", ...m, ...speed } }); toast("Remembered", "You find it under Devices, My robot.", { type: "success" }); } catch (e) { toastErr(e, "Could not remember them"); } } }] });
}

/** The robot from above, front at the top. on: "left" | "right" marks a wheel, dir: "forward" | "backward" shows how it turns. */
function robotSvg({ cls = "", on = "", dir = "", wheels = true, pick = false } = {}) {
  const wheel = (side, x) => `<g class="rs-wheel ${on === side ? "on" : ""} ${pick ? "pick" : ""}" data-wheel="${side}"${pick ? ` role="button" tabindex="0" aria-label="${side} wheel"` : ""}><rect x="${x}" y="58" width="20" height="64" rx="7"/><path class="tread" d="M${x + 3} 72h14M${x + 3} 84h14M${x + 3} 96h14M${x + 3} 108h14"/>${on === side && dir ? `<path class="way" d="${dir === "forward" ? `M${x + 10} 48V16M${x - 1} 27 ${x + 10} 15 ${x + 21} 27` : `M${x + 10} 132v32M${x - 1} 153l11 12 11-12`}"/>` : ""}</g>`;
  return `<svg class="rs ${cls}" viewBox="0 0 180 180" ${pick ? "" : 'aria-hidden="true"'}>${wheels ? wheel("left", 22) + wheel("right", 138) : ""}<rect class="body" x="46" y="38" width="88" height="106" rx="20"/><path class="nose" d="M90 50 104 70H76Z"/><rect class="chip" x="68" y="84" width="44" height="34" rx="6"/><circle class="eye" cx="66" cy="39" r="6"/><circle class="eye" cx="114" cy="39" r="6"/></svg>`;
}

if (typeof module !== "undefined") module.exports = { solveWheels, pinNotes, partNames, freePins, hasWheels, wheelBlocks, defaultRobot, mergeRobot, withRobot, blockMotors, suggestMotors, suggestUltra, partProblem, robotName, robotSvg, ROBOT_MOTORS, ROBOT_ULTRA, ROBOT_SPEED };
