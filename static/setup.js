/* ODROID Studio - "Set up my robot": five short steps that find out how the robot drives and how fast.
   The small programs it runs go through the normal Run, so Stop, the sign of life and the safe end protect them too. */
"use strict";

const WIZARD_NAMES = { move: "How it moves", pins: "Which pins?", topic: "Which topic?", wheels: "Test the wheels", sensor: "Distance sensor", measure: "How fast is it?" };
const MEASURE = { driveS: 2, drivePct: 50, turnS: 3, turnPct: 45, clear: 25 };        // turnPct is what the turn block uses
const ROBOT_BASE = typeof module !== "undefined" ? require("./robot.js").ROBOT_SPEED : ROBOT_SPEED;
const wizardSteps = (kind) => (kind === "ros" ? ["move", "topic", "sensor", "measure"] : kind === "none" ? ["move", "sensor"] : ["move", "pins", "wheels", "sensor", "measure"]);

/* =====================================================================
   The small programs, and what their results mean (pure)
   ===================================================================== */
const pyPin = (p) => { const n = Number(p); if (!Number.isInteger(n) || n < 0 || n > 40) throw new Error("That is not a pin number."); return n; };
const setupCode = (lines) => `#!/usr/bin/env python3\n# Made by "Set up my robot" in ODROID Studio.\nfrom blocks_runtime import *  # noqa: F403\n\n${lines.join("\n")}\n\nrun()\n`;
const motorLine = (drive) => `motor_pins(${[...drive.left, ...drive.right].map(pyPin).join(", ")})`;
/** Nothing turns until the page sends {jog: [motor, direction]}, again and again while the button is held. */
const wheelTestCode = (drive) => setupCode([motorLine(drive), "", "@when_started", "def stack_1():", "    wheel_test()"]);
const sensorTestCode = (ultra) => setupCode(["@every(0.2)", "def stack_1():", `    show_value("front", ultrasonic(${pyPin(ultra.trig)}, ${pyPin(ultra.echo)}))`]);
/** Drives or turns for a fixed time. It brakes when something in front is close, if there is a sensor. */
function measureCode(what, drive) {
  const go = what === "turn" ? `drive_for("left", ${MEASURE.turnPct}, ${MEASURE.turnS})` : `drive_for("forward", ${MEASURE.drivePct}, ${MEASURE.driveS})`;
  // A ROS robot is told a speed, not a power: always ask for the same one, whatever was measured before.
  const ros = drive.kind === "ros" ? [`    top_speed(${ROBOT_BASE.top_cm_s})`, "    robot.top_ang = 1.8"] : [];
  return setupCode([...(drive.kind === "pins" ? [motorLine(drive)] : []), ...(what === "turn" ? [] : [`brake_before(${MEASURE.clear})`]), "", "@when_started", "def stack_1():", ...ros, "    " + go]);
}
const measured = (x, lo, hi, small, big) => { if (!Number.isFinite(x) || x <= 0) throw new Error("Please type a number."); if (x < lo) throw new Error(small); if (x > hi) throw new Error(big); return Math.round(x * 10) / 10; };
/** cm driven in the test -> cm per second at full speed */
const speedFrom = (cm) => measured(cm / (MEASURE.driveS * (MEASURE.drivePct / 100)), 3, 300, "That is too little to measure. If the robot hardly moved, check its battery and test the wheels again.", "That is more than I can believe. Please measure again, in cm.");
/** degrees turned in the test -> degrees per second at full speed */
const turnFrom = (deg) => measured(deg / (MEASURE.turnS * (MEASURE.turnPct / 100)), 10, 1500, "That is too little to measure. If the robot hardly turned, check its battery and test the wheels again.", "That is more than I can believe. Please try it again.");
/** What to store. A ROS robot obeys a speed in m/s, so a higher number would only make it faster, not more exact. */
const speedToKeep = (kind, key, value) => (kind === "ros" ? Math.min(value, ROBOT_BASE[key]) : value);

/** Where the dial was touched, in degrees to the left (0 is straight up). */
const dialAngle = (dx, dy) => (Math.atan2(-dx, -dy) * 180 / Math.PI + 360) % 360;
/** The new total turn, up to 3 turns: the nearest one that points to this angle. A drag stops at the ends, a click goes round. */
function dialMove(total, angle, drag) {
  let t = total + ((((angle - total) % 360) + 540) % 360) - 180;
  if (t < 0) t = drag ? 0 : t + 360; if (t > 1080) t = drag ? 1080 : t - 360;
  return Math.round(t / 5) * 5;
}

/* =====================================================================
   The wizard
   ===================================================================== */
let WZ = null;       // the open wizard: its answers, and the test program it has running
if (typeof onEvent === "function") {
  onEvent("blk", (m) => WZ?.event(m));
  onEvent("status", () => { if (WZ && !S.connected) WZ.lost(); });
}
const wzButton = (id, label, cls = "") => `<button class="btn ${cls}" data-w="${id}">${label}</button>`;
const wzChoice = (key, value, on, title, text, pic = "") => `<button class="wz-choice ${on ? "on" : ""}" aria-pressed="${on}" data-${key}="${esc(value)}">${pic}<b>${esc(title)}</b>${text ? `<span>${esc(text)}</span>` : ""}</button>`;
const wzWire = (a, b) => `<tr><td>${a}</td><td class="to">${icon("chev")}</td><td>${b}</td></tr>`;

