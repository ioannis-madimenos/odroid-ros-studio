/* ODROID ROS Studio - beginner layer: guided tour, example projects, ROS in plain words,
   explanations for common errors. Uses helpers and state from app.js. */
"use strict";

/* =====================================================================
   Error explanations (plain language)
   ===================================================================== */
const HINTS = [
  { re: /(ros2|colcon): command not found|setup\.bash: No such file or directory/,
    title: "ROS 2 is not set up on the robot",
    text: "The robot could not find ROS 2. Either it is not installed yet, or Settings points to the wrong ROS setup file.",
    action: () => ({ label: "Install ROS 2", run: installRos }) },
  { re: /Package '([^']+)' not found/,
    title: "ROS can't find the package “$1”",
    text: "Usually it just hasn't been built yet. Build the workspace, then try again. Also check the spelling of the package name.",
    action: () => ({ label: "Build now", run: buildAll }) },
  { re: /No executable found|executable '([^']*)' not found/i,
    title: "That program doesn't exist in the package",
    text: "For Python packages every node must be listed under console_scripts in setup.py (New node does this for you), and the package must be built afterwards.",
    action: () => ({ label: "Build now", run: buildAll }) },
  { re: /launch file '([^']+)' was not found|file '([^']+)' was not found in the share directory/,
    title: "The launch file isn't installed",
    text: "Build the package so the launch file is copied into install/. For Python packages, setup.py must install the launch folder (New launch file sets this up).",
    action: () => ({ label: "Build now", run: buildAll }) },
  { re: /ModuleNotFoundError: No module named '([^']+)'/,
    title: "Python can't find the module “$1”",
    text: "If it is a ROS package (like rclpy, std_msgs, geometry_msgs) add it to package.xml and run “Install dependencies”. If it is a normal Python library, install it on the robot (for example in the Terminal: sudo apt install python3-<name>).",
    action: () => ({ label: "Install dependencies", run: () => startJob({ kind: "rosdep" }) }) },
  { re: /(IndentationError|SyntaxError|TabError): ?(.*)/,
    title: "There is a typo in the Python code",
    text: "Python stopped at the line shown in Problems. Look for a missing bracket, quote or colon. Python is picky about indentation: use 4 spaces per level and don't mix tabs and spaces." },
  { re: /NameError: name '([^']+)' is not defined/,
    title: "“$1” is used before it exists",
    text: "Check the spelling, and that you imported it or created it earlier in the code (inside a class, use self.$1)." },
  { re: /AttributeError: '([^']+)' object has no attribute '([^']+)'/,
    title: "“$2” doesn't exist on this $1",
    text: "Often a spelling mistake, or a field of a message that is named differently. In the ROS panel, “Send a message…” shows all fields of a message type." },
  { re: /Killed signal terminated program|internal compiler error: Killed|virtual memory exhausted|Cannot allocate memory/,
    title: "The robot ran out of memory while building",
    text: "Compiling C++ uses a lot of RAM. Set “Build workers” to 1 in Settings and build again.",
    action: () => ({ label: "Open settings", run: openSettings }) },
  { re: /Could not find a package configuration file provided by "([^"]+)"|Could NOT find ([\w-]+)/,
    title: "A needed package (“$1”) is missing",
    text: "Your package depends on something that isn't installed on the robot. “Install dependencies” installs everything listed in your package.xml files.",
    action: () => ({ label: "Install dependencies", run: () => startJob({ kind: "rosdep" }) }) },
  { re: /No space left on device/,
    title: "The robot's disk is full",
    text: "Free some space: Clean workspace removes build files, or delete large files in the Terminal." },
  { re: /Unable to locate package ros-/,
    title: "This ROS package isn't available for your robot",
    text: "Check that the package name matches your ROS 2 version (shown in the status bar), and that the ROS apt source is set up (Install ROS 2 does that)." },
  { re: /Sorry, try again|sudo: \d+ incorrect password attempts?/,
    title: "Wrong password",
    text: "The robot rejected the password. Use the password of your user on the robot, then run the task again." },
  { re: /is not in the sudoers file|user .* is not allowed to execute/,
    title: "Your user isn't allowed to use sudo",
    text: "This task needs administrator rights. Log in on the robot as an admin user, or ask whoever set up the robot to add your user to the sudo group." },
  { re: /Permission denied/,
    title: "Permission denied",
    text: "The robot refused access to a file or device. For your own scripts, right-click the file → Make executable. For hardware (serial ports, GPIO) your user may need to be in the right group, e.g. sudo usermod -aG dialout $USER (then reconnect)." },
  { re: /Temporary failure in name resolution|Could not resolve host|Network is unreachable/,
    title: "The robot has no internet",
    text: "Downloading failed. Check that the robot's network cable/Wi-Fi has internet access, then try again." },
  { re: /Could not get lock|Unable to acquire the dpkg frontend lock/,
    title: "Another installation is running on the robot",
    text: "The robot is already installing updates. Wait a few minutes and try again." },
];
function findHints(text, job) {
  if (!text) return [];
  const out = [];
  for (const h of HINTS) {
    const m = text.match(h.re);
    if (!m) continue;
    const fill = (s) => s.replace(/\$(\d)/g, (_, i) => m[+i] || m[1] || "");
    out.push({ title: fill(h.title), text: fill(h.text), action: h.action ? h.action() : null, job: job && job.id });
    if (out.length >= 2) break;
  }
  return out;
}

