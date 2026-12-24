/* ODROID ROS Studio - hardware: setup check, device detection with hot-plug,
   micro-ROS on microcontrollers, serial bridges and ready-made sensor drivers.
   Uses helpers and state from app.js and learn.js. */
"use strict";

S.hw = null; S.check = null;
const hwBusy = new Map();           // device key -> what we're doing with it right now
const hwRemovedAt = new Map();      // device key -> time it disappeared (to ignore re-plugs during flashing)
const MCU_TYPES = ["esp32", "esp32s3", "esp32s3_native", "esp32c3_native", "pico", "teensy41", "teensy40", "due", "nanorp2040connect", "portenta_h7"];
const TYPE_ICON = { mcu: "cpu", arduino: "cpu", camera: "camera", realsense: "camera", joystick: "gamepad", lidar: "radar", hokuyo: "radar", gps: "wifi", serial: "usb", other: "usb" };
const LIDAR_MODELS = [["a1", "RPLIDAR A1"], ["a2", "RPLIDAR A2 (A2M8)"], ["a2m12", "RPLIDAR A2M12"], ["a3", "RPLIDAR A3"], ["s1", "RPLIDAR S1"], ["c1", "RPLIDAR C1"], ["s2", "RPLIDAR S2"]];
const typeInfo = (t) => (S.hw?.types || {})[t];
const shortPath = (p) => (p || "").replace("/dev/serial/by-id/", "").replace(/-if\d+(-port\d+)?$/, "");
const jobsFor = (d) => [...S.jobs.values()].filter((j) => j.status === "running" && j.dev && (j.dev === d.path || j.dev === d.dev));
const agentFor = (d) => jobsFor(d).find((j) => j.kind === "microros_agent");

/* =====================================================================
   Setup check
   ===================================================================== */
/** popup: offers to fix what it finds. force: somebody asked for it, so it says how it went. */
async function runBoardCheck({ popup = false, force = false } = {}) {
  if (!S.connected || (popup && S.checking === "asked")) return null;      // its answer is on the way
  S.checking = force ? "asked" : S.checking || "by itself"; refreshPage();
  try { S.check = await api("/api/board/check"); } catch (e) { if (force) toastErr(e, "Could not check the setup"); return null; } finally { if (force || S.checking !== "asked") S.checking = ""; refreshPage(); }
  updateHwBadge(); if (S.view === "hardware") renderHardware();
  const todo = S.check.checks.filter((c) => ["fail", "warn"].includes(c.status) && (c.fix || c.id === "ros"));
  if (popup && todo.length) setupPopup(todo);
  else if (force && !todo.length && screenNow() !== "robot") toast("The robot is ready", "Everything needed for ROS and hardware is set up.", { type: "success" });
  return S.check;
}
function updateHwBadge() {
  const n = (S.check?.checks || []).filter((c) => ["fail", "warn"].includes(c.status)).length;
  const b = $("#hwBadge"); if (!b) return;
  b.hidden = !n; b.textContent = n; b.style.background = (S.check?.checks || []).some((c) => c.status === "fail") ? "var(--bad)" : "var(--warn)"; linkChanged();
}
const statusIcon = (st) => ({ ok: ["checkCircle", "var(--good)"], warn: ["warn", "var(--warn)"], fail: ["alert", "var(--bad)"], info: ["info", "var(--muted)"] })[st];

/** Something is being fixed or installed: a second one would only get in its way. Says so. */
function installBusy() {
  const j = [...S.jobs.values()].find((x) => x.status === "running" && ["fix", "blocks_deps", "install_ros"].includes(x.kind)); if (!j && !S.installing) return false;
  toast("One moment", `“${j?.title || "Install"}” is still running. Try again when it is done.`, { type: "warn" }); return true;
}
async function setupPopup(items) {
  const body = document.createElement("div"), onlyRos = items.every((c) => c.id === "ros");
  body.innerHTML = `<p>${onlyRos ? "Your programs need nothing more. This one is only for experts." : `A few things on <b>${esc(S.board?.name || S.info.host)}</b> should be set up.`} Tick what to fix: the app does it in one go${S.check.checks.some((c) => c.id === "sudo") ? " (the robot asks for your password once)" : ""}.</p>
    <div class="fix-list">${items.map((c) => {
      const [ico, col] = statusIcon(c.status);
      return `<label class="fix-item"><input type="checkbox" value="${esc(c.fix || c.id)}" ${c.id === "ros" ? "" : "checked"}>${ic(ico, "ic", `color:${col}`)}<div><b>${esc(c.title)}${c.id === "ros" ? " (optional)" : ""}</b><span>${esc(c.detail)}</span>${c.why ? `<em>${esc(c.why)}</em>` : ""}</div></label>`;
    }).join("")}</div>`;
  const ticked = () => { $(".btn.primary", body.closest(".modal")).disabled = !$("input:checked", body); }; body.onchange = ticked;
  const v = await modal({ icon: "wrench", title: onlyRos ? `${robotLabel()} is ready` : `Let’s get ${robotLabel()} ready`, wide: true, body, onOpen: ticked,
    actions: [{ label: "Not now", value: "later" }, { label: "Fix selected", icon: "wrench", primary: true, run: async () => $$("input:checked", body).map((i) => i.value) }] });
  if (v === "later" || v === null) { if (screenNow() !== "robot") toast("No problem", "You can fix these any time on the Robot page.", { actions: [{ label: "Show", run: () => showScreen("robot") }] }); return; }
  if (Array.isArray(v) && v.length) fixChecks(v);
}

