/* ODROID ROS Studio - Settings and Help, and what Tools shows without a robot. */
"use strict";

/** One row of a page. end: html on the right. As a button it gets its click from the caller by data-a. */
const pageRow = (a, icon_, title, small, { end = ic("chev", "ic end"), off = false, button = true } = {}) => `<${button ? `button data-a="${a}" data-keep="row-${a}" ${off ? "disabled" : ""}` : "div"} class="li">${ic(icon_)}<span class="grow"><b>${esc(title)}</b><small>${esc(small)}</small></span>${end}</${button ? "button" : "div"}>`;
const pageSwitch = (a, on, label) => `<button class="sw" role="switch" aria-checked="${!!on}" aria-label="${esc(label)}" data-a="${a}" data-keep="sw-${a}"></button>`;
const pageSection = (title, rows) => `<section class="pgsec"><h2>${title}</h2><div class="card list">${rows}</div></section>`;

/* ---------- Settings ---------- */
/** Page, rail, card, line, words: fixed colours, because each picture shows its own look. */
const LOOK_PICS = { dark: ["#15171c", "#111318", "#1d2026", "#2a2e36", "#f1f3f6"], light: ["#f6f6f4", "#fbfbfa", "#ffffff", "#e6e6e1", "#1c1f24"] };
/** A small picture of the app in one look. */
function lookPic(look) {
  const [page, rail, card, line, words] = LOOK_PICS[look], r = (x, y, w, h, rx, fill, more = "") => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${rx}" fill="${fill}"${more}/>`, box = (x, y, w, h, rx) => r(x, y, w, h, rx, card, ` stroke="${line}"`);
  return `<svg class="lk" viewBox="0 0 220 104" aria-hidden="true">${r(0, 0, 220, 104, 0, page) + r(0, 0, 22, 104, 0, rail) + box(38, 16, 110, 34, 7) + box(156, 16, 48, 34, 7) + box(38, 60, 50, 34, 6) + box(96, 60, 50, 34, 6) + box(154, 60, 50, 34, 6)
    + r(48, 27, 52, 5, 2.5, words) + r(48, 37, 32, 4, 2, words, ' opacity=".5"') + [[45, 26, "#2f6fdb"], [103, 18, "#7650d8"], [161, 22, "#bb5718"]].map(([x, w, c]) => r(x, 67, 26, 6, 2, "#e2a63a") + r(x + 4, 75, w, 6, 2, c)).join("")}</svg>`;
}
const LOOKS = [["dark", "Dark", () => lookPic("dark")], ["light", "Light", () => lookPic("light")], ["auto", "Like the computer", () => `<div class="both">${lookPic("dark")}<div>${lookPic("light")}</div></div>`]];
/** Everything here works at once, so there is no Save. */
function renderSettings() {
  const page = $("#settingsPage"), look = S.ui.look || "dark", off = !S.connected;
  redraw(page, () => {
    page.innerHTML = `<div class="wrap narrow"><h1 data-keep="title" tabindex="-1">Settings</h1><section class="pgsec"><h2>Look</h2><div class="looks" role="radiogroup" aria-label="Look">${LOOKS.map(([k, t, pic]) => `<button role="radio" aria-checked="${k === look}" tabindex="${k === look ? 0 : -1}" data-look="${k}" data-keep="look-${k}">${pic()}<span>${t}${k === look ? ic("check") : ""}</span></button>`).join("")}</div></section>
      ${pageSection("When the app starts", pageRow("", "plug", "Connect to my robot", "The last one, if it needs no password", { button: false, end: pageSwitch("auto", S.ui.autoConnect !== false, "Connect to my robot") }))}
      ${pageSection("Blocks", pageRow("", "blocks", "Show all block groups", "Memory, math, remote control and more are always open", { button: false, end: pageSwitch("more", S.ui.moreBlocks, "Show all block groups") }))}
      ${pageSection("For experts", pageRow("ros", "gear", "ROS and code editor", off ? "Connect a robot first" : "Workspace, build, font size", { off }))}</div>`;
    const looks = $$("[data-look]", page), choose = (k) => { setLook(k); $(`[data-look=${k}]`, page).focus(); };
    looks.forEach((b, i) => { b.onclick = () => choose(b.dataset.look); b.onkeydown = (e) => { const by = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: 2, ArrowUp: 2 }[e.key]; if (by) { e.preventDefault(); choose(looks[(i + by) % 3].dataset.look); } }; });
    const flip = (a, fn) => { $(`[data-a=${a}]`, page).closest(".li").onclick = () => { fn(); renderSettings(); }; };      // the whole row is the switch
    flip("auto", () => saveUi({ autoConnect: S.ui.autoConnect === false })); flip("more", () => { saveUi({ moreBlocks: !S.ui.moreBlocks }); syncToolbox(true); });
    $("[data-a=ros]", page).onclick = openSettings;
  });
}

