/* The living dish page. render(step, p) draws any moment from data.js alone, so play, step and seek show the
 * same picture. In the last act the grown net runs live in lib/model.js, drawn by lib/dish.js. */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id), NS = 'http://www.w3.org/2000/svg', LL = window.LivingLayouts, { clamp } = Story;
  const el = (t, a, p, text) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (text !== undefined) e.textContent = text; if (p) p.appendChild(e); return e; };
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const ease = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2), out3 = (x) => 1 - Math.pow(1 - x, 3), part = (p, a, b) => clamp((p - a) / (b - a));
  const f1 = (v) => Math.round(v * 10) / 10, C = LL.C, S = LL.SIZE;
  let D, steps, at = 0, prog = 0, playing = false, single = false, held = 0, last = 0, raf = 0, sc = null;

  /* ---------- the glass and the eight recordings ---------- */
  const OUT = 384, PITCH = 10.6, AMP = 3.5, A0 = -92;
  function setGlass() {
    const g = $('glass');
    for (const id of ['glass', 'culture', 'alive', 'words']) $(id).setAttribute('viewBox', `0 0 ${S} ${S}`);
    PetriDish.create(g, { places: [], rows: [] }, { w: S, h: S, R: 26, places: {}, gates: {}, dish: { cx: C, cy: C, r: LL.DISH } }, { mode: 'dish', idp: 'glass' });
    const lens = D.recordings.map(Story.length), t0 = D.recordings.map((r) => r.wire[0][1]);
    const deg = 348 / (Math.max(...t0) + Math.max(...lens.map((l, i) => l - t0[i])));
    const rec = el('g', { id: 'recs' }, g);
    sc.rings = D.recordings.map((r, i) => {
      const R = OUT - i * PITCH, box = el('g', {}, rec), at = (t, lv) => { const a = (A0 + (t - t0[i]) * deg) * Math.PI / 180, rr = R + (lv ? AMP : -AMP); return `${f1(rr * Math.cos(a))} ${f1(rr * Math.sin(a))}`; };
      const path = (u, v) => {                             // the wave between two clocks; high is outwards
        let t = 0, d = '';
        for (const [lv, n] of r.wire) { const a = Math.max(t, u), b = Math.min(t + n, v); if (b > a) d += `${d ? 'L' : 'M'}${at(a, lv)}A${R + (lv ? AMP : -AMP)} ${R + (lv ? AMP : -AMP)} 0 0 1 ${at(b, lv)}`; t += n; }
        return d;
      };
      const mark = (t, cls) => { const a = (A0 + (t - t0[i]) * deg) * Math.PI / 180; return el('path', { class: cls, d: `M${f1((R - 5) * Math.cos(a))} ${f1((R - 5) * Math.sin(a))}L${f1((R + 5) * Math.cos(a))} ${f1((R + 5) * Math.sin(a))}` }, box); };
      el('path', { class: 'wave faint', d: path(0, lens[i]), 'vector-effect': 'non-scaling-stroke' }, box);
      const known = el('path', { class: 'wave known' }, box);
      const ticks = D.starts.filter((s) => s[0] === i).map((s) => mark(s[1], 'tick'));
      const stops = D.stop.filter((_, k) => D.starts[k][0] === i).map((c) => mark(c, 'stop'));
      return { box, R, path, known, ticks, stops, len: lens[i], sig: '' };
    });
    sc.drops = D.recordings.map(() => el('circle', { class: 'drop', cx: C, cy: C, r: 0 }, g));
    sc.proof = el('circle', { class: 'proof', cx: C, cy: C, r: LL.DISH + 6.5, pathLength: 100, transform: `rotate(${A0} ${C} ${C})` }, g);
  }
  /* explained stretches of recording i: [[from, to]] */
  function stretches(st, p, i) {
    if (st.run || st.proof || st.replay) return [[0, sc.rings[i].len]];
    if (!st.ticks) return [];
    const k = st.known(ease(p)), out = [];
    D.starts.forEach(([r, c], n) => { if (r === i) { const a = out.length ? c : D.recordings[i].wire[0][1]; if (k[n] > a + 0.3) out.push([out.length ? a : 0, k[n]]); else if (!out.length) out.push([0, 0]); } });
    return out;
  }
  function drawRings(i, st, p) {
    sc.rings.forEach((r, k) => {
      let grown = 1, dot = 0, da = 0;
      if (st.empty) grown = 0;
      if (st.drop) {                                       // each recording falls in as a drop and spreads to its own ring
        const u = part(p, k * 0.085, k * 0.085 + 0.4);
        grown = u < 0.3 ? 0 : out3((u - 0.3) / 0.7);
        dot = u > 0 && u < 0.34 ? 34 - 26 * Math.pow(u / 0.34, 1.6) : 0; da = u < 0.3 ? 0.12 + 0.6 * u / 0.3 : 0.72 * (1 - (u - 0.3) / 0.04);
      }
      r.box.style.display = grown > 0.02 ? '' : 'none';
      r.box.setAttribute('transform', `translate(${C} ${C}) scale(${Math.max(0.001, grown).toFixed(4)})`);
      const fades = st.fold > 0 && steps[i - 1].fold === 0 ? 1 - 0.6 * ease(p) : st.run ? 0.4 - 0.14 * part(p, 0, 0.03) : st.replay ? 1 : st.proof ? 1 - 0.6 * ease(p) : st.fold > 0 ? 0.4 : 1;   // what is learned steps back
      r.box.style.opacity = (fades * Math.min(1, grown * 1.6)).toFixed(3);
      sc.drops[k].setAttribute('r', dot.toFixed(1)); sc.drops[k].style.opacity = clamp(da).toFixed(2);
      const show = i >= 2 ? 1 : 0;
      r.ticks.forEach((t, j) => { t.style.opacity = !show ? 0 : st.lineup ? part(p, 0.1 + j * 0.16, 0.3 + j * 0.16) : i === 3 ? 1 - 0.65 * p : st.grow >= D.grow.length && D.ok ? 0 : 0.35; });
      r.stops.forEach((t) => { t.style.opacity = st.refused ? part(p, 0, 0.3) : 0; });
      const s = st.replay ? [[0, r.len * ease(p)]] : stretches(st, p, k);      // the replay inks in what the net has matched
      const d = s.map(([a, b]) => r.path(a, b)).join('');
      if (d !== r.sig) { r.sig = d; r.known.setAttribute('d', d); }
    });
    /* the glass rim closes in green when every check has passed */
    const q = st.proof ? ease(p) : st.run ? 1 : 0;
    sc.proof.style.display = q > 0 ? '' : 'none'; sc.proof.setAttribute('stroke-dasharray', q >= 1 ? 'none' : `${(100 * q).toFixed(2)} 100`);
  }

  /* ---------- the culture: growth, then folding ---------- */
  function shapes() {
    const W = LL.WHOLE[D.key], done = LL.DONE[D.key], P = D.ok ? PN.parse(D.pn, PN.PRESETS['feat-safe']) : null;
    /* shape 0 is the flower; every fold gives one more, and the last is laid out afresh */
    const list = [{ cells: D.cells, rows: D.rows, at: W.at, R: W.R }];
    D.folds.forEach((f, i) => { const end = i === D.folds.length - 1; list.push({ cells: f.cells, rows: f.rows, at: end ? done.at : W.at, R: end ? done.R : W.R, moved: f.moved, end }); });
    list.forEach((s, i) => { s.h = s.rows.map((_, n) => LL.bow(s.rows, n, D.key, !!s.end) * s.R); s.fix = i; });
    /* which row of the next shape each row becomes: same ends after the move, same job */
    list.forEach((s, i) => {
      const t = list[i + 1]; if (!t) return;
      const mv = (c) => (t.moved[c] === undefined ? c : t.moved[c]);
      s.into = s.rows.map((q) => t.rows.findIndex((z) => z.a === mv(q.a) && z.b === mv(q.b) && z.act === q.act && z.bit === q.bit && z.fifo === q.fifo && z.shift === q.shift));
      s.mv = mv;
      if (D.folds[i].title === 'loop') s.leaf = petals(s, t);
    });
    /* the finished net's own rows and names, so the culture keeps its shapes when it comes alive */
    const cellName = (c) => (D.ok && D.names[c] ? 'grown.' + D.names[c] : D.key + c), keys = [];
    if (P) Story.netRows(list[list.length - 1].rows, D.names, P).forEach((r, i) => { keys[i] = r.key; });
    const kept = new Set(), rows = list[0].rows.map((q, i) => {
      let k = i; for (const s of list) if (s.into) k = s.into[k];
      const keep = P && !kept.has(k); if (keep) kept.add(k);
      return { id: i, key: P ? keys[k] : D.key + i, timed: q.d > 1, heir: keep };    // parts that become one look the same from the start
    });
    const endOf = (c) => list.reduce((x, s) => (s.mv ? s.mv(x) : x), c), loop = list.find((s) => s.leaf), leaf = (c) => (loop && loop.leaf.has(c) ? Math.ceil(Math.abs(loop.leaf.get(c).j - loop.mid) + 0.1) : 0);   // the outer petals travel, so they lie on top
    sc.P = P; sc.list = list; sc.keys = keys; sc.cellName = cellName; sc.rowParts = rows;
    sc.culture = Culture.create($('culture'), { cells: D.cells.map((c) => ({ id: c, name: cellName(endOf(c)), leaf: leaf(c) })), rows: rows.map((r, i) => ({ ...r, leaf: Math.min(leaf(D.rows[i].a), leaf(D.rows[i].b)) })) });
    /* the order in which new parts of a growth step appear: a thread leaves a cell that is already there */
    sc.born = D.grow.map((g, i) => {
      const had = new Set(i ? D.grow[i - 1].cells : [0]), old = new Set(i ? D.grow[i - 1].rows : []), fresh = g.rows.filter((r) => !old.has(r)), depth = new Map(), cellAt = new Map();
      for (const c of had) cellAt.set(c, 0);
      for (let pass = 0; pass < 40; pass++) for (const r of fresh) { const q = D.rows[r]; if (depth.has(r) || !cellAt.has(q.a)) continue; depth.set(r, cellAt.get(q.a)); const d = cellAt.get(q.a) + 1; if (!cellAt.has(q.b) || cellAt.get(q.b) > d) cellAt.set(q.b, d); }
      const most = Math.max(...depth.values()) + 1;
      return { fresh, depth, most, had, cellAt };
    });
  }
  /* the petals of a loop fold: cell -> { j: which petal, turn: the angle from one petal to the next } */
  function petals(s, t) {
    const leaf = new Map();
    for (const c of t.cells) {
      const same = s.cells.filter((x) => s.mv(x) === c).sort((a, b) => a - b); if (same.length < 2) continue;
      const ang = (x) => Math.atan2(s.at[x][1] - C, s.at[x][0] - C), turn = (ang(same[1]) - ang(same[0]) + 4 * Math.PI) % (2 * Math.PI);
      same.forEach((x, j) => leaf.set(x, { j, turn, to: c })); s.mid = (same.length - 1) / 2;
    }
    return leaf;
  }
  /* The loop fold. The petals turn round the dish like a closing fan, the outer ones first, and each lands exactly
   * on the next; what lies on the same spot is drawn once. Then the one petal that is left opens into the loop. */
  function foldLoop(A, B, ids, rid, u, cells, rows) {
    const hops = part(u, 0.03, 0.62) * A.mid, whole = Math.floor(hops), soft = (x) => (1 - Math.cos(Math.PI * x)) / 2, top = A.mid % 1;
    const s = whole + (whole + 1 > A.mid && top ? top * soft((hops - whole) / top) : soft(hops - whole)), open = ease(part(u, 0.6, 0.98)), stem = soft(part(u, 0.2, 0.56));
    const spot = (j) => (j < A.mid ? Math.max(j, s) : Math.min(j, 2 * A.mid - s)), R = A.R + (B.R - A.R) * open, at = new Map(), rep = new Map(), seen = new Map();
    const near = (j) => 1 - Math.min(1, j > 0 ? spot(j) - spot(j - 1) : 1, j < 2 * A.mid ? spot(j + 1) - spot(j) : 1);
    const order = (c) => { const l = A.leaf.get(c); return !l ? 0 : l.j < A.mid ? l.j : 2 * A.mid - l.j + 0.5; };              // of petals on one spot, the outermost is drawn
    /* a petal fades while another comes to lie on it */
    const under = (j) => (j < A.mid ? (j > 0 && spot(j) === j ? 1 - Math.min(1, j - spot(j - 1)) : 0) : Math.max(j < 2 * A.mid && spot(j) === j ? 1 - Math.min(1, spot(j + 1) - j) : 0, top ? 1 - Math.min(1, spot(A.mid + 0.5) - spot(A.mid - 0.5)) : 0));
    const seenAs = (j) => 1 - 0.75 * under(j);
    /* the petal opens: it moves, turns and spreads as one body */
    const body = [...new Set([...A.leaf.values()].map((l) => l.to))], mean = (ps) => [0, 1].map((k) => ps.reduce((a, q) => a + q[k], 0) / ps.length);
    const turned = (c, k) => { const l = A.leaf.get(c), a = Math.atan2(A.at[c][1] - C, A.at[c][0] - C) + (k - l.j) * l.turn, r = Math.hypot(A.at[c][0] - C, A.at[c][1] - C); return [C + r * Math.cos(a), C + r * Math.sin(a)]; };
    const from = body.map((c) => turned(c, A.mid)), to = body.map((c) => B.at[c]), m0 = mean(from), m1 = mean(to);
    let dot = 0, cross = 0; from.forEach((q, n) => { const a = [q[0] - m0[0], q[1] - m0[1]], b = [to[n][0] - m1[0], to[n][1] - m1[1]]; dot += a[0] * b[0] + a[1] * b[1]; cross += a[0] * b[1] - a[1] * b[0]; });
    const phi = Math.atan2(cross, dot), rot = ([x, y], w) => [x * Math.cos(w) - y * Math.sin(w), x * Math.sin(w) + y * Math.cos(w)];
    for (const c of A.cells) {
      const l = A.leaf.get(c), z = B.at[c]; let xy, key = c;
      if (!l) xy = [0, 1].map((k) => A.at[c][k] + (z[k] - A.at[c][k]) * stem);
      else {
        key = l.to + '@' + spot(l.j).toFixed(4);
        if (open <= 0) xy = turned(c, spot(l.j));
        else { const n = body.indexOf(l.to), a = [from[n][0] - m0[0], from[n][1] - m0[1]], b = rot([to[n][0] - m1[0], to[n][1] - m1[1]], -phi), o = rot([0, 1].map((k) => a[k] + (b[k] - a[k]) * open), phi * open); xy = [0, 1].map((k) => m0[k] + (m1[k] - m0[k]) * open + o[k]); }
      }
      const first = seen.get(key); if (first === undefined || order(c) < order(first)) seen.set(key, c);
      at.set(c, xy); rep.set(c, key);
    }
    for (const c of A.cells) rep.set(c, seen.get(rep.get(c)));
    const drawn = new Map(), own = new Map(), home = D.cells;
    home.forEach((c, n) => { const r = rep.get(ids[n]); if (!drawn.has(r)) drawn.set(r, c); const [x, y] = at.get(ids[n]); const l = A.leaf.get(r); cells.set(c, { x, y, R, s: drawn.get(r) === c ? 1 : 0, o: l && open <= 0 && hops < A.mid ? seenAs(l.j) : 1 }); });
    D.rows.forEach((q, n) => { const z = A.rows[rid[n]], key = [A.into[rid[n]], rep.get(z.a), rep.get(z.b)].join(); if (!own.has(key)) own.set(key, n); if (own.get(key) !== n) return;
      const a = A.leaf.get(z.a), b = A.leaf.get(z.b), k = A.into[rid[n]];
      const lie = !a || !b ? open : a.j === b.j ? near(a.j) : 1 - Math.min(1, Math.abs(spot(a.j) - spot(b.j)));     // how far it has taken its place in the loop
      rows.set(n, { a: drawn.get(rep.get(z.a)), b: drawn.get(rep.get(z.b)), h: (A.h[rid[n]] / A.R * (1 - lie) + B.h[k] / B.R * lie) * R, R, t: 3, o: a && b && a.j === b.j && open <= 0 && hops < A.mid ? seenAs(a.j) : 1 }); });
    return hops > 0 && open <= 0;
  }
  function drawCulture(i, st, p) {
    const show = !st.run || p <= 0;
    $('culture').style.display = show ? '' : 'none'; $('alive').style.display = show ? 'none' : '';
    if (!show) return;
    let piled = false;
    const cells = new Map(), rows = new Map(), before = steps[i - 1] || st, W = sc.list[0];
    if (st.fold === 0) {
      const put = (c, s) => cells.set(c, { x: W.at[c][0], y: W.at[c][1], R: W.R, s });
      if (st.grow > 0) {
        const g = sc.born[st.grow - 1], full = D.grow[st.grow - 1], u = st.grow > before.grow ? p : 1, span = 1 / (g.most + 0.35);
        const now = (r) => { const a = g.depth.get(r) * span; return 3 * part(u, a, a + span); };
        put(0, st.grow === 1 && before.grow === 0 ? out3(part(u, 0, 0.12)) : 1);
        for (const c of full.cells) if (!cells.has(c)) put(c, g.had.has(c) ? 1 : 0);
        for (const r of full.rows) {
          const q = W.rows[r], t = g.depth.has(r) ? now(r) : 3;
          rows.set(r, { a: q.a, b: q.b, h: W.h[r], R: W.R, t });
          if (g.depth.has(r) && !g.had.has(q.b)) { const s = out3(clamp((t - 2.55) / 0.45)), a = (g.cellAt.get(q.b)) * span, late = out3(part(u, a - 0.15 * span, a + 0.35 * span)); cells.get(q.b).s = Math.max(cells.get(q.b).s, Math.max(s, late)); }
        }
      }
    } else {
      /* folding: each cell goes to the cell the grower merged it with */
      const f = st.fold - 1, moving = st.fold > before.fold, u = moving ? p : 1, list = sc.list;
      let ids = list[0].cells.map((c) => c), rid = list[0].rows.map((_, r) => r);
      for (let k = 0; k < f; k++) { ids = ids.map(list[k].mv); rid = rid.map((r) => list[k].into[r]); }
      const A = list[f], B = list[f + 1];
      if (A.leaf) piled = foldLoop(A, B, ids, rid, u, cells, rows);
      else {
        const first = ease(part(u, 0.05, 0.95)), joined = first >= 1, rep = (id) => (joined ? A.mv(id) : id);   // one cell is drawn for all that are already one
        list[0].cells.forEach((c, n) => { const id = ids[n], a = A.at[id], b = A.at[A.mv(id)]; cells.set(c, { x: a[0] + (b[0] - a[0]) * first, y: a[1] + (b[1] - a[1]) * first, R: A.R, s: c === rep(id) ? 1 : 0 }); });
        const own = new Map(), idOf = new Map(list[0].cells.map((c, n) => [c, rep(ids[n])]));
        list[0].rows.forEach((q, n) => { const k = joined ? A.into[rid[n]] : rid[n]; if (!own.has(k) || sc.rowParts[n].heir) own.set(k, n); });
        list[0].rows.forEach((q, n) => {
          const r = rid[n], k = A.into[r];
          if (own.get(joined ? k : r) !== n) return;
          rows.set(n, { a: idOf.get(q.a), b: idOf.get(q.b), h: (A.h[r] / A.R * (1 - first) + B.h[k] / B.R * first) * A.R, R: A.R, t: 3 });
        });
      }
    }
    sc.culture.draw({ cells, rows, piled });
  }

  /* a few words on the finished net, once the loop has opened */
  function drawWords(st, p) {
    const f = steps[at - 1], on = D.ok && st.fold === D.folds.length ? (f.fold < st.fold ? part(p, 0.9, 1) : 1) : 0;
    if (sc.words === undefined) { $('words').textContent = ''; if (D.ok) for (const [w, [x, y]] of Object.entries(LL.WORDS[D.key])) el('text', { x, y }, $('words'), w); }
    if (on !== sc.words) { sc.words = on; $('words').style.opacity = on; }
  }

  /* ---------- the finished net, alive ---------- */
  function setAlive() {
    if (!D.ok) { sc.view = null; $('alive').textContent = ''; return; }
    const L = sc.list[sc.list.length - 1], net = sc.P, lay = { w: S, h: S, R: L.R, places: {}, gates: {} };
    for (const c of L.cells) lay.places[sc.cellName(c)] = [L.at[c][0], L.at[c][1], ''];
    L.rows.forEach((q, n) => { const g = Culture.nodeAt(L.at[q.a], L.at[q.b], L.h[n]); lay.gates[sc.keys[n]] = [g[0], g[1], { [sc.cellName(q.a)]: L.h[n] / 2, [sc.cellName(q.b)]: -L.h[n] / 2 }]; });
    sc.view = PetriDish.create($('alive'), net, lay, { mode: 'dish', titles: false, idp: 'alive', motion: () => !still.matches });
    /* the real run, one record per clock from clock 0; before it the host has loaded the bytes, one SPI write at a time */
    const recs = Story.play(D, PetriModel.create(net, { run: false }));
    const wire = recs.map((r) => (r.pins_out >> 8) & 1), want = [];
    for (const [lv, n] of D.run.want) for (let k = 0; k < n; k++) want.push(lv);
    const loads = new Set(L.rows.map((q, n) => (q.fifo === 'load' ? net.rows.find((r) => r.key === sc.keys[n]).slot : -1)));
    sc.live = { recs, wire, same: wire.filter((v, t) => v === want[t]).length, faults: recs[recs.length - 1].faults, bytesAt: recs.filter((r) => r.fired.some((s) => loads.has(s))).map((r) => r.t), t: -1 };
  }
  function runTo(p) {
    const v = sc.live, goal = Math.min(v.recs.length - 1, Math.floor(p * v.recs.length));
    if (goal < v.t || v.t < 0 || goal - v.t > 40) {                         // a jump: nothing travels
      const recent = {}; for (let t = Math.max(0, goal - 12); t <= goal; t++) for (const s of v.recs[t].fired) recent[s] = v.recs[t].t;
      sc.view.update(v.recs[goal], null, { still: true, recent });
    } else for (let t = v.t + 1; t <= goal; t++) sc.view.update(v.recs[t], null, { dur: 420 });
    v.t = goal;
  }

  /* ---------- the strip: one recording, then the new message ---------- */
  function wavePath(pieces, x, u, v) {
    let t = 0, d = '';
    for (const [lv, n] of pieces) { const a = Math.max(t, u), b = Math.min(t + n, v); if (b > a) d += `${d ? 'L' : 'M'}${f1(x(a))} ${lv ? 12 : 44}L${f1(x(b))} ${lv ? 12 : 44}`; t += n; }
    return d;
  }
  const runs = (a) => { const o = []; for (const v of a) if (o.length && o[o.length - 1][0] === v) o[o.length - 1][1]++; else o.push([v, 1]); return o; };
  function setStrip(kind) {
    const svg = $('wire'), room = $('roll').clientWidth, run = kind === 'run', wire = run ? runs(sc.live.wire) : D.recordings[0].wire, n = Story.sum(wire);
    const W = run ? Math.max(room, n * 0.95) : room, x = (t) => 2 + t / n * (W - 4);
    svg.textContent = ''; svg.setAttribute('viewBox', `0 0 ${W} 72`); svg.style.width = W + 'px';
    const s = { kind, x, n, wire, W, room, faint: el('path', { class: 'w-faint', d: run || kind === 'empty' ? '' : wavePath(wire, x, 0, n) }, svg), main: el('path', { class: 'w-main' }, svg), now: el('path', { class: 'w-now' }, svg), marks: [] };
    if (run) sc.live.bytesAt.forEach((t, k) => s.marks.push([t, el('text', { x: x(t), y: 65, class: 'w-byte' }, svg, D.run.text[k])]));
    else if (kind === 'rec') D.starts.filter((q) => q[0] === 0).forEach(([, t], k) => { const g = el('g', {}, svg); el('path', { class: 'tick', d: `M${f1(x(t))} 6V50` }, g); el('text', { x: x(t) + 1, y: 65, class: 'w-byte' }, g, 'byte ' + D.recordings[0].bytes[k]); s.marks.push([t, g]); });
    if (kind === 'rec') D.stop.filter((_, k) => D.starts[k][0] === 0).forEach((t) => s.marks.push([t, el('path', { class: 'stop', d: `M${f1(x(t))} 4V52` }, svg), true]));
    svg.setAttribute('aria-label', run ? 'The wire the grown net draws.' : 'The first recording.');
    $('roll').scrollLeft = 0; sc.strip = s;
  }
  function drawStrip(i, st, p) {
    const kind = st.run ? 'run' : st.empty ? 'empty' : 'rec';
    if (!sc.strip || sc.strip.kind !== kind) setStrip(kind);
    const s = sc.strip;
    if (kind === 'empty') { $('lab').textContent = 'The wire'; $('clock').textContent = ''; return; }
    if (kind === 'run') {
      const t = Math.min(s.n, Math.floor(p * s.n));
      s.main.setAttribute('d', wavePath(s.wire, s.x, 0, t));
      s.now.setAttribute('d', t < s.n ? `M${f1(s.x(t))} 4V52` : '');
      for (const [a, e] of s.marks) e.style.opacity = t > a ? 1 : 0;
      if (t !== s.t) { s.t = t; $('roll').scrollLeft = s.x(t) - s.room * 0.7; }     // follow the pen; a paused wire can be scrolled by hand
      $('lab').textContent = 'Sent by the net'; $('clock').textContent = `clock ${t} of ${s.n}`;
      return;
    }
    $('lab').textContent = 'Recording 1 of 8'; $('clock').textContent = `${s.n} clocks`;
    s.faint.style.opacity = st.drop ? 0.25 * part(p, 0.1, 0.35) : '';
    s.main.setAttribute('d', stretches(st, p, 0).map(([a, b]) => wavePath(s.wire, s.x, a, b)).join(''));
    for (const [, e, stop] of s.marks) e.style.opacity = stop ? (st.refused ? part(p, 0, 0.3) : 0) : i >= 2 ? (st.lineup ? part(p, 0.1, 0.4) : 1) : 0;
  }

  /* ---------- one moment ---------- */
  function render() {
    const st = steps[at], p = prog;
    drawRings(at, st, p); drawCulture(at, st, p); drawWords(st, p); drawStrip(at, st, p);
    if (st.run) runTo(p);
    let say = st.say, cls = '';
    if (st.refused) cls = 'bad';
    if (st.run && p >= 1) { const v = sc.live, ok = v.same === v.wire.length && !v.faults; cls = ok ? 'good' : 'bad'; say = ok ? `Sent: all ${v.same} clocks match the signal's own sender.` : `${v.same} of ${v.wire.length} clocks match.`; }
    if ($('say').textContent !== say) $('say').textContent = say;
    $('say').className = 'say ' + cls;
    [...$('acts').children].forEach((li, a) => {
      const mine = steps.filter((s) => s.act === a && !s.empty), total = mine.reduce((x, s) => x + s.dur, 0), done = steps.reduce((x, s, k) => x + (s.act === a && !s.empty ? (k < at ? s.dur : k === at ? s.dur * p : 0) : 0), 0);
      li.querySelector('b').style.transform = `scaleX(${total ? (done / total).toFixed(4) : 0})`; li.className = !mine.length ? 'never' : st.act === a ? 'on' : '';
    });
    const end = at === steps.length - 1 && p >= 1;
    $('play').textContent = playing ? 'Pause' : 'Play'; off('play', end && !playing);
    off('back', at === 0); off('next', end); off('again', at === 0 && !playing);
  }
  const off = (id, v) => $(id).setAttribute('aria-disabled', v), press = (id, f) => $(id).addEventListener('click', () => { if ($(id).getAttribute('aria-disabled') !== 'true') f(); });   // not `disabled`, which would drop the keyboard focus
  function frame(now) {
    raf = 0;
    if (!playing && !single) return;
    const dt = Math.max(0, Math.min(0.1, (now - last) / 1000)), st = steps[at]; last = now;
    if (prog < 1) { prog = still.matches ? 1 : Math.min(1, prog + dt / st.dur); held = 0; render(); if (prog >= 1 && single) return stop(); } else {
      held += dt;
      if (held >= st.hold + (still.matches ? 1.6 : 0)) { if (at === steps.length - 1) return stop(); at++; prog = 0; render(); }
    }
    raf = requestAnimationFrame(frame);
  }
  const go = () => { last = performance.now(); if (!raf) raf = requestAnimationFrame(frame); };
  function stop() { playing = single = false; cancelAnimationFrame(raf); raf = 0; render(); }
  function seek(i, p) { stop(); at = Math.max(0, Math.min(steps.length - 1, i)); prog = p; if (sc.live) sc.live.t = -1; render(); }
  function play() { if (playing) return stop(); single = false; playing = true; if (at === steps.length - 1 && prog >= 1) { at = 0; prog = 0; } render(); go(); }
  function next() {                                         // play the next step; pressed again while one plays, move on
    playing = false;
    if (prog >= 1 || at === 0 || single) { if (at === steps.length - 1) return seek(at, 1); at++; prog = 0; }
    single = true; render(); go();
  }
  /* the old dish fades away over the new one, so a change of signal is not a cut */
  function fadeOut() {
    document.querySelectorAll('.ghost').forEach((g) => g.remove());
    if (still.matches || at === 0) return;
    const g = document.createElement('div'); g.className = 'ghost'; g.setAttribute('aria-hidden', 'true');
    for (const id of ['glass', 'culture', 'alive', 'words']) { const s = $(id).cloneNode(true); s.removeAttribute('id'); g.appendChild(s); }
    g.addEventListener('animationend', () => g.remove()); $('plate').appendChild(g);
  }
  function choose(key) {
    playing = single = false; cancelAnimationFrame(raf); raf = 0;
    D = window.LIVING.find((d) => d.key === key); steps = Story.steps(D); sc = {}; at = 0; prog = 1;
    setGlass(); shapes(); setAlive();
    [...$('picks').children].forEach((b) => b.setAttribute('aria-pressed', b.dataset.k === key));
    render();
  }
  for (const d of window.LIVING) { const b = document.createElement('button'); b.type = 'button'; b.dataset.k = d.key; b.textContent = d.ok ? d.title : d.title + ' (refused)'; b.addEventListener('click', () => { fadeOut(); choose(d.key); if (!still.matches) play(); }); $('picks').appendChild(b); }
  for (const a of Story.ACTS) { const li = document.createElement('li'), i = document.createElement('i'); i.appendChild(document.createElement('b')); li.append(i, a); $('acts').appendChild(li); }
  press('play', play); press('next', next); press('back', () => seek(at - 1, 1)); press('again', () => { fadeOut(); seek(0, 1); play(); });
  document.addEventListener('visibilitychange', () => { last = performance.now(); });
  let w = innerWidth, rt = 0;
  addEventListener('resize', () => { if (innerWidth === w) return; w = innerWidth; clearTimeout(rt); rt = setTimeout(() => { sc.strip = null; render(); }, 120); });
  const q = new URLSearchParams(location.search);
  choose(window.LIVING.some((d) => d.key === q.get('signal')) ? q.get('signal') : 'fern');
  if (q.has('step')) seek(+q.get('step'), q.has('p') ? +q.get('p') : 1);
  window.LivingDish = { seek, play, stop, choose, get at() { return at; }, get p() { return prog; }, get steps() { return steps; }, get live() { return sc.live; }, get scene() { return sc; } };
})();