async function fixChecks(ids) {
  if (installBusy()) return;
  const installRosToo = ids.includes("install_ros");
  ids = ids.filter((i) => i !== "install_ros" && i !== "ros");
  if (ids.length) {
    try {
      S.installing = true; let r; try { r = await post("/api/board/fix", { ids, cols: jobX.term.cols, rows: jobX.term.rows }); } finally { S.installing = false; }
      showPanel("output");
      const done = await waitForJob(r.id);
      if (done.code === 0) {
        if (r.reconnect) toast("Reconnect to finish", "Device access changes only apply to a new connection.", { type: "success", timeout: 0,
          actions: [{ label: "Reconnect now", run: reconnectNow }] });
        else toast("The robot is fixed", "", { type: "success" });
      }
    } catch (e) { toastErr(e, "Could not start the fixes"); }
  }
  if (installRosToo) await installRos();
  await runBoardCheck();
}
async function reconnectNow() {
  S.userDisconnect = true;
  try { await post("/api/disconnect"); } catch (e) {}
  setTimeout(() => { S.userDisconnect = false; }, 1500);
  S.connected = false; reconnect();
}

/* =====================================================================
   Scanning and hot-plug
   ===================================================================== */
let hwScanning = false;
async function scanHardware({ initial = false } = {}) {
  if (!S.connected || hwScanning) return;
  hwScanning = true;
  if (S.view === "hardware" && !S.hw) renderHardware();
  try { S.hw = await api("/api/hardware"); }
  catch (e) { toastErr(e, "Could not look for devices on the robot"); }
  finally { hwScanning = false; }
  if (!S.hw) return;
  if (S.view === "hardware") renderHardware();
  if (initial) {
    for (const d of S.hw.devices) if (!autoStart(d)) smartNewDevice(d, true);
  }
}
onEvent("hardware", (m) => {
  if (!$("#hwWatch")?.checked) { S.hw = m; if (S.view === "hardware") renderHardware(); return; }
  const now = Date.now();
  for (const k of m.removed || []) hwRemovedAt.set(k, now);
  S.hw = m; if (S.view === "hardware") renderHardware();
  for (const key of m.added || []) {
    const d = m.devices.find((x) => x.key === key); if (!d) continue;
    if (hwBusy.has(key) || jobsFor(d).length) continue;                   // we are flashing/using it: it just reset
    if (now - (hwRemovedAt.get(key) || 0) < 20000) { autoStart(d); continue; }   // quick re-plug: no popup
    if (autoStart(d)) continue;
    smartNewDevice(d, false);
  }
  for (const key of m.removed || []) {
    const was = (m.devices || []).find((x) => x.key === key);
    if (!was) toast("Device unplugged", key.replace(/^usb-/, "").slice(0, 60), { timeout: 3500 });
  }
});
document.addEventListener("studio:connected", () => {
  S.hw = null; S.check = null; S.checking = ""; updateHwBadge();
  setTimeout(async () => {
    await runBoardCheck();      // Home and the Robot page say what needs a fix
    await scanHardware({ initial: true });
  }, 1500);
});
document.addEventListener("studio:exit", () => { if (S.view === "hardware") renderHardware(); });

/** A device we haven't set up: microcontrollers are checked for micro-ROS, everything else gets a popup. */
async function smartNewDevice(d, initial) {
  const g = d.info?.group;
  if (g === "mcu" && !d.remembered?.microros && d.access !== false && !d.bootsel) {
    if (!S.check) await runBoardCheck();
    if (S.check?.agent && !jobsFor(d).length) {
      hwBusy.set(d.key, "checking"); renderHardware();
      const close = toast(`${titleOf(d)} plugged in`, "Checking whether it already runs micro-ROS…", { timeout: 0 });
      let has = false;
      try { has = (await post("/api/microros/probe", { dev: d.path })).microros; } catch (e) {}
      close(); hwBusy.delete(d.key);
      if (has) {
        await remember(d, { type: d.type, microros: { node: null, type: d.type, existing: true } });
        d.remembered = Object.assign(d.remembered || {}, { microros: { node: null, existing: true } });
        await startJob({ kind: "microros_agent", dev: d.path });
        toast(`${titleOf(d)} already runs micro-ROS`, "Its agent is started, so its topics are part of ROS now.", { type: "success",
          actions: [{ label: "Show nodes", run: () => { S.rosKind = "nodes"; syncRosSeg(); showView("ros"); loadRos("nodes"); } }] });
        renderHardware();
        return;
      }
      toast(`${titleOf(d)}: no micro-ROS on it yet`, `${d.chip} · ${shortPath(d.path)}. Install it to make this board a ROS node.`, {
        timeout: 20000, actions: [{ label: "Install micro-ROS", run: () => microRosWizard(d) }, { label: "Serial monitor", run: () => deviceAction(d, "monitor") }] });
      renderHardware();
      return;
    }
    toast(`${titleOf(d)} ${initial ? "found on the robot" : "plugged in"}`, `${d.chip} · ${shortPath(d.path)}. Install micro-ROS to make it a ROS node.`, {
      timeout: 20000, actions: [{ label: "Install micro-ROS", run: () => microRosWizard(d) }, { label: "Serial monitor", run: () => deviceAction(d, "monitor") }] });
    return;
  }
  if (initial && !["arduino"].includes(g)) return;   // on connect, only microcontrollers get a popup
  if (g === "arduino" && d.remembered?.bridge) return;
  toast(`${titleOf(d)} ${initial ? "found on the robot" : "plugged in"}`, `${d.chip || d.name || ""}${d.path ? " · " + shortPath(d.path) : ""}`, { timeout: 15000, actions: deviceQuickActions(d) });
}

