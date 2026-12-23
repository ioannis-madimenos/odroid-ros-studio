/* ODROID Studio - program files: earlier versions, the bin, and programs as files to share.
   The upper half is pure and also runs in Node. */
"use strict";

const SHARE_KIND = "odroid-studio-program", SHARE_FORMAT = 1, SHARE_MAX = 2 * 1024 * 1024;

/** A name the app can save under: no slashes, no dot in front, with room for " 2" behind it. */
const fileSafeName = (n) => [...String(n ?? "").replace(/[/\\\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/g, " ").replace(/\s+/g, " ").replace(/^[\s.]+/, "")].slice(0, 50).join("").trim() || "Program";

/** The text of a <name>.robot file. */
function toExchange(name, data, app) {
  return JSON.stringify({ kind: SHARE_KIND, format: SHARE_FORMAT, app: String(app || ""), name: String(name), words: shareTools().toWords(data), data }, null, 1);
}
/** Reads such a file: {name, data, unknown: [blocks this version doesn't have]}. Throws an Error with a sentence for the user.
    Only the blocks and the notes about them are taken; Python in the file is never used. */
function fromExchange(text) {
  let d = null; const bad = "This is not a program from ODROID Studio, or the file is damaged.";
  try { d = JSON.parse(String(text).replace(/^\ufeff/, "")); } catch (e) { throw new Error(bad); }
  if (!d || typeof d !== "object" || d.kind !== SHARE_KIND) throw new Error(bad);
  if (!Number.isInteger(d.format) || d.format < 1) throw new Error(bad);
  if (d.format > SHARE_FORMAT) throw new Error("This file was made with a newer version of the app. Update this one to open it.");
  const given = d.data; if (!given || typeof given !== "object" || !Array.isArray(given.blocks?.blocks)) throw new Error(bad);
  const studio = cleanStudio(given.studio); let r = null;
  try { r = shareTools().splitKnown({ blocks: { languageVersion: 0, blocks: given.blocks.blocks }, ...(studio ? { studio } : {}) }); JSON.stringify(r.program); shareTools().toWords(r.program); }
  catch (e) { throw new Error(e instanceof RangeError ? "This program is too deeply nested to open." : bad); }
  if (r.unknown.length && !r.program.blocks.blocks.length) throw new Error("This version of the app knows none of the blocks in this file. Update the app to open it.");
  return { name: fileSafeName(d.name), data: r.program, unknown: r.unknown };
}
/** The app's own notes in a program file (practice room, pretend values, ...). What does not look right is left out. */
function cleanStudio(s) {
  const isObj = (x) => !!x && typeof x === "object" && !Array.isArray(x), nums = (a, n) => Array.isArray(a) && a.length === n && a.every((x) => typeof x === "number" && Math.abs(x) < 1e5); if (!isObj(s)) return null;
  const values = (o) => isObj(o) && Object.keys(o).length <= 60 && Object.values(o).every((v) => ["number", "boolean"].includes(typeof v) || (typeof v === "string" && v.length < 200));
  const room = (w) => isObj(w) && [w.w, w.h].every((x) => typeof x === "number" && x >= 100 && x <= 1000) && nums(w.start, 3) && Array.isArray(w.boxes) && w.boxes.length <= 80 && w.boxes.every((b) => nums(b, 4)) && isObj(w.balls) && Object.entries(w.balls).every(([k, b]) => /^(red|green|blue|yellow|orange|purple)$/.test(k) && nums(b, 2))
    && (w.zones === undefined || (Array.isArray(w.zones) && w.zones.length <= 12 && w.zones.every((z) => isObj(z) && nums([z.x, z.y, z.w, z.h], 4)))) && (w.fakes === undefined || values(w.fakes));
  const ok = { format: (x) => Number.isInteger(x), app: (x) => typeof x === "string" && x.length < 40, world: room, fakes: values, mission: (x) => typeof x === "string" && /^[\w-]{1,40}$/.test(x), hush: (x) => Array.isArray(x) && x.length <= 500 && x.every((h) => typeof h === "string" && h.length < 200) };
  return Object.fromEntries(Object.entries(s).filter(([k, v]) => Object.prototype.hasOwnProperty.call(ok, k) && ok[k](v)));
}
const shareTools = () => (typeof module !== "undefined" ? require("./blocks_defs.js") : { toWords, splitKnown });

/** Lines of `words` with a mark on those that are not in `now`. Every line counts as often as it is there. */
function markLines(words, now) {
  const have = new Map(); for (const l of String(now).split("\n")) have.set(l.trim(), (have.get(l.trim()) || 0) + 1);
  return String(words).replace(/\n+$/, "").split("\n").map((text) => { const k = text.trim(), n = have.get(k) || 0; if (n) have.set(k, n - 1); return { text, other: !!k && !n }; });
}
const BEFORE = { words: "before “Turn into blocks”", fix: "before a tip was applied", restore: "before going back to an older version", mission: "before a mission" };
/** "Today 14:32", "Yesterday 9:05", "Mon 3 Mar 14:32" */
function whenWords(seconds, now = new Date()) {
  const t = new Date(typeof seconds === "number" ? seconds * 1000 : seconds), day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime(), days = Math.round((day(now) - day(t)) / 864e5), clock = `${t.getHours()}:${String(t.getMinutes()).padStart(2, "0")}`;
  return `${days === 0 ? "Today" : days === 1 ? "Yesterday" : t.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", ...(t.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }) }).replace(",", "")} ${clock}`;
}
const versionLine = (v, now) => [whenWords(v.time, now), v.blocks != null && `${v.blocks} ${v.blocks === 1 ? "block" : "blocks"}`, BEFORE[v.reason]].filter(Boolean).join(" · ");

/* =====================================================================
   Dialogs
   ===================================================================== */
function programMenuItems() {
  return [{ label: "Earlier versions…", icon: "clock", action: () => showHistory() }, { label: "Deleted programs…", icon: "trash", action: () => showBin() },
    { label: "Save as a file…", icon: "download", action: () => exportProgram() }, { label: "Open a file…", icon: "folderOpen", action: () => pickFile() }];
}
/** Nothing unsaved and nothing running, before another program comes on the screen. */
async function settleProgram() { if (!(await mayLeave())) throw new Error("Your program stays open."); if (BK.running || BK.launching) await stopProgram(); }
/** Puts a program on the screen under a free name and saves it. */
async function openAs(base, data) {
  await settleProgram();
  const name = await freeName(fileSafeName(base)), placed = (data.blocks?.blocks || []).every((b) => Number.isFinite(b.x) && Number.isFinite(b.y));
  loadProgram(name, data, !placed); await saveProgram(); return name;
}
const wordsHtml = (lines) => lines.map((l) => `<div class="${l.other ? "other" : ""}">${esc(l.text) || "&nbsp;"}</div>`).join("");

async function showHistory() {
  const name = BK.name; let list = [];
  try { if (BK.saveTimer) await saveProgram(); list = (await api("/api/blocks/history?" + qs({ name }))).versions; } catch (e) { return toastErr(e, "Could not look for earlier versions"); }
  if (!list.length) return modal({ icon: "clock", title: "Earlier versions", subtitle: name, body: `<p>There are no earlier versions yet. While you work, the app keeps one every few minutes, and always one before a big change.</p>`, actions: [{ label: "Close", primary: true, value: null }] });
  const body = document.createElement("div"), now = toWords(bkSave()); body.className = "pf-hist";
  body.innerHTML = `<div class="pf-list">${list.map((v, i) => { const [when, ...rest] = versionLine(v).split(" · "); return `<button data-i="${i}"><b>${esc(when)}</b><span>${esc(rest.join(" · "))}</span></button>`; }).join("")}</div><div class="pf-side"><div class="pf-words" aria-live="polite"></div><p class="pf-key"><i></i>not in your program now</p></div>`;
  let at = null, data = null, ctl = null;
  const pick = async (i) => {
    at = list[i]; data = null; ctl.buttons.slice(1).forEach((b) => b.disabled = true); $$(".pf-list button", body).forEach((b) => b.classList.toggle("on", +b.dataset.i === i)); const box = $(".pf-words", body), mine = at;
    try {
      const d = await api("/api/blocks/version?" + qs({ name, id: at.id })); if (at !== mine) return;
      const lines = markLines(toWords(d), now); data = d; box.innerHTML = wordsHtml(lines) || "Empty"; $(".pf-key", body).hidden = !lines.some((l) => l.other); ctl.buttons.slice(1).forEach((b) => b.disabled = false);
    } catch (e) { if (at === mine) { box.textContent = e.message; $(".pf-key", body).hidden = true; } }
  };
  const v = await modal({ icon: "clock", title: "Earlier versions", subtitle: `${name}. Nothing gets lost: the program as it is now is kept, too.`, wide: true, body,
    actions: [{ label: "Close", value: null, left: true }, { label: "Open as a copy", icon: "copy", value: "copy" }, { label: "Go back to this", primary: true, value: "back" }],
    onOpen: (c) => { ctl = c; $$(".pf-list button", body).forEach((b) => b.onclick = () => pick(+b.dataset.i)); pick(0); } });
  if (!v || !data) return;
  try {
    if (v === "copy") { const { program, unknown } = splitKnown(data), n = await openAs([...name].slice(0, 44).join("") + " copy", program); return toast("Opened as a copy", `You are now working on “${n}”.${unknown.length ? " Blocks this version doesn't know were left out." : ""}`); }
    await settleProgram(); await post("/api/blocks/op", { op: "restore", name, id: at.id }); await openProgram(name);
    toast("Done", `This is your program from ${whenWords(at.time).replace(/^(Today|Yesterday)/, (x) => x.toLowerCase())}.`, { type: "success" });
  } catch (e) { toastErr(e, "Could not open that version"); }
}

async function showBin() {
  let files = []; try { files = (await api("/api/blocks/bin")).files; } catch (e) { return toastErr(e, "Could not look into the bin"); }
  const body = document.createElement("div"); body.className = "pf-bin";
  const draw = () => {
    body.innerHTML = files.length ? files.map((f, i) => `<div class="bk-dev">${ic("puzzle")}<div><b>${esc(f.name)}</b><span>deleted ${esc(whenWords(f.time).replace(/^(Today|Yesterday)/, (x) => x.toLowerCase()))}</span></div><button class="btn sm" data-i="${i}">Bring back</button></div>`).join("") : `<p>The bin is empty. When you delete a program, you find it here.</p>`;
    $$("[data-i]", body).forEach((b) => b.onclick = async () => {
      b.disabled = true; const f = files[+b.dataset.i];
      try { const r = await post("/api/blocks/op", { op: "undelete", file: f.file }), name = r.name || f.name; files = files.filter((x) => x !== f); draw(); toast("It is back", `“${name}” is in your programs again.`, { type: "success", actions: [{ label: "Open it", run: () => { ctl?.close(null); openProgram(name); } }] }); }
      catch (e) { b.disabled = false; toastErr(e, "Could not bring it back"); }
    });
  };
  let ctl = null; draw();
  return modal({ icon: "trash", title: "Deleted programs", body, actions: [{ label: "Close", primary: true, value: null }], onOpen: (c) => ctl = c });
}

function exportProgram() {
  const a = document.createElement("a"), url = URL.createObjectURL(new Blob([toExchange(BK.name, bkSave(), S.cfg?.version || "3.1.0")], { type: "application/json" }));
  a.href = url; a.download = BK.name.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_") + ".robot"; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000);
  toast("Saved as a file", `“${a.download}” is in your downloads. Send it to a friend, or open it on another computer.`, { type: "success" });
}
function pickFile() { const i = document.createElement("input"); i.type = "file"; i.accept = ".robot,.json"; i.onchange = () => i.files[0] && importFile(i.files[0]); i.click(); }
/** Shows what is in the file first. It opens in Practice and never runs by itself. */
async function importFile(file) {
  try {
    if (file.size > SHARE_MAX) throw new Error("This file is too big to be a program.");
    const r = fromExchange(await file.text()), n = r.unknown.length;
    const ok = await modal({ icon: "puzzle", title: `Open “${r.name}”?`, subtitle: "This is what the program does. It opens in Practice and does not start by itself.", wide: true,
      body: `${n ? `<div class="bk-werr">It uses ${n === 1 ? "a block" : n + " blocks"} this version doesn't know. ${n === 1 ? "It is" : "They are"} left out.</div>` : ""}<div class="pf-words">${wordsHtml(markLines(toWords(r.data), toWords(r.data)))}</div>`,
      actions: [{ label: "Cancel", value: null }, { label: "Open it", primary: true, value: 1 }] });
    if (!ok) return;
    await settleProgram(); BK.wantMode = "practice"; setMode("practice");
    await openAs(r.name, r.data);
  } catch (e) { toastErr(e, "Could not open this file"); }
}
/** Files can be dropped anywhere on the blocks screen. */
function initProgramFiles() {
  const box = $("#blocks"), has = (e) => [...(e.dataTransfer?.types || [])].includes("Files"); let hint = null;
  const hide = () => { hint?.remove(); hint = null; };
  box.addEventListener("dragover", (e) => { if (!has(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = "copy"; if (!hint) { hint = document.createElement("div"); hint.className = "pf-drop"; hint.innerHTML = `${icon("download")}<b>Drop the program here</b>`; box.appendChild(hint); } });
  box.addEventListener("dragleave", (e) => { if (!e.relatedTarget || !box.contains(e.relatedTarget)) hide(); });
  box.addEventListener("drop", (e) => { hide(); if (!has(e)) return; e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) importFile(f); });
}

if (typeof module !== "undefined") module.exports = { toExchange, fromExchange, markLines, whenWords, versionLine, fileSafeName };
