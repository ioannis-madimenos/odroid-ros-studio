/* ODROID Studio - understands pseudocode: turns plain sentences into blocks.
   Uses the same table as the blocks (blocks_defs.js), so everything a block says can also be typed. */
"use strict";

const Lang = (() => {
  const D = typeof module !== "undefined" ? require("./blocks_defs.js") : { DEFS, DEF, segments };
  const SAME = {   // other words for the choices in the lists
    "<": ["is less than", "less than", "is below", "below", "is under", "under", "is smaller than", "smaller than", "is closer than", "closer than", "lower than", "is lower than", "<"],
    ">": ["is greater than", "greater than", "is above", "above", "is over", "over", "is more than", "more than", "is bigger than", "bigger than", "higher than", "is higher than", "is farther than", ">"],
    "=": ["equals", "is equal to", "equal to", "==", "="], "!=": ["is not equal to", "is not", "!=", "≠"],
    "<=": ["is at most", "<=", "is less than or equal to"], ">=": ["is at least", ">=", "is greater than or equal to"],
    backward: ["back", "backwards", "reverse"], forward: ["ahead", "forwards", "straight", "straight ahead"],
    "tilt_fb": ["tilt", "pitch"], tilt_lr: ["roll"], heading: ["compass", "heading", "direction"], cpu_temp: ["cpu temperature"], light: ["brightness"],
    distance: ["the distance", "distance in front", "front distance"], temperature: ["the temperature", "temp"], humidity: ["the humidity"], shake: ["shake"],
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
  function tidy(line) {
    return outsideQuotes(outsideQuotes(line, (s) => s.replace(/[“”„]/g, '"')).replace(/\t/g, "    "), (s) => s
      .replace(/(\d),(\d)/g, "$1.$2").replace(/(\d)\s*(?:seconds?|secs?|s)\b/gi, "$1 seconds").replace(/(\d+(?:\.\d+)?)\s*(?:minutes?|mins?)\b/gi, (_, n) => `${+(n * 60).toFixed(3)} seconds`)
      .replace(/(\d)\s*(?:°|degrees?|deg)(?![\w])/gi, "$1 degrees").replace(/(\d)\s*(?:centimet(?:er|re)s?|cm)\b/gi, "$1 cm").replace(/(\d)\s*(?:percent|%)/gi, "$1 %")
      .replace(/(\d+(?:\.\d+)?)\s*met(?:er|re)s?\b/gi, (_, n) => `${+(n * 100).toFixed(3)} cm`).replace(/(\d) time\b/gi, "$1 times")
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
  const put = (a, node) => {
    const shadow = a.k === "bool" ? undefined : typeof a.d === "string" ? txtNode(a.d) : numNode(a.d ?? 0);
    if (node && (node.type === "num" || node.type === "txt") && a.k !== "bool") return { shadow: node };
    return { ...(shadow ? { shadow } : {}), ...(node ? { block: node } : {}) };
  };
  const make = (type, fields, inputs) => ({ type, ...(Object.keys(fields).length ? { fields } : {}), ...(Object.keys(inputs).length ? { inputs } : {}) });

  const bare = (n) => n.toLowerCase().replace(/^the /, ""), known = (n, ctx) => ctx.vars.has(n) ? n : [...ctx.vars].find((x) => x.toLowerCase() === n.toLowerCase()) || [...ctx.vars].find((x) => bare(x) === bare(n));
  function expr(raw, kind, ctx, depth = 0) {
    let s = raw.trim(); if (!s || depth > 14) return null;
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
      for (const w of ["or", "and"]) { const p = two(w, true); if (p) { const a = sub(p[0], "bool"), b = sub(p[1], "bool"); if (a && b) return make("logic", { OP: w }, { A: put({ k: "bool" }, a), B: put({ k: "bool" }, b) }); } }
      if (/^not\s/i.test(s)) { const a = sub(s.slice(4), "bool"); if (a) return make("not", {}, { A: put({ k: "bool" }, a) }); }
      if (/^(yes|true)$/i.test(s)) return make("yesno", { V: "True" }, {});
      if (/^(no|false)$/i.test(s)) return make("yesno", { V: "False" }, {});
    }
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
  function arg(d, name, raw, ctx, depth, got = {}) {
    const a = d.args[name], s = raw.trim(); if (!s) return null;
    if (["num", "any", "txt", "bool"].includes(a.k)) {
      const n = expr(s, a.k === "num" ? "num" : a.k === "bool" ? "bool" : "any", ctx, depth + 1) || (a.k !== "bool" && a.k !== "num" && depth === 0 && !/["()<>=]/.test(s) && ctx.loose && !(d.id === "var_set" && (/^-\s*\w/.test(s) || s.split(/[*×÷]|\s[-+\/]\s/).some((p, i, l) => l.length > 1 && expr(p, "any", ctx, depth + 1)))) ? txtNode(s) : null);
      return n && { input: put(a, n) };
    }
    if (a.k === "opt") {
      const l = s.toLowerCase().replace(/^the /, ""), o = a.opts.find((x) => x[0].toLowerCase() === l || String(x[1]).toLowerCase() === l || (SAME[x[1]] || []).includes(l));
      return o ? { field: o[1] } : null;
    }
    if ((a.k === "smart" || (a.k === "name" && a.group !== "var")) && greedy(s, d.out)) return null;
    if (a.k === "name" && a.group === "var" && (notName(s) || (!/^"/.test(s) && expr(s, "any", { ...ctx, vars: new Set() }, depth + 1)))) return null;
    if (a.k === "name") { const n = unquote(s); if (!n || n.length > 40 || (a.group === "var" && !/^"/.test(s) && /["()+*/<>=]|^\d/.test(n))) return null; return { field: (a.group === "var" && known(n, ctx)) || n }; }
    if (a.k === "smart") {
      const n = unquote(s);
      if (a.src === "pin" || (a.src === "servo" && /^(?:on )?(?:pin )?\d+$/i.test(n))) { const p = n.match(/^(?:on )?(?:pin )?(\d{1,2})$/i); return p ? { field: p[1] } : null; }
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
    if (v && !notName(v[1]) && !/^pin\b/i.test(v[1]) && !known(v[1].trim(), ctx)) ctx.vars.add(v[1].trim());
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
    const ctx = { vars: new Set(opts.vars || []), smart: opts.smart }, errors = [];
    const lines = text.split("\n").map((raw, i) => ({ no: i + 1, ind: raw.replace(/\t/g, "    ").match(/^ */)[0].length, s: raw.trim() })).map((l) => ({ ...l, blank: !l.s || l.s.startsWith("#") }));
    lines.forEach((l) => learn(tidy(l.s), ctx));
    let i = 0;
    const block = (minInd) => {
      const out = []; let ifNode = null;
      const ind = lines[i]?.ind ?? 0;
      while (i < lines.length) {
        const l = lines[i];
        if (l.blank) { i++; if (minInd === 0 && l.s === "") { let j = i; while (lines[j]?.blank) j++; if (lines[j] && lines[j].ind === 0 && (!out.length || last(out[out.length - 1]).type === "stop_all" || D.DEF[sentence(lines[j].s, ctx)?.type]?.hat)) break; } continue; }
        if (l.ind < minInd || (minInd > 0 && l.ind < ind)) break;
        if (/^(else|otherwise)\b[ :,]*/i.test(l.s) && ifNode) {
          const rest = l.s.replace(/^(else|otherwise)\b[ :,]*/i, ""); i++;
          const parts = [rest ? several(rest, ctx, 0) : null];
          if (rest && !parts[0]) errors.push(problem(l, rest));
          const n = parts[0] && last(parts[0]), inside = nextInd() > l.ind ? block(l.ind + 1) : null;      // "else if ..." owns the lines under it
          if (inside && n && D.DEF[n.type].args.DO) n.inputs = { ...(n.inputs || {}), DO: { block: chain([n.inputs?.DO?.block, inside]) } }; else parts.push(inside);
          ifNode.type = "ifelse"; const e = chain(parts); if (e) ifNode.inputs = { ...(ifNode.inputs || {}), ELSE: { block: e } }; ifNode = n?.type === "if" ? n : null; continue;
        }
        const node = several(l.s, ctx, 0); i++;
        const d = node && D.DEF[node.type], end = node && (d.args.DO ? node : last(node));      // "beep then repeat 3 times" owns the lines under it
        if (!node) { errors.push(problem(l, l.s)); if (nextInd() > l.ind) { const inside = block(l.ind + 1); if (inside) out.push(inside); } ifNode = null; continue; }
        if (d.hat && out.length && minInd === 0) { i--; break; }
        if (!loadable(node, minInd === 0) || (out.length && last(out[out.length - 1]).type === "stop_all")) { errors.push(problem(l, l.s)); ifNode = null; if (nextInd() > l.ind) block(l.ind + 1); continue; }
        if (D.DEF[end.type].args.DO && nextInd() > l.ind) { const inside = chain([end.inputs?.DO?.block, block(l.ind + 1)]); if (inside) end.inputs = { ...(end.inputs || {}), DO: { block: inside } }; }
        ifNode = end.type === "if" ? end : null;
        out.push(node);
        if (d.hat) {      // steps typed under "when ..." without indenting belong to it
          let j = i; while (lines[j]?.s.startsWith("#")) j++;
          if (minInd === 0 && lines[i - 1] === l && !(node.inputs?.DO && last(node.inputs.DO.block).type === "stop_all") && lines[j] && !lines[j].blank && lines[j].ind === l.ind && !D.DEF[sentence(lines[j].s, ctx)?.type]?.hat) { const inside = block(0); if (inside) node.inputs = { ...(node.inputs || {}), DO: { block: chain([node.inputs?.DO?.block, inside]) } }; }
          break;
        }
      }
      return chain(out);
    };
    const nextInd = () => { let j = i; while (lines[j]?.blank) j++; return lines[j] ? lines[j].ind : -1; };
    const tops = [];
    while (i < lines.length) { if (lines[i].blank) { i++; continue; } const before = i, b = block(0); if (b) tops.push(b); if (i === before) i++; }
    return { program: { blocks: { languageVersion: 0, blocks: tops } }, errors, vars: [...ctx.vars] };
  }
  function problem(l, s) { return { line: l.no, text: s, ideas: search(s).slice(0, 3).map((d) => d.text.replace(/\{(\w+)\}/g, (_, k) => example(d, k)).replace(/\s+/g, " ").trim()) }; }
  function example(d, k) { const a = d.args[k]; return a.k === "do" ? "" : a.k === "bool" ? "…" : a.k === "opt" ? (a.opts.find((o) => o[1] === a.d) || a.opts[0])[0] : typeof a.d === "string" && ["any", "txt"].includes(a.k) ? `"${a.d}"` : String(a.d ?? "…"); }

  /* ---------- search ---------- */
  const WORDS = { led: "pin_set pin_blink pin_dim", light: "pin_set pin_blink sense", lamp: "pin_set", motor: "drive motor_pins pin_dim", wheel: "drive steer", obstacle: "explore when_sensor sense", avoid: "explore", sonar: "ultra",
    ultrasonic: "ultra", hcsr04: "ultra", imu: "sense", gyro: "sense turn", tilt: "sense", gps: "sense", loop: "forever repeat", thermostat: "regulate", fan: "regulate pin_set", joystick: "pad_drive pad_axis", remote: "pad_drive scr_button",
    music: "beep buzzer", sound: "beep speak buzzer", arduino: "serial serial_send", esp32: "topic_val serial", pico: "topic_val serial", lidar: "lidar explore follow_wall", graph: "show", chart: "show", excel: "save", log: "save say", ball: "follow_color cam_sees",
    face: "cam_faces", button: "when_pinbutton scr_button pin_button", variable: "var_set var_change", function: "def call", oled: "display", screen: "display scr_button", potentiometer: "analog", voltage: "sense analog" };
  function search(q) {
    const words = tidy(q).toLowerCase().replace(/\bcolor\b/g, "colour").replace(/"[^"]*"/g, " ").split(/[^\p{L}\p{N}/%]+/u).filter((w) => w.length > 1 && !/^\d+$/.test(w)); if (!words.length) return [];
    return D.DEFS.filter((d) => !d.literal).map((d) => {
      const hay = [d.text, ...(d.also || [])].join(" ").toLowerCase().replace(/\{\w+\}/g, " ") + " " + Object.values(d.args).filter((a) => a.k === "opt").flatMap((a) => a.opts.map((o) => o[0])).join(" ").toLowerCase(), tip = (d.tip || "").toLowerCase();
      let score = 0;
      for (const w of words) {
        const stem = w.replace(/(ing|s)$/, "");
        if (new RegExp(`(^|\\W)${w.replace(/[^\p{L}\p{N}]/gu, ".")}(\\W|$)`, "u").test(hay)) score += 5; else if (hay.includes(stem) && stem.length > 2) score += 3; else if (tip.includes(stem) && stem.length > 2) score += 1;
        const k = WORDS[w] || WORDS[stem]; if (k) { const i = k.split(" ").indexOf(d.id); if (i >= 0) score += 9 - i; }
      }
      return { d, score: score - d.text.length / 200 };
    }).filter((x) => x.score > 0.9).sort((a, b) => b.score - a.score).map((x) => x.d);
  }
  return { program, sentence: (s, opts = {}) => several(s, { vars: new Set(opts.vars || []), smart: opts.smart }, 0), search, tidy };
})();

if (typeof module !== "undefined") module.exports = Lang;