/* ---------- sensors wired to micro-ROS boards (reported on /<node>/sensors) ---------- */
const mcuSensors = {};   // node -> { list, at }
let sensorPolling = false;
async function pollMcuSensors(force = false) {
  if (sensorPolling || !S.connected || !S.hw) return;
  sensorPolling = true;
  try {
    for (const d of S.hw.devices) {
      const node = d.remembered?.microros?.node;
      if (!node || !agentFor(d)) continue;
      const prev = mcuSensors[node];
      if (!force && prev && Date.now() - prev.at < (S.view === "hardware" ? 10000 : 30000)) continue;
      let r;
      try { r = await api("/api/microros/sensors?" + qs({ node })); } catch (e) { continue; }
      const before = new Set((prev?.list || []).map((x) => x.addr));
      mcuSensors[node] = { list: r.sensors, online: r.online, at: Date.now() };
      if (r.online && prev) {
        for (const x of r.sensors.filter((y) => !before.has(y.addr))) {
          toast(`Sensor found on “${node}”: ${x.names[0]}`, x.topic ? `It is read automatically: data on ${x.topic}.` : `At I2C address ${x.hex}. Add code for it in the firmware to read it.`, {
            type: "success", actions: [x.topic ? { label: "Watch it", run: () => startJob({ kind: "echo", topic: x.topic }) } : { label: "Edit firmware", run: () => deviceAction(d, "code") }] });
        }
      }
      if (S.view === "hardware") renderHardware();
    }
  } finally { sensorPolling = false; }
}
setInterval(() => pollMcuSensors(), 5000);

/** Start the micro-ROS agent by itself for boards we set up before. Returns true if it did. */
function autoStart(d) {
  const mr = d.remembered?.microros;
  if (!mr || d.remembered.auto_agent === false || !S.check?.agent || agentFor(d) || hwBusy.has(d.key)) return false;
  startJob({ kind: "microros_agent", dev: d.path }).then((j) => j && toast(`micro-ROS board “${mr.node}” connected`, "Started its agent: it's now part of ROS.", { type: "success",
    actions: [{ label: "Show its topics", run: () => showTopicsOf(mr.node) }] }));
  return true;
}
function titleOf(d) {
  if (d.kind === "serial" && d.guessed && (d.maybe || []).length > 1) return "USB device (" + d.maybe.map((t) => typeInfo(t)?.label || t).slice(0, 2).join(" or ") + "?)";
  return d.info?.label || d.name || "Device";
}
function deviceQuickActions(d) {
  const g = d.info?.group, acts = [];
  if (g === "mcu") acts.push(d.remembered?.microros ? { label: "Start agent", run: () => startAgent(d) } : { label: "Install micro-ROS", run: () => microRosWizard(d) });
  if (g === "arduino") acts.push({ label: "Set up serial bridge", run: () => bridgeWizard(d) });
  if (d.kind === "camera") acts.push({ label: "Start camera", run: () => startSensor(d, d.type) });
  if (d.kind === "joystick") acts.push({ label: "Drive with it", run: () => startSensor(d, "joystick") });
  if (d.type === "rplidar") acts.push({ label: "Start LiDAR", run: () => lidarStart(d) });
  if (d.type === "gps") acts.push({ label: "Start GPS", run: () => startSensor(d, "gps") });
  if (d.kind === "serial" && d.guessed && (d.maybe || []).length > 1) acts.push({ label: "What is it?", run: () => identify(d) });
  acts.push({ label: "Show", run: () => showView("hardware") });
  return acts.slice(0, 3);
}

/* =====================================================================
   Actions
   ===================================================================== */
