/* The growing culture. It draws the same marks as lib/dish.js, which stays as it is, but can draw a
 * thread half grown and a net between two shapes. Shapes, seeds and classes match dish.js, so when the net
 * is finished PetriDish can take over without a visible change.
 *
 * Culture.create(svg, {cells:[{id,name}], rows:[{id,key,timed}]}) -> { draw(state), clear() }
 *   state.cells: Map id -> {x, y, R, s}           s = size 0..1, o = opacity (1 if left out)
 *   state.piled: true while petals lie on one another; parts then stack by their `leaf` number
 *   state.rows:  Map id -> {a, b, h, R, t}        a, b = cell ids, h = bow in px, t = 0..3: thread out of a, node, thread into b
 * Culture.nodeAt(A, B, h) -> [x, y]                where a row's node sits
 */
(function () {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg', TAU = Math.PI * 2;
  const el = (tag, attrs, parent) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; };
  const f1 = (v) => String(Math.round(v * 10) / 10), dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const clamp = (v) => Math.max(0, Math.min(1, v));
  /* the seeded decoration of dish.js, copied so one name gives one shape in both */
  const hash = (s) => { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
  const rng = (seed) => () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const wobble = (rand, amps) => { const h = amps.map((A, i) => [i + 2, A * (0.45 + 0.55 * rand()), rand() * TAU]); return (th) => h.reduce((a, c) => a + c[1] * Math.cos(c[0] * th + c[2]), 0); };
  const ring = (rf, n) => { const pts = []; for (let i = 0; i < n; i++) { const th = i / n * TAU, r = rf(th); pts.push([r * Math.cos(th), r * Math.sin(th)]); } return pts; };
  const curve = (pts, loop) => {
    const n = pts.length, at = (i) => (loop ? pts[(i + n) % n] : pts[Math.max(0, Math.min(n - 1, i))]);
    let d = `${loop ? 'M' : ''}${f1(pts[0][0])} ${f1(pts[0][1])}`;
    for (let i = 0; i < (loop ? n : n - 1); i++) {
      const a = at(i - 1), b = at(i), c = at(i + 1), e = at(i + 2);
      d += `C${f1(b[0] + (c[0] - a[0]) / 6)} ${f1(b[1] + (c[1] - a[1]) / 6)} ${f1(c[0] - (e[0] - b[0]) / 6)} ${f1(c[1] - (e[1] - b[1]) / 6)} ${f1(c[0])} ${f1(c[1])}`;
    }
    return d + (loop ? 'Z' : '');
  };
  function quad(a, b, bend) {
    const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1, m = [(a[0] + b[0]) / 2 - dy / L * bend, (a[1] + b[1]) / 2 + dx / L * bend];
    const at = (u) => { const v = 1 - u; return [v * v * a[0] + 2 * u * v * m[0] + u * u * b[0], v * v * a[1] + 2 * u * v * m[1] + u * u * b[1]]; };
    const tan = (u) => { const x = 2 * (1 - u) * (m[0] - a[0]) + 2 * u * (b[0] - m[0]), y = 2 * (1 - u) * (m[1] - a[1]) + 2 * u * (b[1] - m[1]), l = Math.hypot(x, y) || 1; return [x / l, y / l]; };
    return { L, at, tan };
  }
  const leave = (q, c, d, fromEnd) => { const n = Math.max(48, Math.ceil(q.L / 2.5)); for (let i = 0; i <= n; i++) { const u = fromEnd ? 1 - i / n : i / n; if (dist(q.at(u), c) >= d) return u; } return fromEnd ? 0 : 1; };
  const nodeAt = (A, B, h) => { const dx = B[0] - A[0], dy = B[1] - A[1], L = Math.hypot(dx, dy) || 1; return [(A[0] + B[0]) / 2 - dy / L * h, (A[1] + B[1]) / 2 + dx / L * h]; };

  function create(svg, parts) {
    svg.textContent = '';
    svg.classList.add('netsvg', 'dish');
    const layer = (c) => el('g', { class: c }, svg), id = svg.id;
    const defs = el('defs', {}, svg), g0 = el('radialGradient', { id: id + '-cyto', cx: 0.42, cy: 0.36, r: 0.72 }, defs);
    for (const s of [[0, 'cy0'], [0.62, 'cy1'], [1, 'cy2']]) el('stop', { offset: s[0], class: s[1] }, g0);
    const gBed = layer('beds'), gHypha = layer('hyphae'), gGate = layer('gates'), gCell = layer('cells');

    const rows = new Map(), cells = new Map();
    for (const r of parts.rows) {
      const rand = rng(hash('row:' + r.key)), lum = el('g', { class: 'hypha' }, gHypha), walls = el('g', {}, lum), arcs = [];
      for (const side of ['in', 'out']) {
        arcs.push({ side, phase: rand() * TAU, waves: 0.8 + rand() * 1.3, bed: el('path', { class: 'bed' }, gBed), wall: el('path', { class: 'tube-wall' }, walls), tube: el('path', { class: 'tube' }, lum),
          darts: [0, 1].map(() => el('path', { class: 'dart', d: 'M-4.2 -3.9 L4.6 0 L-4.2 3.9 L-1.6 0 Z' }, lum)) });
      }
      const w = wobble(rand, [0.06, 0.04, 0.025]), outer = (th) => 12.5 * (1 + w(th));
      const nBed = el('path', { d: curve(ring(outer, 14), true), class: 'bed' }, gBed), nWall = el('path', { d: curve(ring(outer, 14), true), class: 'node-wall' }, walls);
      const node = el('path', { d: curve(ring((th) => outer(th) - 1.5, 14), true), class: 'node' }, lum);
      const g = el('g', { class: 'gate' + (r.timed ? ' timed' : '') }, gGate), track = el('circle', { class: 'ring-track' }, g), sp = el('g', { class: 'septum' }, g);
      el('path', { class: 'lip l', d: 'M-11.4 -4.8 Q-6 -2.6 -0.3 -1.9 L-0.3 1.9 Q-6 2.6 -11.4 4.8 Q-10.4 0 -11.4 -4.8 Z' }, sp);
      el('path', { class: 'lip r', d: 'M11.4 -4.8 Q6 -2.6 0.3 -1.9 L0.3 1.9 Q6 2.6 11.4 4.8 Q10.4 0 11.4 -4.8 Z' }, sp);
      el('ellipse', { rx: 2.9, ry: 3.6, class: 'plug' }, sp);
      rows.set(r.id, { o: '', all: [lum, g, nBed, ...arcs.map((a) => a.bed)], arcs, node: [nWall, node], nBed, g, track, sp, last: '' });
    }
    for (const c of parts.cells) {
      const rand = rng(hash('place:' + c.name)), size = 0.97 + rand() * 0.08, w = wobble(rand, [0.075, 0.05, 0.028, 0.016]), t = wobble(rand, [1.25, 0.55]), R = 26;
      const outer = (th) => R * size * (1 + w(th)), inner = (th) => outer(th) - (3.1 + t(th));
      const dOut = curve(ring(outer, 22), true), dIn = curve(ring(inner, 22), true), bed = el('path', { d: dOut, class: 'bed' }, gBed);
      const g = el('g', { class: 'cell' }, gCell), under = el('g', {}, g), mouths = el('path', { class: 'mouth' }, g), over = el('g', {}, g);
      el('path', { d: dOut, class: 'membrane' }, under);
      el('path', { d: dIn, class: 'cytoplasm', fill: `url(#${id}-cyto)` }, over);
      for (let v = 0; v < 2; v++) { const a = rand() * TAU, rr = R * (0.5 + rand() * 0.16), x = rr * Math.cos(a), y = rr * Math.sin(a); el('ellipse', { cx: f1(x), cy: f1(y), rx: f1(R * (0.09 + rand() * 0.06)), ry: f1(R * (0.07 + rand() * 0.05)), transform: `rotate(${f1(rand() * 180)} ${f1(x)} ${f1(y)})`, class: 'vacuole' }, over); }
      cells.set(c.id, { o: '', g, bed, scaled: [under, over], mouths, last: '', open: '' });
    }

    /* one thread between parameters p0 and p1 of its curve; a tip that is still growing is round */
    function tube(a, q, C, R, k, uA, uB, p0, p1, tipAt) {
      const left = [], right = [], N = 14, cap = 10 * k / q.L;
      for (let i = 0; i <= N; i++) {
        let u = p0 + (p1 - p0) * i / N;
        if (tipAt) { const e = i / N; u = tipAt > 0 ? p0 + (p1 - p0) * (1 - (1 - e) * (1 - e)) : p0 + (p1 - p0) * e * e; }   // more points near the tip
        const v = (u - uA) / (uB - uA || 1), p = q.at(u), t = q.tan(u);
        let hw = (7.4 - 3.2 * Math.pow(clamp(v), 0.8)) * k + 3.6 * k * Math.exp(-Math.pow(Math.max(0, dist(p, C) - R) / (8 * k), 2)) + 0.65 * k * Math.sin(Math.PI * v) * Math.sin(TAU * v * a.waves + a.phase);
        if (tipAt) { const x = clamp((tipAt > 0 ? p1 - u : u - p0) / cap); hw *= Math.sqrt(1 - (1 - x) * (1 - x)); }
        left.push([p[0] - t[1] * hw, p[1] + t[0] * hw]); right.push([p[0] + t[1] * hw, p[1] - t[0] * hw]);
      }
      return 'M' + curve(left) + 'L' + curve(right.reverse()) + 'Z';
    }

    /* petals that lie on one another: each leaf is then a whole sheet, over the leaves before it. A thread between two leaves lies in the lower one. */
    let sheets = null, piled = false;
    const leafOf = new Map(parts.cells.map((c) => [c.id, c.leaf || 0]));
    function pile(on) {
      if (on === piled) return;
      piled = on;
      const flat = [gBed, gHypha, gGate, gCell];
      if (on && !sheets) sheets = [...Array(Math.max(...leafOf.values()) + 1)].map(() => { const s = el('g', {}, svg); return ['beds', 'hyphae', 'gates', 'cells'].map((c) => el('g', { class: c }, s)); });
      for (const r of parts.rows) { const q = rows.get(r.id), to = on ? sheets[r.leaf || 0] : flat; for (const e of [...q.arcs.map((a) => a.bed), q.nBed]) to[0].appendChild(e); to[1].appendChild(q.all[0]); to[2].appendChild(q.g); }
      for (const [id, c] of cells) { const to = on ? sheets[leafOf.get(id)] : flat; to[0].appendChild(c.bed); to[3].appendChild(c.g); }
    }

    const fade = (part, els, o) => { const v = o === undefined || o >= 1 ? '' : o.toFixed(2); if (v !== part.o) { part.o = v; for (const e of els) e.style.opacity = v; } };

    function draw(st) {
      pile(!!st.piled);
      const open = new Map();
      for (const [id, r] of rows) {
        const s = st.rows.get(id), on = !!s && s.t > 0;
        if (on) fade(r, r.all, s.o);
        if (!on) { if (r.last !== 'off') { r.last = 'off'; for (const e of r.all) e.style.display = 'none'; r.mouths = null; } continue; }
        const A = st.cells.get(s.a), B = st.cells.get(s.b), sig = [A.x, A.y, B.x, B.y, A.R, s.h, s.t].map((v) => v.toFixed(2)).join();
        if (sig !== r.last) {
          if (r.last === 'off' || r.last === '') for (const e of r.all) e.style.display = '';
          r.last = sig;
          const R = s.R, k = R / 26, GATE = 12.5 * k, G = nodeAt([A.x, A.y], [B.x, B.y], s.h), grown = [clamp(s.t), clamp(s.t - 2)];
          r.mouths = [];
          r.arcs.forEach((a, n) => {
            const cell = n ? B : A, C = [cell.x, cell.y], q = quad(C, G, n ? -s.h / 2 : s.h / 2), g = grown[n];
            const u0 = leave(q, C, R * 0.5), u1 = leave(q, G, GATE * 0.3, true), uA = u1 > u0 + 0.02 ? u0 : 0.3, uB = u1 > u0 + 0.02 ? u1 : 0.7;
            for (const e of [a.wall, a.tube, a.bed]) e.style.display = g > 0 ? '' : 'none';
            const eA = leave(q, C, R + 7 * k), eB = leave(q, G, GATE + 7 * k, true), two = q.L - R - GATE > 190 * k;
            a.darts.forEach((d, i) => {
              const v = two ? [0.3, 0.7][i] : 0.5, u = eB > eA ? eA + (eB - eA) * v : 0.5, show = g >= 1 && (two || i === 0);
              d.style.display = show ? '' : 'none';
              if (!show) return;
              const p = q.at(u), t = q.tan(u), sg = n ? -1 : 1;
              d.setAttribute('transform', `translate(${f1(p[0])} ${f1(p[1])}) rotate(${f1(Math.atan2(sg * t[1], sg * t[0]) * 180 / Math.PI)}) scale(${f1(k)})`);
            });
            if (g <= 0) return;
            const p0 = n ? uB - (uB - uA) * g : uA, p1 = n ? uB : uA + (uB - uA) * g, d = tube(a, q, C, R, k, uA, uB, p0, p1, g < 1 ? (n ? -1 : 1) : 0);
            a.wall.setAttribute('d', d); a.tube.setAttribute('d', d); a.bed.setAttribute('d', d);
            a.bed.setAttribute('transform', `translate(${f1(1.5 * k)} ${f1(3 * k)})`);
            const uM = Math.min(p1, leave(q, C, R + 9 * k));
            if (p0 < uM - 0.01 && cell.s > 0.98) {
              const l = [], m = [];
              for (let i = 0; i <= 5; i++) {
                const u = p0 + (uM - p0) * i / 5, v = (u - uA) / (uB - uA), p = q.at(u), t = q.tan(u);
                const hw = (7.4 - 3.2 * Math.pow(clamp(v), 0.8)) * k + 3.6 * k * Math.exp(-Math.pow(Math.max(0, dist(p, C) - R) / (8 * k), 2)) + 0.65 * k * Math.sin(Math.PI * v) * Math.sin(TAU * v * a.waves + a.phase);
                l.push([p[0] - t[1] * hw, p[1] + t[0] * hw]); m.push([p[0] + t[1] * hw, p[1] - t[0] * hw]);
              }
              r.mouths.push([n ? s.b : s.a, 'M' + curve(l) + 'L' + curve(m.reverse()) + 'Z']);
            }
          });
          const ns = clamp(s.t - 1), T = `translate(${f1(G[0])} ${f1(G[1])}) scale(${(k * ns).toFixed(3)})`;
          for (const e of r.node) e.setAttribute('transform', T);
          r.nBed.setAttribute('transform', `translate(${f1(G[0] + 1.5 * k)} ${f1(G[1] + 3 * k)}) scale(${(k * ns).toFixed(3)})`);
          let fx = 0, fy = 0;
          for (const [c, sg] of [[A, 1], [B, -1]]) { const L = dist([c.x, c.y], G) || 1; fx += sg * (G[0] - c.x) / L; fy += sg * (G[1] - c.y) / L; }
          if (Math.hypot(fx, fy) < 0.2) { fx = G[0] - A.x; fy = G[1] - A.y; }
          r.g.setAttribute('transform', `translate(${f1(G[0])} ${f1(G[1])})`);
          r.sp.setAttribute('transform', `rotate(${f1(Math.atan2(fy, fx) * 180 / Math.PI + 90)}) scale(${(k * 1.1 * ns).toFixed(3)})`);
          r.track.setAttribute('r', f1((GATE + 6 * k) * ns)); r.track.style.opacity = ns;
          r.g.style.display = ns > 0 ? '' : 'none';
        }
        for (const [c, d] of r.mouths) open.set(c, (open.get(c) || '') + d);
      }
      for (const [id, c] of cells) {
        const s = st.cells.get(id), on = !!s && s.s > 0.01, sig = on ? [s.x, s.y, s.R, s.s].map((v) => v.toFixed(2)).join() : 'off';
        if (on) fade(c, [c.g, c.bed], s.o);
        if (sig !== c.last) {
          c.g.style.display = c.bed.style.display = on ? '' : 'none';
          c.last = sig;
          if (on) {
            const k = s.R / 26 * s.s, T = `translate(${f1(s.x)} ${f1(s.y)}) scale(${k.toFixed(3)})`;
            for (const e of c.scaled) e.setAttribute('transform', T);
            c.bed.setAttribute('transform', `translate(${f1(s.x + 1.5 * k)} ${f1(s.y + 3.5 * k)}) scale(${k.toFixed(3)})`);
          }
        }
        const m = on ? open.get(id) || '' : '';
        if (m !== c.open) { c.open = m; c.mouths.setAttribute('d', m); }
      }
    }
    return { draw };
  }
  window.Culture = { create, nodeAt };
})();
