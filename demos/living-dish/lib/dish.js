/* PetriChip culture renderer: draws a net as a living culture in a dish, or as a
 * plain diagram. It draws state; it never decides it. Every marking, age and
 * firing passed to update() is a record from model.js or a trace.
 *
 * One mark, one meaning (STYLE.md has the full table):
 *   cell = place            stained nucleus = token        hypha with darts = arc
 *   septum in a node = row  open septum = row enabled      iodine ring = age / delay
 *   green glow = fired      paper disc = inhibitor arc     lens = test arc
 *   pin tag = a pin the row waits for, iodine while that pin is all it waits for
 *   speckled colony = chip fault flag
 * Cell outlines, wall thickness and hypha wobble are decoration. They are seeded
 * from the place name or the row key, so one net always grows the same way.
 *
 * PetriDish.create(svg, net, layout, opts) -> view
 *   layout: { w, h, R, font, dish, places:{NAME:[x,y,label,dx,dy,anchor]}, gates:{ROWKEY:[x,y,{PLACE:bend}]},
 *             notes:[[x,y,text,anchor]], fault:[x,y], autoLabels, pinTags }
 *             pinTags: write each row's pin conditions beside its node; {ROWKEY:[dx,dy,anchor]} places one by hand
 *   dish:   { cx, cy, r, label }  a round dish, or  { shape:'plate', x, y, w, h, rx, label }
 *   opts:   { mode:'dish'|'diagram', onPlace(i,event), onRow(slot,on), onRowPress(slot,event),
 *             rowNum(row,n), titles:false, motion:()=>bool, idp }
 * PetriDish.fromPositions(net, pos, opts) -> layout
 *   pos:    what the viewer has: {"p:NAME":[x,y], "t:ROWKEY":[x,y]} from a layout file, or a
 *           .pos.json {places:{}, rows:{}}, or nothing. Missing keys are filled in, never thrown.
 *   opts:   { fit:'wide'|'narrow', label, scale, R, font, minLabelPx, bands, frame, mode, pad:[sides, top, bottom], shortNames }
 *   bands:  the group bands that belong to these positions; frame: layout.frame of an
 *           earlier layout, to keep the plate still while one node is dragged
 *   layout.unmap([x,y]) turns a point of the drawing back into a viewer position
 * PetriDish.mount(svg, net, pos, opts) -> view   (fromPositions, then create)
 * view:   { update(rec, st, {still, recent, dur}), setFault(text), setBreaks({places,rows}),
 *           highlight(slot,on), reset(), rows, layout, minWidth }
 *   still:  a jump, not a step: nothing travels. recent {slot:t} says which rows fired just before.
 *   dur:    longest time in ms a token may travel (fast playback). A later firing that needs
 *           the token always ends the trip at once.
 * Nodes carry data-p (place index) or data-slot, so a page can add its own gestures.
 *   rec:  a model record {t, marking:[place], enabled:[slot], fired:[slot], ages:{slot:n}}
 */
