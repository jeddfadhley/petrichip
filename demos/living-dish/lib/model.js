/* PetriChip per-clock model: a port of
 * sw/petri/model.py (SPEC.md 1.3, lean rules 1.3b, features 1.5: channel
 * bridge, FAULT_INFO, breakpoint, counter INC; netfmt.md sections 5-6) working
 * on the rows that pn.js parsed or decoded. sw/petri/model.py is the reference; ../check.js
 * compares the two clock for clock on the messages this page sends.
 *
 * One call to step(pins_in, host) is one rising edge:
 *   host.pre  direct changes before the edge (["RXCLR", k, 0]: bench empties RX FIFO k)
 *   host.ops  register writes landing at this edge, Model._pending order:
 *             [NAME, k, value], NAME in CTRL MARK TOKEN_SET TOKEN_CLR PIN_OUT
 *             PIN_OE COUNTER CHAN RXPOP FIREDCLR BP_PLACE BP_ROW
 * and returns the record model.py's trace has for that edge (state after the
 * edge; enabled/ready/fired = decisions taken at it), plus run, overrun
 * (per channel), fault_info and bp_hit.
 * create(net, start): start = {run, sync, tx, marking, sticky}, all optional: RUN at
 * clock 0, the level the synchroniser starts on, initial TX FIFOs, and whether
 * records carry the sticky FIRED bits.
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
  const CHAN_BRIDGE = 0x20;
  const FI_VALID = 0x8000, FI_OVERFLOW = 0x1000, FI_PINCLASH = 0x2000, FI_OVERRUN = 0x4000;
  const chanMask = (cfg) => (cfg.bridge ? 0x3F : 0x1F);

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

  function create(net, start) {
    const cfg = net.cfg, o = start || {};
    const run = o.run !== false, sync = (o.sync || 0) & PIN_MASK;
    const st = {
      t: 0, marking: new Uint8Array(cfg.places), ages: new Array(cfg.timed).fill(0),
      counters: new Array(cfg.counters).fill(0), reloads: net.reloads.map((r) => r & (2 ** cfg.counter_bits - 1)),
      chans: net.chanCfg.map((c) => ({ sr: 0, cfg: c & chanMask(cfg), tx: [], rx: [], overrun: false })),
      out: net.pinOut & PIN_MASK, oe: net.pinOe & PIN_MASK, s1: sync, s2: sync, s3: sync,
      faults: 0, firedSticky: new Set(), run, haltOnFault: false, stepPending: false, lastIn: sync,
      faultInfo: 0, bpPlace: new Set(), bpRow: new Set(), bpHit: false, wantSticky: !!o.sticky,
    };
    (o.tx || []).forEach((q, k) => { if (st.chans[k]) st.chans[k].tx = q.slice(); });
    net.init.forEach((v, i) => { st.marking[i] = o.marking ? +o.marking.includes(i) : v; });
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
    const clash = [], ovf = [];            // SPEC 1.5 FAULT_INFO: pins and places at fault
    const pinAct = new Map(), ctrAct = new Map(), chanAct = new Map();
    for (const r of fired) {
      for (const p of r.out) if (!cfg.lean && prod[p]) { faults |= F_OVERFLOW; ovf.push(p); }
      for (const p of r.in) cons[p] = 1;
      for (const p of r.out) prod[p] = 1;
      for (const a of r.pa) {
        if (pinAct.has(a.pin)) { faults |= F_PINCLASH; clash.push(a.pin); }
        if (cfg.lean) {
          const bit = r.chan < cfg.channels ? dataBit(cfg, st, r.chan) : 0;
          pinAct.set(a.pin, (pinAct.get(a.pin) || 0) | leanCode(a.mode, bit));
        } else if (!pinAct.has(a.pin)) pinAct.set(a.pin, [a.mode, r.chan]);
      }
      if (r.ca && r.ca.ctr < cfg.counters && (r.ca.mode === 1 || r.ca.mode === 2 || (r.ca.mode === 3 && cfg.ctr_inc)) && !ctrAct.has(r.ca.ctr)) ctrAct.set(r.ca.ctr, r.ca.mode);
      if (r.da && r.chan < cfg.channels && !chanAct.has(r.chan)) chanAct.set(r.chan, r.da);
    }
    const newMark = new Uint8Array(cfg.places);
    for (let p = 0; p < cfg.places; p++) {
      const keep = st.marking[p] && !cons[p];
      if (keep && prod[p]) { faults |= F_OVERFLOW; ovf.push(p); }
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
    for (const [k, mode] of ctrAct) newCtr[k] = mode === 1 ? st.reloads[k] : (st.counters[k] + (mode === 3 ? 1 : -1)) & cmask;

    const W = cfg.chan_bits, wmask = 2 ** W - 1;
    // PUSH last, so a bridged push sees the partner's LOAD pop first
    const acts = [...chanAct].sort((a, b) => (a[1] === DA_PUSH) - (b[1] === DA_PUSH));
    const bridged = new Set(), orun = [];
    for (const [k, mode] of acts) {
      const ch = st.chans[k];
      if (mode === DA_LOAD) { if (ch.tx.length) ch.sr = ch.tx.shift() & wmask; }
      else if (mode === DA_SHIFT) {
        const inb = (st.s2 >> (ch.cfg & 0xF)) & 1;
        ch.sr = ch.cfg & 0x10 ? ((ch.sr << 1) | inb) & wmask : (ch.sr >> 1) | (inb << (W - 1));
      } else if (mode === DA_PUSH) {
        let dst = ch.rx;
        if (cfg.bridge && ch.cfg & CHAN_BRIDGE && (k ^ 1) < cfg.channels) { dst = st.chans[k ^ 1].tx; bridged.add(k ^ 1); }
        if (dst.length < cfg.fifo_depth) dst.push(ch.sr); else { ch.overrun = true; orun.push(k); }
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
    if (cfg.fault_capture && !st.faultInfo) {
      const kind = (faults & F_OVERFLOW ? FI_OVERFLOW : 0) | (faults & F_PINCLASH ? FI_PINCLASH : 0) | (orun.length ? FI_OVERRUN : 0);
      if (kind) st.faultInfo = FI_VALID | kind | Math.min(...(ovf.length ? ovf : clash.length ? clash : orun));
    }
    if (cfg.breakpoint && ([...st.bpPlace].some((p) => prod[p]) || [...st.bpRow].some((s) => firedNow.has(s)))) {
      st.bpHit = true; st.run = false;
    }

    for (const op of pending) applyHost(cfg, st, op, engine, firedNow, bridged);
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
      run: st.run ? 1 : 0, overrun: st.chans.map((c) => (c.overrun ? 1 : 0)), fault_info: st.faultInfo, bp_hit: st.bpHit ? 1 : 0,
    };
    if (st.wantSticky) rec.sticky = [...st.firedSticky].sort((a, b) => a - b);
    st.t++;
    return rec;
  }

  function applyHost(cfg, st, [name, k, v], engineRan, firedNow, bridged) {
    const set = (p, on) => { if (p < cfg.places) st.marking[p] = on ? 1 : 0; };
    if (name === 'PIN_OUT' || name === 'PIN_OE') return;
    if (name === 'CTRL') {
      if (v & CTRL_CLR) { st.faults = 0; st.faultInfo = 0; st.bpHit = false; for (const c of st.chans) c.overrun = false; }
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
      if (k % 2 === 0) ch.cfg = v & chanMask(cfg);
      else if (bridged.has(k >> 1)) { /* SPEC 1.5: the bridge's push wins */ }
      else if (ch.tx.length < cfg.fifo_depth) ch.tx.push(v & (2 ** cfg.chan_bits - 1));
    } else if (name === 'RXPOP') { if (st.chans[k].rx.length) st.chans[k].rx.shift(); }
    else if (name === 'BP_PLACE' || name === 'BP_ROW') {
      const [m, n] = name === 'BP_PLACE' ? [st.bpPlace, cfg.places] : [st.bpRow, cfg.rows];
      for (let b = 0; b < 16; b++) if ((v >> b) & 1 && 16 * k + b < n) m.add(16 * k + b); else m.delete(16 * k + b);
    } else if (name === 'FIREDCLR') {
      for (let b = 0; b < 16; b++) if (!firedNow.has(16 * k + b)) st.firedSticky.delete(16 * k + b);
    } else throw new Error(`model.js: host op ${name} not supported`);
  }

  /* Run n clocks. stim(t) -> {pins_in, host} (defaults: last pins_in, no host op). */
  function run(net, n, stim, start) {
    const m = create(net, start);
    const clocks = [];
    for (let t = 0; t < n; t++) {
      const s = stim ? stim(t) : {};
      clocks.push(m.step(s.pins_in, s.host));
    }
    return { clocks, rx: m.st.chans.map((c) => c.rx.slice()) };
  }

  return { create, run };
});
