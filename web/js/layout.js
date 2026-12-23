/* Layered auto-layout for a net: places and rows as one bipartite graph,
 * left to right from the initially marked places. Back arcs (loops) are
 * left out of the layering and drawn as curves under the nodes. Long chains
 * wrap into bands so a 30-layer net stays readable.
 * Positions are keyed "p:NAME" and "t:KEY" (KEY = row key from pn.js: the
 * row name, "#2" added to repeats), which is also the saved-positions sidecar
 * format. layoutGroups() lays out each `net` section on its own band, so a
 * linked net (four.pn) reads as one protocol per band.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PetriLayout = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const GX = 104, GY = 92, MAX_LAYERS = 14, PAD = 56;

  const rowKey = (r) => r.key || r.name || '#' + r.slot;

  function layout(net) {
    const nP = net.places.length, nR = net.rows.length;
    const N = nP + nR; // 0..nP-1 places, nP.. rows
    const succ = Array.from({ length: N }, () => []);
    net.rows.forEach((r, j) => {
      for (const p of r.in) succ[p].push(nP + j);
      for (const p of r.out) succ[nP + j].push(p);
    });
    // DFS to find back edges
    const state = new Uint8Array(N), back = new Set(), orderSeen = [];
    const roots = [];
    net.init.forEach((v, i) => { if (v) roots.push(i); });
    net.rows.forEach((r, j) => { if (!r.in.length) roots.push(nP + j); });
    for (let i = 0; i < N; i++) roots.push(i);
    for (const r0 of roots) {
      if (state[r0]) continue;
      const stack = [[r0, 0]];
      state[r0] = 1; orderSeen.push(r0);
      while (stack.length) {
        const top = stack[stack.length - 1];
        const [v, k] = top;
        if (k < succ[v].length) {
          top[1]++;
          const w = succ[v][k];
          // arcs into an initially marked place return a token to a start: treat as loops
          if (state[w] === 1 || (w < nP && net.init[w])) back.add(v + ',' + w);
          else if (!state[w]) { state[w] = 1; orderSeen.push(w); stack.push([w, 0]); }
        } else { state[v] = 2; stack.pop(); }
      }
    }
    // longest-path layering on the DAG
    const indeg = new Int32Array(N), layer = new Int32Array(N);
    for (let v = 0; v < N; v++) for (const w of succ[v]) if (!back.has(v + ',' + w)) indeg[w]++;
    const q = orderSeen.filter((v) => indeg[v] === 0);
    while (q.length) {
      const v = q.shift();
      for (const w of succ[v]) {
        if (back.has(v + ',' + w)) continue;
        layer[w] = Math.max(layer[w], layer[v] + 1);
        if (--indeg[w] === 0) q.push(w);
      }
    }
    const nL = Math.max(0, ...layer) + 1;
    const cols = Array.from({ length: nL }, () => []);
    for (const v of orderSeen) cols[layer[v]].push(v);
    // barycentre ordering, a few sweeps
    const pred = Array.from({ length: N }, () => []);
    for (let v = 0; v < N; v++) for (const w of succ[v]) { pred[w].push(v); }
    const pos = new Float64Array(N);
    const setPos = () => cols.forEach((c) => c.forEach((v, i) => { pos[v] = i - (c.length - 1) / 2; }));
    setPos();
    for (let s = 0; s < 6; s++) {
      const down = s % 2 === 0;
      const seq = down ? cols : cols.slice().reverse();
      for (const c of seq) {
        const key = new Map();
        for (const v of c) {
          const nb = (down ? pred[v] : succ[v]).filter((u) => layer[u] !== layer[v]);
          key.set(v, nb.length ? nb.reduce((a, u) => a + pos[u], 0) / nb.length : pos[v]);
        }
        c.sort((a, b) => key.get(a) - key.get(b));
        c.forEach((v, i) => { pos[v] = i - (c.length - 1) / 2; });
      }
    }
    // coordinates, wrapping into bands
    const bands = Math.ceil(nL / MAX_LAYERS);
    const perBand = Math.ceil(nL / bands);
    const maxCol = Math.max(1, ...cols.map((c) => c.length));
    const bandH = maxCol * GY + 40;
    const xy = {};
    cols.forEach((c, L) => {
      const b = Math.floor(L / perBand), x = PAD + (L % perBand) * GX;
      c.forEach((v, i) => {
        const y = PAD + b * bandH + (maxCol - 1) * GY / 2 + (i - (c.length - 1) / 2) * GY;
        xy[keyOf(net, v)] = [x, y];
      });
    });
    return xy;
  }

  function keyOf(net, v) {
    const nP = net.places.length;
    return v < nP ? 'p:' + net.places[v] : 't:' + rowKey(net.rows[v - nP]);
  }

  /* Merge a saved sidecar ({"p:IDLE":[x,y], ...} or {places:{}, rows:{}}) over the auto layout. */
  function merge(auto, saved) {
    const out = Object.assign({}, auto);
    if (!saved) return out;
    if (saved.places || saved.rows) {
      for (const k in saved.places || {}) if ('p:' + k in out) out['p:' + k] = saved.places[k];
      for (const k in saved.rows || {}) if ('t:' + k in out) out['t:' + k] = saved.rows[k];
    } else for (const k in saved) if (k in out) out[k] = saved[k];
    return out;
  }

  /* One band per net section; returns {pos, bands: [{group, y0, y1, x0, x1}]}.
   * A global place joins the band of the first section whose rows use it. */
  function layoutGroups(net) {
    const home = net.places.map((_, i) => net.placeGroup[i] || '');
    for (let i = 0; i < home.length; i++) {
      if (home[i]) continue;
      const r = net.rows.find((row) => row.group && (row.in.includes(i) || row.out.includes(i)));
      if (r) home[i] = r.group;
    }
    const groups = net.groups.filter((g) => home.includes(g) || net.rows.some((r) => r.group === g));
    if (groups.length <= 1) return { pos: layout(net), bands: [] };
    const pos = {}, bands = [];
    let y = 0;
    for (const g of groups) {
      const pIx = [], map = new Map();
      home.forEach((h, i) => { if (h === g) { map.set(i, pIx.length); pIx.push(i); } });
      const rows = net.rows.filter((r) => r.group === g);
      const sub = {
        places: pIx.map((i) => net.places[i]), init: pIx.map((i) => net.init[i]),
        rows: rows.map((r) => Object.assign({}, r, {
          in: r.in.filter((p) => map.has(p)).map((p) => map.get(p)),
          out: r.out.filter((p) => map.has(p)).map((p) => map.get(p)) })),
      };
      const xy = layout(sub);
      const ys = Object.values(xy).map((v) => v[1]), xs = Object.values(xy).map((v) => v[0]);
      if (!ys.length) continue;
      const lo = Math.min(...ys), hi = Math.max(...ys);
      const dy = y + PAD - lo + 24;
      for (const k in xy) pos[k] = [xy[k][0], xy[k][1] + dy];
      bands.push({ group: g, y0: y + 8, y1: hi + dy + 40, x0: Math.min(...xs) - 40, x1: Math.max(...xs) + 40 });
      y = hi + dy + 56;
    }
    return { pos, bands };
  }

  return { layout, layoutGroups, merge, rowKey };
});