async function remember(d, data) {
  try { await post("/api/hardware/remember", Object.assign({ key: d.key }, data)); } catch (e) { toastErr(e); }
}
async function stopJobsFor(d) {
  const js = jobsFor(d);
  for (const j of js) await stopJob(j.id);
  if (js.length) await sleep(2500);
}
async function startAgent(d) {
  if (!S.check) await runBoardCheck();
  if (!S.check?.agent) {
    toast("Installing the micro-ROS agent first", "One time only. Its progress is in the Output panel.");
    const j = await startJob({ kind: "microros_agent_install" });
    if (!j) return;
    const r = await waitForJob(j.id);
    if (r.code !== 0) return;
    S.check.agent = true;
  }
  await stopJobsFor(d);
  const j = await startJob({ kind: "microros_agent", dev: d.path });
  if (j && d.remembered?.microros) setTimeout(() => toast(`Agent running for “${d.remembered.microros.node}”`, "If topics don't appear within ~10 s, press the reset/EN button on the microcontroller.", {
    actions: [{ label: "Show its topics", run: () => showTopicsOf(d.remembered.microros.node) }] }), 1500);
}
async function showTopicsOf(node) {
  S.rosKind = "topics"; syncRosSeg(); showView("ros"); $("#rosFilter").value = node; await loadRos("topics"); renderRos();
}
function startSensor(d, kind, extra = {}) { return stopJobsFor(d).then(() => startJob(Object.assign({ kind, dev: d.path || d.dev, config: d.config }, extra))); }
async function lidarStart(d) {
  const model = d.remembered?.lidar_model;
  if (model) return startSensor(d, "lidar", { model });
  const v = await formModal({ title: "Which LiDAR is it?", icon: "radar", submitLabel: "Start", fields: [
    { key: "model", label: "Model (printed on the bottom)", type: "select", options: LIDAR_MODELS, value: "a1" }],
    onSubmit: async () => {} });
  if (!v) return;
  await remember(d, { type: "rplidar" });
  await post("/api/hardware/remember", { key: d.key, lidar_model: v.model }).catch(() => {});
  d.remembered = Object.assign(d.remembered || {}, { lidar_model: v.model });
  startSensor(d, "lidar", { model: v.model });
}
async function identify(d) {
  const opts = [...new Set([...(d.maybe || []), "esp32", "esp32s3", "rplidar", "arduino_nano_clone", "gps", "serial"])];
  const v = await formModal({ title: "What is plugged in here?", icon: "usb", submitLabel: "Save",
    subtitle: `${d.chip} on ${shortPath(d.path)}. This chip is used by several devices, so tell the app once and it remembers.`,
    fields: [{ key: "type", label: "Device", type: "select", options: opts.filter((t) => typeInfo(t)).map((t) => [t, typeInfo(t).label]), value: d.type }],
    onSubmit: async (vals) => { await remember(d, { type: vals.type }); } });
  if (v) { await scanHardware(); const nd = S.hw?.devices.find((x) => x.key === d.key); if (nd) toast("Saved", `This is now known as: ${nd.info.label}.`, { type: "success", actions: deviceQuickActions(nd) }); }
}
async function pickMicrocontroller() {
  if (!S.hw) await scanHardware();
  const mcus = (S.hw?.devices || []).filter((d) => d.kind === "serial");
  if (!mcus.length) return toast("No microcontroller found", "Plug it into one of the robot's USB ports with a data cable (some cables only charge). It shows up here by itself.", { type: "warn", actions: [{ label: "Open Hardware", run: () => showView("hardware") }] });
  if (mcus.length === 1) return microRosWizard(mcus[0]);
  quickPick({ placeholder: "Which device?", getItems: (q) => rankItems(mcus.map((d) => ({ label: `${titleOf(d)} — ${shortPath(d.path)}`, icon: "cpu", run: () => microRosWizard(d) })), q) });
}

