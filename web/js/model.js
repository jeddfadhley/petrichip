/* PetriChip per-clock semantics (SPEC.md section 1.3), a JS port for the
 * viewer and web/check.js. sw/petri/model.py is the reference; when they
 * disagree, check.js says where and this file is fixed to match.
 *
 * One clock, in order:
 *   0. host scenario actions for clock t (FIFO push, token set/clear, pins)
 *   1. wire[p] = driven ? out : outside level (pullup pins: AND of both)
 *   2. guards read the synchronised level s2 (wire two clocks ago);
 *      edges compare s2 with s3, the sample before it
 *   3. enabled -> age update -> ready (fires on its DELAY+1th enabled clock)
 *   4. a ready row is blocked by any lower ready row sharing an IN place
 *   5. fire: M' = (M & ~consumed) | produced; pins, counters, channels update
 *      (pin changes reach the wire on the next clock)
 *   6. synchroniser shifts: s3 <= s2, s2 <= s1, s1 <= wire
 *
 * A trace record for clock t holds the registers at the start of the clock
 * (mark, ages, counters, pins = wire levels) and the rows that fired in it.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PetriModel = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const FIFO_DEPTH = 8;

  function create(net) {
    const nP = net.places.length, nR = net.rows.length, nPin = net.pins.length;
    const st = {
      t: 0,
      mark: Uint8Array.from(net.init),
      age: new Uint32Array(nR),
      ctr: Uint8Array.from(net.counters.map(() => 0)),
      reload: Uint8Array.from(net.counters.map((c) => c.reload)),
      ch: net.chans.map(() => ({ sr: 0, tx: [], rx: [], ovr: 0 })),
      out: new Uint8Array(nPin), oe: new Uint8Array(nPin),
      ext: Uint8Array.from(net.pins.map(() => 1)),
      s1: Uint8Array.from(net.pins.map(() => 1)),
      s2: Uint8Array.from(net.pins.map(() => 1)),
      s3: Uint8Array.from(net.pins.map(() => 1)),
      faults: { overflow: 0, pinclash: 0 },
    };
    const byT = new Map();
    for (const s of net.scenario || []) {
      if (!byT.has(s.t)) byT.set(s.t, []);
      byT.get(s.t).push(s);
    }
    return { net, st, byT, step: () => step(net, st, byT) };
  }

  function wireOf(net, st, p) {
    const drv = st.oe[p] ? st.out[p] : 1;
    if (net.pins[p].pullup) return drv & st.ext[p];
    return st.oe[p] ? st.out[p] : st.ext[p];
  }

  function endBit(net, st, c) {
    const sr = st.ch[c].sr;
    return net.chans[c].msb ? (sr >> 7) & 1 : sr & 1;
  }

  function hostActions(net, st, list) {
    for (const s of list || []) {
      if (s.kind === 'pin') st.ext[s.pin] = s.v;
      else if (s.kind === 'push') for (const b of s.bytes) { if (st.ch[s.chan].tx.length < FIFO_DEPTH) st.ch[s.chan].tx.push(b); }
      else if (s.kind === 'token') st.mark[s.place] = 1;
      else if (s.kind === 'clear') st.mark[s.place] = 0;
      else if (s.kind === 'reload') st.reload[s.ctr] = s.v;
    }
  }

  function enabled(net, st, r) {
    for (const p of r.in) if (!st.mark[p]) return false;
    for (const tst of r.tests) if (!!st.mark[tst.place] === tst.inhibit) return false;
    for (const g of r.pg) {
      const v = st.s2[g.pin], pv = st.s3[g.pin];
      if (g.mode === 'high' && !v) return false;
      if (g.mode === 'low' && v) return false;
      if (g.mode === 'rise' && !(v && !pv)) return false;
      if (g.mode === 'fall' && !(!v && pv)) return false;
    }
    if (r.cg && (st.ctr[r.cg.ctr] === 0) !== r.cg.zero) return false;
    if (r.dg) {
      const c = r.dg.chan;
      if (r.dg.mode === 'empty' && st.ch[c].tx.length) return false;
      if (r.dg.mode === 'bit1' && !endBit(net, st, c)) return false;
      if (r.dg.mode === 'bit0' && endBit(net, st, c)) return false;
    }
    if (r.da && r.da.op === 'load' && !st.ch[r.da.chan].tx.length) return false;
    return true;
  }

  function step(net, st, byT) {
    hostActions(net, st, byT.get(st.t));
    const nP = net.places.length, nPin = net.pins.length;
    const wire = new Uint8Array(nPin);
    for (let p = 0; p < nPin; p++) wire[p] = wireOf(net, st, p);
    const rec = {
      t: st.t, mark: Array.from(st.mark), ages: Array.from(st.age),
      ctr: Array.from(st.ctr), pins: Array.from(wire),
      tx: st.ch.map((c) => c.tx.length), rx: st.ch.map((c) => c.rx.length),
      fired: [], ready: [], enabled: [], faults: [],
    };

    // enable, age, ready
    const ready = [];
    net.rows.forEach((r, i) => {
      if (!enabled(net, st, r)) { st.age[i] = 0; return; }
      rec.enabled.push(i);
      if (st.age[i] >= r.delay) { st.age[i] = 0; ready.push(i); }
      else st.age[i]++;
    });
    rec.ready = ready.slice();

    // conflict: lower ready row sharing an IN place blocks (blocked rows still block)
    const claimed = new Uint8Array(nP);
    const fire = [];
    for (const i of ready) {
      const r = net.rows[i];
      let blocked = false;
      for (const p of r.in) if (claimed[p]) blocked = true;
      for (const p of r.in) claimed[p] = 1;
      if (!blocked) fire.push(i);
    }
    rec.fired = fire;

    // marking
    const cons = new Uint8Array(nP), prod = new Uint8Array(nP);
    for (const i of fire) {
      for (const p of net.rows[i].in) cons[p] = 1;
      for (const p of net.rows[i].out) prod[p] = 1;
    }
    for (let p = 0; p < nP; p++) {
      const kept = st.mark[p] && !cons[p];
      if (prod[p] && kept) { st.faults.overflow = 1; rec.faults.push('OVERFLOW:' + net.places[p]); }
      st.mark[p] = kept || prod[p] ? 1 : 0;
    }

    // pins (lower row wins a clash), using channel bits from before the firing
    const pinBy = new Int32Array(nPin).fill(-1);
    const bits = net.chans.map((_, c) => endBit(net, st, c));
    for (const i of fire) for (const a of net.rows[i].pa) {
      if (pinBy[a.pin] >= 0) { if (pinBy[a.pin] !== i) { st.faults.pinclash = 1; rec.faults.push('PINCLASH:' + net.pins[a.pin].name); } continue; }
      pinBy[a.pin] = i;
      const p = a.pin;
      switch (a.mode) {
        case 'high': st.oe[p] = 1; st.out[p] = 1; break;
        case 'low': st.oe[p] = 1; st.out[p] = 0; break;
        case 'toggle': st.oe[p] = 1; st.out[p] ^= 1; break;
        case 'data': st.oe[p] = 1; st.out[p] = bits[a.chan]; break;
        case 'release': st.oe[p] = 0; break;
        case 'od_data': if (bits[a.chan]) st.oe[p] = 0; else { st.oe[p] = 1; st.out[p] = 0; } break;
      }
    }

    // counters (lower row wins)
    const ctrDone = new Uint8Array(net.counters.length);
    for (const i of fire) {
      const ca = net.rows[i].ca;
      if (!ca || ctrDone[ca.ctr]) continue;
      ctrDone[ca.ctr] = 1;
      if (ca.op === 'reload') st.ctr[ca.ctr] = st.reload[ca.ctr];
      else st.ctr[ca.ctr] = (st.ctr[ca.ctr] - 1) & 255;
    }

    // channels (lower row wins)
    const chDone = new Uint8Array(net.chans.length);
    for (const i of fire) {
      const da = net.rows[i].da;
      if (!da || chDone[da.chan]) continue;
      chDone[da.chan] = 1;
      const c = st.ch[da.chan], cfg = net.chans[da.chan];
      if (da.op === 'load') c.sr = c.tx.shift();
      else if (da.op === 'shift') {
        const inb = cfg.inPin >= 0 ? st.s2[cfg.inPin] : 0;
        c.sr = cfg.msb ? ((c.sr << 1) | inb) & 255 : (c.sr >> 1) | (inb << 7);
      } else if (da.op === 'push') {
        if (c.rx.length < FIFO_DEPTH) c.rx.push(c.sr); else c.ovr = 1;
      }
    }

    for (let p = 0; p < nPin; p++) { st.s3[p] = st.s2[p]; st.s2[p] = st.s1[p]; st.s1[p] = wire[p]; }
    st.t++;
    return rec;
  }

  /* Run n clocks; returns a trace in the viewer's format. */
  function run(net, n) {
    const m = create(net);
    const clocks = [];
    for (let k = 0; k < n; k++) clocks.push(m.step());
    return {
      format: 'petrichip-trace/1', source: 'js-model',
      places: net.places.slice(), rows: net.rows.map((r) => r.label),
      pins: net.pins.map((p) => p.name), counters: net.counters.map((c) => c.name),
      clocks, rxBytes: m.st.ch.map((c) => c.rx.slice()),
    };
  }

  return { create, run, FIFO_DEPTH };
});