/* =====================================================================
   Example projects
   ===================================================================== */
let examplesCache = null;
async function getExamples() { if (!examplesCache) examplesCache = await api("/api/examples"); return examplesCache; }
const pkgByName = (n) => (S.packages?.packages || []).find((p) => p.name === n);

async function createExample(id, { open = true } = {}) {
  if (!S.connected) return;
  try {
    const r = await post("/api/ws/example", { id });
    S.pkgOpen.add(r.package); store.set("pkgOpen", [...S.pkgOpen]);
    await loadPackages(); loadTree(); S.fileIndex = null;
    if (open) { await openFile(r.open); showView("packages"); }
    toast(`Created ${r.package}`, "Next step: build it, so ROS can run it.", { type: "success", actions: [{ label: `Build ${r.package}`, run: () => buildPackages([r.package]) }] });
    return r;
  } catch (e) {
    if (e.data && e.data.exists) { toast("Already there", "This example is already in your workspace.", { type: "warn" }); await loadPackages(); return null; }
    toastErr(e, "Could not create the example");
  }
}

/* =====================================================================
   Install ROS 2 / new launch file
   ===================================================================== */
async function installRos() {
  if (!S.connected || installBusy()) return;
  const have = (S.info.ros_distros || []).length;
  const ok = await modal({
    icon: "download", title: "Install ROS 2 on the robot?",
    body: `<p>${have ? `ROS 2 <b>${esc(S.info.ros_distros.join(", "))}</b> is already installed. Running this again is safe: it only adds what's missing.` :
      "This installs ROS 2 with the official packages from ros.org, picking the right version for the robot's Ubuntu."}</p>
      <p>It needs <b>internet on the robot</b>, downloads about 300 MB and takes <b>10–30 minutes</b> on an ODROID N2. When the robot asks for a password, a window pops up here: type the password of your user on the robot.</p>
      <p class="muted small">Works on Ubuntu 22.04 (Humble), 24.04 (Jazzy) and 26.04 (Lyrical).</p>`,
    actions: [{ label: "Cancel", value: false }, { label: "Install", icon: "download", primary: true, value: true }],
  });
  if (ok) { await startJob({ kind: "install_ros" }); showPanel("output"); }
}

async function newLaunch(pkg) {
  if (!S.connected) return;
  if (!S.packages) await loadPackages();
  const pk = S.packages?.packages || [];
  if (!pk.length) return toast("Create a package first", "", { actions: [{ label: "New package", run: newPackage }] });
  pkg = pkg || currentPackage() || pk[0];
  await formModal({
    title: "New launch file", icon: "rocket", submitLabel: "Create", wide: true,
    subtitle: "A launch file starts several nodes with one click.",
    fields: [
      { key: "package", label: "Package", type: "select", options: pk.map((p) => p.name), value: pkg.name },
      { key: "name", label: "Name", value: "start_all", hint: "Becomes <code>&lt;name&gt;.launch.py</code> in the package's launch folder." },
      { type: "html", html: '<div class="fld"><span>Nodes to start</span><div id="lnNodes"></div></div>' },
    ],
    extra: (form) => {
      const sel = $("[name=package]", form);
      const draw = () => {
        const p = pk.find((x) => x.name === sel.value), box = $("#lnNodes", form);
        box.innerHTML = p.executables.length
          ? p.executables.map((e) => `<label class="check"><input type="checkbox" value="${esc(e)}" checked><span>${esc(e)}</span></label>`).join("")
          : `<div class="hint">The app doesn't know this package's nodes yet: build it first (or add a node with New node).</div>`;
      };
      sel.onchange = draw; draw();
    },
    onSubmit: async (v, ctl, form) => {
      if (!/^[a-z][a-z0-9_]*$/.test(v.name)) throw new Error("Name: lowercase letters, digits and _.");
      const nodes = $$("#lnNodes input:checked", form).map((i) => i.value);
      if (!nodes.length) throw new Error("Choose at least one node (build the package first if the list is empty).");
      const p = pk.find((x) => x.name === v.package);
      const r = await post("/api/ws/new_launch", { package: p.name, path: p.path, name: v.name, nodes });
      S.changedPkgs.add(p.name);
      await openFile(r.file); loadTree(); S.fileIndex = null;
      toast("Launch file created", (r.notes || []).join("\n") || "Build the package, then start it with ▶ in the Packages panel.", { type: "success", actions: [{ label: `Build ${p.name}`, run: () => buildPackages([p.name]) }] });
    },
  });
}

/* =====================================================================
   Guided tour
   ===================================================================== */
const tourKey = () => "tour:" + (S.board?.id || "");
const tourFlags = () => store.get(tourKey(), {});
function setTourFlag(k) { const f = tourFlags(); if (f[k]) return; f[k] = Date.now(); store.set(tourKey(), f); if (S.guideOpen) renderGuide(); }

onEvent("start", (m) => {
  const t = m.job.title;
  if (t === "hello_ros › talker") setTourFlag("talker");
  if (t === "hello_ros › listener") setTourFlag("listener");
  if (t === "hello_ros › hello.launch.py") setTourFlag("launch");
  if (m.job.kind === "echo" && /\/chatter$/.test(t)) setTourFlag("graph");
  if (S.guideOpen) setTimeout(renderGuide, 50);
});
document.addEventListener("studio:saved", (e) => { if (/\/hello_ros\/hello_ros\/talker\.py$/.test(e.detail)) setTourFlag("edit"); });
document.addEventListener("studio:exit", () => { if (S.guideOpen) renderGuide(); });
document.addEventListener("studio:packages", () => {
  if (S.guideOpen) renderGuide();
  const seenKey = "guideSeen:" + (S.board?.id || "");
  if (!store.get(seenKey, false) && S.packages && !S.packages.packages.length) openGuide();
});

function runningJob(title) { return [...S.jobs.values()].find((j) => j.status === "running" && j.title === title); }
async function watchChatter() {
  S.rosKind = "topics"; syncRosSeg(); showView("ros");
  await loadRos("topics");
  const t = (S.ros.topics || []).find((x) => x.name === "/chatter");
  if (t) { S.rosSel = Object.assign({ kind: "topics" }, t); renderRos(); }
  else toast("/chatter isn't there yet", "Start the talker first (step 4), then try again.", { type: "warn" });
}
async function openTalkerLine() {
  const p = pkgByName("hello_ros"); if (!p) return;
  const path = `${p.path}/hello_ros/talker.py`;
  await openFile(path);
  const f = S.files.get(path); if (!f) return;
  const lines = f.model.getValue().split("\n");
  const i = lines.findIndex((l) => l.includes("msg.data ="));
  if (i >= 0) {
    const col = lines[i].indexOf("'") + 2;
    const end = lines[i].indexOf("'", col);
    editor.setSelection({ startLineNumber: i + 1, startColumn: col, endLineNumber: i + 1, endColumn: end > 0 ? end + 1 : col });
    editor.revealLineInCenter(i + 1); editor.focus();
  }
}
async function restartTalker() {
  const r = runningJob("hello_ros › talker");
  if (r) { await stopJob(r.id); await sleep(1500); }
  runSpec({ kind: "run", package: "hello_ros", executable: "talker" });
}
async function stopAllAndLaunch() {
  if ([...S.jobs.values()].some((j) => j.status === "running")) { await stopAll(); await sleep(2000); }
  runSpec({ kind: "launch", package: "hello_ros", file: "hello.launch.py" });
}

function tourSteps() {
  const f = tourFlags(), distros = S.info.ros_distros || [], hp = pkgByName("hello_ros");
  const btn = (label, run, primary = true, iconName) => ({ label, run, primary, icon: iconName });
  return [
    { title: "ROS 2 is installed on the robot", done: distros.length > 0,
      body: distros.length ? `<p>Found ROS 2 <b>${esc(distros.join(", "))}</b> on the robot. ROS 2 is the software that lets robot programs work together.</p>`
        : `<p>ROS 2 is the software that lets robot programs talk to each other. It isn't installed on this robot yet.</p>
           <p class="more">Click <b>Install ROS 2</b>. It needs internet on the robot and takes 10–30 minutes. If the robot asks for a password, type the password of your user on the robot.</p>`,
      actions: distros.length ? [] : [btn("Install ROS 2", installRos, true, "download")] },
    { title: "Create your first project", done: !!hp,
      body: `<p>In ROS, code lives in <b>packages</b>: a folder with your programs plus a file that describes them. Packages are kept on the robot in <code>${esc((S.board?.ws || "~/ros2_ws") + "/src")}</code>.</p>
             <p class="more">Click the button to create <b>hello_ros</b>, a ready-made package with two small programs. You'll see it in the <b>Packages</b> panel on the left.</p>`,
      actions: [btn("Create hello_ros", async () => { await createExample("hello_ros", { open: false }); showView("packages"); }, true, "package")] },
    { title: "Build it", done: !!(hp && hp.built),
      body: `<p>Before ROS can run your code, the package is <b>built</b>: installed into the workspace so ROS can find it. You do this after creating a package or adding a program. When you change code, the app rebuilds automatically before running.</p>
             <p class="more">Click <b>Build</b> and watch the <b>Output</b> panel at the bottom. A green “✔ Build finished” means it worked.</p>`,
      actions: [btn("Build hello_ros", () => buildPackages(["hello_ros"]), true, "hammer")] },
    { title: "Start the talker", done: !!f.talker,
      body: `<p>A running ROS program is called a <b>node</b>. The <b>talker</b> node sends a message twice a second on a <b>topic</b> called <code>/chatter</code>. Think of a topic as a radio channel with a name.</p>
             <p class="more">Its messages appear in the Output panel. Leave it running for the next step.</p>`,
      actions: [btn("▶ Run the talker", () => runSpec({ kind: "run", package: "hello_ros", executable: "talker" }), true)] },
    { title: "Start the listener (keep the talker running)", done: !!f.listener,
      body: `<p>The <b>listener</b> listens to <code>/chatter</code> and prints every message it receives. They are two separate programs, connected only by the topic name. That's how robot parts work together in ROS: the camera node, the motor node and the brain node just share topics.</p>
             <p class="more">In the Output panel, click each program in the list on the left to switch between their messages.</p>`,
      actions: [btn("▶ Run the listener", () => runSpec({ kind: "run", package: "hello_ros", executable: "listener" }), true)] },
    { title: "Look inside with the ROS panel", done: !!f.graph,
      body: `<p>The <b>ROS panel</b> shows what's running right now: <b>nodes</b> (programs), <b>topics</b> (channels) and <b>services</b>. You'll find <code>/chatter</code> under Topics.</p>
             <p class="more">Select it and click <b>Watch messages</b> to see the raw messages. When a robot misbehaves, this is the first place to look.</p>`,
      actions: [btn("Open the ROS panel", watchChatter, true, "graph")] },
    { title: "Change the code", done: !!f.edit,
      body: `<p>Open <code>talker.py</code>. The text in quotes on the highlighted line is what the talker sends. Type your own words, then save with <kbd>Ctrl S</kbd>.</p>
             <p class="more">Then restart the talker: the listener prints your new text. Every line in the file has a comment explaining what it does.</p>`,
      actions: [btn("Open talker.py", openTalkerLine, true, "edit"), btn("Restart the talker", restartTalker, false, "refresh")] },
    { title: "Start everything with one click", done: !!f.launch,
      body: `<p>Starting programs one by one gets tedious. A <b>launch file</b> starts several nodes at once, with their settings. hello_ros has one: <code>hello.launch.py</code>.</p>
             <p class="more">The button stops what's running, then launches both programs together.</p>`,
      actions: [btn("Stop all and launch", stopAllAndLaunch, true, "rocket")] },
    { title: "What next?", done: false, last: true,
      body: `<p>You've used the main ideas of ROS 2. Next, try the example projects below: read a sensor, drive a robot, use a service. Or write your own: <b>Packages → New node</b> gives you a template with every line explained.</p>`,
      actions: [btn("See example projects", () => scrollGuide("examples"), true, "school"), btn("New node", () => newNode(), false, "sparkle")] },
  ];
}