/* ---------- micro-ROS wizard ---------- */
function uniqueNode(base) {
  const used = new Set((S.hw?.devices || []).map((x) => x.remembered?.microros?.node).filter(Boolean));
  let n = base, i = 2; while (used.has(n)) n = `${base}_${i++}`; return n;
}
async function microRosWizard(d) {
  if (!S.connected) return;
  if (!(S.info.ros_distros || []).length) return toast("Install ROS 2 first", "micro-ROS needs ROS 2 on the robot.", { type: "warn", actions: [{ label: "Install ROS 2", run: installRos }] });
  const guess = MCU_TYPES.includes(d.type) ? d.type : "esp32";
  const mr = d.remembered?.microros;
  const v = await formModal({
    title: `micro-ROS on this ${typeInfo(guess)?.label || "microcontroller"}`, icon: "cpu", submitLabel: mr ? "Rebuild & upload" : "Install micro-ROS", submitIcon: "download", wide: true,
    subtitle: `${d.chip} · ${shortPath(d.path)}`,
    fields: [
      { type: "html", html: `<p class="small" style="margin-top:0">micro-ROS turns the microcontroller into a real ROS 2 node: it can read sensors and drive motors, and the rest of your robot sees its topics like any other node. Everything below happens on the ODROID automatically.</p>
        <p class="small">Sensors: I2C sensors wired to the board are detected by the firmware itself and shown in the Hardware panel. An MPU6050/MPU9250 IMU is read automatically and published on <code>/&lt;name&gt;/imu</code>.</p>` },
      { key: "type", label: "Board", type: "select", options: MCU_TYPES.map((t) => [t, typeInfo(t).label + (typeInfo(t).level === "experimental" ? "  (experimental)" : "")]), value: mr?.type || guess,
        hint: d.guessed ? "Detected from the USB chip; change it if it's wrong." : "" },
      { key: "name", label: "Node name", value: mr?.node || uniqueNode((guess.startsWith("esp32") ? "esp32" : guess.replace(/\d+$/, "")) + "_node"), mono: true,
        hint: "Its topics: <code>/&lt;name&gt;/counter</code>, <code>/&lt;name&gt;/sensors</code>, <code>/&lt;name&gt;/imu</code> and <code>/&lt;name&gt;/led</code>." },
      { key: "auto", label: "Start the micro-ROS agent by itself whenever this board is plugged in", type: "checkbox", value: d.remembered?.auto_agent !== false },
      { key: "keep", label: "Keep my changes to the firmware code (don't overwrite main.cpp)", type: "checkbox", value: !!mr },
      { type: "html", html: `<div class="steps-mini"><b>What happens</b><ol>
        <li>Install PlatformIO, the firmware build tool <em>(once)</em></li>
        <li>Build the micro-ROS firmware <em>(first time 10–30 min on the N2, then seconds)</em></li>
        <li>Upload it through the USB cable</li>
        <li>${S.check?.agent ? "Start" : "Install <em>(once, 15–40 min)</em> and start"} the micro-ROS agent on the ODROID</li></ol>
        <div class="hint">You can keep working while it runs; progress is in the Output panel. If the robot asks for your password, a box pops up.</div></div>` },
    ],
    extra: (form) => { const n = $("[name=type]", form), note = document.createElement("div"); note.className = "hint"; n.parentElement.appendChild(note);
      const upd = () => { note.textContent = typeInfo(n.value)?.note || ""; }; n.onchange = upd; upd(); },
    onSubmit: async (vals) => { if (!/^[a-z][a-z0-9_]*$/.test(vals.name)) throw new Error("Node name: lowercase letters, digits and _ (start with a letter)."); },
  });
  if (!v) return;
  runMicroRos(d, v);
}
async function runMicroRos(d, v) {
  hwBusy.set(d.key, "flashing"); renderHardware();
  try {
    await stopJobsFor(d);
    await remember(d, { type: v.type, auto_agent: v.auto });
    const p = await post("/api/microros/project", { dev: d.path, type: v.type, name: v.name, microros: true, overwrite: !v.keep });
    toast("Installing micro-ROS", `Building firmware for “${v.name}”. Watch the Output panel.`, { timeout: 6000 });
    const j = await startJob({ kind: "mcu_flash", project: p.project, dev: d.path, type: v.type, microros: true });
    if (!j) return;
    const r = await waitForJob(j.id);
    if (r.code !== 0) return;
    await remember(d, { microros: { node: v.name, type: v.type, project: p.project, main: p.main, distro: p.distro } });
    d.remembered = Object.assign(d.remembered || {}, { microros: { node: v.name, type: v.type, project: p.project, main: p.main } });
    hwBusy.set(d.key, "agent");
    await startAgent(d);
    setTimeout(() => pollMcuSensors(true), 12000);
    setTimeout(() => toast(`“${v.name}” is a ROS node now`, `Try it: watch /${v.name}/counter, or send {data: true} to /${v.name}/led to switch its LED on.`, {
      type: "success", timeout: 0, actions: [{ label: "Show its topics", run: () => showTopicsOf(v.name) }, { label: "Edit firmware", run: () => openFile(p.main) }] }), 6000);
  } catch (e) { toastErr(e, "micro-ROS setup stopped"); }
  finally { hwBusy.delete(d.key); setTimeout(() => { scanHardware(); }, 4000); }
}
async function reflash(d) {
  const mr = d.remembered?.microros; if (!mr) return microRosWizard(d);
  hwBusy.set(d.key, "flashing"); renderHardware();
  try {
    await stopJobsFor(d);
    const j = await startJob({ kind: "mcu_flash", project: mr.project, dev: d.path, type: mr.type, microros: true });
    if (j && (await waitForJob(j.id)).code === 0) { hwBusy.set(d.key, "agent"); await startAgent(d); }
  } finally { hwBusy.delete(d.key); renderHardware(); }
}

/* ---------- serial bridge (boards too small for micro-ROS) ---------- */
async function bridgeWizard(d) {
  const t = d.info?.bridge ? d.type : "arduino_uno";
  const v = await formModal({
    title: "Connect this Arduino to ROS", icon: "cpu", submitLabel: "Set it up", wide: true, subtitle: `${d.chip} · ${shortPath(d.path)}`,
    fields: [
      { type: "html", html: `<p class="small" style="margin-top:0">An Arduino Uno/Nano/Mega has too little memory for micro-ROS. Instead it sends simple text lines over USB and a small ROS node on the ODROID turns them into topics. Out of the box it publishes analog pin A0 on <code>/arduino/A0</code> and switches the LED when you send <code>LED:1</code> to <code>/arduino/tx</code>.</p>` },
      { key: "type", label: "Board", type: "select", options: ["arduino_uno", "arduino_nano_clone", "arduino_mega"].map((x) => [x, typeInfo(x).label]), value: t },
      { key: "upload", label: "Upload the example sketch to the Arduino (replaces its program)", type: "checkbox", value: !d.remembered?.bridge },
    ],
    onSubmit: async () => {},
  });
  if (!v) return;
  hwBusy.set(d.key, "flashing"); renderHardware();
  try {
    await stopJobsFor(d);
    await remember(d, { type: v.type });
    if (v.upload) {
      const p = await post("/api/microros/project", { dev: d.path, type: v.type, name: "arduino_bridge", microros: false, overwrite: false });
      const j = await startJob({ kind: "mcu_flash", project: p.project, dev: d.path, type: v.type, microros: false });
      if (!j || (await waitForJob(j.id)).code !== 0) return;
    }
    let r;
    try { r = await post("/api/hardware/node", { template: "serial_bridge", name: "arduino", dev: d.path }); }
    catch (e) { if (!(e.data && e.data.exists)) throw e; r = { package: "board_devices", executable: "arduino" }; }
    await remember(d, { bridge: { node: "arduino" } });
    await loadPackages();
    toast("Serial bridge ready", "Building and starting it now. Values appear on /arduino/<name>.", { type: "success" });
    runSpec({ kind: "run", package: r.package, executable: r.executable, args: `--ros-args -p port:=${d.path}` });
  } catch (e) { toastErr(e, "Bridge setup stopped"); }
  finally { hwBusy.delete(d.key); renderHardware(); }
}
async function serialBridgeNode(d) {
  const v = await formModal({ title: "ROS node for this serial device", icon: "usb", submitLabel: "Create & run", fields: [
    { key: "name", label: "Node name", value: "serial_device", mono: true, hint: "Lines like <code>temp:21.5</code> become topics <code>/&lt;name&gt;/temp</code>." },
    { key: "baud", label: "Baud rate", type: "select", options: ["9600", "38400", "57600", "115200", "230400", "460800", "921600"], value: "115200" }],
    onSubmit: async (vals) => { if (!/^[a-z][a-z0-9_]*$/.test(vals.name)) throw new Error("Name: lowercase letters, digits and _."); } });
  if (!v) return;
  try {
    const r = await post("/api/hardware/node", { template: "serial_bridge", name: v.name, dev: d.path, overwrite: true });
    await loadPackages(); await openFile(r.file);
    runSpec({ kind: "run", package: r.package, executable: r.executable, args: `--ros-args -p port:=${d.path} -p baud:=${v.baud}` });
  } catch (e) { toastErr(e); }
}

