/* ODROID Studio - the picture of what a laser scanner or a radar sees, in the side panel. The sensor is in the middle and looks up. */
"use strict";

const SCAN_STEPS = [50, 100, 200, 300, 400, 600, 800, 1200, 2000, 4000];      // cm from the middle to the edge
/** How far the picture reaches: nearly everything fits in, one far reading does not make the rest tiny. */
function scanRange(m, before = 0) {
  const far = (m.people || []).map((p) => p[0]).filter((x) => x != null), d = [...(m.laser || []).filter((x) => x > 0), ...far].sort((a, b) => a - b); if (!d.length) return before || 200;
  const want = Math.max(d[Math.floor((d.length - 1) * 0.9)], ...far, m.new ? m.new[0] : 0), r = SCAN_STEPS.find((x) => x >= want) || SCAN_STEPS[SCAN_STEPS.length - 1];
  return before > r && want > r * 0.8 ? before : r;      // no jumping to and fro at the limit
}
/** Degrees (0 up, positive to the left) and cm -> a point in the picture (radius 100). */
const scanPoint = (deg, cm, range) => { const a = deg * Math.PI / 180, r = Math.min(1, cm / range) * 100; return [-Math.sin(a) * r, -Math.cos(a) * r]; };
const cmWords = (cm) => (cm >= 100 ? `${(cm / 100).toFixed(cm >= 1000 ? 0 : 1)} m` : `${Math.round(cm)} cm`);
/** The picture as SVG text. m: {laser: [cm or 0 for each step around, counter-clockwise from the front], people: [[cm, degrees or null, speed]], new: [cm, degrees]} */
function scanSvg(m, range) {
  const step = 360 / (m.laser?.length || 120), f = (x) => x.toFixed(1), rings = [0.25, 0.5, 0.75, 1].map((k) => `<circle r="${100 * k}" class="ring"/>`).join("");
  const seen = (m.laser || []).map((d, i) => (d > 0 ? [i * step + step / 2, d] : null)), spans = [];
  for (const p of seen) { if (!p) { spans.push(null); continue; } if (!spans.length || !spans[spans.length - 1]) spans.push([]); spans[spans.length - 1].push(p); }
  const area = spans.filter((s) => s?.length > 1).map((s) => `<path class="free" d="M0 0L${s.map(([a, d]) => scanPoint(a, d, range).map(f).join(" ")).join("L")}Z"/>`).join("");
  const dots = seen.filter((p) => p && p[1] <= range).map(([a, d]) => { const [x, y] = scanPoint(a, d, range); return `<circle class="dot" cx="${f(x)}" cy="${f(y)}" r="1.7"/>`; }).join("");
  const mark = m.new ? (([x, y]) => `<circle class="new" cx="${f(x)}" cy="${f(y)}" r="8"/>`)(scanPoint(m.new[1], m.new[0], range)) : "";
  const people = (m.people || []).map(([d, a]) => {
    if (d == null) return "";      // this radar only knows that somebody is there
    if (a == null) return `<path class="arc" d="M${scanPoint(50, d, range).map(f).join(" ")}A${f(Math.min(1, d / range) * 100)} ${f(Math.min(1, d / range) * 100)} 0 0 1 ${scanPoint(-50, d, range).map(f).join(" ")}"/><text x="0" y="${f(scanPoint(0, d, range)[1] - 4)}">${cmWords(d)}</text>`;      // this radar only knows how far
    const [x, y] = scanPoint(a, d, range); return `<g class="who" transform="translate(${f(x)} ${f(y)})"><circle cy="-3.4" r="2.6"/><path d="M-4.6 5a4.6 4.600 0 0 1 9.200 0Z"/><text y="14">${cmWords(d)}</text></g>`;
  }).join("");
  return `<svg viewBox="-104 -104 208 208" role="img">${rings}<path class="ring" d="M0-100V100M-100 0H100"/>${area}${dots}${mark}<path class="me" d="M0-7 5 5 0 2.500-5 5Z"/>${people}<text class="far" x="2" y="-92">${cmWords(range)}</text></svg>`;
}
function scanWords(m) {
  const n = m.people?.length, near = (m.laser || []).filter((x) => x > 0).sort((a, b) => a - b)[0];
  return [n ? `${n === 1 ? "One person" : n + " people"}, ${m.people[0][0] == null ? "somewhere near" : `${cmWords(m.people[0][0])} away`}` : m.people ? "Nobody" : "", near ? `nearest thing ${cmWords(near)}` : m.laser ? "nothing in reach" : "", m.new ? `something new ${cmWords(m.new[0])} away` : ""].filter(Boolean).join(", ");
}
let scanT = 0;
/** Draws BK.scan, or hides the picture when there is none. */
function drawScan() {
  if (scanT) return;
  scanT = setTimeout(() => { scanT = 0;
    const box = $("#bkScan"), m = BK.scan; if (!box) return; box.hidden = !m; if (!m) { box.innerHTML = ""; return; }
    BK.scanRange = scanRange(m, BK.scanRange); const words = scanWords(m); box.innerHTML = `${scanSvg(m, BK.scanRange)}<figcaption></figcaption>`; $("figcaption", box).textContent = cap(words); $("svg", box).setAttribute("aria-label", `What the ${m.laser ? "laser scanner" : "radar"} sees: ${words}`);
    box.classList.toggle("old", !BK.running);
  }, 60);
}
if (typeof module !== "undefined") module.exports = { scanRange, scanPoint, scanSvg, scanWords };
