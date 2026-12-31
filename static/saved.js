/* ODROID Studio - what programs have saved: the tables in blocks_data, here (practice) or on the robot. */
"use strict";

/** A CSV text -> rows of cells. Quotes may contain commas, line breaks and doubled quotes. */
function readCsv(text) {
  const rows = [[]]; let cell = "", q = false; const t = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  for (let i = 0; i < t.length; i++) { const c = t[i]; if (q) { if (c === '"') { if (t[i + 1] === '"') { cell += c; i++; } else q = false; } else cell += c; } else if (c === '"') q = true; else if (c === ",") { rows[rows.length - 1].push(cell); cell = ""; } else if (c === "\n") { rows[rows.length - 1].push(cell); cell = ""; rows.push([]); } else cell += c; }
  rows[rows.length - 1].push(cell); return rows.filter((r) => r.length > 1 || r[0]);
}
/** The columns with numbers, as histories for the graph: [[name, [[time in ms, number]]]] */
function csvGraphs(rows) {
  const head = rows[0] || [], time = (s) => new Date(s.replace(" ", "T")).getTime();
  return head.slice(1).map((name, k) => [name, rows.slice(1).map((r) => [time(r[0] || ""), r[k + 1] === "" || r[k + 1] == null ? NaN : Number(r[k + 1])]).filter(([t, v]) => Number.isFinite(t) && Number.isFinite(v))]).filter(([, h]) => h.length > 2);
}
/** Shows one table, or the list of all. mode: where the program ran, "robot" or "practice". */
async function showTable(name = "", mode = S.connected ? "robot" : "practice") {
  const where = mode === "robot" ? "robot" : "practice"; let r;
  try { r = await api("/api/blocks/data?" + qs({ where, name })); } catch (e) { return toastErr(e, "Could not read it"); }
  if (!name) {
    const other = where === "robot" ? "practice" : S.connected ? "robot" : "", box = html("", ""), l = html("card list", ""); let ctl;
    for (const f of r.files) { const b = html("li", `${ic("list")}<span class="grow"><b>${esc(f.name)}</b><small>${esc(changedWords(f.time))}, ${f.size < 2048 ? f.size + " bytes" : Math.round(f.size / 1024) + " KB"}</small></span>${ic("chev", "ic end")}`, "button"); b.onclick = () => { ctl.close(null); showTable(f.name, where); }; l.append(b); }
    box.append(r.files.length ? l : html("hint", 'Nothing is saved yet. The block “save … to file …” makes a table of what the sensors measure.', "p"));
    return modal({ icon: "list", title: "Saved measurements", subtitle: where === "robot" ? `On ${robotLabel()}` : "From practice, on this computer", body: box, actions: [...(other ? [{ label: other === "robot" ? `Show those of ${robotLabel()}` : "Show those from practice", value: other, left: true, ghost: true }] : []), { label: "Close", value: null, primary: true }], onOpen: (c) => { ctl = c; } }).then((v) => v && showTable("", v));
  }
  const rows = readCsv(r.text), graphs = csvGraphs(rows), last = rows.slice(1).slice(-60).reverse(), box = html("sv", "");
  for (const [k, h] of graphs.slice(0, 8)) { const step = Math.ceil(h.length / 600), few = h.filter((_, i) => i % step === 0 || i === h.length - 1), q = QUANTITIES.find((x) => x[0] === k); box.append(html("sv-one", `<b>${esc(cap(k))}</b><div class="bk-graph">${bigGraph(k, few, q ? q[2] : "").replace("<span>now</span>", `<span>${esc((rows[rows.length - 1][0] || "").slice(0, 16))}</span>`)}</div>`)); }
  box.append(html("sv-table", `<table><tr>${(rows[0] || []).map((c) => `<th>${esc(c)}</th>`).join("")}</tr>${last.map((x) => `<tr>${(rows[0] || []).map((_, i) => `<td>${esc(x[i] ?? "")}</td>`).join("")}</tr>`).join("")}</table>`));
  return modal({ icon: "list", title: name, subtitle: `${rows.length - 1} lines${r.cut ? ", the newest ones" : ""}. ${where === "robot" ? `On ${robotLabel()}` : "On this computer"}: ${r.path}`, wide: true, body: box, actions: [{ label: "All tables", value: "all", left: true, ghost: true }, { label: "Save a copy for a spreadsheet", icon: "download", value: "copy" }, { label: "Close", value: null, primary: true }] }).then((v) => {
    if (v === "all") return showTable("", where); if (v !== "copy") return;
    const a = document.createElement("a"), url = URL.createObjectURL(new Blob(["\uFEFF" + r.text.replace(/^\uFEFF/, "")], { type: "text/csv" })); a.href = url; a.download = name + ".csv"; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000); toast("Saved", `“${a.download}” is in your downloads.`, { type: "success" });
  });
}

/** The values in large, over the whole window: for a screen on the wall. Escape or the button closes it. */
function valueWall() {
  if ($("#bkBig")) return; const w = document.createElement("div"), back = document.activeElement; w.id = "bkBig"; w.setAttribute("role", "dialog"); w.setAttribute("aria-label", "The values in large");
  w.innerHTML = `<header><button class="btn">${ic("x")}Close</button><b>${esc(BK.runName || BK.name || "Values")}</b></header><div class="wvs"></div>`; document.body.appendChild(w);
  const close = () => { w.remove(); document.removeEventListener("keydown", key, true); back?.focus?.(); }, key = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } };
  document.addEventListener("keydown", key, true); $("button", w).onclick = close; $("button", w).focus(); drawWall();
}
function drawWall() {
  const box = $("#bkBig .wvs"); if (!box) return;
  const order = valueOrder(); box.innerHTML = [...BK.values].filter(([k]) => !/^(?:pin|servo) /.test(k)).sort((a, b) => order(a[0]) - order(b[0])).map(([k, { v, u }]) => { const h = BK.hist.get(k); return `<div class="wv"><span>${esc(cap(k))}</span><b>${esc(valueNumber(v, unitOf(k, v, u)))}${unitOf(k, v, u) ? ` <u>${esc(unitOf(k, v, u))}</u>` : ""}</b>${meanHtml(quantityOf(k), v)}${h?.length > 2 ? spark(h) : ""}</div>`; }).join("");
}
if (typeof module !== "undefined") module.exports = { readCsv, csvGraphs };