/* ---------- I2C sensors ---------- */
async function i2cNode(bus, dev) {
  const tmpl = dev.template || "i2c";
  const base = { mpu6050: "imu", bmx280: "barometer", i2c: `i2c_0x${dev.addr.toString(16)}` }[tmpl];
  try {
    let r;
    try { r = await post("/api/hardware/node", { template: tmpl, name: base, bus: bus.bus, addr: dev.addr }); }
    catch (e) {
      if (!(e.data && e.data.exists)) throw e;
      r = { package: "board_devices", executable: base, file: e.data.file };
    }
    await loadPackages(); loadTree(); await openFile(r.file);
    toast(`Node “${base}” ready`, tmpl === "i2c" ? "A starter node: set the register to read from your sensor's datasheet." : "Building and starting it now.", { type: "success" });
    if (tmpl !== "i2c") runSpec({ kind: "run", package: r.package, executable: r.executable });
  } catch (e) { toastErr(e); }
}

/* =====================================================================
   Panel
   ===================================================================== */
function renderHardware() {
  const box = $("#hwView"); if (!box) return;
  if (!S.connected) { box.innerHTML = '<div class="empty-state">Not connected</div>'; return; }
  let html = "";
  // setup card
  const checks = S.check?.checks;
  if (!checks) html += `<div class="hw-card"><div class="row gap"><span class="spinner"></span><span class="muted">Checking the setup</span></div></div>`;
  else {
    const bad = checks.filter((c) => ["fail", "warn"].includes(c.status));
    const fixable = bad.filter((c) => c.fix);
    html += `<div class="hw-card setup ${bad.length ? "todo" : "ok"}"><div class="hw-head">${ic(bad.length ? "wrench" : "checkCircle", "ic", `color:${bad.length ? "var(--warn)" : "var(--good)"}`)}
      <b>${bad.length ? `Setup: ${bad.length} to fix` : "Setup: all good"}</b>
      ${fixable.length ? `<button class="btn sm primary" data-a="fixall">Fix ${fixable.length > 1 ? "all" : "it"}</button>` : ""}<button class="icon-btn sm" data-a="recheck" title="Check again">${icon("refresh")}</button></div>
      <div class="checks">${checks.filter((c) => c.status !== "ok" || bad.length < 4).map((c) => {
        const [ico, col] = statusIcon(c.status);
        return `<div class="check-row" title="${esc(c.why || "")}">${ic(ico, "ic", `color:${col}`)}<div><b>${esc(c.title)}</b><span>${esc(c.detail)}</span></div>${c.fix ? `<button class="btn sm" data-fix="${esc(c.fix)}">Fix</button>` : ""}</div>`;
      }).join("")}</div></div>`;
  }
  // devices
  const hw = S.hw;
  if (!hw) html += `<div class="hw-card"><div class="row gap"><span class="spinner"></span><span class="muted">Looking for devices on the robot</span></div></div>`;
  else {
    const groups = [["Microcontrollers", (d) => ["mcu", "arduino"].includes(d.info.group)], ["Sensors & devices", (d) => d.info.group === "sensor"],
                    ["Other USB-serial devices", (d) => ["serial", "other"].includes(d.info.group)]];
    let any = false;
    for (const [title, pred] of groups) {
      const ds = hw.devices.filter(pred);
      if (!ds.length) continue;
      any = true;
      html += `<div class="h-sub hw-sub">${esc(title)}</div>` + ds.map(deviceCard).join("");
    }
    if (!any) html += `<div class="hw-empty">${ic("usb", "ic", "width:28px;height:28px;color:var(--muted)")}<b>Nothing plugged in</b>Plug a microcontroller, camera, LiDAR or game controller into the robot's USB ports: it appears here by itself.</div>`;
    // I2C
    const buses = hw.i2c.filter((b) => !/hdmi|ddc|aux/i.test(b.name));
    if (buses.length) {
      html += `<div class="h-sub hw-sub">I2C sensors (pin header)</div>`;
      for (const b of buses) {
        html += `<div class="hw-card"><div class="hw-head">${ic("cpu")}<b>I2C bus ${b.bus}</b><span class="muted small">${esc(b.name)}</span></div>`;
        if (!b.access) html += `<div class="hw-note">No permission to use this bus. Fix “Access to USB devices and sensors” above.</div>`;
        else if (!b.scanned) html += `<div class="hw-note">Not scanned${(hw.info.arch || "").startsWith("x86") ? " (only scanned on boards like the ODROID)" : " (install i2c-tools: Fix “Hardware tools”)"}.</div>`;
        else if (!b.devices.length) html += `<div class="hw-note">No sensors answer on this bus. Check the wiring: SDA↔SDA, SCL↔SCL, 3.3V and GND.</div>`;
        else html += b.devices.map((x) => `<div class="i2c-dev"><code>${x.hex}</code><span>${esc(x.names.join(" / "))}</span><button class="btn sm" data-i2c="${b.bus}:${x.addr}">${x.template ? "Create node" : "Starter node"}</button></div>`).join("");
        html += `</div>`;
      }
    }
    if (hw.gpio.length && !/^(x86|i[3-6]86)/.test(hw.info.arch || "")) html += `<div class="h-sub hw-sub">GPIO</div><div class="hw-card"><div class="hw-note">${hw.gpio.map((g) => `<code>${esc(g.chip)}</code> ${esc(g.label)}`).join("<br>")}<br>Pin numbers for the ODROID-N2 header: see the Hardkernel wiki.</div></div>`;
    const others = hw.usb.filter((u) => !hw.devices.some((d) => d.vid === u.vid && d.pid === u.pid));
    if (others.length) html += `<details class="hw-more"><summary>Other USB devices (${others.length})</summary>${others.map((u) => `<div class="usb-row"><code>${u.vid}:${u.pid}</code> ${esc(u.manufacturer)} ${esc(u.product)}</div>`).join("")}</details>`;
  }
  box.innerHTML = html;
  // wire up
  $$("[data-a=fixall]", box).forEach((b) => b.onclick = () => fixChecks(S.check.checks.filter((c) => ["fail", "warn"].includes(c.status) && c.fix).map((c) => c.fix)));
  $$("[data-a=recheck]", box).forEach((b) => b.onclick = () => runBoardCheck({ force: true }));
  $$("[data-fix]", box).forEach((b) => b.onclick = () => b.dataset.fix === "install_ros" ? installRos() : fixChecks([b.dataset.fix]));
  $$("[data-i2c]", box).forEach((b) => b.onclick = () => {
    const [bus, addr] = b.dataset.i2c.split(":").map(Number);
    const bb = S.hw.i2c.find((x) => x.bus === bus); i2cNode(bb, bb.devices.find((x) => x.addr === addr));
  });
  $$("[data-dev]", box).forEach((el) => {
    const d = S.hw.devices.find((x) => x.key === el.dataset.dev); if (!d) return;
    $$("[data-do]", el).forEach((b) => b.onclick = () => deviceAction(d, b.dataset.do));
    $$("[data-topic]", el).forEach((b) => b.onclick = () => startJob({ kind: "echo", topic: b.dataset.topic }));
  });
}

