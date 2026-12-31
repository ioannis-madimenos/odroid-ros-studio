/* ODROID Studio - what a measured value means, in a word or two. Only for everyday things: never for gases that can hurt, there a kind word could be believed. */
"use strict";
/* what is measured -> [below this, the word, 1: worth a look] ... the last one is for all that is left */
const MEANINGS = {
  co2: [[800, "fresh air"], [1200, "getting stale", 1], [Infinity, "open a window", 1]],
  tvoc: [[250, "clean air"], [750, "a bit stuffy", 1], [Infinity, "open a window", 1]],
  voc_index: [[150, "usual air"], [250, "a bit stuffy", 1], [Infinity, "open a window", 1]],
  dust: [[15, "clean"], [35, "a bit dusty"], [Infinity, "dusty", 1]],
  humidity: [[30, "too dry", 1], [60, "good"], [70, "damp"], [Infinity, "too damp", 1]],
  moisture: [[30, "dry, give water", 1], [80, "good"], [Infinity, "very wet"]],
  light: [[10, "dark"], [150, "dim"], [2000, "bright"], [Infinity, "sunlight"]],
  uv: [[3, "low"], [6, "use sun cream", 1], [8, "strong", 1], [Infinity, "stay in the shade", 1]],
  sound: [[40, "quiet"], [65, "normal"], [85, "loud"], [Infinity, "too loud", 1]],
  ph: [[6, "sour"], [8, "about neutral"], [Infinity, "alkaline"]],
  wind: [[1.5, "calm"], [8, "a breeze"], [17, "windy"], [Infinity, "storm", 1]],
  battery: [[20, "charge it soon", 1], [101, ""]],
};
/** ["fresh air", worth a look?], or null when there is nothing to say */
function meaningOf(q, v) {
  const m = typeof v === "number" && Number.isFinite(v) ? MEANINGS[q]?.find(([lim]) => v < lim) : null; return m?.[1] ? [m[1], !!m[2]] : null;
}
const meanHtml = (q, v) => { const m = meaningOf(q, v); return m ? `<small class="mean${m[1] ? " wn" : ""}">${m[0]}</small>` : ""; };
if (typeof module !== "undefined") module.exports = { MEANINGS, meaningOf };