/** step: "move" | "pins" | "topic" | "wheels" | "sensor" | "measure", or its number. */
async function robotWizard({ step } = {}) {
  if (WZ?.el.isConnected) return; WZ?.dispose();
  if (!S.connected) return toast("Connect the robot first", "The set-up tries the wheels and sensors of the real robot.", { type: "warn", actions: [{ label: "Connect", run: askConnect }] });
  if (BK.running || BK.launching) {
    if (!(await confirmModal("A program is running", "The set-up tests the wheels itself, so the program has to stop first.", { okLabel: "Stop it and go on" }))) return;
    await stopProgram(); if (BK.running) return toast("The program is still running", "Press Stop and try again.", { type: "warn" });
  }
  if (!BK.inv) { const done = toast("One moment", "Looking at what is connected.", { timeout: 0 }); try { await loadInventory(); } finally { done(); } }
  await ensureEditor({ open: false });      // it reads the motor block of the open program
  if (!BK.inv || WZ || !S.connected) return;
  const w = WZ = newWizard(BK.inv), steps = wizardSteps(w.kind); w.step = steps.includes(step) ? step : steps[(step | 0) - 1] || steps[0];
  try { await modal({ icon: "wrench", title: "Set up my robot", subtitle: "Short steps. You can skip each one and come back later.", wide: true, body: w.el, actions: [], onOpen: (ctl) => { w.ctl = ctl; ctl.el.classList.add("wz-back"); $(".modal-foot", ctl.el).remove(); w.draw();
    setTimeout(() => { for (const x of $$("*", ctl.el)) if (x.scrollTop) x.scrollTop = 0; }, 50); } }); }      // the focus goes to the name at the end; the question stays in view
  finally { w.dispose(); refreshPage(); }
}

