/* PetriChip net text (.pn) parser for the viewer and web/check.js: a port of
 * sw/petri/asm.py (grammar: sw/petri/netfmt.md section 2). Same statements,
 * same names (net-local "X.name"), same row placement into chip slots, same
 * error messages, so a net that assembles in Python parses here the same way.
 *
 *   const B = 434            place IDLE* DATA      pin TX = 0 high
 *   chan D0 = 0 in RX lsb    counter n = 0 reload 8
 *   net uart_tx              mutex {..} {..}       home {..}   terminal {..} {..}
 *   [@slot] INS -> OUTS [when GUARDS] [after EXPR] [do ACTIONS]
 *
 * parse(text, cfg) returns a net object:
 *   cfg                       sizes (petri.Config fields; default SPEC)
 *   places[i], init[i]        names (in index order) and initial tokens
 *   placeGroup[i]             net section the place was declared in ('' global)
 *   pins [{name, index, group}], pinIx name -> engine index, pinOut, pinOe
 *   chans [{name, index, inPin, msb, cfgWord}], counters [{name, index, reload}]
 *   rows  in slot order: {slot, key, name, label, group, text, ln, in, out,
 *         tests [{place, inhibit}], pg [{pin, mode}], cg {ctr, mode}|null,
 *         dg, pa [{pin, mode}], ca {ctr, mode}|null, chan, da, delay}
 *         (modes are the netfmt.md section 3 field codes; pins are engine indices)
 *   slotIx  slot -> position in rows;  groups  section names in source order
 *   mutex, home, terminal     place-index lists
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PN = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const SPEC = { places: 32, rows: 48, timed: 32, counters: 4, channels: 2, fifo_depth: 8,
    delay_bits: 16, counter_bits: 8, chan_bits: 8, lean: false, name: 'spec' };
  const NPINS = 16;
  const PG = { high: 1, low: 2, rise: 3, fall: 4 };
  const PA = { high: 1, low: 2, toggle: 3, release: 5 };
  const PA_DATA = 4, PA_OD = 6;
  const DG = { bit1: 1, bit0: 2, empty: 3 };
  const DA = { load: 1, shift: 2, push: 3 };
  const PIN_INIT = { z: [0, 0], high: [1, 1], low: [0, 1], z1: [1, 0] };
  const NAMES = {
    pg: ['', 'high', 'low', 'rise', 'fall'],
    pa: ['', 'high', 'low', 'toggle', 'data', 'release', 'od'],
    dg: ['', 'bit1', 'bit0', 'empty'], da: ['', 'load', 'shift', 'push'],
    cg: ['', '== 0', '!= 0'], ca: ['', 'reload', 'dec'],
  };

  class AsmError extends Error {}

  /* integers (dec/0x/0b/0o), names, + - * / ( ), 2Q = 2*Q, / is floor division */
  function evalExpr(text, lookup) {
    const src = String(text).trim().replace(/(?<![\w.])(?!0[xXbBoO])(\d+)([A-Za-z_])/g, '$1*$2');
    const toks = src.match(/0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+|\d+|[A-Za-z_][\w.]*|\S/g) || [];
    let i = 0;
    const bad = () => { throw new AsmError(`bad expression '${text}'`); };
    const floorDiv = (a, b) => { if (b === 0) bad(); return Math.floor(a / b); };
    function atom() {
      const t = toks[i++];
      if (t === undefined) bad();
      if (t === '(') { const v = sum(); if (toks[i++] !== ')') bad(); return v; }
      if (t === '-') return -atom();
      if (t === '+') bad();
      if (/^\d/.test(t)) return Number(t);
      if (/^[A-Za-z_]/.test(t)) return lookup(t);
      return bad();
    }
    function prod() {
      let v = atom();
      while (toks[i] === '*' || toks[i] === '/') v = toks[i++] === '*' ? v * atom() : floorDiv(v, atom());
      return v;
    }
    function sum() {
      let v = prod();
      while (toks[i] === '+' || toks[i] === '-') v = toks[i++] === '+' ? v + prod() : v - prod();
      return v;
    }
    const v = sum();
    if (i !== toks.length) bad();
    return v;
  }

  function parse(text, cfgIn) {
    const cfg = Object.assign({}, SPEC, cfgIn || {});
    const consts = new Map(), places = new Map(), counters = new Map(), pins = new Map(), chans = new Map();
    const placeGroup = [], pinGroup = new Map(), ctrGroup = new Map();
    const reloads = new Array(cfg.counters).fill(0), chanCfg = new Array(cfg.channels).fill(0);
    let marking = new Set(), pinOut = 0, pinOe = 0, net = '';
    const mutexSrc = [], homeSrc = [], termSrc = [], rows = [], groups = [];
    const err = (ln, msg) => { throw new AsmError(`line ${ln}: ${msg}`); };
    const local = (n) => (net ? `${net}.${n}` : n);
    const find = (table, name, ln, what) => {
      for (const k of [local(name), name]) if (table.has(k)) return table.get(k);
      return err(ln, `unknown ${what} '${name}'`);
    };
    const expr = (t, ln) => {
      try { return evalExpr(t, (n) => find(consts, n, ln, 'constant')); } catch (e) {
        if (e instanceof AsmError && !/^line /.test(e.message)) err(ln, e.message);
        throw e;
      }
    };
    const pin = (n, ln) => (pins.has(n) ? pins.get(n) : err(ln, `unknown pin '${n}'`));
    const chan = (n, ln) => (chans.has(n) ? chans.get(n) : err(ln, `unknown channel '${n}'`));
    const place = (n, ln) => find(places, n, ln, 'place');
    const counter = (n, ln) => find(counters, n, ln, 'counter');
    const NAME = '[A-Za-z_][\\w.]*';

    const lines = [];
    text.split(/\r?\n/).forEach((raw, k) => {
      const line = raw.split('#', 1)[0].trim();
      if (line) lines.push([k + 1, line]);
    });
    const setNet = (toks) => { net = toks.length > 1 ? toks[1] : ''; if (!groups.includes(net)) groups.push(net); };

    // pass 1: declarations
    net = '';
    for (const [ln, line] of lines) {
      const toks = line.split(/\s+/);
      if (toks[0] === 'net') { setNet(toks); continue; }
      if (line.includes('->')) continue;
      const kw = toks[0];
      let m;
      if (kw === 'const') {
        if (!(m = line.match(new RegExp(`^const\\s+(${NAME})\\s*=\\s*(.+)$`)))) err(ln, 'const NAME = EXPR');
        consts.set(local(m[1]), expr(m[2], ln));
      } else if (kw === 'place') {
        for (const t of toks.slice(1)) {
          const marked = t.endsWith('*');
          const n = local(t.replace(/\*+$/, ''));
          if (places.has(n)) err(ln, `place ${n} declared twice`);
          const idx = places.size;
          if (idx >= cfg.places) err(ln, `over budget: more than ${cfg.places} places`);
          places.set(n, idx); placeGroup[idx] = net;
          if (marked) marking.add(idx);
        }
      } else if (kw === 'pin') {
        if (!(m = line.match(new RegExp(`^pin\\s+(${NAME})\\s*=\\s*(\\S+)(?:\\s+(\\w+))?\\s*$`)))) err(ln, 'pin NAME = INDEX [high|low|z|z1]');
        const i = expr(m[2], ln);
        if (!(i >= 0 && i < NPINS)) err(ln, `pin index ${i} out of range`);
        pins.set(m[1], i); pinGroup.set(m[1], net);
        if (m[3]) {
          if (!(m[3] in PIN_INIT)) err(ln, `bad pin init ${m[3]}`);
          const [o, e] = PIN_INIT[m[3]];
          pinOut = (pinOut & ~(1 << i)) | (o << i);
          pinOe = (pinOe & ~(1 << i)) | (e << i);
        }
      } else if (kw === 'chan') {
        if (!(m = line.match(new RegExp(`^chan\\s+(${NAME})\\s*=\\s*(\\S+)((?:\\s+\\S+)*)\\s*$`)))) err(ln, 'chan NAME = INDEX [in PIN] [lsb|msb]');
        const k = expr(m[2], ln);
        if (!(k >= 0 && k < cfg.channels)) err(ln, `over budget: channel ${k} (have ${cfg.channels})`);
        const rest = m[3].split(/\s+/).filter(Boolean);
        let v = 0;
        for (let j = 0; j < rest.length;) {
          if (rest[j] === 'in' && j + 1 < rest.length) { v |= pin(rest[j + 1], ln); j += 2; }
          else if (rest[j] === 'lsb' || rest[j] === 'msb') { if (rest[j] === 'msb') v |= 0x10; j += 1; }
          else if (rest[j] === 'bridge') {   // SPEC 1.5 channel bridge (parse only; the JS model has no features)
            if (!cfg.bridge) err(ln, 'bridge needs a config with the channel bridge');
            if ((k ^ 1) >= cfg.channels) err(ln, `channel ${k} has no bridge partner`);
            v |= 0x20; j += 1;
          }
          else err(ln, `bad chan option ${rest[j]}`);
        }
        chans.set(m[1], k); chanCfg[k] = v;
      } else if (kw === 'counter') {
        if (!(m = line.match(new RegExp(`^counter\\s+(${NAME})(?:\\s*=\\s*(\\S+))?(?:\\s+reload\\s+(.+))?\\s*$`)))) err(ln, 'counter NAME [= INDEX] [reload EXPR]');
        let k;
        if (m[2]) k = expr(m[2], ln);
        else {
          const used = new Set(counters.values());
          k = [...Array(cfg.counters).keys()].find((x) => !used.has(x));
          if (k === undefined) err(ln, 'over budget: no free counter');
        }
        if (!(k >= 0 && k < cfg.counters)) err(ln, `over budget: counter ${k} (have ${cfg.counters})`);
        counters.set(local(m[1]), k); ctrGroup.set(local(m[1]), net);
        if (m[3]) {
          const r = expr(m[3], ln);
          if (!(r >= 0 && r < 2 ** cfg.counter_bits)) err(ln, `reload ${r} does not fit`);
          reloads[k] = r;
        }
      } else if (kw === 'mutex') mutexSrc.push([ln, net, line]);
      else if (kw === 'home') homeSrc.push([ln, net, line]);
      else if (kw === 'terminal') termSrc.push([ln, net, line]);
      else err(ln, `unknown statement '${kw}'`);
    }

    // pass 2: rows
    net = '';
    for (const [ln, line] of lines) {
      const toks = line.split(/\s+/);
      if (toks[0] === 'net') { net = toks.length > 1 ? toks[1] : ''; continue; }
      if (line.includes('->')) rows.push(parseRow(ln, line));
    }

    const groupsOf = (ln, line) => [...line.matchAll(/\{([^}]*)\}/g)].map((g) =>
      g[1].split(/\s+/).filter(Boolean).map((n) => place(n, ln)));
    const mutex = mutexSrc.map(([ln, n, line]) => {
      net = n;
      const g = groupsOf(ln, line);
      if (g.length < 2) err(ln, 'mutex needs two or more {..} groups');
      return g;
    });
    const markings = (ln, line) => {
      const body = line.includes(' ') ? line.split(/\s+/).slice(1).join(' ') : '';
      if (body.replace(/\{[^}]*\}/g, '').trim()) err(ln, 'markings are written {P Q ...}');
      return groupsOf(ln, line).map((g) => [...new Set(g)].sort((a, b) => a - b));
    };
    let home = null;
    for (const [ln, n, line] of homeSrc) {
      net = n;
      const ms = markings(ln, line);
      if (ms.length !== 1) err(ln, 'home takes one {..} marking');
      if (home !== null) err(ln, 'home given twice');
      home = ms[0];
    }
    const terminal = [];
    for (const [ln, n, line] of termSrc) {
      net = n;
      const ms = markings(ln, line);
      if (!ms.length) err(ln, 'terminal needs one or more {..} markings');
      for (const m of ms) if (!terminal.some((x) => x.join() === m.join())) terminal.push(m);
    }

    placeRows();
    rows.sort((a, b) => a.slot - b.slot);
    const slotIx = new Map(rows.map((r, j) => [r.slot, j]));
    const seen = new Map();
    for (const r of rows) {
      const n = (seen.get(r.name) || 0) + 1;
      seen.set(r.name, n);
      r.key = n === 1 ? r.name : `${r.name} #${n}`;
    }
    const placeNames = [...places.keys()];
    const init = placeNames.map((_, i) => (marking.has(i) ? 1 : 0));
    const pinList = [...pins.entries()].map(([name, index]) => ({ name, index, group: pinGroup.get(name) }));
    const chanList = [...chans.entries()].map(([name, index]) => ({
      name, index, inPin: chanCfg[index] & 0xF, msb: !!(chanCfg[index] & 0x10), cfgWord: chanCfg[index] }));
    const ctrList = [...counters.entries()].map(([name, index]) => ({ name, index, reload: reloads[index], group: ctrGroup.get(name) }));
    if (!groups.includes('')) groups.unshift('');
    return {
      cfg, places: placeNames, init, placeGroup, pins: pinList, pinIx: pins, pinOut, pinOe,
      chans: chanList, chanCfg, counters: ctrList, reloads, rows, slotIx, groups,
      mutex, home, terminal, warnings: [],
    };

    function parseRow(ln, line) {
      const m = line.match(/^(?:@(\d+)\s+)?(.*?)->(.*)$/);
      const r = { ln, text: line.trim(), group: net, in: [], out: [], tests: [], pg: [], cg: null, dg: 0, pa: [],
        ca: null, chan: null, da: 0, delay: 0, slot: m[1] !== undefined ? +m[1] : null };
      const ins = m[2].split(/\s+/).filter(Boolean);
      const parts = m[3].split(/\b(when|after|do)\b/);
      const outs = parts[0].split(/\s+/).filter(Boolean);
      const cl = {};
      for (let i = 1; i < parts.length; i += 2) {
        if (parts[i] in cl) err(ln, `two '${parts[i]}' clauses`);
        cl[parts[i]] = parts[i + 1].trim();
      }
      const addP = (list, n) => { if (n !== '-') { const p = place(n, ln); if (!list.includes(p)) list.push(p); } };
      for (const n of ins) addP(r.in, n);
      for (const n of outs) addP(r.out, n);
      r.in.sort((a, b) => a - b); r.out.sort((a, b) => a - b);
      if ('after' in cl) {
        r.delay = expr(cl.after, ln);
        if (!(r.delay >= 0 && r.delay < 2 ** cfg.delay_bits)) err(ln, `delay ${r.delay} does not fit ${cfg.delay_bits} bits`);
      }
      const setchan = (k) => {
        if (r.chan !== null && r.chan !== k) err(ln, 'a row has one channel field; two channels named');
        r.chan = k;
      };
      const list = (s, re) => (s || '').split(re).map((x) => x.trim()).filter(Boolean);
      for (const g of list(cl.when, /,|\band\b/)) {
        const t = g.split(/\s+/);
        if (t.length === 2 && t[0] === 'not') r.tests.push({ place: place(t[1], ln), inhibit: true });
        else if (t.length === 1) r.tests.push({ place: place(t[0], ln), inhibit: false });
        else if (t.length === 2 && t[1] in PG && pins.has(t[0])) r.pg.push({ pin: pin(t[0], ln), mode: PG[t[1]] });
        else if (t.length === 2 && t[1] in DG) {
          if (r.dg) err(ln, 'more than one data guard');
          setchan(chan(t[0], ln)); r.dg = DG[t[1]];
        } else if (t.length === 3 && (t[1] === '==' || t[1] === '!=')) {
          if (r.cg) err(ln, 'more than one counter guard');
          if (expr(t[2], ln) !== 0) err(ln, 'counter guards compare with 0 only');
          r.cg = { ctr: counter(t[0], ln), mode: t[1] === '==' ? 1 : 2 };
        } else err(ln, `bad guard '${g}'`);
      }
      for (const a of list(cl.do, /,/)) {
        const t = a.split(/\s+/);
        if (t.length === 2 && (t[0] === 'reload' || t[0] === 'dec' || t[0] === 'inc')) {
          if (r.ca) err(ln, 'more than one counter action');
          if (t[0] === 'inc' && !cfg.ctr_inc) err(ln, 'inc needs a config with counter INC');
          r.ca = { ctr: counter(t[1], ln), mode: { reload: 1, dec: 2, inc: 3 }[t[0]] };
        } else if (t.length === 2 && t[0] in DA) {
          if (r.da) err(ln, 'more than one data action');
          setchan(chan(t[1], ln)); r.da = DA[t[0]];
        } else if (t.length === 2 && t[1] in PA) r.pa.push({ pin: pin(t[0], ln), mode: PA[t[1]] });
        else if (t.length === 3 && (t[1] === 'data' || t[1] === 'od')) {
          setchan(chan(t[2], ln));
          r.pa.push({ pin: pin(t[0], ln), mode: t[1] === 'data' ? PA_DATA : PA_OD });
        } else err(ln, `bad action '${a}'`);
      }
      if (r.tests.length > 2) err(ln, 'more than 2 test arcs');
      if (r.pg.length > 2) err(ln, 'more than 2 pin guards');
      if (r.pa.length > 2) err(ln, 'more than 2 pin actions');
      if (r.delay && r.pg.some((g) => g.mode === PG.rise || g.mode === PG.fall)) err(ln, 'edge guards require delay 0');
      r.name = (net ? net + ': ' : '') + ins.join(' ') + ' -> ' + outs.join(' ');
      r.label = ins.join(' ') + ' → ' + outs.join(' ');
      r.chan = r.chan === null ? 0 : r.chan;
      r.local = { ins, outs };
      return r;
    }

    function placeRows() {
      const slots = new Array(cfg.rows).fill(null);
      for (const r of rows) {
        if (r.slot === null) continue;
        if (!(r.slot >= 0 && r.slot < cfg.rows)) err(r.ln, `slot ${r.slot} out of range`);
        if (r.delay && r.slot >= cfg.timed) err(r.ln, `slot ${r.slot} is not a timed row`);
        if (slots[r.slot]) err(r.ln, `slot ${r.slot} used twice`);
        slots[r.slot] = r;
      }
      for (const timed of [true, false]) {
        let free = [];
        for (let i = 0; i < cfg.timed; i++) if (!slots[i]) free.push(i);
        if (!timed) {
          const imm = [];
          for (let i = cfg.timed; i < cfg.rows; i++) if (!slots[i]) imm.push(i);
          free = imm.concat(free);
        }
        for (const r of rows) {
          if (r.slot === null && !!r.delay === timed) {
            if (!free.length) err(r.ln, `over budget: no ${timed ? 'timed' : 'free'} row left`);
            r.slot = free.shift();
            slots[r.slot] = r;
          }
        }
      }
    }
  }

  /* Human-readable guards and actions of a row, for tooltips. */
  function describeRow(net, r) {
    const P = (i) => net.places[i];
    const pinName = (e) => (net.pins.find((p) => p.index === e) || { name: 'pin' + e }).name;
    const ctrName = (k) => (net.counters.find((c) => c.index === k) || { name: 'c' + k }).name;
    const chName = (k) => (net.chans.find((c) => c.index === k) || { name: 'D' + k }).name;
    const g = [], a = [];
    for (const t of r.tests) g.push((t.inhibit ? 'no token in ' : 'token in ') + P(t.place));
    for (const p of r.pg) g.push(pinName(p.pin) + ' ' + NAMES.pg[p.mode]);
    if (r.cg) g.push(ctrName(r.cg.ctr) + ' ' + NAMES.cg[r.cg.mode]);
    if (r.dg) g.push(chName(r.chan) + ' ' + NAMES.dg[r.dg]);
    if (r.da === DA.load) g.push(chName(r.chan) + ' TX FIFO not empty');
    for (const p of r.pa) a.push(pinName(p.pin) + ' ' + NAMES.pa[p.mode] + (p.mode === PA_DATA || p.mode === PA_OD ? ' ' + chName(r.chan) : ''));
    if (r.ca) a.push(NAMES.ca[r.ca.mode] + ' ' + ctrName(r.ca.ctr));
    if (r.da) a.push(NAMES.da[r.da] + ' ' + chName(r.chan));
    return { guards: g, actions: a };
  }

  return { parse, describeRow, evalExpr, AsmError, SPEC, NAMES };
});
