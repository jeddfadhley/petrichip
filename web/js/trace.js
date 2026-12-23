/* Trace loader. Turns a per-clock JSON trace (from sw/petri/model.py, the
 * JS model, or a STEP-mode chip capture) into arrays indexed like the net.
 *
 * Accepted shape, lenient on purpose:
 *   { "clocks": [ { "t": 0,
 *       "mark":  ["IDLE"] | 5 (bitmask, bit i = place i) | [1,0,1] | {"IDLE":1},
 *       "fired": [0, 3] | ["start"] | 9 (bitmask),
 *       "ages":  [0, 4, ...]            optional, per row
 *       "pins":  {"TX": 1} | [1, 0] (trace.pins order) | 0x100 (bit = engine pin index)
 *       "ctr":   [8, 0]                 optional, per counter
 *   } ], "places": [...], "rows": [...], "pins": [...] }      names optional
 * Top-level "trace" or "steps" are taken as "clocks"; "marking" as "mark",
 * "age" as "ages", "counters" as "ctr".
 * A record holds the registers at the start of clock t and the rows that
 * fire during it.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PetriTrace = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  function bitsOf(n, len) {
    const a = new Array(len).fill(0);
    for (let i = 0; i < len; i++) a[i] = Math.floor(n / 2 ** i) % 2;
    return a;
  }

  function normalise(net, raw) {
    const clocksIn = raw.clocks || raw.trace || raw.steps || (Array.isArray(raw) ? raw : null);
    if (!clocksIn) throw new Error('trace: no "clocks" array');
    const nP = net.places.length, nR = net.rows.length, nPin = net.pins.length;
    const pIx = new Map(net.places.map((n, i) => [n, i]));
    const rIx = new Map();
    net.rows.forEach((r, i) => { rIx.set(r.label, i); if (r.name) rIx.set(r.name, i); });
    const pinIx = new Map(net.pins.map((p, i) => [p.name, i]));
    const tracePins = raw.pins || null;

    const placeOf = (n) => {
      if (typeof n === 'number') return n;
      if (!pIx.has(n)) throw new Error(`trace: unknown place ${n}`);
      return pIx.get(n);
    };

    const out = [];
    clocksIn.forEach((c, k) => {
      const t = c.t !== undefined ? c.t : c.clock !== undefined ? c.clock : k;
      let mark = c.mark !== undefined ? c.mark : c.marking;
      let m;
      if (typeof mark === 'number' || typeof mark === 'string' && /^(0x)?[0-9a-f]+$/i.test(mark)) m = bitsOf(Number(mark), nP);
      else if (Array.isArray(mark) && mark.length && typeof mark[0] === 'string') {
        m = new Array(nP).fill(0); for (const n of mark) m[placeOf(n)] = 1;
      } else if (Array.isArray(mark)) { m = new Array(nP).fill(0); mark.forEach((v, i) => { if (i < nP) m[i] = v ? 1 : 0; }); }
      else if (mark && typeof mark === 'object') { m = new Array(nP).fill(0); for (const n in mark) if (mark[n]) m[placeOf(n)] = 1; }
      else m = null;

      let f = c.fired !== undefined ? c.fired : c.fire;
      let fired = [];
      if (typeof f === 'number') fired = bitsOf(f, nR).flatMap((v, i) => (v ? [i] : []));
      else if (Array.isArray(f)) fired = f.map((x) => {
        if (typeof x === 'number') return x;
        if (!rIx.has(x)) throw new Error(`trace: unknown row ${x}`);
        return rIx.get(x);
      });

      let pins = null;
      const pv = c.pins !== undefined ? c.pins : c.wire;
      if (typeof pv === 'number') pins = net.pins.map((p) => Math.floor(pv / 2 ** p.index) % 2);
      else if (Array.isArray(pv)) {
        pins = new Array(nPin).fill(0);
        pv.forEach((v, i) => {
          const j = tracePins ? pinIx.get(tracePins[i]) : i;
          if (j !== undefined && j < nPin) pins[j] = v ? 1 : 0;
        });
      } else if (pv && typeof pv === 'object') {
        pins = new Array(nPin).fill(0);
        for (const n in pv) if (pinIx.has(n)) pins[pinIx.get(n)] = pv[n] ? 1 : 0;
      }
      const ages = c.ages || c.age || null;
      const ctr = c.ctr || c.counters || null;
      out.push({ t, mark: m, fired, ages, pins, ctr });
    });
    // fill missing markings forward (a trace may list only changes)
    let last = Array.from(net.init);
    for (const c of out) { if (!c.mark) c.mark = last.slice(); last = c.mark; }
    return { clocks: out, source: raw.source || 'file' };
  }

  return { normalise };
});