function newWizard(inv) {
  const r = inv.robot, d = r?.drive || {}, w = { get inv() { return BK.inv || inv; }, el: document.createElement("div"), closed: false, busy: false, err: "", test: null,
    kind: d.kind || ((inv.drive_topics || []).length ? "ros" : "pins"), name: r?.name || S.board?.name || "My robot", topic: d.topic || "", pins: suggestMotors(inv, bkSave()), slot: 0,
    lifted: false, motor: 0, tried: false, answers: [], result: null, has: r ? (r.ultra ? "yes" : r.updated ? "no" : "") : "", ultra: null, reading: undefined, readings: 0,
    floor: false, what: "drive", ran: false, cm: "", deg: 90, told: "", done: new Set() };
  const topics = inv.drive_topics || []; if (!r && topics.length) w.topic = topics.includes("/cmd_vel") ? "/cmd_vel" : topics.length === 1 ? topics[0] : "";
  if (!w.topic && !topics.length) w.topic = "/cmd_vel";
  w.ultra = suggestUltra(inv, w.kind === "pins" ? [...w.pins.left, ...w.pins.right] : []);
  w.el.className = "wz";

  /* ---------- the test program ---------- */
  w.start = (kind, code) => {
    if (w.test || w.closed) return;
    const t = w.test = { kind, state: "starting" }; w.err = ""; if (!w.held) w.draw();       // a redraw would take the held button away
    const stops = BK.stops; BK.launching = (BK.launching || 0) + 1; runButton();      // the big Stop works from now on
    t.done = (async () => {
      try { await runCode(code, { mode: "robot", name: "setup" }); if (w.closed || t.stop) await stopProgram(); else if (BK.stops !== stops && t.state !== "on") { t.stop = true; w.over(t); } }       // closed or stopped while it was still starting
      catch (e) { t.error = e.message; w.over(t); }
      finally { BK.launching--; runButton(); }
    })();
  };
  /** Ends the test and waits until the robot has really finished it. quiet: the page changes, so its result does not matter. */
  w.stop = async (quiet) => { const t = w.test; w.letGo(); if (t) { t.stop = true; t.quiet = !!quiet; } await stopProgram(); if (t) { await t.done; w.over(t); } };
  w.over = (t) => { if (!t || w.test !== t) return; w.test = null; w.letGo(); if (!t.quiet) w.ended(t); if (!w.closed) w.draw(); };
  w.lost = () => { w.letGo(); if (w.test) { w.test = null; w.err = "The connection to the robot was lost. It stops its wheels by itself."; w.draw(); } };
  w.event = (m) => {
    const t = w.test; if (!t) return;
    if (m.t === "run") { t.state = m.name === "setup" ? "on" : t.state; w.status(); }
    else if (m.t === "live" && t.kind === "sensor" && "front" in m.values) { w.reading = m.values.front[0]; w.readings += typeof w.reading === "number" ? 1 : 0; w.number(); }
    else if (m.t === "brake" && m.on && t.kind === "drive" && !t.braked) { t.braked = m.why === "blind" ? "blind" : "near"; stopProgram(); }        // cut short: this drive can't be measured
    else if (m.t === "error") t.error = m.message;
    else if (m.t === "stopped") t.end = m;
    else if (m.t === "ended" && t.state === "on") w.over(t);       // before "run" it belongs to an older program
  };
  w.ended = (t) => {
    if (t.error) w.err = t.error;
    else if (t.kind !== "drive" && t.kind !== "turn") { if (!t.end && !t.stop) w.err = "The test ended early. Is the robot still connected?"; }
    else if (t.braked === "blind") w.err = "The front sensor doesn't answer, so I don't drive. Check its wires, or say that there is none in the step before.";
    else if (t.braked) w.err = `Something is closer than ${MEASURE.clear} cm in front, so I stopped. Make room and drive again.`;
    else if (t.stop) w.err = "It was stopped early, so I can't use this one. Please try again.";
    else if (!t.end) w.err = "The connection was lost for a moment, so I can't use this one. Please try again.";
    else if (!t.end.finished) w.err = "It was stopped early, so I can't use this one. Please try again.";
    else { w.ran = true; w.told = ""; }
  };

  /* ---------- holding a button turns one wheel ---------- */
  let jog = 0;
  w.letGo = () => { clearInterval(jog); jog = 0; w.held = false; };
  w.hold = (on) => {
    w.letGo(); if (!on || !w.lifted || w.closed) return w.status();
    const button = $("[data-w=hold]", w.el); w.held = true; const since = Date.now(); let first = 0;
    const tick = () => {
      if (!w.held || !button.isConnected || !w.lifted) return w.letGo();
      if (w.test?.state !== "on") return Date.now() - since > 25000 ? w.letGo() : undefined;
      first ||= Date.now(); if (Date.now() - first > 2900) return w.letGo(), w.status("That is enough. Let go of the button.");
      bkSend({ jog: [w.motor, 1] }); if (!w.tried) { w.tried = true; $$("[data-turned]", w.el).forEach((b) => b.disabled = false); } w.status();
    };
    if (!w.test) w.start("wheels", wheelTestCode(w.pins));
    jog = setInterval(tick, 150); tick();
  };
  w.blur = () => w.letGo();
  w.key = (e) => {        // the space bar is Stop while something runs. It never turns the wheel: Enter does that.
    if (e.key === " " && (w.test || e.target.dataset?.w === "hold")) { e.preventDefault(); e.stopPropagation(); if (e.type === "keydown" && !e.repeat && w.test) w.stop(); }
    else if (e.key === "Enter" && e.type === "keydown" && e.target.tagName === "INPUT" && w.el.contains(e.target)) { e.preventDefault(); e.stopPropagation(); $("[data-w=next]", w.el)?.click(); }
  };
  w.dispose = () => {        // closing the dialog ends a test that is running
    w.closed = true; w.letGo(); removeEventListener("keydown", w.key, true); removeEventListener("keyup", w.key, true); removeEventListener("blur", w.blur); if (WZ === w) WZ = null; if (w.test) stopProgram();
  };
  addEventListener("keydown", w.key, true); addEventListener("keyup", w.key, true); addEventListener("blur", w.blur);

  /* ---------- moving on ---------- */
  w.save = async (patch) => {
    w.busy = true; w.err = ""; w.draw();         // before the wait for the test to end: a second click must not count again
    if (w.test) await w.stop(true);
    try { await saveRobot(patch); return true; } catch (e) { w.err = e.message; return false; } finally { w.busy = false; }
  };
  w.drive = () => ({ kind: w.kind, ...(w.kind === "pins" ? { left: w.pins.left, right: w.pins.right } : {}), ...(w.kind === "ros" ? { topic: w.topic } : {}) });
  w.go = async (step) => { if (w.test) await w.stop(true); w.err = ""; w.told = ""; w.step = step; w.ran = false; w.what = "drive"; w.draw(); $(".wz-step", w.el)?.scrollIntoView?.({ block: "nearest" }); };
  w.move = (by) => { const s = wizardSteps(w.kind), i = s.indexOf(w.step) + by; return w.go(i >= s.length ? "end" : w.step === "end" ? s[s.length - 1] : s[Math.max(0, i)]); };
  w.turnPage = async (what, by) => { const at = w.step + w.what; if (w.test) await w.stop(true); if (w.busy || at !== w.step + w.what) return; if (WIZARD_PAGES[w.step][what]?.(w)) { w.err = ""; return w.draw(); } return w.move(by); };
  w.next = async () => {
    if (w.busy) return;
    const page = WIZARD_PAGES[w.step], patch = page.result?.(w); if (typeof patch === "string") { w.err = patch; return w.draw(); }
    if (patch && !(await w.save(patch))) return w.draw();
    w.done.add(w.step); if (page.stay?.(w)) return w.draw();
    return w.move(1);
  };

  /* ---------- drawing ---------- */
  w.status = (text) => { const s = $(".wz-status", w.el); if (s) s.textContent = text || WIZARD_PAGES[w.step].status?.(w) || ""; };
  w.number = () => WIZARD_PAGES[w.step].number?.(w);
  w.draw = () => {
    if (w.closed) return;
    const s = wizardSteps(w.kind), i = s.indexOf(w.step), page = WIZARD_PAGES[w.step], had = document.activeElement?.dataset?.w;
    w.el.innerHTML = `<ol class="wz-steps">${s.map((x, k) => `<li><button data-step="${x}" class="${x === w.step ? "on" : w.done.has(x) ? "done" : ""}" ${x === w.step ? 'aria-current="step"' : ""}><i>${w.done.has(x) && x !== w.step ? icon("check") : k + 1}</i>${esc(WIZARD_NAMES[x])}</button></li>`).join("")}</ol>
      <div class="wz-step">${page.html(w)}</div>
      <div class="wz-err" role="alert" ${w.err ? "" : "hidden"}>${icon("alert")}<span></span></div>
      <div class="wz-foot">${wzButton("stop", `<i>${icon("stop")}</i>Stop`, "danger")}<span class="grow"></span>${i > 0 || w.step === "end" ? wzButton("back", "Back") : ""}${w.step === "end" ? wzButton("close", "Close", "primary") : wzButton("skip", "Skip", "ghost") + wzButton("next", w.busy ? '<span class="spinner"></span>Saving…' : "Next", "primary")}</div>`;
    $(".wz-err span", w.el).textContent = w.err;
    const on = (id, fn) => { const b = $(`[data-w=${id}]`, w.el); if (b) b.onclick = fn; };
    on("stop", () => w.stop()); on("back", () => w.turnPage("back", -1)); on("skip", () => w.turnPage("skip", 1)); on("next", () => w.next()); on("close", () => w.ctl.close());
    $$("[data-step]", w.el).forEach((b) => b.onclick = () => w.go(b.dataset.step));
    const nx = $("[data-w=next]", w.el); if (nx && $(".wz-step .btn.primary", w.el)) nx.classList.remove("primary");      // one blue button: the step itself comes first
    if (nx) nx.disabled = w.busy || !!w.test && ["drive", "turn"].includes(w.test.kind) || page.ready?.(w) === false;
    page.wire?.(w, (sel, fn) => $$(sel, w.el).forEach((b) => fn(b))); w.status(); w.number();
    if (had) $(`[data-w=${had}]`, w.el)?.focus();
  };
  return w;
}