function deviceCard(d) {
  const g = d.info.group, busy = hwBusy.get(d.key), agent = agentFor(d), running = jobsFor(d);
  const icn = TYPE_ICON[d.info.sensor] || TYPE_ICON[g] || "usb";
  const tags = [];
  if (d.info.level === "experimental") tags.push(`<span class="tag">experimental</span>`);
  if (d.remembered?.microros) tags.push(`<span class="tag py">micro-ROS${d.remembered.microros.node ? ": " + esc(d.remembered.microros.node) : " (its own firmware)"}</span>`);
  if (agent) tags.push(`<span class="tag odroid">agent running</span>`);
  else if (running.length) tags.push(`<span class="tag odroid">in use</span>`);
  if (busy) tags.push(`<span class="tag">${{ flashing: "uploading firmware…", checking: "checking for micro-ROS…" }[busy] || "starting…"}</span>`);
  if (d.access === false) tags.push(`<span class="tag" style="color:var(--bad)">no permission</span>`);
  const btns = [];
  const B = (act, label, primary, ico) => btns.push(`<button class="btn sm ${primary ? "primary" : ""}" data-do="${act}">${ico ? `<i>${icon(ico)}</i>` : ""}${esc(label)}</button>`);
  if (d.access === false) B("access", "Fix access", true, "wrench");
  if (g === "mcu") {
    if (d.remembered?.microros) {
      agent ? B("stopagent", "Stop agent", false, "stop") : B("agent", "Start agent", true, "play");
      if (d.remembered.microros.node) { B("reflash", "Upload again", false, "download"); B("code", "Firmware code", false, "fileCode"); }
      else B("microros", "Replace with app firmware", false, "download");
    } else B("microros", "Install micro-ROS", true, "download");
    B("monitor", "Serial monitor", false, "terminal");
  } else if (g === "arduino") { B("bridge", d.remembered?.bridge ? "Restart bridge" : "Set up serial bridge", true, "link"); B("monitor", "Serial monitor", false, "terminal"); }
  else if (d.kind === "camera") B("camera", d.type === "realsense" ? "Start RealSense" : "Start camera", true, "camera");
  else if (d.kind === "joystick") B("joystick", "Drive robot with it", true, "gamepad");
  else if (d.type === "rplidar") B("lidar", "Start LiDAR", true, "radar");
  else if (d.type === "gps") B("gps", "Start GPS", true, "wifi");
  else if (d.type === "hokuyo") B("hokuyo", "Start LiDAR", true, "radar");
  else if (d.kind === "serial") { B("bridgenode", "Make a ROS node for it", true, "link"); B("monitor", "Serial monitor", false, "terminal"); }
  if (running.length && !agent) B("stop", "Stop", false, "stop");
  if (d.kind === "serial") B("identify", "What is it?", false, "help");
  const sub = d.kind === "serial" ? `${esc(d.chip)} · <span class="mono">${esc(shortPath(d.path))}</span>` : esc(d.name || d.chip || d.path);
  const mr = d.remembered?.microros, sens = mr?.node && mcuSensors[mr.node];
  let sensHtml = "";
  if (mr?.node && agent) {
    if (!sens) sensHtml = `<div class="hw-note"><span class="spinner" style="width:10px;height:10px;vertical-align:-1px"></span> Looking for sensors connected to it…</div>`;
    else if (!sens.online) sensHtml = `<div class="hw-note">Waiting for “${esc(mr.node)}” to connect (press its reset button if this takes long).</div>`;
    else if (!sens.list.length) sensHtml = `<div class="hw-note">No I2C sensors connected to it. Wire them to its I2C pins (ESP32: SDA 21, SCL 22 · Pico: GP4/GP5): they're found automatically.</div>`;
    else sensHtml = `<div class="mcu-sensors"><div class="h-sub" style="margin:2px 0 4px">Sensors on this board</div>${sens.list.map((x) =>
      `<div class="i2c-dev"><code>${x.hex}</code><span>${esc(x.names[0])}</span>${x.topic ? `<button class="btn sm" data-topic="${esc(x.topic)}">Watch</button>` : `<span class="muted small">not read yet</span>`}</div>`).join("")}</div>`;
  }
  const note = d.bootsel ? "In BOOTSEL mode (the button was held while plugging in). Unplug and plug it in again normally." : (d.info.note || "");
  return `<div class="hw-card dev" data-dev="${esc(d.key)}"><div class="hw-head">${ic(icn)}<b>${esc(titleOf(d))}</b></div>
    <div class="hw-subline">${sub}</div>${tags.length ? `<div class="hw-tags">${tags.join("")}</div>` : ""}
    ${note ? `<div class="hw-note">${esc(note)}</div>` : ""}${sensHtml}<div class="hw-acts">${btns.join("")}</div></div>`;
}
function deviceAction(d, act) {
  ({
    access: () => fixChecks(["groups"]), microros: () => microRosWizard(d), agent: () => startAgent(d), reflash: () => reflash(d),
    stopagent: () => { const a = agentFor(d); if (a) stopJob(a.id); }, code: () => openFile(d.remembered.microros.main || d.remembered.microros.project + "/src/main.cpp"),
    monitor: () => startSensor(d, "serial_monitor").then(() => showPanel("output")), bridge: () => bridgeWizard(d), camera: () => startSensor(d, d.type),
    joystick: () => startSensor(d, "joystick"), lidar: () => lidarStart(d), gps: () => startSensor(d, "gps"), hokuyo: () => startSensor(d, "hokuyo"),
    bridgenode: () => serialBridgeNode(d), identify: () => identify(d), stop: () => stopJobsFor(d),
  })[act]?.();
}

