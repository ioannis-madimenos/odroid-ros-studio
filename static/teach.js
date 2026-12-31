/* ODROID Studio - teaching by showing: finds the sensor and the limit that tell two situations apart.
   The upper half is pure and also runs in Node. */
"use strict";

/** The least difference that means something, for each kind of measurement. */
const LEAST = { distance: 3, temperature: 0.3, humidity: 2, light: 8, tilt_fb: 3, tilt_lr: 3, turn_rate: 5, shake: 5, gforce: 0.05, magnet: 4, heading: 8, people: 0.5, person_dist: 20, person_dir: 8, person_speed: 8, breath: 2, heart: 5, co2: 40, tvoc: 25, dust: 4, voc_index: 30, o2: 0.3, co: 3, o3: 25, hottest: 0.6, pressure: 0.3, voltage: 0.03, current: 5, weight: 3, spo2: 2, rain: 0.3 };
const middleOf = (l, k = 0.5) => { const s = [...l].sort((a, b) => a - b); return s[Math.round((s.length - 1) * k)]; };
/** The roundest number between two others: 23.4 and 51.8 -> 40. */
function roundLimit(lo, hi) {
  const mid = (lo + hi) / 2, room = (hi - lo) / 5;
  for (const step of [1000, 500, 100, 50, 10, 5, 2, 1, 0.5, 0.1, 0.05, 0.01]) { const x = Math.round(mid / step) * step; if (Math.abs(x - mid) <= room) return +x.toFixed(2); }
  return +mid.toFixed(3);
}
/** usual, shown: {key: [numbers, null = nothing in range]}. info(key) -> {q, least}. -> [{key, below, limit, usual, shown, score, sure}], the clearest first. */
function findLimits(usual, shown, info = () => ({})) {
  const out = [];
  for (const key of Object.keys(usual)) {
    const { q = "", least } = info(key), far = /dist/.test(q), clean = (l) => (l || []).map((x) => (x == null && far ? Infinity : x)).filter((x) => typeof x === "number" && !Number.isNaN(x)), a = clean(usual[key]), b = clean(shown[key]);
    if (a.length < 3 || b.length < 3) continue;
    const ma = middleOf(a), mb = middleOf(b); if (ma === mb) continue;
    const below = mb < ma, inner = below ? [middleOf(b, 0.95), middleOf(a, 0.05)] : [middleOf(a, 0.95), middleOf(b, 0.05)];      // the edges that face each other
    if (q === "heading" || !Number.isFinite(inner[0])) continue;
    const hi = Number.isFinite(inner[1]) ? inner[1] : Math.max(inner[0] * 2, inner[0] + 30), gap = hi - inner[0], need = least ?? LEAST[q] ?? Math.max(0.02 * Math.abs(Number.isFinite(ma) ? ma : mb), 0.5);
    if (Math.abs((Number.isFinite(ma) ? ma : hi) - (Number.isFinite(mb) ? mb : hi)) < need) continue;
    const spread = Math.max(need, middleOf(a.filter(Number.isFinite).map((x) => Math.abs(x - ma)).concat(0), 0.8), middleOf(b.filter(Number.isFinite).map((x) => Math.abs(x - mb)).concat(0), 0.8));
    out.push({ key, q, below, limit: gap > 0 ? roundLimit(inner[0], hi) : +((ma + mb) / 2).toFixed(2), usual: Number.isFinite(ma) ? ma : null, shown: Number.isFinite(mb) ? mb : null, score: gap / spread, sure: gap > need });
  }
  return out.sort((x, y) => y.score - x.score);
}