(function () {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg', TAU = Math.PI * 2;
  const el = (tag, attrs, parent, text) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs || {}) e.setAttribute(k, attrs[k]);
    if (text !== undefined) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  };
  const f1 = (v) => String(Math.round(v * 10) / 10);
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  let uid = 0;

  /* ---------- deterministic decoration ---------- */
  const hash = (s) => { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
  const rng = (seed) => () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  /* a few low harmonics: a soft outline that never comes out a perfect circle */
  const wobble = (rand, amps) => { const h = amps.map((A, i) => [i + 2, A * (0.45 + 0.55 * rand()), rand() * TAU]); return (th) => h.reduce((a, c) => a + c[1] * Math.cos(c[0] * th + c[2]), 0); };
  const ring = (cx, cy, rf, n) => { const pts = []; for (let i = 0; i < n; i++) { const th = i / n * TAU, r = rf(th); pts.push([cx + r * Math.cos(th), cy + r * Math.sin(th)]); } return pts; };
  const closed = (pts) => {
    const n = pts.length; let d = `M${f1(pts[0][0])} ${f1(pts[0][1])}`;
    for (let i = 0; i < n; i++) {
      const a = pts[(i - 1 + n) % n], b = pts[i], c = pts[(i + 1) % n], e = pts[(i + 2) % n];
      d += `C${f1(b[0] + (c[0] - a[0]) / 6)} ${f1(b[1] + (c[1] - a[1]) / 6)} ${f1(c[0] - (e[0] - b[0]) / 6)} ${f1(c[1] - (e[1] - b[1]) / 6)} ${f1(c[0])} ${f1(c[1])}`;
    }
    return d + 'Z';
  };
  const open = (pts) => {
    const n = pts.length; let d = `${f1(pts[0][0])} ${f1(pts[0][1])}`;
    for (let i = 0; i < n - 1; i++) {
      const a = pts[Math.max(0, i - 1)], b = pts[i], c = pts[i + 1], e = pts[Math.min(n - 1, i + 2)];
      d += `C${f1(b[0] + (c[0] - a[0]) / 6)} ${f1(b[1] + (c[1] - a[1]) / 6)} ${f1(c[0] - (e[0] - b[0]) / 6)} ${f1(c[1] - (e[1] - b[1]) / 6)} ${f1(c[0])} ${f1(c[1])}`;
    }
    return d;
  };

  /* ---------- curves ---------- */
  function quad(a, b, bend) {
    const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1;
    const m = [(a[0] + b[0]) / 2 - dy / L * bend, (a[1] + b[1]) / 2 + dx / L * bend];
    const at = (u) => { const v = 1 - u; return [v * v * a[0] + 2 * u * v * m[0] + u * u * b[0], v * v * a[1] + 2 * u * v * m[1] + u * u * b[1]]; };
    const der = (u) => [2 * (1 - u) * (m[0] - a[0]) + 2 * u * (b[0] - m[0]), 2 * (1 - u) * (m[1] - a[1]) + 2 * u * (b[1] - m[1])];
    const tan = (u) => { const d = der(u), l = Math.hypot(d[0], d[1]) || 1; return [d[0] / l, d[1] / l]; };
    return { a, b, m, L, at, der, tan };
  }
  /* the piece of a curve between two parameters, as an SVG path; u1 < u0 runs it backwards */
  const piece = (q, u0, u1) => { const p0 = q.at(u0), d = q.der(u0), p2 = q.at(u1); return `M${f1(p0[0])} ${f1(p0[1])} Q${f1(p0[0] + d[0] * (u1 - u0) / 2)} ${f1(p0[1] + d[1] * (u1 - u0) / 2)} ${f1(p2[0])} ${f1(p2[1])}`; };
  /* first parameter (from either end) at which the curve is at least d away from c */
  const leave = (q, c, d, fromEnd) => { const n = Math.max(48, Math.ceil(q.L / 2.5)); for (let i = 0; i <= n; i++) { const u = fromEnd ? 1 - i / n : i / n; if (dist(q.at(u), c) >= d) return u; } return fromEnd ? 0 : 1; };
  const poly = (q, u0, u1, n) => { const pts = []; for (let i = 0; i <= n; i++) pts.push(q.at(u0 + (u1 - u0) * i / n)); return pts; };
  const cross = (a, b, c, d) => {
    const s = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
    return s(a, b, c) * s(a, b, d) < 0 && s(c, d, a) * s(c, d, b) < 0;
  };
  const crossings = (A, B) => { let n = 0; for (let i = 1; i < A.length; i++) for (let j = 1; j < B.length; j++) if (cross(A[i - 1], A[i], B[j - 1], B[j])) n++; return n; };

  function create(svg, net, layout, opts) {
    const o = opts || {}, mode = o.mode || 'dish', organic = mode !== 'diagram', id = o.idp || 'd' + (++uid);
    const R = layout.R || 26, k = R / 26, GATE = organic ? 12.5 * k : 15, RINGR = organic ? GATE + 6 * k : 15;
    const FONT = layout.font || 0;
    svg.textContent = '';
    svg.setAttribute('viewBox', `0 0 ${layout.w} ${layout.h}`);
    svg.classList.remove('dish', 'diagram', 'faulted', 'tracing');
    svg.classList.add('netsvg', organic ? 'dish' : 'diagram');

    /* ---------- where things are ---------- */
    const P = net.places.map((name, i) => {
      const p = (layout.places || {})[name] || [layout.w / 2 + ((i % 7) - 3) * 2.6 * R, layout.h / 2 + (Math.floor(i / 7) - 1) * 2.6 * R];
      const label = p[2] === undefined ? name : p[2];
      return { name, x: p[0], y: p[1], label, lines: [label], auto: !!layout.autoLabels && p[3] === undefined && p[4] === undefined,
        dx: p[3] || 0, dy: p[4] === undefined ? R + 17 : p[4], anchor: p[5] || 'middle' };
    });
    const rows = net.rows.slice().sort((a, b) => a.ln - b.ln);
    const GP = rows.map((r) => {
      const g = (layout.gates || {})[r.key];
      if (g) return g;
      const ps = r.in.concat(r.out).map((p) => P[p]).filter(Boolean);      // no saved spot: sit among its places
      return ps.length ? [ps.reduce((a, p) => a + p.x, 0) / ps.length + 9, ps.reduce((a, p) => a + p.y, 0) / ps.length + 9] : [layout.w / 2, layout.h / 2];
    });
    const blockers = P.map((p) => [p.x, p.y, R + 5]).concat(GP.map((g) => [g[0], g[1], GATE + 6]));
    const hits = (q, skip) => { let n = 0; for (let i = 1; i < 12; i++) { const pt = q.at(i / 12); for (let j = 0; j < blockers.length; j++) if (!skip.includes(j) && dist(pt, blockers[j]) < blockers[j][2]) { n++; break; } } return n; };

    /* arcs: one curve from the cell centre to the row's node, bent only if a straight one would run through something */
    const lines = [];
    const geo = rows.map((r, n) => {
      const G = [GP[n][0], GP[n][1]], bendOf = GP[n][2] || {}, arcs = [];
      const loop = r.in.filter((p) => r.out.includes(p));
      let fx = 0, fy = 0;
      for (const side of ['in', 'out']) for (const p of r[side]) {
        if (!P[p]) continue;
        const C = [P[p].x, P[p].y], L = dist(C, G) || 1;
        let bend = bendOf[P[p].name];
        if (loop.includes(p)) bend = (side === 'in' ? 1 : -1) * Math.max(14 * k, 0.17 * L);
        else if (bend === undefined) {
          let best = 1e9; bend = 0;
          for (const c of [0, 0.16, -0.16, 0.3, -0.3, 0.44, -0.44]) { const cost = hits(quad(C, G, c * L), [p, P.length + n]) * 4 + Math.abs(c) * 1.2; if (cost < best - 1e-9) { best = cost; bend = c * L; } }
        }
        const q = quad(C, G, bend);
        arcs.push({ side, p, q, C });
        lines.push(poly(q, 0.1, 0.9, 8));
        fx += (side === 'in' ? 1 : -1) * (G[0] - C[0]) / L; fy += (side === 'in' ? 1 : -1) * (G[1] - C[1]) / L;
      }
      if (Math.hypot(fx, fy) < 0.2 && arcs.length) { fx = G[0] - arcs[0].C[0]; fy = G[1] - arcs[0].C[1]; }
      return { r, n, G, arcs, ang: Math.atan2(fy, fx) * 180 / Math.PI + 90, looks: [] };
    });
    const tubePts = [];
    for (const g of geo) for (const a of g.arcs) { const n = Math.max(6, Math.ceil(a.q.L / 12)); for (let j = 1; j < n; j++) tubePts.push(a.q.at(j / n)); }
    /* looks (inhibitor and test arcs): routed after the hyphae, each picking the bend that crosses least */
    const lookLines = [], DISC = 6.5 * k, ZONE = 11.5 * k, LOOKR = GATE + (organic ? 15 : 10) * k;
    for (const g of geo) {
      const bendOf = GP[g.n][2] || {};
      for (const t of g.r.tests) {
        if (!P[t.place]) continue;
        const C = [P[t.place].x, P[t.place].y], L = dist(C, g.G) || 1;
        let pick = null;
        // a look at a place the row also feeds or drains must bow, or it would lie on that hypha
        const own = g.r.in.includes(t.place) || g.r.out.includes(t.place);
        const cands = bendOf[P[t.place].name] !== undefined ? [bendOf[P[t.place].name] / L] : own ? [0.34, -0.34, 0.5, -0.5] : [0, 0.14, -0.14, 0.28, -0.28, 0.42, -0.42, 0.58, -0.58];
        for (const c of cands) {
          const q = quad(C, g.G, c * L), pl = poly(q, 0.06, 0.94, 12);
          let cost = Math.abs(c) * 2 + hits(q, [t.place, P.length + g.n]) * 5;
          for (const other of lookLines) cost += crossings(pl, other) * 12;
          for (const tube of lines) cost += crossings(pl, tube) * 1.5;
          const dm = Math.hypot(q.m[0] - g.G[0], q.m[1] - g.G[1]) || 1, spot = [g.G[0] + LOOKR * (q.m[0] - g.G[0]) / dm, g.G[1] + LOOKR * (q.m[1] - g.G[1]) / dm];
          let on = 0;                                  // a disc or lens should not sit on a hypha
          for (const tp of tubePts) if (dist(tp, spot) < ZONE + 5 * k) on++;
          cost += Math.min(on, 3) * 3;
          if (!pick || cost < pick.cost - 1e-9) pick = { cost, q, pl };
        }
        lookLines.push(pick.pl);
        const d = [pick.q.m[0] - g.G[0], pick.q.m[1] - g.G[1]];
        g.looks.push({ t, C, q0: pick.q, a: Math.atan2(d[1], d[0]) });
      }
      /* discs and lenses sit on a ring round the node; nudge them apart so none overlap */
      const need = 2 * Math.asin(Math.min(1, (ZONE + 1) / LOOKR)), ls = g.looks.slice().sort((a, b) => a.a - b.a);
      for (let pass = 0; pass < 8 && ls.length > 1; pass++) for (let i = 0; i < ls.length; i++) {
        const a = ls[i], b = ls[(i + 1) % ls.length];
        let gap = b.a - a.a + (i === ls.length - 1 ? TAU : 0);
        if (gap < need && ls.length * need < TAU) { a.a -= (need - gap) / 2; b.a += (need - gap) / 2; }
      }
      for (const lk of g.looks) {
        lk.at = [g.G[0] + LOOKR * Math.cos(lk.a), g.G[1] + LOOKR * Math.sin(lk.a)];
        const dx = lk.at[0] - lk.C[0], dy = lk.at[1] - lk.C[1], L = Math.hypot(dx, dy) || 1;
        // keep the chosen bow: same control point, new end on the ring
        const mid = [(lk.C[0] + lk.at[0]) / 2, (lk.C[1] + lk.at[1]) / 2];
        lk.q = quad(lk.C, lk.at, (lk.q0.m[0] - mid[0]) * (-dy / L) + (lk.q0.m[1] - mid[1]) * (dx / L));
      }
    }

    /* ---------- labels: hand-placed, or the least crowded of eight spots ---------- */
    const font = FONT || (organic ? 15.5 : 13.5), cw = font * 0.61, lh = font * 1.1;
    const tags = new Map();
    if (layout.autoLabels || layout.pinTags) {
      const pts = [];
      for (const tp of tubePts) pts.push(tp);
      for (const g of geo) for (const lk of g.looks) { const n = Math.max(6, Math.ceil(lk.q.L / 12)); for (let j = 1; j < n; j++) pts.push(lk.q.at(j / n)); }
      const nodes = P.map((p) => [p.x, p.y, R + 3]).concat(geo.map((g) => [g.G[0], g.G[1], GATE + 8 * k]));
      for (const g of geo) for (const lk of g.looks) nodes.push([lk.at[0], lk.at[1], ZONE]);
      const boxes = (layout.notes || []).map((nt) => { const w = String(nt[2]).length * 8.4, x0 = nt[3] === 'start' ? nt[0] : nt[3] === 'end' ? nt[0] - w : nt[0] - w / 2; return [x0, nt[1] - 15, x0 + w, nt[1] + 5]; });
      const d = layout.dish, lim = d && d.shape === 'plate' ? [d.x + 6, d.y + 6, d.x + d.w - 6, d.y + d.h - 6] : [4, 4, layout.w - 4, layout.h - 4];
      P.forEach((p, i) => {
        if (!p.auto) return;
        if (p.label.length > 11) {                       // a long name breaks at the . or _ nearest its middle
          let cut = -1;
          for (let j = 2; j < p.label.length - 2; j++) if ('._'.includes(p.label[j]) && (cut < 0 || Math.abs(j - p.label.length / 2) < Math.abs(cut - p.label.length / 2))) cut = j;
          if (cut > 0) p.lines = [p.label.slice(0, cut + 1), p.label.slice(cut + 1)];
        }
        const w = Math.max(...p.lines.map((s) => s.length)) * cw, h = p.lines.length * lh, far = R * 0.74;
        const spots = [[0, R + 5 + h / 2, 'middle'], [0, -(R + 5 + h / 2), 'middle'], [R + 7, 0, 'start'], [-(R + 7), 0, 'end'],
          [far, far + h / 2 + 3, 'start'], [-far, far + h / 2 + 3, 'end'], [far, -(far + h / 2 + 3), 'start'], [-far, -(far + h / 2 + 3), 'end']];
        let best = null;
        spots.forEach((s, n) => {
          const x0 = p.x + s[0] - (s[2] === 'middle' ? w / 2 : s[2] === 'end' ? w : 0), y0 = p.y + s[1] - h / 2, box = [x0 - 3, y0 - 2, x0 + w + 3, y0 + h + 2];
          let cost = n * 0.35;
          nodes.forEach((c, j) => { if (j !== i && Math.hypot(c[0] - Math.max(box[0], Math.min(c[0], box[2])), c[1] - Math.max(box[1], Math.min(c[1], box[3]))) < c[2]) cost += 30; });
          let near = 0;
          for (const q of pts) if (q[0] > box[0] - 4 && q[0] < box[2] + 4 && q[1] > box[1] - 4 && q[1] < box[3] + 4) near++;
          cost += Math.min(near, 5) * 4;
          for (const b of boxes) if (box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]) cost += 12;
          if (box[0] < lim[0] || box[1] < lim[1] || box[2] > lim[2] || box[3] > lim[3]) cost += 25;
          if (!best || cost < best.cost - 1e-9) best = { cost, s, box, y0 };
        });
        boxes.push(best.box);
        p.dx = best.s[0]; p.dy = best.y0 + font * 0.84 - p.y; p.anchor = best.s[2];
      });
      /* pin tags: one line per pin condition, in the least crowded spot round the node */
      if (layout.pinTags) for (const g of geo) {
        const said = (g.r.pg || []).map((c) => { const p = (net.pins || []).filter((x) => x.index === c.pin), q = p.find((x) => x.dir !== 'out') || p[0]; return `${q ? q.name : 'pin ' + c.pin} ${['', 'high', 'low', 'rise', 'fall'][c.mode]}`; });
        if (!said.length) continue;
        const w = Math.max(...said.map((s) => s.length)) * cw, h = said.length * lh, off = GATE + 9 * k, far = off * 0.74, hand = layout.pinTags[g.r.key];
        const spots = hand ? [hand] : [[off, 0, 'start'], [-off, 0, 'end'], [0, off + h / 2, 'middle'], [0, -(off + h / 2), 'middle'],
          [far, far + h / 2, 'start'], [-far, far + h / 2, 'end'], [far, -(far + h / 2), 'start'], [-far, -(far + h / 2), 'end']];
        let best = null;
        spots.forEach((s, n) => {
          const x0 = g.G[0] + s[0] - (s[2] === 'middle' ? w / 2 : s[2] === 'end' ? w : 0), y0 = g.G[1] + s[1] - h / 2, box = [x0 - 3, y0 - 2, x0 + w + 3, y0 + h + 2];
          let cost = n * 0.35, near = 0;
          for (const c of nodes) if (!(c[0] === g.G[0] && c[1] === g.G[1]) && Math.hypot(c[0] - Math.max(box[0], Math.min(c[0], box[2])), c[1] - Math.max(box[1], Math.min(c[1], box[3]))) < c[2]) cost += 30;
          for (const q of pts) if (q[0] > box[0] - 4 && q[0] < box[2] + 4 && q[1] > box[1] - 4 && q[1] < box[3] + 4) near++;
          cost += Math.min(near, 8) * 3;
          for (const b of boxes) if (box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]) cost += 20;
          if (box[0] < lim[0] || box[1] < lim[1] || box[2] > lim[2] || box[3] > lim[3]) cost += 40;
          if (!best || cost < best.cost - 1e-9) best = { cost, x: g.G[0] + s[0], y0, box, anchor: s[2] };
        });
        boxes.push(best.box);
        tags.set(g.r.slot, { said, x: best.x, y: best.y0 + font * 0.84, anchor: best.anchor });
      }
    }

    /* ---------- defs ---------- */
    const defs = el('defs', {}, svg);
    el('path', { d: 'M0 0 L9 4 L0 8 Z', class: 'arrowhead' },
      el('marker', { id: `${id}-arr`, viewBox: '0 0 9 8', refX: 8, refY: 4, markerWidth: 8, markerHeight: 7, orient: 'auto-start-reverse', markerUnits: 'userSpaceOnUse' }, defs));
    const pat = el('pattern', { id: `${id}-speck`, width: 9, height: 9, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(28)' }, defs);
    el('circle', { cx: 2, cy: 2, r: 1.5, class: 'speck' }, pat);
    el('circle', { cx: 6.5, cy: 6.5, r: 1, class: 'speck' }, pat);
    const grad = (name, attrs, stops) => { const g = el('radialGradient', Object.assign({ id: `${id}-${name}` }, attrs), defs); for (const s of stops) el('stop', { offset: s[0], class: s[1] }, g); return `url(#${id}-${name})`; };
    const cytoFill = grad('cyto', { cx: 0.42, cy: 0.36, r: 0.72 }, [[0, 'cy0'], [0.62, 'cy1'], [1, 'cy2']]);
    const fullFill = grad('full', { cx: 0.42, cy: 0.36, r: 0.72 }, [[0, 'fu0'], [0.62, 'fu1'], [1, 'fu2']]);
    const glowFill = grad('glow', {}, [[0, 'gl0'], [0.45, 'gl0'], [1, 'gl1']]);

    /* ---------- the dish: glass, agar with a little depth ---------- */
    if (layout.dish) {
      const d = layout.dish, plate = d.shape === 'plate';
      const shape = (grow, cls, dy, fill) => {
        const a = plate ? { x: d.x - grow, y: d.y - grow + (dy || 0), width: d.w + 2 * grow, height: d.h + 2 * grow, rx: Math.max(4, d.rx + grow) } : { cx: d.cx, cy: d.cy + (dy || 0), r: d.r + grow };
        a.class = cls; if (fill) a.fill = fill;
        return el(plate ? 'rect' : 'circle', a, svg);
      };
      const cx = plate ? d.x + d.w / 2 : d.cx, cy = plate ? d.y + d.h / 2 : d.cy, rr = plate ? Math.hypot(d.w, d.h) / 2 : d.r;
      const agar = grad('agar', { gradientUnits: 'userSpaceOnUse', cx: f1(cx - rr * 0.12), cy: f1(cy - rr * 0.16), r: f1(rr * 1.08) }, [[0, 'ag0'], [0.6, 'ag1'], [1, 'ag2']]);
      shape(13, 'dish-shadow', 5);
      shape(13, 'dish-lid');
      shape(0, 'dish-agar', 0, agar);
      shape(-5, 'dish-deep');
      shape(-10, 'dish-meniscus');
      if (plate) el('path', { class: 'dish-glint', d: `M${f1(d.x + d.rx * 0.5)} ${f1(d.y - 6.5)} H${f1(d.x + Math.min(d.w * 0.3, d.rx * 0.5 + 90))}` }, svg);
      else { const a0 = -2.5, a1 = -1.95, gr = d.r + 6.5; el('path', { class: 'dish-glint', d: `M${f1(d.cx + gr * Math.cos(a0))} ${f1(d.cy + gr * Math.sin(a0))} A${gr} ${gr} 0 0 1 ${f1(d.cx + gr * Math.cos(a1))} ${f1(d.cy + gr * Math.sin(a1))}` }, svg); }
      if (d.label && plate) { const t = el('text', { class: 'dish-label', x: f1(d.x + d.w / 2), y: f1(d.y + d.h - 20), 'text-anchor': 'middle' }, svg, d.label); if (FONT) t.style.fontSize = FONT + 'px'; }
      else if (d.label) {
        const lr = d.r - 24;
        el('path', { id: `${id}-rim`, d: `M${d.cx - lr} ${d.cy} A${lr} ${lr} 0 0 0 ${d.cx + lr} ${d.cy}`, fill: 'none' }, defs);
        el('textPath', { href: `#${id}-rim`, startOffset: '50%', 'text-anchor': 'middle' }, el('text', { class: 'dish-label' }, svg), d.label);
      }
    }

    const layer = (cls, hidden) => el('g', hidden ? { class: cls, 'aria-hidden': 'true' } : { class: cls }, svg);
    const gBed = layer('beds', true), gNote = layer('notes'), gLook = layer('looks', true), gGlow = layer('glows', true);
    const gWall = layer('walls', true), gHypha = layer('hyphae', true), gMark = layer('marks', true);
    const gGate = layer('gates'), gCell = layer('cells'), gName = layer('names', true), gFly = layer('fly', true), gFault = layer('fault', true);
    for (const nt of layout.notes || []) { const t = el('text', { x: nt[0], y: nt[1], class: 'note', 'text-anchor': nt[3] || 'middle' }, gNote, nt[2]); if (FONT) t.style.fontSize = (FONT + 1) + 'px'; }

    /* ---------- rows: hyphae, node and septum ---------- */
    const G = new Map(), mouths = P.map(() => []);
    for (const g of geo) {
      const r = g.r, rand = rng(hash('row:' + r.key)), gx = g.G[0], gy = g.G[1];
      const parts = [], trail = [], segs = { in: [], out: [] };
      const gg = el('g', { class: 'gate', transform: `translate(${f1(gx)} ${f1(gy)})`, 'data-slot': r.slot }, gGate);
      const num = o.rowNum ? o.rowNum(r, g.n) : g.n + 1, about = `Row ${num}: ${r.text || r.name || ''}`;
      if (o.titles === false) gg.setAttribute('aria-label', about); else el('title', {}, gg, about);
      parts.push(gg);
      let ringEl;
      if (organic) {
        const lum = el('g', { class: 'hypha' }, gHypha), walls = el('g', {}, lum), bed = el('g', { transform: `translate(${f1(1.5 * k)} ${f1(3 * k)})` }, gBed);
        parts.push(lum);
        for (const a of g.arcs) {
          const q = a.q, u0 = leave(q, a.C, R * 0.5), u1 = leave(q, g.G, GATE * 0.3, true);
          const uA = u1 > u0 + 0.02 ? u0 : 0.3, uB = u1 > u0 + 0.02 ? u1 : 0.7, N = 14, left = [], right = [];
          const phase = rand() * TAU, waves = 0.8 + rand() * 1.3;
          const edge = (u, L2, R2) => {
            const v = (u - uA) / (uB - uA), p = q.at(u), t = q.tan(u);
            const hw = (7.4 - 3.2 * Math.pow(v, 0.8)) * k + 3.6 * k * Math.exp(-Math.pow(Math.max(0, dist(p, a.C) - R) / (8 * k), 2)) + 0.65 * k * Math.sin(Math.PI * v) * Math.sin(TAU * v * waves + phase);
            L2.push([p[0] - t[1] * hw, p[1] + t[0] * hw]); R2.push([p[0] + t[1] * hw, p[1] - t[0] * hw]);
          };
          for (let i = 0; i <= N; i++) edge(uA + (uB - uA) * i / N, left, right);
          const d = 'M' + open(left) + 'L' + open(right.reverse()) + 'Z';
          /* the mouth: the short piece that opens this hypha into its own cell. Any other hypha passes under the membrane. */
          const uM = Math.min(uB, leave(q, a.C, R + 9 * k)), ml = [], mr = [];
          for (let i = 0; i <= 5; i++) edge(uA + (uM - uA) * i / 5, ml, mr);
          mouths[a.p].push('M' + open(ml) + 'L' + open(mr.reverse()) + 'Z');
          el('path', { d, class: 'bed' }, bed);
          el('path', { d, class: 'tube-wall' }, walls);
          el('path', { d, class: 'tube' }, lum);
          /* darts inside the hypha point the way its tokens travel */
          const eA = leave(q, a.C, R + 7 * k), eB = leave(q, g.G, GATE + 7 * k, true), vis = q.L - R - GATE;
          for (const v of vis > 190 * k ? [0.3, 0.7] : [0.5]) {
            const u = eB > eA ? eA + (eB - eA) * v : 0.5, p = q.at(u), t = q.tan(u), s = a.side === 'in' ? 1 : -1;
            el('path', { class: 'dart', d: 'M-4.2 -3.9 L4.6 0 L-4.2 3.9 L-1.6 0 Z', transform: `translate(${f1(p[0])} ${f1(p[1])}) rotate(${f1(Math.atan2(s * t[1], s * t[0]) * 180 / Math.PI)}) scale(${f1(k)})` }, lum);
          }
          segs[a.side].push({ p: a.p, at: a.side === 'in' ? q.at : (u) => q.at(1 - u), tan: a.side === 'in' ? q.tan : (u) => { const t = q.tan(1 - u); return [-t[0], -t[1]]; } });
        }
        const w = wobble(rand, [0.06, 0.04, 0.025]), outer = (th) => GATE * (1 + w(th)), node = closed(ring(gx, gy, outer, 14));
        el('path', { d: node, class: 'bed' }, bed);
        el('path', { d: node, class: 'node-wall' }, walls);
        el('path', { d: closed(ring(gx, gy, (th) => outer(th) - 1.5 * k, 14)), class: 'node' }, lum);
        parts.push(el('circle', { cx: f1(gx), cy: f1(gy), r: f1(GATE + 17 * k), class: 'glow', fill: glowFill }, gGlow));
        el('circle', { r: f1(RINGR), class: 'ring-track' }, gg);
        ringEl = el('circle', { r: f1(RINGR), class: 'ring', pathLength: 100, 'stroke-dasharray': '0 100', transform: 'rotate(-90)' }, gg);
        el('circle', { r: f1(RINGR + 5 * k), class: 'hot-ring' }, gg);
        /* the septum: two wall ingrowths and a plug. Enabled, the plug is gone and the pore stands open. */
        const sp = el('g', { transform: `rotate(${f1(g.ang)}) scale(${(k * 1.1).toFixed(2)})`, class: 'septum' }, gg);
        el('ellipse', { rx: 6.6, ry: 5.2, class: 'pore' }, sp);
        el('path', { class: 'lip l', d: 'M-11.4 -4.8 Q-6 -2.6 -0.3 -1.9 L-0.3 1.9 Q-6 2.6 -11.4 4.8 Q-10.4 0 -11.4 -4.8 Z' }, sp);
        el('path', { class: 'lip r', d: 'M11.4 -4.8 Q6 -2.6 0.3 -1.9 L0.3 1.9 Q6 2.6 11.4 4.8 Q10.4 0 11.4 -4.8 Z' }, sp);
        el('ellipse', { rx: 2.9, ry: 3.6, class: 'plug' }, sp);
        el('circle', { r: f1(GATE + 5 * k), class: 'hit' }, gg);
      } else {
        const gChan = gWall;
        for (const a of g.arcs) {
          const q = a.q, isIn = a.side === 'in';
          const uc = leave(q, a.C, R + (isIn ? 1 : 5)), ug = leave(q, g.G, GATE - 1 + (isIn ? 4 : 0), true);
          trail.push(el('path', { d: isIn ? piece(q, uc, Math.max(ug, uc)) : piece(q, Math.max(ug, uc), uc), class: 'channel', 'marker-end': `url(#${id}-arr)` }, gChan));
          segs[a.side].push({ p: a.p, at: isIn ? q.at : (u) => q.at(1 - u), tan: isIn ? q.tan : (u) => { const t = q.tan(1 - u); return [-t[0], -t[1]]; } });
        }
        parts.push(el('circle', { cx: f1(gx), cy: f1(gy), r: GATE + 7, class: 'halo' }, gGlow));
        el('circle', { r: GATE, class: 'ring-track' }, gg);
        ringEl = el('circle', { r: GATE, class: 'ring', pathLength: 100, 'stroke-dasharray': '0 100', transform: 'rotate(-90)' }, gg);
        el('circle', { r: GATE + 7, class: 'hot-ring' }, gg);
        const bar = el('g', { transform: `rotate(${f1(g.ang)})`, class: 'bar' }, gg);
        el('rect', { x: -11, y: -3.5, width: 22, height: 7, rx: 2, class: 'bar-shut' }, bar);
        el('rect', { x: -11, y: -3.5, width: 7.5, height: 7, rx: 2, class: 'bar-open' }, bar);
        el('rect', { x: 3.5, y: -3.5, width: 7.5, height: 7, rx: 2, class: 'bar-open' }, bar);
        /* the number sits off one end of the bar, on the side further from any place or its label */
        const an = g.ang * Math.PI / 180, far = (s) => { const x = gx + s * 25 * Math.cos(an), y = gy + s * 25 * Math.sin(an); return Math.min(...P.map((p) => Math.min(Math.hypot(p.x - x, p.y - y), Math.hypot(p.x + p.dx - x, p.y + p.dy - y) + 6))); };
        const s = GP[g.n][3] || (far(1) > far(-1) ? 1 : -1);
        const nt = el('text', { x: f1(s * 25 * Math.cos(an)), y: f1(s * 25 * Math.sin(an) + 4.5), class: 'gate-num', 'text-anchor': 'middle' }, gg, String(num));
        if (FONT) nt.style.fontSize = FONT + 'px';
        el('circle', { r: GATE + 4, class: 'hit' }, gg);
      }
      for (const lk of g.looks) {
        const kind = lk.t.inhibit ? 'inhibit' : 'test', b = lk.at;
        const mk = el('g', {}, gMark);
        trail.push(mk, el('path', { d: piece(lk.q, leave(lk.q, lk.C, R + 2), 1), class: 'look ' + kind }, gLook),
          el('path', { d: `M${f1(b[0])} ${f1(b[1])} L${f1(gx)} ${f1(gy)}`, class: 'look stem ' + kind }, gLook));
        if (lk.t.inhibit) {
          el('circle', { cx: f1(b[0]), cy: f1(b[1]), r: f1(ZONE), class: 'zone' }, mk);
          el('circle', { cx: f1(b[0]), cy: f1(b[1]), r: f1(DISC), class: 'disc' }, mk);
        } else {
          const s = 9 * k;
          el('path', { class: 'lens', d: `M${f1(b[0] - s)} ${f1(b[1])} Q${f1(b[0])} ${f1(b[1] - s)} ${f1(b[0] + s)} ${f1(b[1])} Q${f1(b[0])} ${f1(b[1] + s)} ${f1(b[0] - s)} ${f1(b[1])} Z` }, mk);
          el('circle', { cx: f1(b[0]), cy: f1(b[1]), r: f1(2.4 * k), class: 'lens-eye' }, mk);
        }
      }
      if (o.onRow) { gg.addEventListener('mouseenter', () => o.onRow(r.slot, true)); gg.addEventListener('mouseleave', () => o.onRow(r.slot, false)); }
      if (o.onRowPress) {
        gg.setAttribute('tabindex', '0'); gg.setAttribute('role', 'button');
        gg.addEventListener('click', (e) => o.onRowPress(r.slot, e));
        gg.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); o.onRowPress(r.slot, e); } });
      }
      G.set(r.slot, { r, n: g.n, g: gg, parts, trail, ring: ringEl, x: gx, y: gy, segs, firedAt: -1e9, en: null, dash: '', timed: null });
    }

    /* ---------- tokens ---------- */
    /* a stained nucleus: a notched bean with two darker nucleoli, so it never reads as an eye */
    const bean = (() => { const pts = []; for (let i = 0; i < 16; i++) { const th = i / 16 * TAU, c = Math.cos(th), s = Math.sin(th); pts.push([R * (0.5 * c + 0.04), R * (0.39 * s + 0.06 + (s < 0 ? 0.13 * Math.exp(-Math.pow(c / 0.42, 2)) : 0))]); } return closed(pts); })();
    function nucleus(g) {
      el('path', { d: bean, class: 'nuc-body' }, g);
      el('circle', { r: f1(R * 0.085), cx: f1(-R * 0.17), cy: f1(R * 0.16), class: 'nuc-dot' }, g);
      el('circle', { r: f1(R * 0.062), cx: f1(R * 0.22), cy: f1(R * 0.1), class: 'nuc-dot' }, g);
      return g;
    }

    /* ---------- places ---------- */
    const cells = P.map((p, i) => {
      const rand = rng(hash('place:' + p.name));
      const g = el('g', { class: 'cell', transform: `translate(${f1(p.x)} ${f1(p.y)})`, 'data-p': i }, gCell);
      if (organic) {
        const size = 0.97 + rand() * 0.08, w = wobble(rand, [0.075, 0.05, 0.028, 0.016]), t = wobble(rand, [1.25, 0.55]);
        const outer = (th) => R * size * (1 + w(th)), inner = (th) => outer(th) - (3.1 + t(th)) * k;
        const dOut = closed(ring(0, 0, outer, 22));
        el('path', { d: dOut, class: 'bed', transform: `translate(${f1(p.x + 1.5 * k)} ${f1(p.y + 3.5 * k)})` }, gBed);
        el('path', { d: dOut, class: 'membrane' }, g);
        el('path', { d: mouths[i].join(''), class: 'mouth', transform: `translate(${f1(-p.x)} ${f1(-p.y)})` }, g);
        const dIn = closed(ring(0, 0, inner, 22));
        el('path', { d: dIn, class: 'cytoplasm', fill: cytoFill }, g);
        el('path', { d: dIn, class: 'cytoplasm full', fill: fullFill }, g);
        for (let v = 0; v < 2; v++) { const a = rand() * TAU, rr = R * (0.5 + rand() * 0.16); el('ellipse', { cx: f1(rr * Math.cos(a)), cy: f1(rr * Math.sin(a)), rx: f1(R * (0.09 + rand() * 0.06)), ry: f1(R * (0.07 + rand() * 0.05)), transform: `rotate(${f1(rand() * 180)} ${f1(rr * Math.cos(a))} ${f1(rr * Math.sin(a))})`, class: 'vacuole' }, g); }
        el('path', { d: dIn, class: 'flush' }, g);
        nucleus(el('g', { class: 'nucleus' }, el('g', { transform: `rotate(${f1(-24 + (rand() - 0.5) * 50)})` }, g)));
        el('path', { d: closed(ring(0, 0, (th) => outer(th) + 3.5 * k, 22)), class: 'focus-ring' }, g);
        el('circle', { r: f1(R + 3), class: 'hit' }, g);
      } else {
        el('circle', { r: R, class: 'membrane' }, g);
        el('circle', { r: R - 3.5, class: 'cytoplasm' }, g);
        nucleus(el('g', { class: 'nucleus' }, el('g', { transform: 'rotate(-24)' }, g)));
      }
      /* names sit above every cell, so no later cell can cover one. The cell itself carries the name for a screen reader. */
      const tx = el('text', { x: f1(p.x + p.dx), y: f1(p.y + p.dy), class: 'cell-label', 'text-anchor': p.anchor }, gName, p.lines.length > 1 ? undefined : p.label);
      if (p.lines.length > 1) p.lines.forEach((s, n) => el('tspan', { x: f1(p.x + p.dx), dy: n ? f1(lh) : 0 }, tx, s));
      if (FONT) tx.style.fontSize = FONT + 'px';
      if (o.onPlace) {
        g.setAttribute('tabindex', '0'); g.setAttribute('role', 'button');
        g.addEventListener('click', (e) => o.onPlace(i, e));
        g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); o.onPlace(i, e); } });
      } else g.setAttribute('role', 'img');
      return { g, has: null, hideUntil: 0 };
    });

    /* ---------- pin tags: what a row waits for outside the dish ---------- */
    for (const t of tags.values()) {
      t.el = el('text', { x: f1(t.x), y: f1(t.y), class: 'pin-tag', 'text-anchor': t.anchor }, gName);
      t.said.forEach((s, n) => el('tspan', { x: f1(t.x), dy: n ? f1(lh) : 0 }, t.el, s));
      if (FONT) t.el.style.fontSize = FONT + 'px';
    }
    /* is the pin all this row waits for? Yes when its tokens were there on this clock, its looks and counter agree, and it still was not enabled */
    function onlyPin(r, rec, mark, fresh, en) {
      if (en.has(r.slot) || r.dg || r.da === 1 || !r.in.every((p) => mark.has(p) && !fresh.has(p))) return false;
      if (!r.tests.every((t) => !fresh.has(t.place) && mark.has(t.place) !== !!t.inhibit)) return false;
      if (!r.cg) return true;
      const v = (rec.counters || [])[r.cg.ctr];
      return v !== undefined && (v === 0) === (r.cg.mode === 1);
    }

    /* ---------- the fault colony ---------- */
    const blot = el('g', { class: 'blot' }, gFault);
    let faultText = null;
    if (layout.fault) {
      const bx = layout.fault[0], by = layout.fault[1], fo = layout.fault[2] || {}, s = fo.scale || 1, rand = rng(hash('fault colony'));
      for (const c of [[0, 0, 30], [26, -14, 19], [-24, 12, 17], [14, 24, 15], [-12, -26, 13]]) {
        const w = wobble(rand, [0.1, 0.07, 0.05]), d = closed(ring(bx + c[0] * s, by + c[1] * s, (th) => c[2] * s * (1 + w(th)), 14));
        el('path', { d, class: 'colony' }, blot);
        el('path', { d, fill: `url(#${id}-speck)` }, blot);
      }
      faultText = fo.side === 'left' ? el('text', { x: f1(bx - 44 * s), y: f1(by + 5), class: 'fault-label', 'text-anchor': 'end' }, blot)
        : el('text', { x: f1(bx), y: f1(by + 62 * s), class: 'fault-label', 'text-anchor': 'middle' }, blot);
      if (FONT) faultText.style.fontSize = FONT + 'px';
    }

    /* ---------- breakpoint flags: an ink flag planted beside the place or row ---------- */
    const gFlag = el('g', { class: 'flags', 'aria-hidden': 'true' });
    svg.insertBefore(gFlag, gFly);
    function setBreaks(b) {
      gFlag.textContent = '';
      const plant = (x, y, off) => {
        const a = off * 0.707, g = el('g', { class: 'flag', transform: `translate(${f1(x + a)} ${f1(y - a)}) scale(${f1(k)})` }, gFlag);
        el('path', { class: 'pole', d: 'M0 0 V-25' }, g);
        el('path', { class: 'cloth', d: 'M0 -26 L17 -20.5 L0 -14 Z' }, g);
      };
      for (const i of (b && b.places) || []) if (P[i]) plant(P[i].x, P[i].y, R - 2);
      for (const s of (b && b.rows) || []) { const gt = G.get(s); if (gt) plant(gt.x, gt.y, GATE); }
    }

    /* ---------- nuclei in flight: in to the node, fuse, divide, out to each destination ---------- */
    const flights = [];
    let raf = 0;
    const DUR = organic ? 640 : 520, MEET = 0.46, PART = 0.54;
    const pose = (e, s, u, size) => {
      const p = s.at(u), t = s.tan(u), squeeze = organic ? Math.sin(Math.PI * Math.min(1, u * 1.15)) * 0.24 : 0;
      e.setAttribute('transform', `translate(${f1(p[0])} ${f1(p[1])}) rotate(${f1(Math.atan2(t[1], t[0]) * 180 / Math.PI)}) scale(${(size * (1 + squeeze)).toFixed(2)} ${(size * (1 - squeeze)).toFixed(2)})`);
    };
    function tick(now) {
      raf = 0;
      for (let i = flights.length - 1; i >= 0; i--) {
        const f = flights[i], u = Math.max(0, Math.min(1, (now - f.t0) / f.dur)), ease = (x) => (x < 0.5 ? 2 * x * x : 1 - 2 * (1 - x) * (1 - x));
        const a = ease(Math.min(1, u / MEET)), b = ease(Math.max(0, (u - PART) / (1 - PART))), small = organic ? 0.52 : 1;
        f.ins.forEach((s, n) => { pose(f.inEl[n], s, a, 1 - (1 - small) * a); f.inEl[n].style.display = u < 0.5 ? '' : 'none'; });
        f.outs.forEach((s, n) => { pose(f.outEl[n], s, b, small + (1 - small) * b); f.outEl[n].style.display = u >= 0.5 ? '' : 'none'; });
        if (u >= 1) land(f);
      }
      if (flights.length) raf = requestAnimationFrame(tick);
    }
    function land(f) {
      f.inEl.concat(f.outEl).forEach((x) => x.remove());
      flights.splice(flights.indexOf(f), 1);
      for (const s of f.outs) { cells[s.p].hideUntil = 0; paintCell(s.p); }
    }
    function fly(gt, dur) {
      /* a token cannot leave a cell it is still travelling to: that trip ends now */
      for (const f of flights.slice()) if (f.outs.some((a) => gt.segs.in.some((b) => b.p === a.p))) land(f);
      if (flights.length > 28) return;
      const now = performance.now();
      const dot = () => { const g = nucleus(el('g', { class: 'nucleus flying' }, gFly)); g.style.display = 'none'; return g; };
      const f = { t0: now, dur, ins: gt.segs.in, outs: gt.segs.out, inEl: gt.segs.in.map(dot), outEl: gt.segs.out.map(dot) };
      for (const s of f.outs) cells[s.p].hideUntil = now + dur + 400;      // land() shows it
      flights.push(f);
      if (!raf) raf = requestAnimationFrame(tick);
    }
    function paintCell(i) {
      const c = cells[i], wait = c.has && performance.now() < c.hideUntil;
      c.g.classList.toggle('has', !!c.has);
      c.g.classList.toggle('arriving', wait);
      if (c.has && !wait && c.landed) { c.landed = false; c.g.classList.remove('settle'); void c.g.getBoundingClientRect(); c.g.classList.add('settle'); }
    }
    const cls = (gt, name, on) => { for (const e of gt.parts) e.classList.toggle(name, !!on); };
    const refire = (gt) => { cls(gt, 'fired', false); void gt.g.getBoundingClientRect(); cls(gt, 'fired', true); };

    let lastT = -1;
    function update(rec, st, uo) {
      const still = !!(uo && uo.still), moving = !still && (!o.motion || o.motion()) && !document.hidden;
      const dur = Math.min(DUR, (uo && uo.dur) || DUR);
      const mark = new Set(rec.marking), en = new Set(rec.enabled), ages = rec.ages || {};
      if (rec.t < lastT) for (const gt of G.values()) if (gt.firedAt > rec.t) { gt.firedAt = -1e9; cls(gt, 'fired', false); }
      if (still) {
        for (const f of flights.slice()) land(f);
        for (const c of cells) { c.landed = false; c.g.classList.remove('settle'); }
        if (uo.recent) for (const [slot, gt] of G) {
          const t = uo.recent[slot];
          gt.firedAt = t === undefined ? -1e9 : t;
          cls(gt, 'still', true); cls(gt, 'fired', t !== undefined);
        }
      }
      for (const s of rec.fired || []) {
        const gt = G.get(s);
        if (!gt) continue;
        gt.firedAt = rec.t;
        cls(gt, 'still', !moving);
        refire(gt);
        if (moving) { fly(gt, dur); for (const sg of gt.segs.out) cells[sg.p].landed = true; }
      }
      cells.forEach((c, i) => {
        const has = mark.has(i);
        if (has !== c.has) {
          c.has = has;
          c.g.setAttribute('aria-label', `${P[i].name}: ${has ? 'holds a token' : 'empty'}${o.onPlace ? `. Press to ${has ? 'remove it' : 'add one'}.` : ''}`);
        }
        paintCell(i);
      });
      for (const [slot, gt] of G) {
        const e = en.has(slot), d = gt.r.delay, dash = d > 0 && e ? `${f1(100 * Math.min(1, (ages[String(slot)] || 0) / d))} 100` : '0 100';
        if (e !== gt.en) { gt.en = e; cls(gt, 'enabled', e); }
        if ((d > 0) !== gt.timed) { gt.timed = d > 0; gt.g.classList.toggle('timed', d > 0); }
        if (dash !== gt.dash) { gt.dash = dash; gt.ring.setAttribute('stroke-dasharray', dash); }
        if (gt.firedAt > -1e8 && rec.t - gt.firedAt > 12) { gt.firedAt = -1e9; cls(gt, 'fired', false); }
      }
      if (tags.size) {
        const fresh = new Set();
        for (const s of rec.fired || []) if (G.has(s)) for (const p of G.get(s).r.in.concat(G.get(s).r.out)) fresh.add(p);
        for (const [slot, t] of tags) t.el.classList.toggle('waiting', onlyPin(G.get(slot).r, rec, mark, fresh, en));
      }
      lastT = rec.t;
    }
    function setFault(text) {
      blot.classList.toggle('on', !!text);
      svg.classList.toggle('faulted', !!text);
      if (faultText) faultText.textContent = text || '';
    }
    function highlight(slot, on) { const gt = G.get(slot); if (!gt) return; for (const e of gt.parts.concat(gt.trail)) e.classList.toggle('hot', !!on); svg.classList.toggle('tracing', !!svg.querySelector('.gate.hot')); }
    function reset() {
      for (const gt of G.values()) { gt.firedAt = -1e9; cls(gt, 'fired', false); for (const e of gt.parts.concat(gt.trail)) e.classList.remove('hot'); }
      svg.classList.remove('tracing');
      for (const c of cells) { c.hideUntil = 0; c.landed = false; c.g.classList.remove('settle'); }
      for (const f of flights) f.inEl.concat(f.outEl).forEach((x) => x.remove());
      flights.length = 0; lastT = -1; setFault('');
    }
    const minWidth = Math.ceil(layout.w * (layout.minLabelPx || 12) / font);
    return { update, setFault, setBreaks, highlight, reset, rows, layout, minWidth };
  }

  /* ---------- the generic path: any net, from the positions the viewer already has ---------- */
  function fromPositions(net, saved, opts) {
    const o = opts || {}, R = o.R || 24, S = o.scale || 1.14, font = o.font || 16;
    const PL = typeof window !== 'undefined' ? window.PetriLayout : null;
    const keyOf = (r) => r.key || r.name || '#' + r.slot;
    let pos = {}, bands = [];
    const flat = saved && (saved.places || saved.rows) ? null : saved, spot = (kind, n) => (flat ? flat[kind + n] : saved && ((kind === 'p:' ? saved.places : saved.rows) || {})[n]);
    const whole = !!saved && net.places.every((n) => spot('p:', n)) && net.rows.every((r) => spot('t:', keyOf(r)));
    if (whole) bands = o.bands || [];                      // every node has a spot: no automatic layout to work out
    if (PL && !whole) {
      try { const lay = PL.layoutGroups(net); pos = PL.merge(lay.pos, saved); bands = o.bands || (saved ? [] : lay.bands || []); } catch (e) { pos = {}; }
    }
    if (saved && (whole || !PL)) {
      if (saved.places || saved.rows) { for (const n in saved.places || {}) pos['p:' + n] = saved.places[n]; for (const n in saved.rows || {}) pos['t:' + n] = saved.rows[n]; }
      else pos = Object.assign({}, saved);
    }
    const ok = (p) => Array.isArray(p) && isFinite(p[0]) && isFinite(p[1]);
    const keys = net.places.map((n) => 'p:' + n).concat(net.rows.map((r) => 't:' + keyOf(r)));
    const have = keys.filter((n) => ok(pos[n])).map((n) => pos[n]);
    const floor = have.length ? Math.max(...have.map((p) => p[1])) + 100 : 60, left = have.length ? Math.min(...have.map((p) => p[0])) : 60;
    let miss = 0;
    for (const n of keys) if (!ok(pos[n])) { pos[n] = [left + (miss % 8) * 104, floor + Math.floor(miss / 8) * 92]; miss++; }   // anything without a spot goes on a spare shelf
    const xs = keys.map((n) => pos[n][0]), ys = keys.map((n) => pos[n][1]);
    const turn = o.frame ? o.frame.turn : o.fit === 'narrow' && (Math.max(...xs) - Math.min(...xs)) > (Math.max(...ys) - Math.min(...ys));
    const F = o.frame || null;
    const x0 = F ? F.x0 : keys.length ? Math.min(...xs) : 0, y0 = F ? F.y0 : keys.length ? Math.min(...ys) : 0;
    const [padX, padT, padB] = o.pad || [84, 78, o.mode === 'diagram' ? 84 : 128];
    const tr = (p) => (turn ? [padX + (p[1] - y0) * S, padT + (p[0] - x0) * S] : [padX + (p[0] - x0) * S, padT + (p[1] - y0) * S]);
    const L = { R, font, autoLabels: true, places: {}, gates: {}, notes: [], minLabelPx: o.minLabelPx || 12 };
    let mx = 0, my = 0;
    /* a group name already written on its band, or shared by every place, is left off the cell */
    const groups = net.placeGroup || [], firstDot = net.places.length ? net.places[0].split('.')[0] + '.' : '';
    const shared = net.places.length > 1 && firstDot.length > 1 && net.places.every((n) => n.startsWith(firstDot)) ? firstDot : '';
    const short = (n, i) => (o.mode === 'diagram' && !o.shortNames ? n : shared ? n.slice(shared.length) : bands.length && groups[i] && n.startsWith(groups[i] + '.') ? n.slice(groups[i].length + 1) : n);
    net.places.forEach((n, i) => { const p = tr(pos['p:' + n]); L.places[n] = [Math.round(p[0]), Math.round(p[1]), short(n, i)]; mx = Math.max(mx, p[0]); my = Math.max(my, p[1]); });
    for (const r of net.rows) { const p = tr(pos['t:' + keyOf(r)]); L.gates[r.key] = [Math.round(p[0]), Math.round(p[1])]; mx = Math.max(mx, p[0]); my = Math.max(my, p[1]); }
    L.w = Math.max(Math.round(mx + padX), 300); L.h = Math.round(my + padB);
    if (F) { L.w = F.w; L.h = F.h; }
    L.frame = { x0, y0, turn, w: L.w, h: L.h };
    L.unmap = (p) => (turn ? [(p[1] - padT) / S + x0, (p[0] - padX) / S + y0] : [(p[0] - padX) / S + x0, (p[1] - padT) / S + y0]);
    if (o.mode !== 'diagram') L.dish = { shape: 'plate', x: 15, y: 15, w: L.w - 30, h: L.h - 34, rx: Math.min(64, L.w / 6), label: o.label || '' };
    L.fault = [L.w - 74, L.h - 74, { scale: 0.62, side: 'left' }];
    for (const b of bands) { const p = tr([b.x0, (b.y0 + b.y1) / 2]), q = tr([b.x0, b.y0]); L.notes.push(turn ? [Math.round(p[0]), Math.max(50, Math.round(p[1] + 6)), b.group, 'middle'] : [Math.max(40, Math.round(q[0])), Math.max(50, Math.round(q[1] + 26)), b.group, 'start']); }
    return L;
  }
  function mount(svg, net, pos, opts) { return create(svg, net, fromPositions(net, pos, opts), opts); }

  /* ---------- one mark on its own, for a key. Drawn by the same code as the dish. ---------- */
  function key(svg, kind) {
    const row = (extra) => Object.assign({ slot: 0, key: 'key', ln: 1, text: '', in: [0], out: [1], tests: [], delay: 0 }, extra || {});
    const two = { w: 132, h: 64, R: 22, places: { a: [-6, 32, ''], b: [138, 32, ''] }, gates: { key: [66, 32] } };
    const one = { w: 64, h: 64, R: 22, places: { a: [32, 32, ''] }, gates: {} };
    const look = { w: 132, h: 64, R: 22, places: { a: [-6, 44, ''], b: [138, 44, ''], c: [-4, -22, ''] }, gates: { key: [76, 44, { c: 0 }] } };
    const rec = { t: 0, marking: [], enabled: [], fired: [], ages: {} };
    let net = { places: ['a', 'b'], rows: [row()] }, lay = two;
    if (kind === 'cell' || kind === 'token' || kind === 'flag') { net = { places: ['a'], rows: [] }; lay = kind === 'flag' ? { w: 64, h: 64, R: 18, places: { a: [28, 42, ''] }, gates: {} } : one; if (kind === 'token') rec.marking = [0]; }
    else if (kind === 'open') rec.enabled = [0];
    else if (kind === 'ring') { net.rows = [row({ delay: 10 })]; rec.enabled = [0]; rec.ages = { 0: 6 }; }
    else if (kind === 'fired') rec.fired = [0];
    else if (kind === 'pin') { net = { places: ['a', 'b'], pins: [{ name: 'BTN', index: 0, dir: 'in' }], rows: [row({ pg: [{ pin: 0, mode: 1 }] })] }; lay = Object.assign({}, two, { font: 16, pinTags: { key: [0, -23, 'middle'] }, gates: { key: [66, 42] }, places: { a: [-6, 42, ''], b: [138, 42, ''] } }); rec.marking = [0]; }
    else if (kind === 'disc' || kind === 'lens') { net = { places: ['a', 'b', 'c'], rows: [row({ tests: [{ place: 2, inhibit: kind === 'disc' }] })] }; lay = look; }
    else if (kind === 'colony') { net = { places: [], rows: [] }; lay = { w: 96, h: 64, R: 22, places: {}, gates: {}, fault: [46, 34, { scale: 0.72 }] }; }
    const v = create(svg, net, lay, { mode: 'dish', idp: 'key-' + kind });
    v.update(rec, null, { still: true });
    if (kind === 'colony') v.setFault(' ');
    if (kind === 'flag') v.setBreaks({ places: [0] });
    return v;
  }

  window.PetriDish = { create, fromPositions, mount, key };
})();