const CONCEPTS = [
  ["folder", "Workspace", "The folder on the robot that holds your ROS code (~/ros2_ws). Your packages go in src/. The build creates build/, install/ and log/: never edit those.", "Files panel"],
  ["package", "Package", "A folder of related programs, plus package.xml (its name and what it needs) and setup.py or CMakeLists.txt (how to build it).", "Packages panel"],
  ["node", "Node", "One running program. A robot usually runs many: one reads a sensor, one drives the motors, one decides what to do.", "▶ in Packages · running ones in the ROS panel"],
  ["topic", "Topic", "A named channel for a stream of messages, like /cmd_vel (speed commands) or /scan (laser data). Any number of nodes can send and listen.", "ROS panel → Topics"],
  ["list", "Message", "The data sent on a topic. Its type says what's inside: std_msgs/msg/String holds text, geometry_msgs/msg/Twist holds speeds.", "“Send a message…” shows all fields"],
  ["send", "Publisher / subscriber", "A publisher sends messages to a topic, a subscriber receives them. They don't need to know each other: only the topic name and type must match.", "New node → Publisher / Subscriber"],
  ["service", "Service", "A request with an answer, like asking “turn the LED on” and getting “done”. Topics are for streams, services for one-off actions.", "ROS panel → Services"],
  ["params", "Parameter", "A setting of a node you can change without editing code, like a speed limit. Use the ⚙ button next to ▶, or set it in a launch file.", "⚙ next to ▶ in Packages"],
  ["rocket", "Launch file", "A small file that starts several nodes at once, with their parameters.", "Package menu → New launch file"],
  ["hammer", "Build", "Turns your packages into programs ROS can run (colcon build). Needed after creating a package or adding a node. The app rebuilds changed packages before running them.", "Build button · Ctrl B"],
  ["wifi", "ROS_DOMAIN_ID", "Nodes on the same network find each other automatically. If several robots share a network, give each a different number so they don't mix.", "Settings"],
];
const FAQ = [
  ["I pressed ▶ and it stops right away", "Look at the Problems tab at the bottom: it explains common errors in plain words. Most often the package isn't built yet or there is a typo in the code."],
  ["Where are my files?", "On the robot, in the workspace folder (see Files). This computer only shows them. To copy a file to this computer, right-click it → Download. To add files, drag them onto the Files panel."],
  ["How do I make my robot move?", "Your robot's motor driver node must listen to the topic /cmd_vel. Try the “Drive in a square” example: it sends speed commands and includes a monitor so you can test without a robot."],
  ["Python or C++?", "Start with Python: easier to read and no compiling. Use C++ later for code that must be very fast."],
  ["Can I break something?", "Your code runs as your normal user. Stop everything with ■ Stop (Shift F5). “Clean workspace” only deletes build results, never your code."],
  ["How do I use the terminal?", "The Terminal tab at the bottom is a shell on the robot with ROS already loaded. Try: ros2 topic list  or  ros2 node list."],
];

