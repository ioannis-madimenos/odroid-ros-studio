/* ODROID Studio - understands pseudocode: turns plain sentences into blocks.
   Uses the same table as the blocks (blocks_defs.js), so everything a block says can also be typed.
   What people say in other words comes from blocks_phrases.js; understand() tells whether it is sure. */
"use strict";

const Lang = (() => {
  const D = typeof module !== "undefined" ? require("./blocks_defs.js") : { DEFS, DEF, segments, toWords, HEARS };
  const P = typeof module !== "undefined" ? require("./blocks_phrases.js") : PHRASES;
  const SAME = {   // other words for the choices in the lists
    "<": ["is less than", "less than", "is below", "below", "is under", "under", "is smaller than", "smaller than", "is closer than", "closer than", "lower than", "is lower than", "<"],
    ">": ["is greater than", "greater than", "is above", "above", "is over", "over", "is more than", "more than", "is bigger than", "bigger than", "higher than", "is higher than", "is farther than", ">"],
    "=": ["equals", "is equal to", "equal to", "==", "="], "!=": ["is not equal to", "is not", "!=", "≠"],
    "<=": ["is at most", "<=", "is less than or equal to"], ">=": ["is at least", ">=", "is greater than or equal to"],
    backward: ["back", "backwards", "reverse"], forward: ["ahead", "forwards", "straight", "straight ahead"],
    "tilt_fb": ["tilt", "pitch"], tilt_lr: ["roll"], heading: ["compass", "heading", "direction"], cpu_temp: ["board temperature", "cpu temperature", "processor temperature"], cpu_load: ["board load", "cpu load", "processor load"], light: ["brightness"],
    distance: ["the distance", "distance in front", "front distance"], temperature: ["the temperature", "temp"], humidity: ["the humidity"], shake: ["shake"], gforce: ["g force"], moisture: ["moisture", "soil humidity"], sound: ["noise level", "sound level"], uv: ["uv"], tds: ["tds", "water purity"], turbidity: ["turbidity"], ec: ["ec value"], wind: ["wind"], gas: ["gas"], magnet: ["magnetism", "magnetic field strength"], people: ["how many people"], co2: ["carbon dioxide"], tvoc: ["voc"], voc_index: ["voc index", "air quality index"], o2: ["oxygen level"], h2s: ["hydrogen sulphide"], so2: ["sulphur dioxide"], voltage2: ["second voltage"], current2: ["second current"], voltage3: ["third voltage"], current3: ["third current"], breath: ["breathing", "breath rate", "respiration rate", "breaths per minute"], heart: ["heartbeat", "pulse", "my pulse", "my heart rate", "heart beat", "pulse rate", "heartbeats per minute", "beats per minute"], spo2: ["spo2", "oxygen saturation", "blood oxygen"], rain: ["rainfall"], weight: ["the weight"], "thumbs up": ["thumb up", "like"], colours: ["colors"], x: ["position"],
    True: ["on", "yes", "true"], False: ["off", "no", "false"] };
  const COMPARE = [["is less than or equal to", "<="], ["is greater than or equal to", ">="], ["is not equal to", "!="], ["is at most", "<="], ["is at least", ">="],
    ...["is less than", "is below", "is under", "is smaller than", "is closer than", "is lower than"].map((w) => [w, "<"]),
    ...["is greater than", "is above", "is over", "is more than", "is bigger than", "is higher than", "is farther than"].map((w) => [w, ">"]),
    ["is equal to", "="], ["equals", "="], ["is not", "!="], ["<=", "<="], [">=", ">="], ["!=", "!="], ["==", "="], ["<", "<"], [">", ">"], ["=", "="], ["is", "="]];
  const compiled = [];
  for (const d of D.DEFS) {
    if (d.op || d.literal || d.id === "yesno" || d.id === "var_get" || d.hideWords) continue;
    for (const t of [d.text, ...(d.also || []), ...(d.id === "serial" || d.id === "sense" ? [] : [])]) {
      const segs = D.segments(t).filter((s) => !s.arg || d.args[s.arg].k !== "do");
      compiled.push({ d, segs, weight: segs.filter((s) => !s.arg).join(" ").length * 3 - segs.filter((s) => s.arg).length, first: typeof segs[0] === "string" ? segs[0].toLowerCase().split(" ")[0] : "" });
    }
  }
  compiled.sort((a, b) => b.weight - a.weight);

  /* ---------- tidy up what people type ---------- */
  const outsideQuotes = (s, fn) => s.split(/("[^"]*")/).map((p, i) => (i % 2 ? p : fn(p))).join("");
  const units = (s) => s.replace(/(\d),(\d)/g, "$1.$2").replace(/(\d)\s*(?:seconds?|secs?|s)\b/gi, "$1 seconds").replace(/(\d+(?:\.\d+)?)\s*(?:minutes?|mins?)\b/gi, (_, n) => `${+(n * 60).toFixed(3)} seconds`)
      .replace(/(\d)\s*(?:°|degrees?|deg)(?![\w])/gi, "$1 degrees").replace(/(\d)\s*(?:centimet(?:er|re)s?|cm)\b/gi, "$1 cm").replace(/(\d)\s*(?:percent|%)/gi, "$1 %")
      .replace(/(\d+(?:\.\d+)?)\s*met(?:er|re)s?\b/gi, (_, n) => `${+(n * 100).toFixed(3)} cm`).replace(/(\d) time\b/gi, "$1 times");
  function tidy(line) {
    return outsideQuotes(outsideQuotes(line, (s) => s.replace(/[“”„]/g, '"')).replace(/\t/g, "    "), (s) => units(s)
      .replace(/\b(?:go|move|walk|run)\s+(?=forward|back|ahead|straight|left|right)/gi, "drive ").replace(/\bdrive\s+backwards?\b|\bdrive\s+back\b/gi, "drive backward")
      .replace(/\bdrive\s+(?:ahead|straight|forwards)\b/gi, "drive forward").replace(/\b(?:rotate|spin)\b/gi, "turn").replace(line.includes("display") ? /\b(?:print|log)\s+/gi : /\b(?:print|write|log)\s+/gi, "say ")
      .replace(/\b(?:the\s+)?(?:led|light|lamp)\s+on\s+pin\b/gi, "pin").replace(/\bcolor(?=\s+sensor\b)/gi, "colour").replace(/\s+/g, " "))
      .replace(/^\s*(?:please|then|and|robot|the robot should)[ ,]+/i, "").replace(/[\s.:;{]+$/, "").trim();
  }

  /* ---------- finding words outside quotes and brackets ---------- */
  function mask(s) { let q = false, d = 0, out = ""; for (const c of s) { if (c === '"') q = !q; if (!q && c === "(") d++; out += q || d || c === '"' ? "\u0001" : c.toLowerCase(); if (!q && c === ")") d--; } return out; }
  const wordy = (c) => c !== undefined && /[\w\u00C0-\uFFFF]/.test(c);
  function at(m, lit, i) {
    if (!m.startsWith(lit, i)) return false;
    return !(wordy(lit[0]) && wordy(m[i - 1])) && !(wordy(lit[lit.length - 1]) && wordy(m[i + lit.length]));
  }
  const unquote = (s) => s.trim().replace(/^"(.*)"$/, "$1").trim();

  /* ---------- expressions ---------- */
  const numNode = (n) => ({ type: "num", fields: { NUM: Number(n) } });
  const txtNode = (t) => ({ type: "txt", fields: { TEXT: t } });
  const LOOSE = new WeakSet(), looseText = (t) => { const n = txtNode(t); LOOSE.add(n); return n; };   // text without quotes, taken because nothing else fitted
  const put = (a, node) => {
    const shadow = a.k === "bool" ? undefined : typeof a.d === "string" ? txtNode(a.d) : numNode(a.d ?? 0);
    if (node && (node.type === "num" || node.type === "txt") && a.k !== "bool") return { shadow: node };
    return { ...(shadow ? { shadow } : {}), ...(node ? { block: node } : {}) };
  };
  const make = (type, fields, inputs) => ({ type, ...(Object.keys(fields).length ? { fields } : {}), ...(Object.keys(inputs).length ? { inputs } : {}) });

  const COMMON = new Set(["people", "level", "angle", "gas", "wind", "sound", "ec", "orp", "breath", "heart"]);      // names inside the app that people also use for their own things
  const LONG = new Set("distance temperature humidity light tilt_fb tilt_lr turn_rate shake gforce grav_x grav_y grav_z heading magnet mag_x mag_y mag_z people person_dist person_dir person_speed co2 tvoc dust hottest pressure voltage current battery latitude longitude gps_speed satellites altitude cpu_temp cpu_load memory wifi".split(" "));
  const MAYBE = new Set(D.DEF.sense.args.Q.opts.filter((o) => !LONG.has(o[1])).flatMap((o) => [o[0], ...(COMMON.has(o[1]) ? [] : [o[1]]), ...(SAME[o[1]] || [])]).map((x) => x.toLowerCase()));      // measurements that people also use as names: "set weight to 5" makes a name of it
  const bare = (n) => n.toLowerCase().replace(/^the /, ""), known = (n, ctx) => ctx.vars.has(n) ? n : [...ctx.vars].find((x) => x.toLowerCase() === n.toLowerCase()) || [...ctx.vars].find((x) => bare(x) === bare(n));
  function expr(raw, kind, ctx, depth = 0) {
    let s = raw.trim(); if (!s || depth > 14 || (ctx.work && --ctx.work.left < 0)) return null;
    while (s[0] === "(" && mask(s).replace(/\u0001/g, "") === "") {
      let d = 0, whole = true, q = false; for (let i = 0; i < s.length; i++) { if (s[i] === '"') q = !q; if (q) continue; if (s[i] === "(") d++; if (s[i] === ")" && --d === 0 && i < s.length - 1) whole = false; }
      if (!whole) break; s = s.slice(1, -1).trim();
    }
    const fits = (n) => n && (kind === "any" || (D.DEF[n.type].out === "bool") === (kind === "bool") || (kind !== "bool" && n.type === "var_get")) ? n : null;
    if (/^"[^"]*"$/.test(s)) return kind === "bool" ? null : txtNode(s.slice(1, -1));
    const num = s.match(/^(-?\d+(?:\.\d+)?)\s*(?:%|cm|degrees|seconds|lux|v|hz|c|times)?$/i);
    if (num) return kind === "bool" ? null : numNode(num[1]);
    const m = mask(s), sub = (x, k) => expr(x, k, ctx, depth + 1);
    const held = (i) => [...ctx.vars].some((v) => { if (!v.includes("-")) return false; const x = v.toLowerCase(); for (let j = m.indexOf(x); j >= 0; j = m.indexOf(x, j + 1)) if (i > j && i < j + x.length && at(m, x, j)) return true; return false; }) || /\b(?:topic|device|from)\s+\S+$/.test(m.slice(0, i));   // a hyphen inside a name is no minus
    const openEnd = (l) => /[-+*\/×÷]$/.test(l) || (/\b(?:plus|minus|times|divided by)$/i.test(l) && ![...ctx.vars].some((v) => { const b = l.toLowerCase(), x = v.toLowerCase(); return b.endsWith(x) && /(?:^|[-+*\/×÷<>=]|\b(?:plus|minus|times|by|the))\s*$/.test(b.slice(0, b.length - x.length)); }));   // "10 times -5", but a variable may be called "times"
    const two = (word, last) => { for (let i = last ? m.length : 0; last ? i >= 0 : i < m.length; i += last ? -1 : 1) if (at(m, word, i) && i > 0 && !(word === "-" && held(i))) { const r = [s.slice(0, i), s.slice(i + word.length)]; if (r[0].trim() && r[1].trim() && !openEnd(r[0].trim())) return r; } return null; };
    if (kind !== "num") {
      const long = m.match(/^(.+?)\s+for\s+(\d+(?:\.\d+)?)\s+seconds$/);      // "nobody is here for 600 seconds": all of it has to last
      if (long && !openEnd(long[1])) { const c = sub(s.slice(0, long[1].length), "bool"); if (c) return make("lasting", {}, { C: put({ k: "bool" }, c), N: put({ k: "num", d: 10 }, numNode(long[2])) }); }
      for (const w of ["or", "and"]) { const p = two(w, true); if (p) { const a = sub(p[0], "bool"), b = sub(p[1], "bool"); if (a && b) return make("logic", { OP: w }, { A: put({ k: "bool" }, a), B: put({ k: "bool" }, b) }); } }
      if (/^not\s/i.test(s)) { const a = sub(s.slice(4), "bool"); if (a) return make("not", {}, { A: put({ k: "bool" }, a) }); }
      if (/^(yes|true)$/i.test(s)) return make("yesno", { V: "True" }, {});
      if (/^(no|false)$/i.test(s)) return make("yesno", { V: "False" }, {});
    }
    const mine = kind !== "bool" && ((ctx.given?.size && known(unquote(s), { vars: ctx.given })) || (MAYBE.has(bare(unquote(s))) && known(unquote(s), ctx))); if (mine) return make("var_get", { V: mine }, {});      // the program's own names win over the names of sensors
    for (const c of compiled) if (c.d.out) { const r = fits(matchDef(c, s, m, ctx, depth)?.node); if (r) return r; }
    if (kind !== "num") for (const [w, op] of COMPARE) {
      const p = two(w); if (!p) continue;
      const a = sub(p[0], "any"), b = sub(p[1], "any");
      if (a && b) return make("compare", { OP: op }, { A: put({ k: "any", d: 0 }, a), B: put({ k: "any", d: 10 }, b) });
    }
    for (const ops of [[["+", "+"], ["-", "-"], ["plus", "+"], ["minus", "-"]], [["×", "*"], ["*", "*"], ["÷", "/"], ["/", "/"], ["times", "*"], ["divided by", "/"], ["remainder of ÷", "%"]]]) for (const [w, op] of ops) {
      const p = two(w, true); if (!p) continue;
      const a = sub(p[0], "any"), b = sub(p[1], "any");
      if (a && b) return fits(make("math", { OP: op }, { A: put({ k: "any", d: 1 }, a), B: put({ k: "any", d: 1 }, b) }));
    }
    const v = known(unquote(s), ctx);
    return v && kind !== "bool" ? make("var_get", { V: v }, {}) : v ? make("compare", { OP: "=" }, { A: put({ k: "any", d: 0 }, make("var_get", { V: v }, {})), B: put({ k: "any", d: 1 }, make("yesno", { V: "True" }, {})) }) : null;
  }

  /* ---------- one sentence against one block ---------- */
  const STARTS = new Set(compiled.filter((c) => !c.d.out && c.first).map((c) => c.first));
  const tail = (s) => /\sthen\s/i.test(s) || [...s.matchAll(/(?:\sand\s+|[,;]\s*)([a-z]+)/gi)].some((x) => STARTS.has(x[1].toLowerCase()));   // the next step is not part of a name
  const notName = (n) => /^(?:if|when|whenever|while|until|else|otherwise|(?:wait|repeat)\s+(?:until|while))\s/i.test(n) || /^(?:pin|servo)\s+\d+$/i.test(n) || tail(n);
  const greedy = (s, out) => !/^"[^"]*"$/.test(s) && (/"|\s(?:[-+*/×÷<>=]|plus|minus|times|divided by|remainder of)(?:\s|$)/i.test(s) || tail(s) || (out && /\s(?:<=|>=|!=|==|is|equals|but between|changed by)(?:\s|$)/i.test(s)));   // a name must not swallow the sum behind it
  const SAYS = new Set(["say", "speak", "notify", "display"]);
  function arg(d, name, raw, ctx, depth, got = {}) {
    const a = d.args[name], s = raw.trim(); if (!s) return null;
    if (["num", "any", "txt", "bool"].includes(a.k)) {
      const got1 = expr(s, a.k === "num" ? "num" : a.k === "bool" ? "bool" : "any", ctx, depth + 1), said = got1 && depth === 0 && SAYS.has(d.id) && s[0] !== "(" && D.DEF[got1.type].cat === "detect" && D.DEF[got1.type].out === "bool";      // "say somebody is here" says these words, not "yes"
      const n = said ? (ctx.loose ? looseText(s) : null) : got1 || (a.k !== "bool" && a.k !== "num" && depth === 0 && !/["()<>=]/.test(s) && ctx.loose && !(d.id === "var_set" && (/^-\s*\w/.test(s) || s.split(/[*×÷]|\s[-+\/]\s/).some((p, i, l) => l.length > 1 && expr(p, "any", ctx, depth + 1)))) ? looseText(s) : null);
      return n && { input: put(a, n) };
    }
    if (a.k === "opt") {
      const l = s.toLowerCase().replace(/^the /, ""), o = a.opts.find((x) => x[0].toLowerCase() === l || (String(x[1]).toLowerCase() === l && !COMMON.has(l)) || (SAME[x[1]] || []).includes(l));
      return o ? { field: o[1] } : null;
    }
    if ((a.k === "smart" || (a.k === "name" && a.group !== "var")) && greedy(s, d.out)) return null;
    if (a.k === "name" && a.group === "var" && (notName(s) || (!/^"/.test(s) && !MAYBE.has(bare(s)) && !(ctx.given && known(s, { vars: ctx.given })) && expr(s, "any", { ...ctx, vars: new Set() }, depth + 1)))) return null;
    if (a.k === "name") { const n = unquote(s); if (!n || n.length > 40 || (a.group === "var" && !/^"/.test(s) && /["()+*/<>=]|^\d/.test(n))) return null; return { field: (a.group === "var" && known(n, ctx)) || n }; }
    if (a.k === "smart") {
      const n = unquote(s);
      if (a.src === "pin" || (a.src === "servo" && /^(?:on )?(?:pin )?\d+$/i.test(n))) { const p = n.match(/^(?:on )?(?:pin )?(\d{1,2})$/i); return p ? { field: p[1] } : null; }
      if (a.src === "heard") return D.HEARS.includes(n.toLowerCase()) ? { field: n.toLowerCase() } : null;      // another command would never be heard
      const v = ctx.smart ? ctx.smart(a.src, n, got.Q?.field) : n; if (a.src === "servo" && !/^i2c:/.test(v)) return null; return v == null ? null : { field: v };
    }
    return null;
  }
  function matchDef(c, s, m, ctx, depth = 0) {
    const { d, segs } = c, got = {};
    if (c.first && !m.trimStart().startsWith(c.first)) return null;
    const go = (i, pos) => {
      while (s[pos] === " ") pos++;
      if (i === segs.length) { const rest = s.slice(pos).trim(); if (!rest) return { rest: "" }; return d.args.DO ? { rest: rest.replace(/^(?:then|do|[,:])\s*/i, "") } : null; }
      const g = segs[i];
      if (typeof g === "string") { const l = g.toLowerCase(); return at(m, l, pos) ? go(i + 1, pos + l.length) : null; }
      const next = segs[i + 1], ends = [];
      if (typeof next === "string") { const l = next.toLowerCase(); for (let j = pos + 1; j < m.length; j++) if (at(m, l, j)) ends.push(j); }
      else if (next) { for (let j = pos + 1; j < m.length; j++) if (m[j] === " ") ends.push(j); }
      else {
        ends.push(s.length);
        if (d.args.DO) for (const w of [" then ", ", ", ": ", " do "]) { const j = m.indexOf(w, pos); if (j > 0) ends.push(j); }
        if (d.args.DO && depth === 0) for (let j = m.length - 1; j > pos; j--) if (m[j] === " ") ends.push(j);      // "when i see red stop"
      }
      for (const e of ends) {
        const v = arg(d, g.arg, s.slice(pos, e), ctx, depth, got); if (!v) continue;
        got[g.arg] = v;
        const r = go(i + 1, e);
        if (r && r.rest && !next && !/^\s*(then|do|,|:)/i.test(s.slice(e)) && !several(r.rest, ctx, 1)) continue;
        if (r) return r;
      }
      return null;
    };
    const r = go(0, 0); if (!r) return null;
    const fields = {}, inputs = {};
    for (const [k, a] of Object.entries(d.args)) {
      const v = got[k];
      if (v?.field !== undefined) fields[k] = v.field; else if (v?.input) inputs[k] = v.input;
      else if (a.k === "do") continue; else if (["num", "any", "txt"].includes(a.k)) inputs[k] = put(a, null); else if (a.k !== "bool") fields[k] = a.d;
    }
    return { node: make(d.id, fields, inputs), rest: r.rest, d };
  }

  /* ---------- sentences ---------- */
  const last = (n) => { while (n.next) n = n.next.block; return n; };
  const chain = (list) => { list = list.filter(Boolean); for (let i = 0; i < list.length - 1; i++) last(list[i]).next = { block: list[i + 1] }; return list[0] || null; };
  function sentence(line, ctx, depth = 0) {
    const s = tidy(line); if (!s || depth > 8) return null;
    const m = mask(s);
    if (/^remember\s/i.test(s) || /^set\s/i.test(s) || /^[\w ]+=/.test(s)) learn(s, ctx);
    for (const loose of [false, true]) for (const c of compiled) {
      if (c.d.out) continue;
      const r = matchDef(c, s, m, { ...ctx, loose }, 0); if (!r) continue;
      if (r.rest) {
        let body = r.rest, other = null;
        if (r.d.id === "if" || r.d.id === "ifelse") { const mm = mask(body); const i = mm.search(/(?:^|[ ,])(?:else|otherwise)\b/); if (i >= 0) { other = body.slice(i).replace(/^[ ,]*(?:else|otherwise)[ ,]*/i, ""); body = body.slice(0, i).replace(/[ ,]+$/, ""); } }
        const inside = several(body, ctx, depth); if (!inside) continue;
        if (inside.next && (r.d.id === "for_time" || (["while", "until"].includes(r.d.id) && !/(?:\b(?:then|do)|[,:])\s*$/i.test(s.slice(0, s.length - r.rest.length))))) {      // "for 3 seconds drive forward then stop": the stop comes afterwards
          let p = inside; while (p.next && !["stop", "stop_all"].includes(p.next.block.type)) p = p.next.block;
          if (p.next) { r.node.next = p.next; delete p.next; }
        }
        r.node.inputs = { ...(r.node.inputs || {}), DO: { block: inside } };
        if (other) { const e = several(other, ctx, depth); if (!e) continue; r.node.type = "ifelse"; r.node.inputs.ELSE = { block: e }; }
      }
      return r.node;
    }
    return null;
  }
  function several(text, ctx, depth) {   // "stop and turn left, then say hi"
    const one = sentence(text, ctx, depth + 1); if (one && !hasLooseTail(one)) return one;
    const m = mask(text), cuts = [];
    for (const w of [" and then ", " then ", "; ", ", ", " and "]) for (let i = m.indexOf(w); i >= 0; i = m.indexOf(w, i + 1)) cuts.push([i, w.length]);
    for (const [i, n] of cuts.sort((a, b) => a[0] - b[0] || b[1] - a[1])) {
      const a = sentence(text.slice(0, i), ctx, depth + 1); if (!a) continue;
      const b = several(text.slice(i + n), ctx, depth + 1); if (b) return chain([a, b]);
    }
    return one;
  }
  const hasLooseTail = (n) => Object.values(n.inputs || {}).some((i) => i.shadow?.type === "txt" && / (then|and) |, /.test(i.shadow.fields.TEXT));
  function learn(s, ctx) {
    const v = s.match(/^set\s+"?(.+?)"?\s+to\s/i) || s.match(/\bas\s+"?([\w ]+?)"?$/i) || s.match(/^([\w ]+?)\s*=[^=]/) || s.match(/^change\s+"?(.+?)"?\s+by\s/i) || s.match(/^count\s+(?!with)"?(.+?)"?\s+from\s/i);
    if (v && !(MAYBE.has(bare(v[1])) && /^(?:show|learn)\s/i.test(s)) && !notName(v[1]) && !/^pin\b/i.test(v[1]) && !known(v[1].trim(), ctx)) ctx.vars.add(v[1].trim());
  }

  /* ---------- whole programs, structure by indentation ---------- */
  /** Only shapes that exist as blocks: "when" at the very left, nothing after "stop the program". */
  const loadable = (n, top) => {
    for (let b = n; b; b = b.next?.block, top = false) {
      if ((D.DEF[b.type].hat && !top) || (b.type === "stop_all" && b.next)) return false;
      for (const k of ["DO", "ELSE"]) if (b.inputs?.[k]?.block && !loadable(b.inputs[k].block, false)) return false;
    }
    return true;
  };
  function program(text, opts = {}) {
    const ctx = context(opts), errors = [], notes = new Set(); let loop = false;      // loop: the lines being read are repeated
    const lines = text.split("\n").map((raw, i) => ({ no: i + 1, ind: raw.replace(/\t/g, "    ").match(/^ */)[0].length, s: raw.trim() })).map((l) => ({ ...l, blank: !l.s || l.s.startsWith("#") }));
    lines.forEach((l) => { if (!opts.recipe) learn(tidy(l.s), ctx); const f = l.s.match(/^to\s+"?(.+?)"?\s+do\b/i); if (f) ctx.funcs.add(f[1]); });
    const read = (s) => { const n = several(s, ctx, 0); if (n && (opts.strict || (!doubtful(n, s, ctx) && !misread(n, loop)))) return opts.strict ? n : halted(n); if (opts.strict) return null; const u = understand(s, { ...opts, vars: ctx.vars, given: ctx.given, funcs: ctx.funcs, loop, ideas: false }); if (!u.sure) return null; learnFrom(u.node, ctx); if (u.note) notes.add(u.note); return u.node; };
    const hats = new Map(), isHat = (s) => { if (!hats.has(s)) hats.set(s, !!D.DEF[read(s)?.type]?.hat); return hats.get(s); };
    const wrong = (l, s, nested) => errors.push(errors.length >= 4 ? { line: l.no, text: s, ideas: [] } : problem(l, s, { ...opts, vars: ctx.vars, given: ctx.given, funcs: ctx.funcs, loop }, nested));      // the page shows the first 4
    let i = 0;
    const under = (n, ind) => { const was = loop; loop = was || LOOPS.has(n.type); const b = block(ind); loop = was; return b; };
    const block = (minInd) => {
      const out = []; let ifNode = null;
      const ind = lines[i]?.ind ?? 0;
      while (i < lines.length) {
        const l = lines[i];
        if (l.blank) { i++; if (minInd === 0 && l.s === "") { let j = i; while (lines[j]?.blank) j++; if (lines[j] && lines[j].ind === 0 && (!out.length || last(out[out.length - 1]).type === "stop_all" || isHat(lines[j].s))) break; } continue; }
        if (l.ind < minInd || (minInd > 0 && l.ind < ind)) break;
        if (/^(else|otherwise)\b[ :,]*/i.test(l.s) && ifNode) {
          const rest = l.s.replace(/^(else|otherwise)\b[ :,]*/i, ""); i++;
          const parts = [rest ? read(rest) : null];
          if (parts[0] && !loadable(parts[0], false)) parts[0] = null;
          if (rest && !parts[0]) wrong(l, rest, true);
          const n = parts[0] && last(parts[0]), inside = nextInd() > l.ind ? block(l.ind + 1) : null;      // "else if ..." owns the lines under it
          if (inside && n && D.DEF[n.type].args.DO) n.inputs = { ...(n.inputs || {}), DO: { block: chain([n.inputs?.DO?.block, inside]) } }; else parts.push(inside);
          ifNode.type = "ifelse"; const e = chain(parts); if (e) ifNode.inputs = { ...(ifNode.inputs || {}), ELSE: { block: e } }; ifNode = n?.type === "if" ? n : null; continue;
        }
        const node = read(l.s); i++;
        const d = node && D.DEF[node.type], end = node && (d.args.DO ? node : last(node));      // "beep then repeat 3 times" owns the lines under it
        if (!node) { wrong(l, l.s, minInd > 0); if (nextInd() > l.ind) { const inside = block(l.ind + 1); if (inside) out.push(inside); } ifNode = null; continue; }
        if (d.hat && out.length && minInd === 0) { i--; break; }
        if (!loadable(node, minInd === 0) || (out.length && last(out[out.length - 1]).type === "stop_all")) { wrong(l, l.s, minInd > 0); ifNode = null; if (nextInd() > l.ind) block(l.ind + 1); continue; }
        if (D.DEF[end.type].args.DO && nextInd() > l.ind) { const inside = chain([end.inputs?.DO?.block, under(end, l.ind + 1)]); if (inside) end.inputs = { ...(end.inputs || {}), DO: { block: inside } }; }
        ifNode = end.type === "if" ? end : null;
        out.push(node);
        if (d.hat) {      // steps typed under "when ..." without indenting belong to it
          let j = i; while (lines[j]?.s.startsWith("#")) j++;
          if (minInd === 0 && lines[i - 1] === l && !(node.inputs?.DO && last(node.inputs.DO.block).type === "stop_all") && lines[j] && !lines[j].blank && lines[j].ind === l.ind && !isHat(lines[j].s)) { const inside = under(node, 0); if (inside) node.inputs = { ...(node.inputs || {}), DO: { block: chain([node.inputs?.DO?.block, inside]) } }; }
          break;
        }
      }
      return chain(out);
    };
    const nextInd = () => { let j = i; while (lines[j]?.blank) j++; return lines[j] ? lines[j].ind : -1; };
    const tops = [];
    while (i < lines.length) { if (lines[i].blank) { i++; continue; } const before = i, b = block(0); if (b) tops.push(b); if (i === before) i++; }
    return { program: { blocks: { languageVersion: 0, blocks: tops } }, errors, vars: [...ctx.vars], notes: [...notes] };
  }
  /* =====================================================================
     What people really say. Never a silent guess: a result is "sure" only when every word was used.
     ===================================================================== */
  const lc = (s) => String(s).toLowerCase(), esc1 = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), copy = (n) => JSON.parse(JSON.stringify(n));
  const context = (o = {}) => ({ vars: new Set(o.vars || []), given: new Set(o.given || o.vars || []), smart: o.smart, funcs: new Set(o.funcs || []), parts: Array.isArray(o.parts) ? Object.fromEntries(o.parts.map((p) => [p.name, p.pin])) : o.parts || {} });
  const KEEPS = new Set(["drive", "steer"]), ENDLESS = new Set(["forever", "explore", "follow_color", "keep_distance", "follow_wall", "pad_drive", "regulate"]);
  const WHEELS = new Set([...KEEPS, "drive_for", "drive_cm", "turn", "stop", "face", "explore", "follow_color", "keep_distance", "follow_wall", "pad_drive"]);
  /** Every block in a tree, the shadows too. */
  function each(n, fn) { for (; n; n = n.next?.block) { fn(n); for (const i of Object.values(n.inputs || {})) { if (i.block) each(i.block, fn); else if (i.shadow) fn(i.shadow); } } }
  /** "while distance > 30 drive forward": the wheels stop when the loop is over. */
  function halted(n) {
    for (let b = n; b; b = b.next?.block) {
      for (const k of ["DO", "ELSE"]) if (b.inputs?.[k]?.block) halted(b.inputs[k].block);
      if (["while", "until"].includes(b.type) && b.inputs?.DO?.block && rolling(b.inputs.DO.block) && !WHEELS.has(b.next?.block?.type)) b.next = { block: { type: "stop", ...(b.next ? { next: b.next } : {}) } };
    }
    return n;
  }
  const has = (n, set) => { let y = false; each(n, (b) => { if (set.has(b.type)) y = true; }); return y; };
  const learnFrom = (n, ctx) => each(n, (b) => { if (b.type === "var_set" || b.type === "var_change" || b.type === "count") ctx.vars.add(b.fields.V); });

  /* ---------- would one sentence do something else than it says? ---------- */
  const IFS = new Set(["if", "ifelse"]), LOOPS = new Set(["forever", "while", "until", "for_time", "when_every"]);
  const wheels = (n) => { const l = []; for (; n; n = n.next?.block) if (WHEELS.has(n.type)) l.push(n.fields?.W || ""); return l; };      // where the steps drive to
  const nearer = (n, ops = ["<", "<=", "="], typed = "") => { const c = n.inputs?.C?.block, a = c?.type === "compare" && ops.includes(c.fields.OP) && c.inputs?.A?.block; return !!a && ((a.type === "sense" && a.fields.Q === "distance") || (a.type === "lidar" && a.fields.D === "front") || (ABOUT.test(typed) && (["lidar_at", "lidar_near", "lidar_new_at", "person"].includes(a.type) || (a.type === "sense" && a.fields.Q === "person_dist")))); };
  /** "drive forward and if you see a wall stop" looks only once, a second "if" hides in the first, driving backward never brings the thing in front closer. loop: the steps are repeated. */
  function misread(n, loop, typed = "") {
    let going = null;
    for (let b = n; b; b = b.next?.block) {
      const then = b.type === "wait_until" ? !going && b.next?.block : ["if", "ifelse", "while", "when_true"].includes(b.type) && b.inputs?.DO?.block;
      if (then && nearer(b, undefined, typed) && /^forward/.test(wheels(then)[0]) && ABOUT.test(typed)) return true;      // "wait until the distance is 100 then drive forward" does not mean "at most"
      if (going && ((IFS.has(b.type) && !loop) || (b.type === "wait_until" && /^backward/.test(going.fields?.W || "") && nearer(b, undefined, typed)))) return true;
      for (const k of ["DO", "ELSE"]) {
        const first = b.inputs?.[k]?.block; if (!first) continue;
        if (((b.type === "until" && nearer(b, undefined, typed)) || (b.type === "while" && nearer(b, [">", ">="]))) && rolling(first) && /^backward/.test(wheels(first).pop())) return true;
        for (let x = first.next?.block; x; x = x.next?.block) if ((IFS.has(b.type) && IFS.has(x.type)) || (b.type === "for_time" && x.type === "for_time")) return true;
        if (misread(first, loop || LOOPS.has(b.type), typed)) return true;
      }
      if (typed && b.type === "while" && !loop && b.inputs?.C?.block && has(b.inputs.C.block, new Set(["lasting"]))) return true;      // "while you see red for 2 seconds": no at the first look, so it ends at once
      if (WHEELS.has(b.type)) going = KEEPS.has(b.type) ? b : null; else if (/^wait/.test(b.type)) going = null;
    }
    return false;
  }

  /* ---------- was a sentence swallowed by a text or a name? ---------- */
  const CLUE = /\b(?:every|each|times|twice|until|random|when|whenever|between|if|unless|while|then)\b/i;
  const quoted = (t, typed) => typed.replace(/[“”„]/g, '"').includes(`"${t}"`);
  const ABOUT = /\bdistance(?: on the \w+| of (?:the (?:nearest|new) thing|a person|person \S+)| at \S+(?: degrees|°)?)? is \d/i;
  function doubtful(n, typed, ctx) {
    let bad = has(n, new Set(["for_time"])) && /^(?!when the program starts )(?:when|whenever|if|while|repeat while)\s(?:(?!\bthen\b|\bdo\b|[,:]).)+? for \S+ (?:seconds?|minutes?|hours?)[\s,:]+\S/i.test(tidy(typed)); const about = ABOUT.test(typed);
    each(n, (b) => {
      const d = D.DEF[b.type];
      if (about && b.type === "compare" && b.fields.OP === "=" && ["sense", "lidar", "lidar_at", "lidar_near", "lidar_new_at", "person"].includes(b.inputs?.A?.block?.type)) bad = true;      // "the distance is 20" is never exactly 20
      if (LOOSE.has(b) && ["save", "show"].some((x) => has(n, new Set([x]))) && b.fields.TEXT.split(/\s*,\s*|\s+and\s+/i).some((x) => quantity(x))) bad = true;      // "save temperature and wetness" would save these words
      if (LOOSE.has(b)) { const t = b.fields.TEXT, m = t.match(/\b([a-z]{3,7}) \d+(?:\.\d+)? seconds$/i); if (CLUE.test(t) || (m && near(lc(m[1]), "every") === 1)) bad = true; }
      if (b.type === "var_set" && LOOSE.has(b.inputs?.X?.shadow || b)) { const m = b.inputs.X.shadow.fields.TEXT.match(/^(.+?) (?:plus|minus|divided by) /i); if (m && [b.fields.V, ...ctx.vars].some((v) => lc(v) === lc(m[1]))) bad = true; }      // "set score to score plus one"
      if (b.type === "call" && !quoted(b.fields.F, typed) && ![...ctx.funcs].some((f) => lc(f) === lc(b.fields.F)) && (/\s/.test(b.fields.F) || /^(?:nothing|it|that|this|something|so)$/i.test(b.fields.F))) bad = true;
      if (b.type === "var_set" && !ctx.given.has(b.fields.V) && /\sto\s+(?:on|off|[\d.]+\s*(?:%|percent))[\s.!]*$/i.test(typed) && partOf(b.fields.V, ctx, true)) bad = true;      // "set the lamp to 30 %" is the lamp, not something to remember
      for (const [k, a] of Object.entries(d.args)) {
        if (!["name", "smart"].includes(a.k) || a.group === "func") continue;
        const v = String(b.fields?.[k] ?? ""), inner = v.split(/\s+/).slice(1);
        if (!inner.length || quoted(v, typed) || (a.group === "var" && ctx.given.has(v)) || (a.group === "var" && ([...ctx.vars].some((x) => x === v && !typed.trim().endsWith(v)) || !typed.trim().endsWith(v)))) continue;
        if (CLUE.test(v) || (a.group !== "var" && inner.some((w) => STARTS.has(lc(w))))) bad = true;
      }
    });
    return bad;
  }

  /* ---------- other spellings, number words, units ---------- */
  const NUM = Object.keys(P.numbers).join("|"), TEN = Object.keys(P.tens).join("|");
  const NUMWORDS = new RegExp(`\\b(?:(?:(${NUM}|an?) )?(hundred)(?:(?: and)? (?:(${TEN})(?:[- ](${NUM}))?|(${NUM})))?|(${TEN})(?:[- ](${NUM}))?|(${NUM}))\\b`, "gi");
  const AND_HALF = new RegExp(`\\b(${NUM}|an?|\\d+) and a half\\b`, "gi");
  const word = (w) => (w ? P.numbers[lc(w)] ?? P.tens[lc(w)] ?? 1 : 0);
  const norm = (text) => outsideQuotes(text.replace(/[“”„]/g, '"'), (s) => {
    for (const [a, b] of P.clean) s = s.replace(a, b);
    s = s.replace(AND_HALF, (_, w) => String((/^\d/.test(w) ? +w : word(w)) + 0.5)).replace(/\bonce$/i, "1 times").replace(/\btwice\b/gi, "2 times")
      .replace(NUMWORDS, (_, h, hundred, t1, u1, v1, t2, u2, v2) => String(hundred ? (h ? word(h) : 1) * 100 + word(t1) + word(u1) + word(v1) : word(t2) + word(u2) + word(v2)));
    for (const [a, b] of P.units) s = s.replace(a, b);
    return units(s).replace(/\bforward[- ](left|right)\b/gi, "forward-$1").replace(/\s+/g, " ");
  }).replace(/[\s.:;!?]+$/, "").trim();
  function strip(s) {   // "please ... now"
    s = s.replace(/[\s.:;!?]+$/, "").trim(); for (let b; b !== s;) { b = s; s = s.replace(P.before, ""); } return s;
  }
  const stripEnd = (s) => { for (let b; b !== s;) { b = s; s = s.replace(P.after, ""); } return s; };

  /* ---------- strict reading, without side effects ---------- */
  const strict = (s, ctx, plain) => {
    let r = ctx.seen?.get(s);
    if (r === undefined) {
      const n = several(s, { ...ctx, vars: new Set(ctx.vars) }, 0); r = null;
      if (n && !doubtful(n, s, ctx) && loadable(n, true)) { r = { n: halted(n), loose: [] }; each(n, (b) => { if (LOOSE.has(b)) r.loose.push(b.fields.TEXT); }); }
      ctx.seen?.set(s, r);
    }
    return r && !(plain && r.loose.length) ? { n: copy(r.n), loose: r.loose } : null;
  };
  /** Sentences of the tables: one or more lines of block language. */
  const lines = (text, ctx) => { const r = program(text, { vars: ctx.vars, smart: ctx.smart, funcs: ctx.funcs, strict: true, recipe: true }); if (r.errors.length || r.program.blocks.blocks.length !== 1) return null; let loose = false; const n = r.program.blocks.blocks[0]; each(n, (b) => { if (LOOSE.has(b)) loose = true; }); return loose ? null : n; };

  /* ---------- driving and turning, words in any order ---------- */
  function moveSentence(t, rotate) {
    if (t.includes('"')) return null;
    let s = ` ${lc(t).replace(/[,]/g, " ").replace(/\s+/g, " ").replace(/ /g, "  ")} `.replace(/ {3,}/g, "  "), way = null, speed = null, bit = false, cm = null, sec = null, deg = null;
    const flat = () => { s = ` ${s.trim().replace(/\s+/g, " ")} `; }; flat();
    const take = (r) => { const m = s.match(r); if (m) { s = s.replace(r, " "); flat(); } return m; };
    let turning = false;
    if (take(/^ (?:reverse|back (?:up|off)) /)) way = "backward";
    else if (take(/^ (?:slowly |carefully |quickly )?(?:(?:start|keep|keep on|continue)(?: to)? )?(?:turn|rotate|turning|rotating) /) && !/slowly|carefully|quickly/.test(t.split(/turn|rotat/i)[0])) turning = true;
    else { const m = take(/^ (slowly |carefully |quickly )?(?:(?:start|keep|keep on|continue)(?: to)? )?(?:drive|driving|go|going|move|moving|run|walk|ride|roll) /); if (!m && !/^ (?:forwards?|backwards?) \d/.test(s)) return null; if (m?.[1]) s = ` ${m[1]}${s.trim()} `; if (/^ go $/i.test(` ${lc(t)} `)) return null; }
    for (const [r, v] of P.speeds) { const m = take(r); if (m) { if (speed != null) return null; speed = v || +m[1]; } }
    if (take(P.bit)) bit = true;
    let m; if ((m = take(/ (?:for |by |about )?(\d+(?:\.\d+)?) cm /))) cm = +m[1];
    if ((m = take(/ (?:for |during )?(\d+(?:\.\d+)?) seconds /))) sec = +m[1];
    if ((m = take(/ (?:by |about )?(\d+(?:\.\d+)?) degrees /))) deg = +m[1];
    for (const [w, r] of P.ways) if (take(r)) { if (way) return null; way = w; }
    if (turning && deg == null && (m = take(/ (?:by )?(\d+(?:\.\d+)?) /))) deg = +m[1];
    while (take(P.filler));
    if (s.trim()) return null;
    if ([cm, sec, deg, bit || null].filter((x) => x != null).length > 1 || (speed != null && (speed < 0 || speed > 100))) return null;
    const side = way === "left" || way === "right", keep = /^(?:\w+ly )?(?:keep|continue|start) /i.test(t);
    if (turning || (side && (deg != null || bit))) {
      if (!side && !(rotate && !way)) return null;
      if (rotate && deg == null && cm == null && !bit && sec == null) return `drive ${way || "left"} at ${speed ?? 30} %`;      // "turn left until ..."
      if (cm != null || !side) return null;
      if (sec != null) return `drive ${way} at ${speed ?? 50} % for ${sec} seconds`;
      if (keep && deg == null && !bit) return `drive ${way} at ${speed ?? 50} %`;
      return speed != null ? null : `turn ${way} ${deg ?? (bit ? 20 : 90)} degrees`;
    }
    if (deg != null) return null;
    if (bit) cm = 15;
    if (cm != null) return side || /-/.test(way || "") ? null : `drive ${way || "forward"} ${cm} cm at ${speed ?? 50} %`;
    return `drive ${way || "forward"} at ${speed ?? 50} %${sec != null ? ` for ${sec} seconds` : ""}`;
  }

  /* ---------- lamps and other named parts ---------- */
  const isLamp = (k) => lc(k).split(/[^\p{L}\p{N}]+/u).some((w) => P.lamps.includes(w));
  function partOf(name, ctx, lampToo) {
    const n = lc(name).replace(/^(?:the|my|a|an) /, ""), parts = Object.entries(ctx.parts), own = parts.find(([k]) => lc(k) === n); if (own) return { pin: own[1], name };
    if (!lampToo || !P.lamps.includes(n)) return null;
    const lamps = parts.filter(([k]) => isLamp(k));
    if (lamps.length === 1) return { pin: lamps[0][1], name, note: `I used “${lamps[0][0]}” on pin ${lamps[0][1]}.` };
    if (lamps.length || parts.some(([, p]) => +p === 11)) return null;      // which one? or pin 11 is something else
    return { pin: 11, name, note: "I used pin 11. Change it in the block if your LED is elsewhere." };
  }
  function partSentence(t, ctx) {
    let m, p; const on = (x) => lc(x), done = (text) => ({ text, note: p.note, eaten: [p.name] });
    if ((m = t.match(/^(?:turn|switch|put|set) (.+?) (?:to )?(on|off)(?: for (\d+(?:\.\d+)?) seconds)?$/i)) && (p = partOf(m[1], ctx, true))) m = [0, m[2], 0, m[3]];
    else if ((m = t.match(/^(?:turn|switch|put) (on|off) (.+?)(?: for (\d+(?:\.\d+)?) seconds)?$/i)) && (p = partOf(m[2], ctx, true))); else m = null;
    if (m) return done(`turn pin ${p.pin} ${on(m[1])}${m[3] ? `\nwait ${m[3]} seconds\nturn pin ${p.pin} ${on(m[1]) === "on" ? "off" : "on"}` : ""}`);
    if ((m = t.match(/^(?:blink|flash) (.+?)(?: (\d+) times)?$/i)) && (p = partOf(m[1], ctx, true))) return done(`blink pin ${p.pin} ${m[2] || 5} times`);
    if ((m = t.match(/^(?:dim|set) (.+?) to (\d+(?:\.\d+)?) %$/i)) && (p = partOf(m[1], ctx, true))) return done(`set pin ${p.pin} to ${m[2]} %`);
    if ((m = t.match(/^(?:toggle|switch) (.+?)(?: over)?$/i)) && (p = partOf(m[1], ctx, true))) return done(`toggle pin ${p.pin}`);
    if ((m = t.match(/^buzz (.+)$/i)) && (p = partOf(m[1], ctx))) return done(`buzz pin ${p.pin}`);
    if ((m = t.match(/^(?:turn|move|set) (.+?) to (\d+(?:\.\d+)?) degrees$/i)) && (p = partOf(m[1], ctx))) return done(`move servo ${p.pin} to ${m[2]} degrees`);
    return null;
  }

  /* ---------- conditions ---------- */
  function conditionText(c, ctx, notes, eaten) {
    let s = norm(c);
    for (const [a, b, note] of P.conditions) s = outsideQuotes(s, (x) => x.replace(a, (...m) => { if (note) notes.push(note); return typeof b === "string" ? b.replace(/\$(\d)/g, (_, i) => m[i] || "") : b(...m); }));
    s = s.replace(/screen button "([^"]*)" is pressed|"([^"]*)" button on (?:the )?screen is pressed/gi, (_, a, b) => `screen button "${a ?? b}" is pressed`);
    for (const [name, pin] of Object.entries(ctx.parts)) s = outsideQuotes(s, (x) => x.replace(new RegExp(`(?<![\\p{L}\\p{N}])(?:the |my )?${esc1(name)}(?: button)? is (pressed|on|off)(?![\\p{L}\\p{N}])`, "giu"), (m, w) => { eaten.push(name); return lc(w) === "pressed" ? `button on pin ${pin} is pressed` : lc(w) === "on" ? `pin ${pin} is on` : `not pin ${pin} is on`; }));
    return s;
  }
  const HEAD = { when: /^(?:when|whenever|as soon as|once|each time|every time|any time|the moment)\s/i, if: /^(?:only )?if\s/i, while: /^(?:repeat )?(?:while|as long as)\s/i, until: /^(?:repeat )?until\s/i, every: /^(?:every|each)\s/i, repeat: /^(?:repeat|do)\s(?=.*\btimes$|.*\btwice$)/i, for: /^for\s/i, forever: /^(?:forever|always|repeat forever|all the time)$/i, after: /^after\s/i };
  /** "when i see a wall" -> the empty block, or for "after 5 seconds" the wait block. */
  function head(text, ctx) {
    const kind = Object.keys(HEAD).find((k) => HEAD[k].test(text)); if (!kind) return null;
    const rest = text.replace(HEAD[kind], "").trim(), notes = [], eaten = [], tries = [];
    if (["when", "if", "while", "until"].includes(kind)) {
      const w = { when: ["when", "whenever"], if: ["if"], while: ["repeat while"], until: ["repeat until"] }[kind];
      for (const x of w) tries.push([`${x} ${rest}`, 0]);
      const c = conditionText(rest, ctx, notes, eaten); for (const x of w) tries.push([`${x} ${c}`, 1]);
    } else {
      const r = kind === "forever" ? "" : norm(text).replace(HEAD[kind], "").trim(), m = r.match(/^(\d+(?:\.\d+)?) (seconds|times)$/), sec = m?.[2] === "seconds";
      if (kind === "after") return sec ? { kind, n: strict(`wait ${m[1]} seconds`, ctx)?.n, notes, eaten } : null;
      const t = kind === "forever" ? "forever" : kind === "repeat" ? m && !sec && `repeat ${m[1]} times` : sec && +m[1] > 0 && (kind === "every" ? `every ${m[1]} seconds` : `for ${m[1]} seconds`); if (!t) return null;
      tries.push([t, 0]);
    }
    for (const [t, own] of tries) {
      const n = strict(`${t}, stop the program`, ctx, true)?.n, b = n?.inputs?.DO?.block; if (!b || b.type !== "stop_all" || b.next || n.next) continue;
      delete n.inputs.DO; if (!Object.keys(n.inputs).length) delete n.inputs; return { kind, n, notes: own ? notes : [], eaten: own ? eaten : [] };
    }
    return null;
  }
  const waitFor = (kindText, ctx) => { const h = head(`until ${kindText}`, ctx); return h && { n: { type: "wait_until", inputs: h.n.inputs }, notes: h.notes, eaten: h.eaten }; };

  /* ---------- the parts of a sentence ---------- */
  const got = (n, ...from) => n && { n, notes: [...new Set(from.flatMap((x) => x?.notes || []))], eaten: from.flatMap((x) => x?.eaten || []) };
  const JOINED = /\b(?:and|then)\b|[,;]/i;
  const single = (n) => !n.next, multi = (n) => { while (!n.next && n.inputs?.DO?.block) n = n.inputs.DO.block; return !!n.next; };      // more than one step, also inside "if ..."
  const rolling = (n) => { let y = false; for (; n; n = n.next?.block) if (WHEELS.has(n.type)) y = KEEPS.has(n.type); return y; };      // still driving after these steps?
  const deepest = (n) => { n = last(n); return n.inputs?.DO?.block ? deepest(n.inputs.DO.block) : n; }, moving = (n) => { let y = false; each(n, (b) => { if (WHEELS.has(b.type) && b.type !== "stop") y = true; }); return y; };
  function inside(h, b, ctx) {   // put the steps b into the block h
    if (!b || !loadable(b.n, false)) return null;
    const k = h.kind, endless = has(b.n, ENDLESS), keeps = KEEPS.has(last(b.n).type);
    if (k === "after") return endless || !h.n ? got(h.n && chain([h.n, b.n]), h, b) : got(chain([h.n, b.n]), h, b);
    if (endless && ["every", "repeat", "until", "while"].includes(k)) return null;      // would never come back to check
    if (k === "repeat" && keeps && single(b.n)) return null;                            // driving on 3 times means nothing
    const n = h.n; n.inputs = { ...(n.inputs || {}), DO: { block: b.n } };
    return got((k === "until" || k === "while") && rolling(b.n) ? chain([n, { type: "stop" }]) : n, h, b);
  }
  function parts(text) {   // places outside quotes where a sentence can be split
    const m = mask(text), out = []; for (let i = 1; i < m.length; i++) if (m[i] === " " || m[i] === "," || m[i] === ":") out.push(i); return { m, out };
  }
  function leading(s, ctx, memo) {
    if (!/^(?:when|as soon|once|each|every|any time|the moment|only if|if|while|as long|until|repeat|do|for|forever|always|all the time|after)/i.test(s) && !/^\S+ times\s|^twice\s/i.test(s)) return null;
    if (/^\S+ times\s|^twice\s/i.test(s)) s = "repeat " + s;
    const whole = head(s.replace(/[\s,]*(?:then|do)?$/i, ""), ctx); if (whole && whole.kind !== "after") return got(whole.n, whole);
    const { m, out } = parts(s), clear = out.filter((i) => /^(?:, | then |: | do )/.test(m.slice(i, i + 6))), at0 = [...clear, ...out.filter((i) => !clear.includes(i)).reverse()];
    for (const i of at0) {
      const b = s.slice(i).replace(/^[\s,:]*(?:(?:then|do)\s+(?!\S+$|nothing))?/i, "").replace(/^(?:then|do)\s+(?=\S)/i, (x) => (/^then/i.test(x) ? "" : x)).trim(), h = b && head(s.slice(0, i).replace(/[\s,:]+$/, ""), ctx); if (!h) continue;
      if (["when", "if", "while"].includes(h.kind) && h.node?.type !== "when_start" && h.n?.type !== "when_start" && !clear.includes(i) && /^for\s/i.test(b)) break;      // "when nobody is here for 10 minutes turn off the light": after ten minutes, not for ten minutes
      if (h.kind === "if") {
        const mm = mask(b), j = mm.search(/(?:^|[ ,])(?:else|otherwise|if not)\b/);
        if (j > 0) {
          const y = inside(h, U(b.slice(0, j).replace(/[ ,]+$/, ""), ctx, memo), ctx), e = U(b.slice(j).replace(/^[ ,]*(?:else|otherwise|if not)[ ,]*/i, ""), ctx, memo);
          if (y && e && loadable(e.n, false)) { y.n.type = "ifelse"; y.n.inputs.ELSE = { block: e.n }; return got(y.n, y, e); } continue;
        }
      }
      const body = U(b, ctx, memo); if (!body) continue;
      let tail = null; if (["for", "while", "until"].includes(h.kind)) for (let p = body.n; p.next; p = p.next.block) if (["stop", "stop_all"].includes(p.next.block.type)) { tail = p.next.block; delete p.next; break; }      // "for 3 seconds drive forward then stop"
      const r = inside(h, body, ctx); if (r) return tail ? got(chain([r.n, last(r.n).type === "stop" && tail.type === "stop" ? tail.next?.block : tail]), r) : r;
    }
    return null;
  }
  const TRAIL = /\b(?:when|whenever|as soon as|each time|every time|if|only if|while|as long as|until|every|for|after|forever|all the time|always)\b/g;
  function trailing(s, ctx, memo) {
    const m = mask(s), joined = (x) => JOINED.test(mask(x).replace(/\u0001/g, " ")); let t;
    const turned = s.match(/^(?:when|whenever|as soon as|if) (.+?)(?:,? then|,)? (alert|warn|notify|tell) me$/i); if (turned) s = `${turned[2]} me when ${turned[1]}`;      // "when the plant is dry warn me"
    const alert = s.match(/^(?:alert|warn|notify|tell) me (?:when|if|as soon as|whenever) (.+)$/i);
    if (alert) { const h = head("when " + alert[1], ctx); if (h) return inside(h, { n: { type: "notify", inputs: { X: { shadow: txtNode(alert[1].replace(/"/g, "'")) } } }, notes: [], eaten: [alert[1]] }, ctx); }
    if ((t = m.match(/^(.+?),? (\S+ times|twice|once)$/))) {
      const x = s.slice(0, t[1].length), h = head("repeat " + s.slice(m.length - t[2].length), ctx), b = h && (U(x, ctx, memo) || (/^do /i.test(x) && U(x.slice(3), ctx, memo)));
      if (b) return joined(x) && multi(b.n) ? null : inside(h, b, ctx);      // "beep and turn left 3 times": which of them?
    }
    for (const k of [...m.matchAll(TRAIL)].reverse()) {
      if (!k.index) continue;
      const x = s.slice(0, k.index).replace(/[\s,]+$/, ""), c = s.slice(k.index); if (!x || /\b(?:and|then|or|but|repeat|wait|not)$/i.test(x)) continue;
      let other = null, ct = c; if (/^(?:only )?if\b/i.test(c)) { const j = mask(c).search(/[ ,](?:else|otherwise)\b/); if (j > 0) { other = c.slice(j).replace(/^[ ,]*(?:else|otherwise)[ ,]*/i, ""); ct = c.slice(0, j).replace(/[ ,]+$/, ""); } }
      const h = head(ct, ctx); if (!h) continue;
      if (h.kind === "until") {
        const spin = moveSentence(stripEnd(strip(norm(x))), true), b = spin ? { n: lines(spin, ctx), notes: / left /.test(spin) && !/\bleft\b/i.test(x) ? ["I turn left. You can change it in the block."] : [], eaten: [] } : U(x, ctx, memo); if (!b?.n) continue;
        if (KEEPS.has(last(b.n).type) && single(b.n)) return got(chain([b.n, { type: "wait_until", inputs: h.n.inputs }, { type: "stop" }]), b, h);
        if (has(b.n, KEEPS) || has(b.n, ENDLESS) || last(b.n).type === "stop" || (joined(x) && b.n.next)) return null;
        return inside(h, b, ctx);
      }
      const b = U(x, ctx, memo); if (!b) continue;
      if (joined(x) && b.n.next && (["if", "for", "while", "after"].includes(h.kind) || / then\b/i.test(x) || KEEPS.has(b.n.type) || ENDLESS.has(b.n.type))) return null;      // which steps belong to it?
      if (joined(x) && multi(b.n) && (IFS.has(b.n.type) || ["if", "for", "while", "after"].includes(h.kind))) return null;      // "if you see red stop and take a photo every 5 seconds"
      if (h.kind === "for") {
        if (b.n.type === "pin_blink" && single(b.n)) b.n.inputs.N = { shadow: numNode(1) };
        else if (!has(b.n, ENDLESS) && !b.n.next) continue;
        if (last(b.n).type === "forever") continue;
      }
      if (h.kind === "when" && (joined(x) || /\. /.test(mask(x))) && moving(b.n) && /^stop/.test(deepest(b.n).type)) return null;      // "turn left and stop when you see red"
      const r = inside(h, b, ctx); if (!r) continue;
      if (other) { const e = U(other, ctx, memo); if (!e || !loadable(e.n, false)) continue; r.n.type = "ifelse"; r.n.inputs.ELSE = { block: e.n }; return got(r.n, r, e); }
      return r;
    }
    return null;
  }
  function sequence(s, ctx, memo) {
    const m = mask(s), cuts = [];
    for (const w of [", and then ", " and then ", ", then ", " after that ", " then ", "; ", ". ", ", and ", ", ", " and ", " & "]) for (let i = m.indexOf(w); i >= 0; i = m.indexOf(w, i + 1)) cuts.push([i, w.length]);
    for (const [i, len] of cuts.sort((a, b) => a[0] - b[0] || b[1] - a[1])) {
      const a = U(s.slice(0, i), ctx, memo), bt = s.slice(i + len).trim(); if (!a || !bt || D.DEF[a.n.type].hat || has(a.n, ENDLESS) || last(a.n).type === "stop_all") continue;
      const going = KEEPS.has(last(a.n).type), and = !/then|that/.test(m.slice(i, i + len)), cond = bt.match(/^(.+?),? (?:when|as soon as) (.+)$/i);
      if (going && cond) {   // "drive forward and stop when you see red"
        const x = U(cond[1], ctx, memo), w = x && WHEELS.has(x.n.type) && !D.DEF[x.n.type].hat && waitFor(cond[2], ctx); if (w) return got(chain([a.n, w.n, x.n]), a, w, x);
      }
      if (and && /and|&/.test(m.slice(i, i + len)) && IFS.has(last(a.n).type) && !/^(?:only )?if\b/i.test(strip(s))) return null;      // "stop if something is close and turn left"
      const b = U(bt, ctx, memo); if (!b || D.DEF[b.n.type].hat) continue;
      if (b.n.type === "until" && /^(?!repeat|until)/i.test(bt) && going) { if (has(b.n, WHEELS)) continue; return got(chain([a.n, b.n, { type: "stop" }]), a, b); }
      if (and && b.n.type === "repeat" && /(?:times|twice)$/i.test(bt)) return null;                                     // which steps are repeated?
      if (["if", "ifelse"].includes(b.n.type) && !/^(?:only )?if\b/i.test(bt) && (and || going)) return null;             // "drive forward and stop if ..." would look only once
      if (going && and && /\bfor \S+(?: \S+)?$/i.test(bt) && !has(b.n, WHEELS)) return null;                              // "drive and beep for 2 seconds"
      if (b.n.type === "stop" && last(a.n).type === "stop") { if (!b.n.next) return got(a.n, a, b); b.n = b.n.next.block; }      // "drive until ... then stop"
      return got(chain([a.n, b.n]), a, b);
    }
    return null;
  }

  /** Understand a sentence with every word used, or null. */
  function U(text, ctx, memo) {
    const raw = strip(text), key = raw; if (!raw) return null;
    if (memo.has(key)) { const r = memo.get(key); return r && { ...r, n: copy(r.n) }; }
    if (memo.size > 1500) return null;
    memo.set(key, null);
    const r = understandPart(raw, ctx, memo); memo.set(key, r); return r && { ...r, n: copy(r.n) };
  }
  function understandPart(raw, ctx, memo) {
    const as = strict(raw, ctx); let n = as?.n;
    if (n) {
      const texts = as.loose;
      const cut = texts.length && raw.endsWith(texts[texts.length - 1]) ? [...mask(raw).matchAll(/ and |, /g)].some((x) => U(raw.slice(x.index + x[0].length).replace(/^(?:don['’]?t|do not|never) /i, ""), ctx, memo)) : false;      // "say hello and dance"
      if (!cut) return { n, notes: [], eaten: texts, strict: true };
    }
    const own = [...ctx.funcs].find((f) => lc(f) === lc(raw)); if (own) return { n: { type: "call", fields: { F: own } }, notes: [], eaten: [own] };
    const s = stripEnd(raw), t = norm(s);
    if (s !== raw && (n = strict(s, ctx, true)?.n)) return { n, notes: [], eaten: [] };
    if ((n = strict(t, ctx, true)?.n)) return { n, notes: [], eaten: [] };
    const wait = t.match(/^wait (?:until|till) (.+)$/i); if (wait) { const w = waitFor(wait[1], ctx); if (w) return w; }
    const part = partSentence(t, ctx); if (part && (n = lines(part.text, ctx))) return { n, notes: part.note ? [part.note] : [], eaten: part.eaten };
    for (const [a, b, note] of P.table) { const m = t.match(a), x = m && lines(typeof b === "string" ? b.replace(/\$(\d)/g, (_, i) => m[i] || "") : b(m), ctx); if (x) return { n: x, notes: note ? [note] : [], eaten: [] }; }
    const go = moveSentence(t); if (go && (n = lines(go, ctx))) return { n, notes: [], eaten: [] };
    return leading(s, ctx, memo) || sequence(s, ctx, memo) || trailing(s, ctx, memo);
  }

  /* ---------- the last check: the directions and numbers that were typed ---------- */
  const OPPOSITE = { left: "right", right: "left", forward: "backward", backward: "forward" };
  function typedInfo(text, eaten = []) {
    let s = norm(text.replace(/"[^"]*"/g, " ")); for (const e of eaten) s = s.replace(new RegExp(esc1(norm(e)), "i"), " ").replace(new RegExp(esc1(e), "i"), " ");
    s = lc(stripEnd(s)).replace(/\bstraight (?=back|ahead|forward|on\b)/g, "").replace(/\bfront\b/g, " ");
    const dirs = [...s.matchAll(/\b(left|right|forwards?|ahead|straight|forth|backwards?|back|reverse)\b/g)].map((m) => ({ left: "left", right: "right" }[m[1]] || (/^(?:back|rev)/.test(m[1]) ? "backward" : "forward")));
    return { text: s, dirs, nums: [...s.matchAll(/(?<![\w.])(\d+(?:\.\d+)?)(?: (%|cm|degrees|seconds|times|hz))?/g)].map((m) => ({ v: +m[1], u: m[2] || "" })), not: /\b(?:not|never|without|unless|instead)\b/.test(s) };
  }
  function madeOf(n) {
    const dirs = [], nums = []; const val = (b, k) => b.inputs?.[k]?.block ? null : +(b.inputs?.[k]?.shadow?.fields?.NUM ?? 0);
    each(n, (b) => {
      if (["drive", "drive_for", "drive_cm"].includes(b.type)) dirs.push(...b.fields.W.split("-"));
      if (["turn", "follow_wall"].includes(b.type)) dirs.push(b.fields.W);
      if (b.type === "lidar") dirs.push({ left: "left", right: "right", back: "backward", front: "" }[b.fields.D] || "");
      if (b.type === "steer") { const f = val(b, "F"), r = val(b, "R"); dirs.push(f > 0 ? "forward" : f < 0 ? "backward" : "", r > 0 ? "right" : r < 0 ? "left" : ""); }
      for (const v of Object.values(b.fields || {})) for (const m of String(v).matchAll(/\d+(?:\.\d+)?/g)) nums.push(+m[0]);
    });
    return { dirs: dirs.filter(Boolean), nums };
  }
  const opposes = (typed, made) => made.dirs.some((d) => typed.dirs.includes(OPPOSITE[d]) && !typed.dirs.includes(d));
  function complete(r, text) {
    const t = typedInfo(text, r.eaten), m = madeOf(r.n), d = [...m.dirs];
    for (const x of t.dirs) { const i = d.indexOf(x); if (i < 0) return false; d.splice(i, 1); }
    return t.nums.every((x) => m.nums.some((y) => Math.abs(x.v - y) < 0.011));
  }

  /* ---------- typing mistakes ---------- */
  /** Steps from one word to the other: one letter more, less, different, or two neighbours swapped. */
  function near(a, b) {
    if (Math.abs(a.length - b.length) > 2) return 9;
    let p2 = [], p = [...Array(b.length + 1).keys()];
    for (let i = 1; i <= a.length; i++) { const c = [i]; for (let j = 1; j <= b.length; j++) { c[j] = Math.min(p[j] + 1, c[j - 1] + 1, p[j - 1] + (a[i - 1] !== b[j - 1])); if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) c[j] = Math.min(c[j], p2[j - 2] + 1); } p2 = p; p = c; }
    return p[b.length];
  }
  const split = (s) => lc(s).split(/[^\p{L}]+/u).filter(Boolean);
  const VOCAB = new Set(split([...D.DEFS.flatMap((d) => [d.text.replace(/\{\w+\}/g, " "), ...(d.also || []).map((a) => a.replace(/\{\w+\}/g, " ")), ...Object.values(d.args).filter((a) => a.k === "opt").flatMap((a) => a.opts.map((o) => o[0]))]), ...Object.values(SAME).flat(), P.COLOR.replace(/\|/g, " ")].join(" ")).concat(split("around square circle dance photo picture lamp light obstacles something slowly temperature ball twice")).filter((w) => w.length > 2));
  const KNOWN = new Set([...VOCAB, ...P.known, ...P.small, ...Object.keys(P.numbers), ...Object.keys(P.tens), "hundred", "percent", "centimeter", "centimeters", "degree", "second", "minute", "hour", "time"]);
  function repairs(text, ctx) {
    const mine = [...ctx.vars, ...ctx.funcs, ...Object.keys(ctx.parts)].flatMap(split), pool = [...new Set([...VOCAB, ...mine])]; let out = [""], fixed = 0, many = false;
    for (const tok of text.split(/("[^"]*"|\p{L}+)/u)) {
      const w = lc(tok); let c = [tok];
      if (w.length >= 4 && !tok.startsWith('"') && /^\p{L}+$/u.test(tok) && !KNOWN.has(w) && !KNOWN.has(w.replace(/s$/, "")) && !mine.includes(w)) {
        const f = pool.filter((v) => near(w, v) <= (w.length >= 7 && v.length >= 6 ? 2 : 1)), best = Math.min(...f.map((v) => near(w, v))), l = f.filter((v) => near(w, v) === best).slice(0, 5); if (l.length) { c = l; fixed++; if (l.length > 1) many = true; }
      }
      out = out.flatMap((o) => c.map((x) => o + x)); if (out.length > 30) return { list: [], best: text };
    }
    return { list: fixed ? out : [], best: fixed && !many ? out[0] : text };
  }

  /* ---------- did you mean ...? ---------- */
  const wordsOf = (n) => (D.DEF[n.type].out ? D.toWords({ blocks: { blocks: [{ type: "say", inputs: { X: { block: n } } }] } }).trim().slice(4).replace(/^\((.*)\)$/s, "$1") : D.toWords({ blocks: { blocks: [n] } }).trim());
  const UNIT = { "%": "%", cm: "cm", degrees: "degrees", seconds: "seconds", times: "times", hz: "hz" };
  /** The block of a search hit with the numbers, colours and directions that were typed. */
  function filled(d, info, dir) {
    const segs = D.segments(d.text), nums = info.nums.map((x) => ({ ...x })), fields = {}, inputs = {}, numArgs = [];
    const unit = (k) => { const nxt = segs[segs.findIndex((x) => x.arg === k) + 1]; return UNIT[lc(typeof nxt === "string" ? nxt.split(/[ ,]/)[0] : "")] || ""; };
    for (const [k, a] of Object.entries(d.args)) {
      if (a.k === "do") continue;
      if (a.k === "bool") inputs[k] = { block: make("compare", { OP: "<" }, { A: put({ k: "any", d: 0 }, make("sense", { Q: "distance", SRC: "auto" }, {})), B: put({ k: "any", d: 10 }, numNode(info.nums[0]?.v ?? 20)) }) };
      else if (["num", "any", "txt"].includes(a.k)) { inputs[k] = put(a, null); if (a.k === "num") numArgs.push(k); }
      else if (a.k === "opt") {
        const values = a.opts.map((o) => o[1]), sided = values.includes("left") || values.includes("forward");
        if (sided && dir) { if (!values.includes(dir)) return null; fields[k] = dir; continue; }
        const o = sided ? null : a.opts.find((o) => (" " + info.text.replace(/[^\p{L}\p{N}]+/gu, " ") + " ").includes(` ${lc(o[0])} `)); fields[k] = o ? o[1] : a.d;
      } else fields[k] = a.d;
    }
    for (const same of [true, false]) for (const k of numArgs) { if (inputs[k].done) continue; const i = nums.findIndex((x) => (same ? x.u && x.u === unit(k) : !x.u)); if (i >= 0) { inputs[k] = { ...put(d.args[k], numNode(nums[i].v)), done: true }; nums.splice(i, 1); } }
    for (const i of Object.values(inputs)) delete i.done;
    return { node: make(d.id, fields, inputs), left: nums.length };
  }
  const DIRWORD = /^(?:left|right|forwards?|ahead|straight|backwards?|back|reverse)$/;
  function ideasFor(text, ctx, memo, best) {
    const out = [], info = typedInfo(best), t = stripEnd(strip(norm(text)));
    const pins = Object.entries(ctx.parts), typedPin = (p) => info.nums.some((x) => x.v === +p) || pins.some(([k, v]) => +v === +p && info.text.includes(lc(k)));
    const lampy = pins.length && new RegExp(`\\b(?:${P.lamps.join("|")})\\b`).test(info.text), stopping = /\b(?:stop|halt)/.test(info.text), moves = (n) => { let y = false; each(n, (b) => { if (WHEELS.has(b.type) && b.type !== "stop") y = true; }); return y; };
    const add = (n, asked) => {      // "do not turn left" never offers to turn left, "stop beeping" never offers to drive
      if (!n || misread(n, ctx.loop) || opposes(info, madeOf(n)) || (!asked && ((info.not || /^(?:stop|halt)/.test(info.text)) && moves(n))) || (!asked && info.not && stopping && has(n, new Set(["stop", "stop_all"])))) return;
      let taken = false; each(n, (b) => { if (/^(?:pin_(?!read|button)|buzzer|servo)/.test(b.type) && pins.some(([k, v]) => +v === +b.fields.P && !(lampy && isLamp(k))) && !typedPin(b.fields.P)) taken = true; }); if (taken) return;      // that pin is another part
      const words = wordsOf(n); if (!out.some((x) => x.words === words)) out.push({ node: n, words });
    };
    const lit = several(text, { ...ctx, vars: new Set(ctx.vars) }, 0); if (lit && lit.type !== "call" && !D.DEF[lit.type].hat) { let l = false; each(lit, (b) => { if (LOOSE.has(b)) l = true; }); if (l) add(copy(lit)); }      // the words exactly as a text
    if (lampy) for (const [k] of pins) if (isLamp(k)) { const u = U(t.replace(new RegExp(`(?:\\b(?:the|my|a) )?\\b(?:${P.lamps.join("|")})\\b`, "i"), k), ctx, memo); if (u) add(u.n, true); }
    for (const base of best === text ? [t] : [t, stripEnd(strip(norm(best)))]) for (const [a, b] of P.ask) {
      const m = base.match(a); if (!m) continue;
      for (const x of typeof b === "function" ? b(m) : b) { const r = U(base.replace(a, (...g) => x.replace(/\$(\d)/g, (_, i) => (typeof g[i] === "string" ? g[i] : ""))).replace(/\s+/g, " "), ctx, memo); if (r) add(r.n, true); }
      if (out.length > 1) break;
    }
    const words = split(best.replace(/"[^"]*"/g, " ")).filter((w) => !P.small.includes(w)), dirs = [...new Set(info.dirs)], plain = words.filter((w) => !DIRWORD.test(w)), unknown = plain.some((w) => !KNOWN.has(w)), asked = out.length;
    const hits = search(plain.join(" ") || (dirs.length ? "turn drive" : "")).filter((d) => d.cat !== "pins" || !/\bturn\b/.test(info.text) || /\b(?:on|off|pin|led|lamp|light|servo|fan|switch)\b/.test(info.text)).slice(0, 6), list = [];
    for (const d of hits) {
      if (d.op || d.hideWords || d.id === "def" || d.id === "motor_pins" || (d.id === "call" && !ctx.funcs.size) || (d.id === "steer" && dirs.length)) continue;
      const both = d.id === "turn" ? ["left", "right"] : unknown && d.args.W?.k === "opt" && d.cat === "move" ? ["forward", "backward"] : [null];      // no direction understood: never offer only one side
      for (const dir of dirs.length ? dirs : both) { const f = filled(d, info, dir); if (f) { if (d.id === "call") f.node.fields.F = [...ctx.funcs][0]; list.push(f); } }
    }
    list.map((x, i) => [x.left, i, x]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, asked ? 2 : 5).forEach((x) => add(x[2].node));
    return out.slice(0, 6);
  }

  /** What a typed sentence means.
      sure: node is meant, Enter may add it. Not sure: node (if any) is a repaired sentence, shown as readAs; ideas are other possibilities. */
  const PERSON = "(?:somebody|someone|anybody|anyone|a person|people)", NOBODY = "(?:nobody|no one|no person)", ABOUT_HERE = "(?:there|around|near(?:by)?|close(?: by)?|at the door|in front(?: of (?:it|me|you|the (?:robot|sensor|door)))?)";
  const QWORDS = { "air quality": "tvoc", "bad air": "tvoc", smell: "tvoc", particles: "dust", "fine dust": "dust", "pm2.5": "dust", pm25: "dust", pm: "dust", smoke: "gas", noise: "sound", volume: "sound", sound: "sound", moisture: "moisture", soil: "moisture", plant: "moisture", humidity: "humidity", moist: "humidity", weight: "weight", heartbeat: "heart", pulse: "heart", oxygen: "o2", "oxygen in the air": "o2", monoxide: "co", "rotten eggs": "h2s", ph: "ph", motion: "gforce", gravity: "gforce", magnet: "magnet", uv: "uv", wind: "wind", gas: "gas", heat: "temperature" };
  /** The measurement that some words name exactly ("CO2", "the temperature", "dust sensor"), or "". loose: also words that only hint at it. */
  function quantity(text, loose = false) {
    const t = lc(text).replace(/^(?:the|my) /, "").replace(/ (?:sensor|value|level|measurement)$/, "").trim(), o = D.DEF.sense.args.Q.opts.find((x) => lc(x[0]) === t || lc(x[0]) === lc(text).trim() || (SAME[x[1]] || []).includes(t)); if (o) return o[1];
    const q = loose && QWORDS[t]; return q && D.DEF.sense.args.Q.opts.some((x) => x[1] === q) ? q : "";
  }
  /* "when it hears turn on the light turn on pin 11": the command ends where one of the known ones ends */
  const HEARD = new RegExp(`\\b(when(?:ever)?) (?:(?:it|the robot) hears|you hear|(?:i|you|somebody|someone) says?)(?: the (?:command|words))? (${[...D.HEARS].sort((a, b) => b.length - a.length).join("|")})(?![\\w-])`, "gi"), HEARD2 = /\b(when(?:ever)?) (?:the robot hears|you hear|(?:i|you|somebody|someone) says?)(?: the (?:command|words))? $/gi;
  /** What people say -> what the robot can sense. senses: {q: [measurements], switches: [{name, says}], camera}, or null when no robot is known. */
  function adapt(text, senses) {
    let t = outsideQuotes(text.replace(/[“”„]/g, '"').replace(/[’‘`]/g, "'"), (s) => { for (const [a, b] of P.early) s = s.replace(a, b); return s.replace(HEARD, (m, w, c) => `${w} it hears "${c.toLowerCase()}"`).replace(HEARD2, "$1 it hears "); });
    const many = t.match(/^(.*?)\b(save|record|log|show|display)\s+(.+?)(\s+(?:to|in|into)\s+(?:a |the )?file\s+(?:"[^"]*"|[\w-]+))?(\s+every\s.+)?$/i);      // "save temperature, CO2 and dust to file station every 10 seconds"
    if (many && /,|\band\b/i.test(many[3])) { const l = many[3].split(/\s*,\s*(?:and\s+)?|\s+and\s+/i).filter(Boolean); if (l.length > 1 && l.every((x) => quantity(x))) t = `${many[5] ? many[5].trim() + " " : ""}${many[1]}${l.map((x) => `${/^(?:log|record)$/i.test(many[2]) ? "save" : /^display$/i.test(many[2]) ? "show" : many[2]} ${x}${many[4] ? many[4].replace(/\s+(?:in|into)\s+/i, " to ").replace(/file/i, "file") : ""}`).join(" then ")}`; }
    if (!senses) return t; const is = (a, b) => new RegExp(`\\b(?:${a}) (?:${b})(?![\\w-])`, "gi"), people = senses.q.includes("people"), eye = (senses.switches || []).find((x) => /^some/.test(x.says));
    const SAID = /(\b(?:say|speak|pop up|write|print|display|notify(?: me)?)\s(?!(?:when|whenever|if|while|until)\b|\()[^(]*?(?=[,;]|\b(?:when|whenever|if|while|until|then|else|otherwise|as soon as)\b|$))/i;      // these words are said, not asked
    return outsideQuotes(t, (all) => all.split(SAID).map((s, i) => {
      if (i % 2) return s;
      if (people) {
        s = s.replace(is(`there (?:is|are)`, `${PERSON}(?: ${ABOUT_HERE})?`), "somebody is here").replace(is(`there (?:is|are)`, `${NOBODY}(?: ${ABOUT_HERE})?`), "nobody is here").replace(is(PERSON, `(?:is|are) ${ABOUT_HERE}`), "somebody is here").replace(is(NOBODY, `(?:is|are) ${ABOUT_HERE}`), "nobody is here").replace(is(PERSON, "comes? (?:near(?:er)?|closer?)"), "somebody comes");
        if (!senses.camera) s = s.replace(is(PERSON, "(?:moves?|(?:is|are) moving)"), "somebody is here");
      } else if (eye) {
        const n = `"${eye.name}"`, here = `(?:is|are) (?:here|in the room|moving|${ABOUT_HERE})|moves?|walks? (?:by|past|in)|passes(?: by)?`, sees = /(?:motion|movement) (?:is )?(?:detected|seen|noticed)|there is (?:some |any )?(?:motion|movement)/gi;
        s = s.replace(new RegExp(`\\b(when(?:ever)?) ${PERSON} (?:comes?(?: in| near| closer?| into the room| here)?|enters?(?: the room)?|arrives?|appears?)\\b`, "gi"), `$1 ${n} notices something`).replace(new RegExp(`\\b(when(?:ever)?) (?:${PERSON} (?:leaves?(?: the room)?|goes? (?:away|out)|is gone)|${NOBODY} is (?:here|there|in the room))(?! for\\b)`, "gi"), `$1 ${n} is quiet again`)
          .replace(is(PERSON, here), `${n} notices something`).replace(is(NOBODY, `is (?:here|in the room|${ABOUT_HERE})|moves`), `not ${n} notices something`); if (!senses.camera) s = s.replace(sees, `${n} notices something`).replace(/\bsomething moves\b/gi, `${n} notices something`);
      }
      for (const x of senses.switches || []) if (x !== eye && x.says && !(x.says === "a magnet is near" && senses.q.includes("magnet"))) s = s.replace(new RegExp(`(?<![\\w"])(?:${x.says.replace(/^it /, "(?:it|the sensor) ").replace(/^a /, "(?:a|the) ")})(?![\\w"])`, "gi"), `"${x.name}" notices something`);
      return s;
    }).join(""));
  }
  const WORK = 20000;      // a very long sentence must not freeze the page
  function understand(text, opts = {}) {
    const ctx = Object.assign(context(opts), { loop: opts.loop, seen: new Map(), work: { left: WORK } }), memo = new Map(), none = { node: null, sure: false, readAs: "", note: "", ideas: [] }; text = adapt(String(text).trim().slice(0, 300), opts.senses); if (!text) return none;
    const done = (r, sure) => ({ node: r.n, sure, readAs: sure ? "" : oneLine(wordsOf(r.n)), note: r.notes.join(" "), ideas: [] });
    const r = U(text, ctx, memo); if (r && ctx.work.left >= 0 && (r.strict || complete(r, text)) && !misread(r.n, opts.loop, text)) return done(r, true);      // out of patience: some readings were not tried, so never sure
    if (opts.ideas === false) return none;
    ctx.work.left = WORK / 2; memo.clear(); ctx.seen.clear();
    const fix = repairs(text, ctx), found = new Map(), typed = typedInfo(text);
    for (const x of fix.list) { const u = U(x, ctx, memo); if (u && ctx.work.left >= 0 && complete(u, x) && !opposes(typed, madeOf(u.n)) && !misread(u.n, opts.loop, text)) found.set(wordsOf(u.n), u); }
    const one = found.size === 1 ? done([...found.values()][0], false) : none, more = found.size > 1 ? [...found].map(([words, u]) => ({ node: u.n, words })) : [];
    const mine = one.node && wordsOf(one.node);
    return { ...one, ideas: [...more, ...ideasFor(text, ctx, memo, fix.best)].filter((x, i, l) => x.words !== mine && l.findIndex((y) => y.words === x.words) === i).slice(0, 6) };
  }
  const oneLine = (w) => w.split("\n").map((x) => x.trim()).reduce((a, x) => `${a}${/(?:then|else|doing)$/.test(a) ? " " : ", "}${x}`);

  /** A line that is not clear. Every idea is a line (or a few) that can take its place. */
  function problem(l, s, opts, nested) {
    if (opts.strict) return { line: l.no, text: s, ideas: [] };      // only testing an idea: no ideas for ideas
    const u = understand(s, opts), list = [u.node && !u.sure && wordsOf(u.node), ...u.ideas.filter((x) => !D.DEF[x.node.type].out).map((x) => x.words)].filter(Boolean);
    const w = nested && u.sure && D.DEF[u.node.type].hat && s.match(/^(.+?),? (when|whenever|as soon as) (.+)$/i);      // "stop when you see red" between other steps
    if (w) for (const t of [`wait until ${w[3]} then ${w[1]}`, `if ${w[3]} then ${w[1]}`]) { const r = understand(t, { ...opts, ideas: false }); if (r.sure) list.unshift(wordsOf(r.node)); }
    if (w) list.splice(0, 2, ...list.slice(0, 2).reverse());
    const fits = (t) => { const r = program(t, { ...opts, strict: true }), b = r.program.blocks.blocks; return !r.errors.length && b.length === 1 && loadable(b[0], !nested); };
    const starts = /^\s*(?:when|whenever|if|every|while|repeat)\b/i, keeps = list.filter((x) => starts.test(x)); if (starts.test(s) && keeps.length) list.splice(0, list.length, ...keeps);      // "when shaken stop" must not become just "stop"
    return { line: l.no, text: s, ideas: list.filter((x, i) => list.indexOf(x) === i && fits(x)).slice(0, 3).map((words) => ({ words })) };
  }

  /* ---------- search ---------- */
  const WORDS = { gesture: "when_gesture last_gesture", hand: "when_gesture", wave: "when_gesture", voice: "when_heard last_heard", hear: "when_heard", listen: "when_heard", command: "when_heard last_heard", huskylens: "husky_sees husky_look husky_where husky_learn husky_count", husky: "husky_sees husky_look husky_where", card: "when_card card_no", rfid: "when_card card_no", nfc: "when_card card_no", tag: "when_card husky_look",
    lightning: "when_lightning storm_km", storm: "when_lightning storm_km", thunder: "when_lightning", scale: "scale_empty scale_cal scale", weigh: "scale_empty scale_cal sense", weight: "sense scale_empty scale_cal", heart: "sense", pulse: "sense", rain: "sense when_sensor", knob: "when_knob sense", led: "pin_set pin_blink pin_dim", light: "pin_set pin_blink sense", lamp: "pin_set", motor: "drive motor_pins pin_dim", wheel: "drive steer", obstacle: "explore when_sensor sense", avoid: "explore", sonar: "ultra",
    ultrasonic: "ultra", hcsr04: "ultra", imu: "sense", gyro: "sense turn", tilt: "sense", gps: "sense", loop: "forever repeat", thermostat: "regulate", fan: "regulate pin_set", joystick: "pad_drive pad_axis", remote: "pad_drive scr_button",
    music: "beep buzzer", sound: "beep speak buzzer", arduino: "serial serial_send", esp32: "topic_val serial", pico: "topic_val serial", lidar: "lidar lidar_near lidar_zone room_learn lidar_new explore follow_wall", laser: "lidar lidar_near lidar_at lidar_zone", radar: "person_here person when_person", mmwave: "person_here person when_person", presence: "person_here when_person", person: "person_here person when_person cam_faces", people: "person_here when_person sense passes", intruder: "lidar_new when_person room_learn", visitor: "passes when_person", count: "passes lidar_things count var_change", counter: "passes var_change",
    magnet: "when_magnet magnet_near sense", magnetometer: "when_magnet compass_point compass_cal", compass: "compass_point sense compass_cal face", gravity: "side_up sense motion_is", accelerometer: "when_motion motion_is sense", gyroscope: "sense when_motion", imu: "when_motion motion_is sense", shake: "when_motion motion_is", lift: "when_motion", lifted: "when_motion", pick: "when_motion", picked: "when_motion", pir: "when_notice notice", motion: "when_notice notice when_motion", movement: "when_notice notice when_motion", door: "when_notice when_magnet", touch: "when_touch pad_touched when_notice notice", water: "when_notice sense", soil: "sense when_sensor", plant: "sense when_sensor", moisture: "sense when_sensor", alarm: "notify beep when_sensor", learn: "learn_state looks_like", teach: "learn_state looks_like", recognize: "looks_like state_now", unusual: "unusual", strange: "unusual", csv: "save", file: "save", table: "save", spreadsheet: "save", record: "save", tap: "when_motion", drop: "when_motion", fall: "when_motion motion_is", tilt: "sense motion_is set_level", tof: "sense passes", level: "motion_is set_level side_up", stairs: "climbed", lift: "climbed", elevator: "climbed", air: "sense", graph: "show", chart: "show", excel: "save", log: "save say", ball: "follow_color cam_sees",
    face: "cam_faces", button: "when_pinbutton scr_button pin_button", variable: "var_set var_change", function: "def call", oled: "display", screen: "display scr_button", potentiometer: "analog", voltage: "sense analog" };
  function search(q) {
    const words = tidy(q).toLowerCase().replace(/\bcolor\b/g, "colour").replace(/"[^"]*"/g, " ").split(/[^\p{L}\p{N}/%]+/u).filter((w) => w.length > 1 && !/^\d+$/.test(w)); if (!words.length) return [];
    return D.DEFS.filter((d) => !d.literal).map((d) => {
      const hay = [d.text, ...(d.also || [])].join(" ").toLowerCase().replace(/\{\w+\}/g, " ") + " " + Object.values(d.args).filter((a) => a.k === "opt").flatMap((a) => a.opts.map((o) => o[0])).join(" ").toLowerCase(), tip = (d.tip || "").toLowerCase();
      let score = 0;
      for (const w of words) {
        const stem = w.replace(/(ing|s)$/, "");
        if (new RegExp(`(^|\\W)${w.replace(/[^\p{L}\p{N}]/gu, ".")}(\\W|$)`, "u").test(hay)) score += 5; else if (hay.includes(stem) && stem.length > 2) score += 3; else if (tip.includes(stem) && stem.length > 2) score += 1;
        const k = WORDS[w] || WORDS[stem] || P.hints[w]; if (k) { const i = k.split(" ").indexOf(d.id); if (i >= 0) score += 9 - i; }
      }
      return { d, score: score - d.text.length / 200 };
    }).filter((x) => x.score > 0.9).sort((a, b) => b.score - a.score).map((x) => x.d);
  }
  return { quantity, adapt, program, sentence: (s, opts = {}) => several(s, context(opts), 0), understand, search, tidy };
})();

if (typeof module !== "undefined") module.exports = Lang;