/* Each page: html, wire (its buttons), ready (may Next be pressed), result (what Next stores; a text is a complaint). */
const WIZARD_PAGES = {
  move: {
    html: (w) => `<h4>How does it move?</h4><div class="wz-choices">
      ${wzChoice("kind", "pins", w.kind === "pins", "Two motors on a motor driver", "A small board like the L298N or TB6612, with wires to the pins.", robotSvg({ cls: "small", on: "left" }))}
      ${wzChoice("kind", "ros", w.kind === "ros", "It is a ROS robot", w.inv.ros ? "Its own ROS program drives the wheels." : "ROS 2 was not found on this robot.", robotSvg({ cls: "small" }))}
      ${wzChoice("kind", "none", w.kind === "none", "No wheels", "It only measures, shows or moves servos.", robotSvg({ cls: "small", wheels: false }))}</div>
      <label class="fld"><span>What is it called?</span><input data-w="name" maxlength="24" value="${esc(w.name)}"></label>`,
    wire(w, all) { all("[data-kind]", (b) => b.onclick = () => { w.kind = b.dataset.kind; w.draw(); }); $("[data-w=name]", w.el).oninput = (e) => w.name = e.target.value; },
    // wheels on pins are only stored once the pins were chosen, on the next page
    result: (w) => (w.kind === "pins" && w.inv.robot?.drive?.kind !== "pins" ? null : { name: robotName(w.name), ...(w.kind === "pins" ? {} : { drive: { kind: w.kind, ...(w.kind === "ros" && w.topic ? { topic: w.topic } : {}) } }) }),
  },

  topic: {
    html(w) {
      const t = w.inv.drive_topics || [];
      return `<h4>Where does it listen for drive commands?</h4>${t.length ? `<p>These programs on the robot wait for drive commands right now.</p><div class="wz-choices list">${t.map((x) => wzChoice("topic", x, w.topic === x, x)).join("")}</div>`
        : `<p>Nothing listens for drive commands at the moment. If you know the name, type it. Most robots use <code>/cmd_vel</code>. Start the robot's own driver before you drive (Tools, Packages).</p>`}
        <label class="fld"><span>Topic</span><input data-w="topic" class="mono" value="${esc(w.topic)}" spellcheck="false"></label>`;
    },
    wire(w, all) { all("[data-topic]", (b) => b.onclick = () => { w.topic = b.dataset.topic; w.draw(); }); $("[data-w=topic]", w.el).oninput = (e) => w.topic = e.target.value.trim(); },
    result: (w) => (/^\/?[A-Za-z_][\w/]{0,99}$/.test(w.topic) ? { drive: { kind: "ros", topic: w.topic[0] === "/" ? w.topic : "/" + w.topic } } : "Please choose or type a topic, like /cmd_vel."),
  },

  pins: {
    slots: [["left", 0, "IN1"], ["left", 1, "IN2"], ["left", 2, "ENA"], ["right", 0, "IN3"], ["right", 1, "IN4"], ["right", 2, "ENB"]],
    html(w) {
      const used = this.slots.map(([s, i]) => w.pins[s][i]), notes = pinNotes({ ...(w.inv.robot || {}), drive: null }), seen = new Map((w.inv.pins || []).map((p) => [+p.n, p])), blind = !seen.size;
      const slot = (k) => { const [s, i, name] = this.slots[k], n = used[k]; return `<button class="wz-slot ${s} ${w.slot === k ? "on" : ""}" data-slot="${k}" aria-pressed="${w.slot === k}"><span>${name}</span><b>${n ? "pin " + n : i === 2 ? "no wire" : "choose"}</b></button>`; };
      const pin = (n) => {
        const p = seen.get(n), k = used.indexOf(n), h = typeof HEADER === "object" ? HEADER[n] : "", ok = !h && (blind ? ROBOT_PINS.includes(n) : p && !p.used) && !notes[n];
        return `<button data-pin="${n}" ${ok ? "" : "disabled"} class="${k >= 0 ? this.slots[k][0] : h === "GND" ? "gnd" : ok ? (p?.note ? "sp" : "io") : ""}" title="${esc(`Pin ${n}${h ? ": " + h : notes[n] ? ": " + notes[n] : p?.used ? " (in use)" : p?.note ? ": " + p.note : ""}`)}"><b>${n}</b><small>${k >= 0 ? this.slots[k][2] : esc(h || "")}</small></button>`;
      };
      return `<h4>Which pins go to the motor driver?</h4><p>These are free. If your wires are somewhere else, click a name and then the pin. Swapped wires don't matter, the next step finds that out.</p>
        <div class="wz-slots"><div><em>Left motor</em>${[0, 1, 2].map(slot).join("")}</div><div><em>Right motor</em>${[3, 4, 5].map(slot).join("")}</div></div>
        ${w.slot % 3 === 2 ? `<p class="wz-note">ENA and ENB set the speed. If the driver has a little jumper there instead of a wire: ${wzButton("nowire", "No wire", "sm")}</p>` : ""}
        <div class="wz-pins">${Array.from({ length: 40 }, (_, i) => pin(i + 1)).join("")}</div>${blind ? `<p class="wz-note">I can't see the pins of this robot, so please check the numbers yourself.</p>` : ""}
        <table class="wz-wires">${this.slots.map(([s, , name], k) => (used[k] ? wzWire(`Driver <b>${name}</b>`, `pin <b class="${s}">${used[k]}</b>`) : "")).join("")}${wzWire("Driver <b>GND</b>", "a <b>GND</b> pin, for example 6, and minus of the battery")}</table>
        <p class="wz-note">The motors need their own battery on the driver. Never power them from the pins.</p>`;
    },
    wire(w, all) {
      all("[data-slot]", (b) => b.onclick = () => { w.slot = +b.dataset.slot; w.draw(); });
      const put = (n) => {
        const [s, i] = this.slots[w.slot], old = w.pins[s][i], other = this.slots.find(([a, k]) => n && w.pins[a][k] === n);
        if (other) w.pins[other[0]][other[1]] = old;       // never the same pin twice: the two change places
        w.pins[s][i] = n; w.slot = (w.slot + 1) % 6; w.answers = []; w.motor = 0; w.result = null; w.draw();
      };
      all("[data-pin]", (b) => b.onclick = () => put(+b.dataset.pin)); all("[data-w=nowire]", (b) => b.onclick = () => put(0));
    },
    result: (w) => (["left", "right"].every((s) => w.pins[s][0] && w.pins[s][1]) ? { name: robotName(w.name), drive: { kind: "pins", left: w.pins.left, right: w.pins.right } } : "Each motor needs two pins. Click the one that is missing, then a pin."),
  },

  wheels: {
    html(w) {
      const a = w.answers[w.motor], nr = ["first", "second"][w.motor], r = w.result, auto = w.inv.autostart;
      const top = `<h4>Which wheel is which?</h4><label class="wz-tick ${w.lifted ? "on" : ""}"><input type="checkbox" data-w="lifted" ${w.lifted ? "checked" : ""}><span><b>The wheels are off the ground</b>Put the robot on a box or a book, so that it can't drive away.</span></label>${auto ? `<p class="wz-note">“${esc(auto)}” starts by itself with the robot. It is stopped for this test and starts again the next time you switch the robot on.</p>` : ""}`;
      if (r?.ok) return `${top}<div class="wz-two"><div>${robotSvg({ on: "" })}</div><div class="wz-good">${icon("checkCircle")}<b>${esc(r.text)}</b><div class="row gap">${wzButton("again", "Test again", "sm")}</div></div></div>`;
      if (r && !r.ok && r.check) return `${top}<div class="wz-check"><b>${esc(r.text)}</b><ul>${r.check.map((x) => `<li>${esc(x)}</li>`).join("")}</ul><div class="row gap">${wzButton("again", "Try again", "primary")}${wzButton("pins", "Change the pins")}</div></div>`;
      const off = w.tried && w.lifted ? "" : "disabled";
      return `${top}<div class="wz-two"><div>${robotSvg({ on: a?.wheel, dir: a?.dir, pick: true })}<small class="front">You look at it from above, front at the top.</small></div>
        <div><button class="btn wz-hold" data-w="hold" ${w.lifted ? "" : "disabled"}><i>${icon("refresh")}</i>Hold to turn the ${nr} wheel</button><div class="wz-status" aria-live="polite"></div>
        ${r?.text ? `<p class="wz-warn">${esc(r.text)}</p>` : ""}
        <div class="wz-q">Which wheel turned?</div><div class="wz-ans">${[["left", "Left"], ["right", "Right"], ["none", "None"]].map(([v, l]) => `<button class="btn ${a?.wheel === v ? "on" : ""}" data-turned="${v}" ${off}>${l}</button>`).join("")}</div>
        ${a?.wheel ? `<div class="wz-q">Which way did it turn?</div><div class="wz-ans"><button class="btn" data-way="forward">↑ Forward</button><button class="btn" data-way="backward">↓ Backward</button></div>` : ""}</div></div>`;
    },
    status: (w) => (!w.lifted ? "Tick the box above first." : w.test?.state === "starting" ? "Getting ready…" : w.held && w.test ? "It turns. Look at the wheels." : w.test ? "Ready. Hold the button and look at the wheels." : w.held ? "Getting ready…" : "Hold the button and look at the wheels."),
    wire(w, all) {
      $("[data-w=lifted]", w.el).onchange = async (e) => { w.lifted = e.target.checked; if (!w.lifted) { if (w.test) await w.stop(true); } else if (!w.result?.ok) w.start("wheels", wheelTestCode(w.pins)); w.draw(); };
      all("[data-w=hold]", (b) => holdButton(b, w.hold));
      const again = () => { w.answers = []; w.motor = 0; w.tried = false; w.result = null; w.draw(); };
      all("[data-w=again]", (b) => b.onclick = again); all("[data-w=pins]", (b) => b.onclick = () => { again(); w.go("pins"); });
      const turned = (v) => { if (!w.tried || !w.lifted) return; w.letGo(); if (v === "none") { w.answers[w.motor] = { wheel: "none" }; w.result = solveWheels(w.pins, w.answers); if (w.test) w.stop(true); } else { w.answers[w.motor] = { wheel: v }; w.result = null; } w.draw(); };
      all("[data-turned]", (b) => b.onclick = () => turned(b.dataset.turned));
      all(".pick", (g) => { g.onclick = () => turned(g.dataset.wheel); g.onkeydown = (e) => { if (e.key === "Enter") turned(g.dataset.wheel); }; });
      all("[data-way]", (b) => b.onclick = async () => {
        if (w.busy) return;
        w.answers[w.motor].dir = b.dataset.way; if (w.motor === 0) { w.motor = 1; w.tried = false; return w.draw(); }
        const r = solveWheels(w.pins, w.answers); if (!r.ok) { w.answers = []; w.motor = 0; w.tried = false; w.result = r; return w.draw(); }
        const before = w.pins; w.pins = { left: r.left, right: r.right };
        if (await w.save({ drive: w.drive() })) { w.result = r; w.done.add("wheels"); } else { w.pins = before; w.answers = []; w.motor = 0; w.tried = false; w.result = null; }
        w.draw();
      });
    },
    ready: (w) => !!w.result?.ok,
  },

  sensor: {
    html(w) {
      const taken = w.kind === "pins" ? [...w.pins.left, ...w.pins.right] : [], old = w.inv.robot?.ultra; if (!w.ultra.trig || taken.includes(w.ultra.trig) || taken.includes(w.ultra.echo)) w.ultra = suggestUltra(w.inv, taken);
      const free = [...new Set([...(old ? [old.trig, old.echo] : []), ...freePins(w.inv, taken)])].filter((n) => n && !taken.includes(n)).sort((a, b) => a - b), u = w.ultra;
      const pick = (k) => `<select data-ultra="${k}">${[...new Set([u[k], ...free])].filter(Boolean).sort((a, b) => a - b).map((n) => `<option ${n === u[k] ? "selected" : ""}>${n}</option>`).join("")}</select>`, others = (w.inv.sources?.distance || []).filter((s) => !s.id.startsWith("ultra:"));
      return `<h4>Do you have an ultrasonic sensor?</h4><p>The HC-SR04 is the one with two round “eyes”. It lets the robot see what is in front.${others.length ? ` I already found: ${esc(others.map((s) => s.label).join(", "))}.` : ""}</p>
        <div class="wz-choices two">${wzChoice("has", "yes", w.has === "yes", "Yes, it has one", "", EYES_SVG)}${wzChoice("has", "no", w.has === "no", "No", "")}</div>
        ${w.has !== "yes" ? "" : `<div class="wz-two even"><table class="wz-wires">${wzWire("<b>VCC</b>", "a <b>5V</b> pin, for example 2")}${wzWire("<b>GND</b>", "a <b>GND</b> pin, for example 6")}${wzWire("<b>TRIG</b>", `pin ${pick("trig")}`)}${wzWire("<b>ECHO</b>", `1 kΩ resistor, then pin ${pick("echo")}`)}${wzWire("the same pin", "2 kΩ resistor, then <b>GND</b>")}</table>
        <div class="wz-live"><b class="n">–</b><div class="bar"><i></i></div><div class="wz-status" aria-live="polite"></div>${w.test ? wzButton("endtest", "End the test") : wzButton("try", "Try it", "primary")}</div></div><p class="wz-warn">Don't leave out the two resistors: ECHO gives 5 V, and the pins of the robot take only 3.3 V.</p>`}`;
    },
    status: (w) => (w.test?.state === "starting" ? "Getting ready…" : w.test ? (typeof w.reading === "number" ? "It works. Move your hand in front of it." : w.reading === null ? "No answer yet. Hold your hand in front of it. If nothing comes, check the four wires." : "Move your hand in front of it.") : w.readings ? "It works." : ""),
    number(w) { const n = $(".wz-live .n", w.el); if (!n) return; const v = w.reading, ok = typeof v === "number"; n.textContent = ok ? `${Math.round(v)} cm` : "–"; $(".bar i", w.el).style.width = (ok ? Math.min(100, v / 2) : 0) + "%"; w.status(); },
    wire(w, all) {
      all("[data-has]", (b) => b.onclick = async () => { w.has = b.dataset.has; if (w.has === "no" && w.test) await w.stop(true); w.draw(); });
      all("[data-ultra]", (s) => s.onchange = async () => { const k = s.dataset.ultra, o = k === "trig" ? "echo" : "trig", n = +s.value; if (w.ultra[o] === n) w.ultra[o] = w.ultra[k]; w.ultra[k] = n; w.reading = undefined; w.readings = 0; if (w.test) await w.stop(true); w.draw(); });
      all("[data-w=try]", (b) => b.onclick = () => { w.reading = undefined; w.readings = 0; w.start("sensor", sensorTestCode(w.ultra)); }); all("[data-w=endtest]", (b) => b.onclick = () => w.stop());
    },
    ready: (w) => !!w.has,
    result: (w) => (w.has === "no" ? { ultra: null } : w.ultra.trig && w.ultra.echo ? { ultra: { trig: w.ultra.trig, echo: w.ultra.echo } } : "Please choose both pins."),
  },

  measure: {
    html(w) {
      const turn = w.what === "turn", gyro = (w.inv.sources?.turn_rate || []).length, run = w.test && ["drive", "turn"].includes(w.test.kind), s = turn ? MEASURE.turnS : MEASURE.driveS;
      const top = `<h4>${turn ? "How fast does it turn?" : "How fast does it drive?"}</h4><label class="wz-tick ${w.floor ? "on" : ""}"><input type="checkbox" data-w="floor" ${w.floor ? "checked" : ""}><span><b>The robot is on the floor, with 1.5 m free in front</b>Keep people, pets and stairs away from it.</span></label>`;
      const how = turn ? `Remember where its front points now. It turns left for ${s} seconds.${gyro ? " Your robot has a motion sensor and turns exactly anyway, so you can skip this." : ""}` : `Put something on the floor next to a wheel to mark the start. It drives forward for ${s} seconds.`;
      const go = `<p>${how}</p><button class="btn ${w.ran ? "" : "primary"} wz-big" data-w="go" ${w.floor && !run ? "" : "disabled"}><i>${icon("play")}</i>${run ? (w.test.state === "starting" ? "Getting ready…" : turn ? "Turning…" : "Driving…") : w.ran ? "Do it again" : turn ? "Turn left now" : "Drive now"}</button><div class="wz-status" aria-live="polite"></div>`;
      const ask = !w.ran || run ? "" : turn ? `<div class="wz-q">How far did it turn?</div><div class="wz-dialrow">${dialSvg(w.deg)}<div><b class="wz-deg"></b><p>Drag the pointer to where the front points now. Count full turns, too.</p><div class="row gap">${wzButton("less", "− 1 turn", "sm")}${wzButton("more", "+ 1 turn", "sm")}</div></div></div>`
        : `<label class="wz-q" for="wzCm">How many cm was that?</label><div class="wz-cm"><input id="wzCm" data-w="cm" type="number" inputmode="decimal" min="1" max="300" step="any" value="${esc(w.cm)}"><span>cm</span><em class="wz-says"></em></div>`;
      return `${top}<div class="${turn ? "" : "wz-two"}">${turn ? "" : `<div>${robotSvg({})}</div>`}<div>${w.told ? `<p class="wz-goodline">${icon("check")}${esc(w.told)}</p>` : ""}${go}${ask}</div></div>`;
    },
    status: (w) => (!w.floor ? "Tick the box above first." : w.test ? "The Stop button or the space bar stops it." : ""),
    number(w) {
      if ($(".wz-deg", w.el)) { $(".wz-deg", w.el).textContent = turnWords(w.deg); drawDial($(".wz-dial", w.el), w.deg); }
      const s = $(".wz-says", w.el); if (s) { let t = ""; if (w.cm) try { t = `That is ${Math.round(speedFrom(+w.cm))} cm per second at full speed.`; } catch (e) { t = ""; } s.textContent = t; }
    },
    wire(w, all) {
      $("[data-w=floor]", w.el).onchange = async (e) => { w.floor = e.target.checked; if (!w.floor && w.test) await w.stop(); w.draw(); };
      all("[data-w=go]", (b) => b.onclick = async () => {
        const kept = w.inv.robot?.drive || {}, d = w.drive(); w.ran = false;
        if (Object.keys(d).some((k) => JSON.stringify(kept[k]) !== JSON.stringify(d[k])) && !(await w.save({ drive: d }))) return w.draw();       // the program on the robot reads the topic from there
        if (w.floor && !w.closed) w.start(w.what, measureCode(w.what, d));
      });
      all("[data-w=cm]", (i) => { i.oninput = () => { w.cm = i.value; w.number(); $("[data-w=next]", w.el).disabled = !this.ready(w); }; });
      const set = (v) => { w.deg = Math.max(0, Math.min(1080, v)); w.number(); };
      all("[data-w=less]", (b) => b.onclick = () => set(w.deg - 360)); all("[data-w=more]", (b) => b.onclick = () => set(w.deg + 360));
      all(".wz-dial", (g) => {
        const at = (e, drag) => { const r = g.getBoundingClientRect(); set(dialMove(w.deg, dialAngle(e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2), drag)); };
        g.onpointerdown = (e) => { g.setPointerCapture(e.pointerId); at(e, false); }; g.onpointermove = (e) => { if (g.hasPointerCapture(e.pointerId)) at(e, true); };
        g.onkeydown = (e) => { const by = { ArrowLeft: 5, ArrowUp: 5, ArrowRight: -5, ArrowDown: -5, PageUp: 90, PageDown: -90 }[e.key]; if (by) { e.preventDefault(); set(w.deg + by); } };
      });
    },
    ready: (w) => w.ran && !w.test && (w.what === "turn" ? w.deg > 0 : +w.cm > 0),
    result(w) {
      try {
        const turn = w.what === "turn", key = turn ? "top_deg_s" : "top_cm_s", v = turn ? turnFrom(w.deg) : speedFrom(+w.cm);
        w.much = w.kind === "ros" && v > ROBOT_BASE[key] * 1.2;
        return { drive: { ...w.drive(), [key]: speedToKeep(w.kind, key, v), ...(turn ? {} : { measured: true }) } };
      } catch (e) { return e.message; }
    },
    stay(w) { if (w.what === "turn") return false; w.what = "turn"; w.ran = false; w.told = (w.much ? "Saved. It drove farther than ROS asked for: its own driver needs the right wheel size." : "Saved.") + " Now the same for turning."; return true; },
    skip(w) { if (w.what === "turn") return false; w.what = "turn"; w.ran = false; w.told = ""; return true; },
    back(w) { if (w.what === "drive") return false; w.what = "drive"; w.ran = false; w.told = ""; return true; },
  },

  end: {
    html(w) {
      const r = w.inv.robot, d = r?.drive || {}, row = (ok, t) => `<li class="${ok ? "ok" : ""}">${icon(ok ? "check" : "info")}<span>${esc(t)}</span></li>`;
      if (!r) return `<h4>Nothing changed</h4><p>You skipped all the steps. You find the set-up again on the Robot page.</p>`;
      return `<h4>${esc(r.name)} is ready</h4><div class="wz-two"><div>${robotSvg({ wheels: d.kind !== "none" })}</div><ul class="wz-sum">${row(true, driveWords(d))}
        ${d.kind === "pins" ? row(w.done.has("wheels"), w.done.has("wheels") ? "The wheels turn the right way" : "The wheels were not tested") : ""}${d.kind === "none" ? "" : row(d.measured, d.measured ? `${Math.round(d.top_cm_s)} cm per second at full speed` : "The speed was not measured, so distances are a guess")}
        ${row(!!(w.inv.sources?.distance || []).length, (w.inv.sources?.distance || []).length ? `It looks ahead with: ${(w.inv.sources.distance[0].label)}` : "It has no distance sensor, so it can't avoid things")}</ul></div>
        <p>${wheelBlocks(bkSave()).length ? "The open program has its own motor or speed block, and that one wins. Remove it, then the program uses what we found out." : "Every program knows this robot now."} You can change it any time on the Robot page.</p>`;
    },
  },
};