$("#hwRefresh").onclick = async () => { await Promise.all([scanHardware(), runBoardCheck()]); };
$("#hwWatch").checked = store.get("hwWatch", true);
$("#hwWatch").onchange = (e) => store.set("hwWatch", e.target.checked);

/* plain-language help for firmware / device errors (used by the Problems panel) */
HINTS.unshift(
  { re: /Failed to connect to ESP32|Wrong boot mode detected|Timed out waiting for packet header/,
    title: "The ESP32 didn't enter upload mode",
    text: "Hold the BOOT button on the ESP32, start the upload again, and release BOOT when “Connecting…” appears. Some boards need a short press of EN/RST while BOOT is held." },
  { re: /could not open port|Device or resource busy|Resource temporarily unavailable/,
    title: "The USB port is busy",
    text: "Another program is using it (a micro-ROS agent, serial monitor or bridge). Stop it in the Output panel, then try again." },
  { re: /Permission denied: '\/dev\/|Permission denied.*tty/,
    title: "No permission to use the USB device",
    text: "Your user needs to be in the “dialout” group. Use Hardware, Setup, Fix, then reconnect.",
    action: () => ({ label: "Fix access", run: () => fixChecks(["groups"]) }) },
  { re: /Unknown board ID|UnknownBoard/,
    title: "Wrong board type",
    text: "PlatformIO doesn't know this board. Open the micro-ROS setup again and choose the right board." },
  { re: /No such file or directory: '\/dev\/|could not find port|Serial port .* not found|No device found on/,
    title: "The microcontroller disappeared",
    text: "It was unplugged or reset into another mode. Plug it in again (use a data cable, not a charge-only one) and retry." },
  { re: /micro_ros_platformio|micro-ROS library.*(fail|error)|colcon.*failed/i,
    title: "Building the micro-ROS library failed",
    text: "Usually a missing tool or not enough memory. Fix “Memory for building” and “Hardware tools” in the Hardware panel, then upload again." },
);