function scrollGuide(id) { document.getElementById("g-" + id)?.scrollIntoView({ behavior: "smooth", block: "start" }); }
function openGuide(section) {
  if (!S.connected) return;
  S.guideOpen = true;
  if (S.board) store.set("guideSeen:" + S.board.id, true);
  activate(GUIDE);
  if (section) setTimeout(() => scrollGuide(section), 80);
}

let guideBusy = false;
async function renderGuide() {
  const box = $("#guide");
  if (!box || box.hidden || guideBusy) return;
  guideBusy = true;
  try {
    const examples = await getExamples().catch(() => []);
    const steps = tourSteps(), done = steps.filter((s) => s.done).length, total = steps.length - 1;
    const current = steps.findIndex((s) => !s.done);
    const scroll = box.scrollTop;
    box.innerHTML = `<div class="welcome-in">
      <div class="g-hero"><div class="gi">${icon("school")}</div><div><h2>Learn ROS 2 on your ODROID</h2><p>No ROS knowledge needed. Follow the steps: the buttons do the work, and each step explains what just happened.</p></div></div>
      <div class="g-nav"><button data-go="tour">1 · Guided tour</button><button data-go="examples">2 · Example projects</button><button data-go="concepts">3 · ROS in plain words</button><button data-go="faq">4 · Questions</button></div>
      <section class="g-section" id="g-tour"><h3>Your first ROS programs</h3><p class="lead">About 10 minutes. Steps tick themselves off as you go.</p>
        <div class="g-progress"><div class="progress"><div style="width:${Math.round((100 * Math.min(done, total)) / total)}%"></div></div><span>${Math.min(done, total)} of ${total} done</span></div>
        <div id="gSteps"></div></section>
      <section class="g-section" id="g-examples"><h3>Example projects</h3><p class="lead">Complete, working packages to learn from and change. Every line of code is explained.</p><div class="ex-grid" id="gEx"></div></section>
      <section class="g-section" id="g-concepts"><h3>ROS in plain words</h3><p class="lead">The handful of ideas you need.</p>
        <div class="concepts">${CONCEPTS.map(([ico, t, d, w]) => `<div class="concept"><b>${ic(ico)}${esc(t)}</b><p>${esc(d)}</p><div class="where">In the app: ${esc(w)}</div></div>`).join("")}</div></section>
      <section class="g-section faq" id="g-faq"><h3>Questions</h3>${FAQ.map(([q, a]) => `<details><summary>${esc(q)}</summary><div>${esc(a)}</div></details>`).join("")}</section>
    </div>`;
    $$("[data-go]", box).forEach((b) => b.onclick = () => scrollGuide(b.dataset.go));
    const sbox = $("#gSteps", box);
    steps.forEach((st, i) => {
      const d = document.createElement("div");
      d.className = "step" + (st.done ? " done" : "") + (i === current ? " current" : "");
      d.innerHTML = `<div class="num">${st.done ? icon("check") : st.last ? "★" : i + 1}</div><div><h4></h4><div class="body">${st.body}</div><div class="acts"></div></div>`;
      $("h4", d).textContent = st.title;
      const acts = $(".acts", d);
      st.actions.forEach((a) => {
        const b = document.createElement("button");
        b.className = "btn sm" + (a.primary && (i === current || (st.last && current < 0)) ? " primary" : "");
        b.innerHTML = (a.icon ? `<i>${icon(a.icon)}</i>` : "") + esc(a.label);
        b.onclick = async () => { b.disabled = true; try { await a.run(); } catch (e) { toastErr(e); } finally { b.disabled = false; } };
        acts.appendChild(b);
      });
      if (!st.actions.length) acts.remove();
      sbox.appendChild(d);
    });
    const ebox = $("#gEx", box);
    for (const ex of examples) {
      const p = pkgByName(ex.id);
      const c = document.createElement("div"); c.className = "ex-card";
      c.innerHTML = `<b></b><p></p><div class="tags">${ex.learn.map((l) => `<span class="tag">${esc(l)}</span>`).join("")}</div><div class="acts"></div>`;
      $("b", c).textContent = ex.title; $("p", c).textContent = ex.summary;
      const acts = $(".acts", c);
      const add = (label, run, primary, ico) => { const b = document.createElement("button"); b.className = "btn sm" + (primary ? " primary" : ""); b.innerHTML = (ico ? `<i>${icon(ico)}</i>` : "") + esc(label); b.onclick = run; acts.appendChild(b); };
      if (!p) add("Create", () => createExample(ex.id), false, "plus");
      else {
        if (ex.launch[0]) add(p.built ? "▶ Launch" : "Build & launch", () => runSpec({ kind: "launch", package: ex.id, file: ex.launch[0] }), false);
        add("Open code", async () => { await openFile(`${p.path}/${ex.id}/${ex.open}.py`); S.pkgOpen.add(ex.id); showView("packages"); }, false, "fileCode");
      }
      ebox.appendChild(c);
    }
    box.scrollTop = scroll;
  } finally { guideBusy = false; }
}
