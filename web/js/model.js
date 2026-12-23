/* PetriChip per-clock model for the viewer and web/check.js: a port of
 * sw/petri/model.py (SPEC.md 1.3, netfmt.md sections 5-6) working on the rows
 * that pn.js parsed. sw/petri/model.py is the reference; `node web/check.js`
 * compares the two clock for clock on every sample trace.
 *
 * One call to step(pins_in, host) is one rising edge:
 *   host.pre  direct changes before the edge (["RXCLR", k, 0]: bench empties RX FIFO k)
 *   host.ops  register writes landing at this edge, Model._pending order:
 *             [NAME, k, value], NAME in CTRL MARK TOKEN_SET TOKEN_CLR PIN_OUT
 *             PIN_OE COUNTER CHAN RXPOP FIREDCLR
 * and returns the record model.py's trace has for that edge (state after the
 * edge; enabled/ready/fired = decisions taken at it).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PetriModel = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const PG_HIGH = 1, PG_LOW = 2, PG_RISE = 3, PG_FALL = 4;
  const PA_HIGH = 1, PA_LOW = 2, PA_TOGGLE = 3, PA_DATA = 4, PA_RELEASE = 5, PA_OD = 6;
  const DG_BIT1 = 1, DG_BIT0 = 2, DG_EMPTY = 3;
  const DA_LOAD = 1, DA_SHIFT = 2, DA_PUSH = 3;
  const F_OVERFLOW = 1, F_PINCLASH = 2;
  const CTRL_RUN = 1, CTRL_STEP = 2, CTRL_HALT = 4, CTRL_CLR = 8;
  const PIN_MASK = 0xFFFF;

  // SPEC 1.3b lean pin combine (model.py lean_code / lean_apply)
  function leanCode(mode, bit) {
    return { [PA_HIGH]: 1, [PA_LOW]: 2, [PA_TOGGLE]: 3, [PA_DATA]: bit ? 1 : 2, [PA_RELEASE]: 5, [PA_OD]: bit ? 6 : 2 }[mode] || 0;
  }
  function leanApply(e, pin, out, oe) {
    const b = 1 << pin;
    if (e === 1) return [out | b, oe | b];
    if (e === 2) return [out & ~b, oe | b];
    if (e === 3) return [out ^ b, oe | b];
    if (e === 5) return [out, oe & ~b];
    if (e === 6 || e === 7) return [out & ~b, oe & ~b];
    return [out, oe];
  }

  function create(net, opts) {
    const cfg = net.cfg;
    const run = !opts || opts.run !== false;
    const st = {
      t: 0, marking: new Uint8Array(cfg.places), ages: new Array(cfg.timed).fill(0),
      counters: new Array(cfg.counters).fill(0), reloads: net.reloads.map((r) => r & (2 ** cfg.counter_bits - 1)),
      chans: net.chanCfg.map((c) => ({ sr: 0, cfg: c & 0x1F, tx: [], rx: [], overrun: false })),
      out: net.pinOut & PIN_MASK, oe: net.pinOe & PIN_MASK, s1: 0, s2: 0, s3: 0,
      faults: 0, firedSticky: new Set(), run, haltOnFault: false, stepPending: false, lastIn: 0,
    };
    net.init.forEach((v, i) => { st.marking[i] = v; });
    return { net, st, step: (pinsIn, host) => step(net, st, pinsIn, host) };
  }

  function dataBit(cfg, st, k) {
    const c = st.chans[k];
    return c.cfg & 0x10 ? (c.sr >> (cfg.chan_bits - 1)) & 1 : c.sr & 1;
  }

  function enabled(cfg, st, r) {
    if (!r.in.length) return false;
    for (const p of r.in) if (!st.marking[p]) return false;
    for (const t of r.tests) {
      if (t.place >= cfg.places) return false;
      if (!!st.marking[t.place] === t.inhibit) return false;
    }
    for (const g of r.pg) {
      const lv = (st.s2 >> g.pin) & 1, pv = (st.s3 >> g.pin) & 1;
      const ok = g.mode === PG_HIGH ? lv === 1 : g.mode === PG_LOW ? lv === 0 :
        g.mode === PG_RISE ? lv === 1 && pv === 0 : g.mode === PG_FALL ? lv === 0 && pv === 1 : false;
      if (!ok) return false;
    }
    if (r.cg) {
      const v = r.cg.ctr < cfg.counters ? st.counters[r.cg.ctr] : 0;
      if (r.cg.mode === 1 && v !== 0) return false;
      if (r.cg.mode === 2 && v === 0) return false;
      if (r.cg.mode === 3) return false;
    }
    if (r.dg || r.da === DA_LOAD) {
      if (r.chan >= cfg.channels) return false;
      const ch = st.chans[r.chan];
      if (r.dg === DG_BIT1 && dataBit(cfg, st, r.chan) !== 1) return false;
      if (r.dg === DG_BIT0 && dataBit(cfg, st, r.chan) !== 0) return false;
      if (r.dg === DG_EMPTY && ch.tx.length) return false;
      if (r.da === DA_LOAD && !ch.tx.length) return false;
    }
    return true;
  }

  function step(net, st, pinsIn, host) {
    const cfg = net.cfg, rows = net.rows, T = cfg.timed;
    if (pinsIn === undefined || pinsIn === null) pinsIn = st.lastIn;
    pinsIn &= PIN_MASK;
    st.lastIn = pinsIn;
    for (const [name, k] of (host && host.pre) || []) {
      if (name === 'RXCLR') st.chans[k].rx = [];
      else throw new Error('model.js: unknown pre op ' + name);
    }
    const pending = ((host && host.ops) || []).map((o) => o.slice());
    const engine = st.run || st.stepPending;
    const en = [], ready = [], fired = [];
    const newAges = st.ages.slice();
    if (engine) {
      for (const r of rows) {
        const e = enabled(cfg, st, r), i = r.slot;
        if (e) en.push(i);
        if (i < T) {
          const a = st.ages[i];
          if (e && a === r.delay) { ready.push(r); newAges[i] = 0; }
          else if (e && a < r.delay) newAges[i] = a + 1;
          else newAges[i] = 0;
        } else if (e) ready.push(r);
      }
      const seen = new Uint8Array(cfg.places);
      for (const r of ready) {
        if (!r.in.some((p) => seen[p])) fired.push(r);
        for (const p of r.in) seen[p] = 1;
      }
    }
    const cons = new Uint8Array(cfg.places), prod = new Uint8Array(cfg.places);
    let faults = 0;
    const pinAct = new Map(), ctrAct = new Map(), chanAct = new Map();
    for (const r of fired) {
      if (!cfg.lean && r.out.some((p) => prod[p])) faults |= F_OVERFLOW;
      for (const p of r.in) cons[p] = 1;
      for (const p of r.out) prod[p] = 1;
      for (const a of r.pa) {
        if (pinAct.has(a.pin)) faults |= F_PINCLASH;
        if (cfg.lean) {
          const bit = r.chan < cfg.channels ? dataBit(cfg, st, r.chan) : 0;
          pinAct.set(a.pin, (pinAct.get(a.pin) || 0) | leanCode(a.mode, bit));
        } else if (!pinAct.has(a.pin)) pinAct.set(a.pin, [a.mode, r.chan]);
      }
      if (r.ca && r.ca.ctr < cfg.counters && (r.ca.mode === 1 || r.ca.mode === 2) && !ctrAct.has(r.ca.ctr)) ctrAct.set(r.ca.ctr, r.ca.mode);
      if (r.da && r.chan < cfg.channels && !chanAct.has(r.chan)) chanAct.set(r.chan, r.da);
    }
    const newMark = new Uint8Array(cfg.places);
    for (let p = 0; p < cfg.places; p++) {
      const keep = st.marking[p] && !cons[p];
      if (keep && prod[p]) faults |= F_OVERFLOW;
      newMark[p] = keep || prod[p] ? 1 : 0;
    }

    // pins (data bits are pre-firing values); host PIN_OUT/PIN_OE first
    let out = st.out, oe = st.oe;
    for (const [name, , v] of pending) {
      if (name === 'PIN_OUT') out = v & PIN_MASK;
      else if (name === 'PIN_OE') oe = v & PIN_MASK;
    }
    if (cfg.lean) {
      for (const [pin, e] of pinAct) [out, oe] = leanApply(e, pin, out, oe);
    } else {
      for (const [pin, [mode, ch]] of pinAct) {
        const b = 1 << pin;
        const bit = ch < cfg.channels ? dataBit(cfg, st, ch) : 0;
        if (mode === PA_HIGH) { out |= b; oe |= b; }
        else if (mode === PA_LOW) { out &= ~b; oe |= b; }
        else if (mode === PA_TOGGLE) { out ^= b; oe |= b; }
        else if (mode === PA_DATA) { out = (out & ~b) | (bit << pin); oe |= b; }
        else if (mode === PA_RELEASE) oe &= ~b;
        else if (mode === PA_OD) { out &= ~b; if (bit) oe &= ~b; else oe |= b; }
      }
    }

    const cmask = 2 ** cfg.counter_bits - 1;
    const newCtr = st.counters.slice();
    for (const [k, mode] of ctrAct) newCtr[k] = mode === 1 ? st.reloads[k] : (st.counters[k] - 1) & cmask;

    const W = cfg.chan_bits, wmask = 2 ** W - 1;
    for (const [k, mode] of chanAct) {
      const ch = st.chans[k];
      if (mode === DA_LOAD) { if (ch.tx.length) ch.sr = ch.tx.shift() & wmask; }
      else if (mode === DA_SHIFT) {
        const inb = (st.s2 >> (ch.cfg & 0xF)) & 1;
        ch.sr = ch.cfg & 0x10 ? ((ch.sr << 1) | inb) & wmask : (ch.sr >> 1) | (inb << (W - 1));
      } else if (mode === DA_PUSH) {
        if (ch.rx.length < cfg.fifo_depth) ch.rx.push(ch.sr); else ch.overrun = true;
      }
    }

    st.faults |= faults;
    const firedNow = new Set(fired.map((r) => r.slot));
    for (const s of firedNow) st.firedSticky.add(s);
    st.marking = newMark;
    st.ages = newAges;
    st.counters = newCtr;
    st.out = out & PIN_MASK; st.oe = oe & PIN_MASK;
    st.stepPending = false;
    if (st.haltOnFault && st.faults) st.run = false;

    for (const op of pending) applyHost(cfg, st, op, engine, firedNow);
    st.s3 = st.s2; st.s2 = st.s1; st.s1 = pinsIn;

    const marking = [];
    for (let p = 0; p < cfg.places; p++) if (st.marking[p]) marking.push(p);
    const ages = {};
    st.ages.forEach((a, i) => { if (a) ages[String(i)] = a; });
    const rec = {
      t: st.t, pins_in: pinsIn, pins_out: st.out, oe: st.oe, marking, enabled: en,
      ready: ready.map((r) => r.slot), fired: fired.map((r) => r.slot), ages,
      counters: st.counters.slice(), faults: st.faults,
      chan: st.chans.map((c) => ({ sr: c.sr, tx: c.tx.slice(), rx: c.rx.slice() })),
    };
    st.t++;
    return rec;
  }

  function applyHost(cfg, st, [name, k, v], engineRan, firedNow) {
    const set = (p, on) => { if (p < cfg.places) st.marking[p] = on ? 1 : 0; };
    if (name === 'PIN_OUT' || name === 'PIN_OE') return;
    if (name === 'CTRL') {
      if (v & CTRL_CLR) { st.faults = 0; for (const c of st.chans) c.overrun = false; }
      st.haltOnFault = !!(v & CTRL_HALT);
      st.run = !!(v & CTRL_RUN);
      if (v & CTRL_STEP && !st.run) st.stepPending = true;
    } else if (name === 'MARK') {
      if (!engineRan) for (let b = 0; b < 16; b++) set(16 * k + b, (v >> b) & 1);
    } else if (name === 'TOKEN_SET') {
      for (let b = 0; b < 16; b++) if ((v >> b) & 1) set(16 * k + b, 1);
    } else if (name === 'TOKEN_CLR') {
      for (let b = 0; b < 16; b++) if ((v >> b) & 1) set(16 * k + b, 0);
    } else if (name === 'COUNTER') st.reloads[k] = v & (2 ** cfg.counter_bits - 1);
    else if (name === 'CHAN') {
      const ch = st.chans[k >> 1];
      if (k % 2 === 0) ch.cfg = v & 0x1F;
      else if (ch.tx.length < cfg.fifo_depth) ch.tx.push(v & (2 ** cfg.chan_bits - 1));
    } else if (name === 'RXPOP') { if (st.chans[k].rx.length) st.chans[k].rx.shift(); }
    else if (name === 'FIREDCLR') {
      for (let b = 0; b < 16; b++) if (!firedNow.has(16 * k + b)) st.firedSticky.delete(16 * k + b);
    } else throw new Error(`model.js: host op ${name} not supported`);
  }

  /* Run n clocks. stim(t) -> {pins_in, host} (defaults: last pins_in, no host op). */
  function run(net, n, stim) {
    const m = create(net);
    const clocks = [];
    for (let t = 0; t < n; t++) {
      const s = stim ? stim(t) : {};
      clocks.push(m.step(s.pins_in, s.host));
    }
    return { clocks, rx: m.st.chans.map((c) => c.rx.slice()) };
  }

  return { create, run };
});