/* ---------- the dial ---------- */
const EYES_SVG = `<svg class="eyes" viewBox="0 0 90 44" aria-hidden="true"><rect x="2" y="4" width="86" height="34" rx="5"/><circle cx="24" cy="21" r="13"/><circle cx="66" cy="21" r="13"/><circle class="in" cx="24" cy="21" r="7"/><circle class="in" cx="66" cy="21" r="7"/></svg>`;
const turnWords = (deg) => { const n = Math.floor(deg / 360), r = deg % 360; return n ? `${n} ${n === 1 ? "turn" : "turns"}${r ? ` and ${r}°` : ""}` : `${r}°`; };
function dialSvg(deg) {
  const ticks = Array.from({ length: 24 }, (_, i) => { const a = (i * Math.PI) / 12, r = i % 6 ? 86 : 80; return `<path d="M${(100 + r * Math.sin(a)).toFixed(1)} ${(100 - r * Math.cos(a)).toFixed(1)}L${(100 + 92 * Math.sin(a)).toFixed(1)} ${(100 - 92 * Math.cos(a)).toFixed(1)}"/>`; }).join("");
  return `<svg class="wz-dial" viewBox="0 0 200 200" role="slider" tabindex="0" aria-label="How far it turned to the left" aria-valuemin="0" aria-valuemax="1080" aria-valuenow="${deg}"><circle class="ring" cx="100" cy="100" r="94"/><g class="ticks">${ticks}</g><path class="from" d="M100 100V22"/><path class="arc"/><g class="hand"><path d="M100 72V24"/><circle cx="100" cy="24" r="10"/><g class="bot"><rect x="82" y="80" width="36" height="42" rx="9"/><rect class="wh" x="74" y="88" width="7" height="26" rx="3"/><rect class="wh" x="119" y="88" width="7" height="26" rx="3"/><path class="nose" d="M100 84l7 10H93Z"/></g></g></svg>`;
}
function drawDial(svg, deg) {
  const r = deg >= 360 ? 359.9 : deg, a = (r * Math.PI) / 180, R = 58; svg.setAttribute("aria-valuenow", deg); svg.setAttribute("aria-valuetext", turnWords(deg));
  $(".hand", svg).setAttribute("transform", `rotate(${-deg} 100 100)`); $(".arc", svg).setAttribute("d", deg ? `M100 ${100 - R}A${R} ${R} 0 ${r > 180 ? 1 : 0} 0 ${(100 - R * Math.sin(a)).toFixed(1)} ${(100 - R * Math.cos(a)).toFixed(1)}` : "");
}

if (typeof module !== "undefined") module.exports = { wheelTestCode, sensorTestCode, measureCode, speedFrom, turnFrom, speedToKeep, dialAngle, dialMove, wizardSteps, turnWords, MEASURE };