/* ---------- Help ---------- */
const practiceNow = async () => { await showScreen("program"); return setMode("practice", true); };
function renderHelp() {
  const page = $("#helpPage"), off = !S.connected, solved = MISSIONS.filter((m) => missionBest(m.id)).length, keys = [["Run", "F5"], ["Stop", "Shift F5"], ["Stop the real robot", "Space"], ["Search, or say it", "Ctrl K"], ["Undo, redo", "Ctrl Z, Ctrl Shift Z"], ["Rename the program", "F2"],
    ["Find a block", "/"], ["Copy and paste blocks", "Ctrl C, Ctrl V"], ["Remove the chosen block", "Delete"], ...(inWindow ? [["New program", "Ctrl N"], ["Open another", "Ctrl O"], ["Full screen", "F11"]] : [])];
  redraw(page, () => {
    page.innerHTML = `<div class="wrap narrow"><h1 data-keep="title" tabindex="-1">Help</h1>
      ${pageSection("Learn", pageRow("missions", "school", "Missions", `Eight small challenges on the screen. ${solved} of ${MISSIONS.length} solved`) + pageRow("practice", "screen", "Practice on the screen", "Try a program without a robot") + pageRow("ros", "terminal", "Learn ROS 2", off ? "Connect a robot first" : "Step by step, on your robot", { off }))}
      ${pageSection("Keys", keys.map(([what, k]) => `<div class="li key"><span class="grow">${what}</span><kbd>${k}</kbd></div>`).join("") + pageRow("keys", "keyb", "Keys for the tools", "Files, terminal, build"))}
      ${pageSection("About", pageRow("about", "info", `ODROID ROS Studio ${APP()}`, "What is new"))}</div>`;
    const on = { missions: missionsDialog, practice: practiceNow, ros: async () => { await showScreen("tools"); openGuide(); }, keys: showHelp, about: showAbout };
    for (const [a, fn] of Object.entries(on)) $(`[data-a=${a}]`, page).onclick = fn;
  });
}
const NEWS = [["plus", "Add a sensor", "About 200 sensors, many from DFRobot: the wires, the calibration and finished blocks. It is on the Robot page."], ["sparkle", "Show me", "Show the robot what it should notice. It finds the sensor and the limit by itself. It is under New program."], ["radar", "Detect", "New blocks for radar, laser scanner, motion sensor, compass and air. They need no wheels."], ["screen", "Windows", "The app runs on Linux, and now also on Windows 10 and 11."], ["home", "Home", "Your robot and all your programs. Run any of them with one tap."], ["search", "Search", "Ctrl K finds blocks, programs and everything the app can do. A whole sentence becomes blocks."], ["robot", "Robot", "What it has, its wheels, brakes and pins, all on one page."],
  ["screen", "Runs on", "Beside Run: choose your robot, or practice on the screen."], ["stop", "Stop", "One red button, always in the same place."], ["bulb", "Dark or light", "Choose the look under Settings."]];
const RELEASES = "https://github.com/ioannis-madimenos/odroid-ros-studio/releases";
/** "What is new" */
function showAbout() {
  return modal({ icon: "info", title: `ODROID ROS Studio ${APP()}`, subtitle: "What is new", body: `<div class="news">${NEWS.map(([i, t, d]) => `<div>${ic(i)}<span><b>${t}</b><small>${d}</small></span></div>`).join("")}</div><p class="small muted">All versions: <a href="${RELEASES}" target="_blank" rel="noopener">${RELEASES.slice(8)}</a></p>`, actions: [{ label: "Close", value: null, primary: true }] });
}

/* ---------- Tools ---------- */
/** Tools is on the screen: terminals get their size, closed ones open again. */
function toolsShown() { drawTools(); setTimeout(() => { fitAll(); if (S.connected) terms.forEach((t) => t.closed && t.reconnect()); }, 30); }
/** Without a robot there is nothing to work on. After a lost connection the open files stay. */
function drawTools() {
  const off = !S.connected && (!S.board || !ideInit), box = $("#toolsOff"), b = myRobot(); box.hidden = !off; $("#workbench").hidden = off;
  $$("#topbar button").forEach((x) => { x.disabled = off; }); if (!off) return; $("#banner").hidden = true;
  const state = b ? linkOf(b) : "off";
  redraw(box, () => {
    box.innerHTML = `${faceOf(b)}<h1 data-keep="title" tabindex="-1">Tools work on the robot</h1><p>Files, terminal and ROS live on the robot itself.</p>`;
    if (state === "ask") return box.append(askPassword(b));
    const x = html("btn primary", state === "busy" ? spin("Connecting") : `${ic("plug")}Connect${b ? " " + esc(robotLabel(b)) : ""}`, "button"); x.disabled = state === "busy"; x.dataset.keep = "connect"; x.onclick = () => (b ? connectRobot(b.id) : askConnect()); box.append(x);
    if (state === "failed") box.append(html("fld-err", esc(S.link.text), "p"));
  });
}
