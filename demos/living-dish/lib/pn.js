/* PetriChip net text (.pn) parser: a port of
 * sw/petri/asm.py (grammar: sw/petri/netfmt.md section 2). Same statements,
 * same names (net-local "X.name"), same row placement into chip slots, same
 * error messages, so a net that assembles in Python parses here the same way.
 *
 *   const B = 434            place IDLE* DATA      pin TX = 0 high
 *   chan D0 = 0 in RX lsb    counter n = 0 reload 8
 *   net uart_tx              mutex {..} {..}       home {..}   terminal {..} {..}
 *   [@slot] INS -> OUTS [when GUARDS] [after [long] EXPR] [do ACTIONS [then ACTIONS]...]
 *
 * parse(text, cfg) returns a net object:
 *   cfg                       sizes (petri.Config fields); left out, the finished chip: feat-safe, as in sw/petri
 *   places[i], init[i]        names (in index order) and initial tokens
 *   placeGroup[i]             net section the place was declared in ('' global)
 *   pins [{name, index, group, dir}] (0-7 are two-way; 8 and up have separate inputs and
 *   outputs, SPEC.md: a name given a start level is the output, one without is the input), pinIx name -> engine index, pinOut, pinOe
 *   chans [{name, index, inPin, msb, bridge, cfgWord}], counters [{name, index, reload}]
 *   rows  in slot order: {slot, key, name, label, group, text, ln, in, out,
 *         tests [{place, inhibit}], pg [{pin, mode}], cg {ctr, mode}|null,
 *         dg, pa [{pin, mode}], ca {ctr, mode}|null, chan, da, delay}
 *         (modes are the netfmt.md section 3 field codes; pins are engine indices)
 *   slotIx  slot -> position in rows;  groups  section names in source order
 *   mutex, home, terminal     place-index lists;  warnings  asm.py's notes
 * `after long` and `then` add helper rows and places (names with a '~', netfmt.md section 11).
 * toImage(net) gives the flat config image; sw/tests/test_web_mutants.py holds it to asm.py's.
 *
 * fromImage(words, cfg) decodes a flat config image (config.py row_fields and
 * image_layout) into the same shape, for programs that never were text.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PN = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const SPEC = { places: 32, rows: 48, timed: 32, counters: 4, channels: 2, fifo_depth: 8,
    delay_bits: 16, counter_bits: 8, chan_bits: 8, lean: false, name: 'spec' };
  /* the presets of sw/petri/config.py (check.js compares them), plus the four-channel SPEC of four.pn */
  const FEAT = { rows: 44, timed: 28, counters: 8, channels: 4, fifo_depth: 4, bridge: true, fault_capture: true, breakpoint: true, ctr_inc: true, start_high: true };
  const PRESETS = Object.fromEntries(Object.entries({
    '4x2': { places: 16, rows: 16, timed: 16, counters: 2, channels: 1 }, spec: {}, 'spec-4ch': { channels: 4 },
    mid: { places: 48, rows: 64, counters: 8, channels: 4 }, big: { places: 64, rows: 64, timed: 48, counters: 8, channels: 4 },
    'spec-lean': { lean: true }, feat: FEAT, 'feat-lean': Object.assign({ lean: true }, FEAT),
    'feat-safe': Object.assign({ lean: true }, FEAT, { rows: 40, timed: 24 }),
  }).map(([name, c]) => [name, Object.assign({}, SPEC, c, { name })]));
  const CHIP = PRESETS['feat-safe'];        // the chip that ships: sw/petri/config.py DEFAULT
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
    cg: ['', '== 0', '!= 0'], ca: ['', 'reload', 'dec', 'inc'],
  };

  class AsmError extends Error {}

  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const RESERVED = ('when after do and not then long net place pin chan counter const mutex home terminal ' +     // never names
    'high low rise fall toggle release data od bit1 bit0 empty reload dec inc load shift push').split(' ');

  /* integers (dec/0x/0b/0o), names, + - * / ( ), unary minus; / and // are floor
   * division; 2Q = 2*Q. The same parser as asm.py's eval_expr, on BigInt as Python's
   * numbers have no limit. Returns a BigInt; evalExpr a Number. */
  function evalBig(text, lookup) {
    if (/\/\s*(?!0[xXbBoO])[0-9]+[A-Za-z_]/.test(text)) throw new AsmError(`ambiguous '${text.trim()}': write /(2*Q), or brackets`);
    const src = text.trim().replace(/(?<![\w.])(?!0[xXbBoO])([0-9]+)([A-Za-z_])/g, '$1*$2');
    const toks = src.match(/0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+|0+|[1-9][0-9]*|[A-Za-z_][\w.]*|\/\/|\S/g) || [];
    let i = 0;
    const bad = () => { throw new AsmError(`bad expression '${text}'`); };
    const floorDiv = (a, b) => { if (b === 0n) bad(); const q = a / b; return a % b !== 0n && (a < 0n) !== (b < 0n) ? q - 1n : q; };
    function atom() {
      const t = toks[i++];
      if (t === undefined) bad();
      if (t === '(') { const v = sum(); if (toks[i++] !== ')') bad(); return v; }
      if (t === '-') return -atom();
      if (/^[0-9]/.test(t)) return BigInt(t);
      if (/^[A-Za-z_]/.test(t)) return BigInt(lookup(t));
      return bad();
    }
    function prod() {
      let v = atom();
      while (toks[i] === '*' || toks[i] === '/' || toks[i] === '//') v = toks[i++] === '*' ? v * atom() : floorDiv(v, atom());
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
  const evalExpr = (text, lookup) => Number(evalBig(String(text), lookup));

  function parse(text, cfgIn) {
    const cfg = Object.assign({}, SPEC, cfgIn || CHIP);
    const consts = new Map(), places = new Map(), counters = new Map(), pins = new Map(), chans = new Map();
    const placeGroup = [], pinSet = new Set(), pinGroup = new Map(), ctrGroup = new Map();
    const reloads = new Array(cfg.counters).fill(0), chanCfg = new Array(cfg.channels).fill(0);
    let marking = new Set(), pinOut = 0, pinOe = 0, net = '';
    const mutexSrc = [], homeSrc = [], termSrc = [], rows = [], groups = [];
    const constUsed = new Set(), pinInit = new Map(), autoCtrs = new Map();
    const hops = [], rest = [], longRows = [], notes = [];
    const err = (ln, msg) => { throw new AsmError(`line ${ln}: ${msg}`); };
    const local = (n) => (net ? `${net}.${n}` : n);
    const find = (table, name, ln, what) => {
      for (const k of [local(name), name]) if (table.has(k)) return table.get(k);
      return err(ln, `unknown ${what} '${name}'`);
    };
    // a BigInt; num() once it is known to be in range
    const expr = (t, ln) => {
      try {
        return evalBig(t, (n) => {
          if (!consts.has(local(n))) constUsed.add(local(n));
          return find(consts, n, ln, 'constant');
        });
      } catch (e) {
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
    text.split(/\r\n|\n/).forEach((raw, k) => {
      const hidden = raw.match(/[\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]/);     // a comment must end where the reader sees it end
      if (hidden) err(k + 1, 'a hidden line break, character U+' + hidden[0].charCodeAt(0).toString(16).toUpperCase().padStart(4, '0'));
      const line = raw.split('#', 1)[0].replace(/^[ \t]+|[ \t]+$/g, '');
      if (/[^\t -~]/.test(line)) err(k + 1, 'only plain ASCII text outside comments');
      if (line) lines.push([k + 1, line]);
    });
    const checkName = (n, ln, what) => {
      if (!new RegExp(`^${NAME}$`).test(n)) err(ln, `bad ${what} name '${n}'` + (n ? '' : ' (write the * against the name)'));
      if (RESERVED.includes(n)) err(ln, `bad ${what} name '${n}': a word of the language`);
    };
    const items = (ln, text, sep) => {      // a guard or action list; none may be missing
      const out = text.split(sep).map((x) => x.trim());
      if (out.includes('')) err(ln, `an empty item in '${text}'`);
      return out;
    };
    const setNet = (ln, toks) => {
      if (toks.length > 2) err(ln, 'net takes one name');
      net = toks.length > 1 ? toks[1] : '';
      if (net) checkName(net, ln, 'net');
      if (!groups.includes(net)) groups.push(net);
    };

    // pass 1: declarations
    net = '';
    for (const [ln, line] of lines) {
      const toks = line.split(/\s+/);
      if (toks[0] === 'net') { setNet(ln, toks); continue; }
      if (line.includes('->')) continue;
      const kw = toks[0];
      let m;
      if (kw === 'const') {
        if (!(m = line.match(new RegExp(`^const\\s+(${NAME})\\s*=\\s*(.+)$`)))) err(ln, 'const NAME = EXPR');
        checkName(m[1], ln, 'constant');
        const n = local(m[1]), v = expr(m[2], ln);
        if (consts.has(n) && consts.get(n) !== v) err(ln, `constant ${n} declared twice, as ${consts.get(n)} and ${v}`);
        if (constUsed.has(n) && !consts.has(n)) err(ln, `constant ${n} declared after a line that already used '${m[1]}'`);
        consts.set(n, v);
      } else if (kw === 'place') {
        for (const tok of toks.slice(1)) {
          const marked = tok.endsWith('*'), t = marked ? tok.slice(0, -1) : tok;
          checkName(t, ln, 'place');
          const n = local(t);
          if (places.has(n)) err(ln, `place ${n} declared twice`);
          const idx = places.size;
          if (idx >= cfg.places) err(ln, `over budget: more than ${cfg.places} places`);
          places.set(n, idx); placeGroup[idx] = net;
          if (marked) marking.add(idx);
        }
      } else if (kw === 'pin') {
        if (!(m = line.match(new RegExp(`^pin\\s+(${NAME})\\s*=\\s*(\\S+)(?:\\s+(\\w+))?\\s*$`)))) err(ln, 'pin NAME = INDEX [high|low|z|z1]');
        checkName(m[1], ln, 'pin');
        const big = expr(m[2], ln), i = Number(big);
        if (!(big >= 0n && big < NPINS)) err(ln, `pin index ${big} out of range`);
        if (pins.has(m[1]) && pins.get(m[1]) !== i) err(ln, `pin ${m[1]} declared twice, as ${pins.get(m[1])} and ${i}`);
        pins.set(m[1], i); pinGroup.set(m[1], net);
        if (m[3]) {
          pinSet.add(m[1]);
          if (!has(PIN_INIT, m[3])) err(ln, `bad pin init ${m[3]}`);
          if (pinInit.has(i) && pinInit.get(i) !== m[3]) err(ln, `pin ${i} given two start levels, ${pinInit.get(i)} and ${m[3]}`);
          pinInit.set(i, m[3]);
          const [o, e] = PIN_INIT[m[3]];
          pinOut = (pinOut & ~(1 << i)) | (o << i);
          pinOe = (pinOe & ~(1 << i)) | (e << i);
        }
      } else if (kw === 'chan') {
        if (!(m = line.match(new RegExp(`^chan\\s+(${NAME})\\s*=\\s*(\\S+)((?:\\s+\\S+)*)\\s*$`)))) err(ln, 'chan NAME = INDEX [in PIN] [lsb|msb]');
        checkName(m[1], ln, 'channel');
        const big = expr(m[2], ln), k = Number(big);
        if (!(big >= 0n && big < cfg.channels)) err(ln, `over budget: channel ${big} (have ${cfg.channels})`);
        const opt = m[3].split(/\s+/).filter(Boolean);
        if (opt.filter((x) => x === 'in').length > 1 || opt.filter((x) => x === 'lsb' || x === 'msb').length > 1) err(ln, "a channel takes one 'in PIN' and one of lsb, msb");
        let v = 0;
        for (let j = 0; j < opt.length;) {
          if (opt[j] === 'in' && j + 1 < opt.length) { v |= pin(opt[j + 1], ln); j += 2; }
          else if (opt[j] === 'lsb' || opt[j] === 'msb') { if (opt[j] === 'msb') v |= 0x10; j += 1; }
          else if (opt[j] === 'bridge') {   // SPEC 1.5 channel bridge
            if (!cfg.bridge) err(ln, 'bridge needs a config with the channel bridge');
            if ((k ^ 1) >= cfg.channels) err(ln, `channel ${k} has no bridge partner`);
            v |= 0x20; j += 1;
          }
          else err(ln, `bad chan option ${opt[j]}`);
        }
        if (chans.has(m[1]) && chans.get(m[1]) !== k) err(ln, `channel ${m[1]} declared twice, as ${chans.get(m[1])} and ${k}`);
        if ([...chans.values()].includes(k) && chanCfg[k] !== v) err(ln, `channel ${k} declared twice with different options`);
        chans.set(m[1], k); chanCfg[k] = v;
      } else if (kw === 'counter') {
        if (!(m = line.match(new RegExp(`^counter\\s+(${NAME})(?:\\s*=\\s*(\\S+))?(?:\\s+reload\\s+(.+))?\\s*$`)))) err(ln, 'counter NAME [= INDEX] [reload EXPR]');
        checkName(m[1], ln, 'counter');
        const big = m[2] ? expr(m[2], ln) : BigInt(freeCounter(ln)), k = Number(big), n = local(m[1]);
        if (!(big >= 0n && big < cfg.counters)) err(ln, `over budget: counter ${big} (have ${cfg.counters})`);
        if (counters.has(n) && (!m[2] || counters.get(n) !== k)) err(ln, `counter ${n} declared twice`);
        if (autoCtrs.has(k) && autoCtrs.get(k) !== n) {
          err(ln, `counter ${k} is already taken by ${autoCtrs.get(k)}, which was given the lowest free one; declare the counters with an index first`);
        }
        if (!m[2]) autoCtrs.set(k, n);
        const r = m[3] ? expr(m[3], ln) : 0n;      // no reload part means 0
        if (!(r >= 0n && r < 2 ** cfg.counter_bits)) err(ln, `reload ${r} does not fit`);
        if ([...counters.values()].includes(k) && reloads[k] !== Number(r)) err(ln, `counter ${k} given two reload values, ${reloads[k]} and ${r}`);
        counters.set(n, k); ctrGroup.set(n, net);
        reloads[k] = Number(r);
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
      if (line.includes('->')) rows.push(...parseRow(ln, line));
    }

    const more = longRows.map((x) => expandLong(...x));      // once every row is known
    rows.push(...more.flat());

    const asc = (list) => list.sort((a, b) => a - b);
    const markings = (ln, line) => {
      if (line.replace(/^\S+/, '').replace(/\{[^{}]*\}/g, '').trim()) err(ln, 'markings are written {P Q ...}');
      return [...line.matchAll(/\{([^{}]*)\}/g)].map((g) => {
        const out = [];
        for (const n of g[1].split(/\s+/).filter(Boolean)) {
          const p = place(n, ln);
          if (out.includes(p)) err(ln, `place ${n} is named twice in one {..}`);
          out.push(p);
        }
        return asc(out);
      });
    };
    const mutex = mutexSrc.map(([ln, n, line]) => {
      net = n;
      let g = markings(ln, line);
      if (g.length < 2) err(ln, 'mutex needs two or more {..} groups');
      if (g.some((x) => !x.length)) err(ln, 'mutex has an empty {} group, which can never be marked');
      const meets = (a, b) => a.some((p) => b.includes(p));
      for (const h of hops) {     // between two `then` steps the token counts as arrived in OUT,
        const side = g.some((x) => meets(x, h.out)) ? h.out : h.in;     // or as still in IN if OUT isn't named
        g = g.map((x) => (meets(x, side) ? asc([...x, h.place]) : x));
      }
      return g;
    });
    let home = null;
    for (const [ln, n, line] of homeSrc) {
      net = n;
      const ms = markings(ln, line);
      if (ms.length !== 1) err(ln, 'home takes one {..} marking');
      if (home !== null) err(ln, 'home given twice');
      home = asc([...ms[0], ...rest]);
    }
    const terminal = [];
    for (const [ln, n, line] of termSrc) {
      net = n;
      const ms = markings(ln, line);
      if (!ms.length) err(ln, 'terminal needs one or more {..} markings');
      for (const m of ms.map((x) => asc([...x, ...rest]))) if (!terminal.some((x) => x.join() === m.join())) terminal.push(m);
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
    const pinList = [...pins.entries()].map(([name, index]) => ({ name, index, group: pinGroup.get(name), dir: index < 8 ? 'io' : pinSet.has(name) ? 'out' : 'in' }));
    const chanList = [...chans.entries()].map(([name, index]) => ({
      name, index, inPin: chanCfg[index] & 0xF, msb: !!(chanCfg[index] & 0x10), bridge: !!(chanCfg[index] & 0x20), cfgWord: chanCfg[index] }));
    const ctrList = [...counters.entries()].map(([name, index]) => ({ name, index, reload: reloads[index], group: ctrGroup.get(name) }));
    if (!groups.includes('')) groups.unshift('');
    return {
      cfg, places: placeNames, init, placeGroup, pins: pinList, pinIx: pins, pinOut, pinOe,
      chans: chanList, chanCfg, counters: ctrList, reloads, rows, slotIx, groups,
      mutex, home, terminal, warnings: notes,
    };

    function freeCounter(ln) {
      const used = new Set(counters.values());
      const k = [...Array(cfg.counters).keys()].find((x) => !used.has(x));
      return k === undefined ? err(ln, 'over budget: no free counter') : k;
    }

    /* A new place for an expansion, after every declared one ('~' cannot be typed). */
    function helper(base, tag, ln, marked) {
      let n = `${base}~${tag}`;
      for (let k = 2; places.has(n); k++) n = `${base}~${tag}${k}`;
      const idx = places.size;
      if (idx >= cfg.places) err(ln, `over budget: this row needs one more place (have ${cfg.places})`);
      places.set(n, idx); placeGroup[idx] = net;
      if (marked) marking.add(idx);
      return idx;
    }
    function baseName(list) { return list.length ? placeName(Math.min(...list)) : 'row'; }

    /* The rows an expansion adds: named after the row they belong to. */
    function newRow(r, what, ins, outs, more) {
      return Object.assign({ ln: r.ln, text: r.text, group: r.group, in: ins, out: outs, tests: [], pg: [], cg: null, dg: 0, pa: [],
        ca: null, chan: null, da: 0, delay: 0, slot: null, name: `${r.name} [${what}]`, label: `${r.label} [${what}]`, helper: true,
        local: { ins: ins.map((p) => placeName(p)), outs: outs.map((p) => placeName(p)) } }, more);
    }
    function placeName(p) { return [...places.keys()][p]; }

    function doActions(r, text, ln) {
      const setchan = (k) => {
        if (r.chan !== null && r.chan !== k) err(ln, 'a row has one channel field; two channels named');
        r.chan = k;
      };
      for (const a of text.trim() ? items(ln, text, ',') : []) {
        const t = a.split(/\s+/);
        if (t.length === 2 && (t[0] === 'reload' || t[0] === 'dec' || t[0] === 'inc')) {
          if (r.ca) err(ln, 'more than one counter action');
          if (t[0] === 'inc' && !cfg.ctr_inc) err(ln, 'inc needs a config with counter INC');
          r.ca = { ctr: counter(t[1], ln), mode: { reload: 1, dec: 2, inc: 3 }[t[0]] };
        } else if (t.length === 2 && has(DA, t[0])) {
          if (r.da) err(ln, 'more than one data action');
          setchan(chan(t[1], ln)); r.da = DA[t[0]];
        } else if (t.length === 2 && has(PA, t[1])) r.pa.push({ pin: pin(t[0], ln), mode: PA[t[1]] });
        else if (t.length === 3 && (t[1] === 'data' || t[1] === 'od')) {
          setchan(chan(t[2], ln));
          r.pa.push({ pin: pin(t[0], ln), mode: t[1] === 'data' ? PA_DATA : PA_OD });
        } else err(ln, `bad action '${a}'`);
      }
      if (r.pa.length > 2) err(ln, 'more than 2 pin actions (split them: do X high, Y low then Z high)');
    }

    /* `after long N` is exactly `after N`, or it is refused (asm.py check_long). */
    function checkLong(r, ln) {
      const split = (what) => `; use two rows: wait in the first (A -> V after long N), and ${what} in the second (V -> B ..)`;
      if (r.cg) err(ln, "after long keeps its own count in the row's counter guard" + split('test the counter'));
      if (r.dg) err(ln, "after long can't start again when a data guard changes" + split('test the data'));
      if (r.da === DA.load) err(ln, "after long can't start again when the byte to load arrives" + split('load'));
      if (r.pg.some((g) => g.mode === PG.rise || g.mode === PG.fall)) err(ln, 'edge guards require delay 0');
      const conds = r.in.map((p) => ({ place: p, inhibit: false }));
      if (!conds.length) err(ln, 'after long needs an IN place');
      for (const t of r.tests) if (!conds.some((c) => c.place === t.place && c.inhibit === t.inhibit)) conds.push(t);
      if (conds.length > 2) err(ln, 'after long can watch 2 places, IN places and test arcs together, and this row has more' + split('test the others'));
      return conds;
    }

    /* The counter loop beside the row (asm.py expand_long, netfmt.md section 11). */
    function expandLong(r, n, conds) {
      const ln = r.ln, full = 2 ** cfg.delay_bits, most = 2 ** cfg.counter_bits - 1;
      const tooLong = () => err(ln, `delay ${n} is too long for one counter (at most ${(most + 1) * full - 1})`);
      if (n > BigInt((most + 1) * full)) tooLong();
      const N = Number(n);
      let k, count = 0, j = 0;
      for (k = full - 1; k > 0; k--) {
        count = Math.max(1, Math.ceil((N - full + 1) / (k + 1)));
        j = N - 1 - count * (k + 1);
        if (j >= 1) break;
      }
      if (j < 1 || count > most) tooLong();
      const shared = rows.some((o) => o !== r && o.in.some((p) => r.in.includes(p)));
      net = r.group;
      const ctr = freeCounter(ln), name = baseName(r.in);
      counters.set(`${name}~n${ctr}`, ctr); ctrGroup.set(`${name}~n${ctr}`, net);
      reloads[ctr] = count;
      const z = helper(name, 'rest', ln, true), t = helper(name, 'wait', ln, false);
      rest.push(z);
      const same = () => ({ tests: conds.map((c) => ({ ...c })), pg: r.pg.map((g) => ({ ...g })) });
      const out = [newRow(r, 'long wait: start', [z], [t], { ...same(), ca: { ctr, mode: 1 } }),
        newRow(r, 'long wait: tick', [t], [t], { ...same(), cg: { ctr, mode: 2 }, ca: { ctr, mode: 2 }, delay: k })];
      if (shared) out.push(newRow(r, 'long wait: again', [t], [t], { ...same(), cg: { ctr, mode: 1 }, ca: { ctr, mode: 1 }, delay: j + 1 }));
      for (const c of conds) out.push(newRow(r, 'long wait: cancel', [t], [z], { tests: [{ place: c.place, inhibit: !c.inhibit }] }));
      const seenPg = new Set();
      for (const g of r.pg) {
        if (seenPg.has(g.pin + ' ' + g.mode)) continue;
        seenPg.add(g.pin + ' ' + g.mode);
        out.push(newRow(r, 'long wait: cancel', [t], [z], { pg: [{ pin: g.pin, mode: g.mode === PG.high ? PG.low : PG.high }] }));
      }
      r.in = [...r.in, t].sort((a, b) => a - b); r.out = [...r.out, z].sort((a, b) => a - b);
      r.cg = { ctr, mode: 1 }; r.delay = j;
      for (const x of out) x.chan = 0;
      notes.push(`line ${ln}: after long ${n} uses counter ${ctr}, 2 places and ${out.length + 1} rows (${shared ? 3 : 2} timed)`);
      return out;
    }

    function parseRow(ln, line) {
      const m = line.match(/^(?:@(\d+)\s+)?(.*?)->(.*)$/);
      const r = { ln, text: line.trim(), group: net, in: [], out: [], tests: [], pg: [], cg: null, dg: 0, pa: [],
        ca: null, chan: null, da: 0, delay: 0, slot: m[1] !== undefined ? +m[1] : null };
      const ins = m[2].split(/\s+/).filter(Boolean);
      const parts = m[3].split(/\b(when|after|do)\b/);
      const outs = parts[0].split(/\s+/).filter(Boolean);
      const cl = {};
      for (let i = 1; i < parts.length; i += 2) {
        if (has(cl, parts[i])) err(ln, `two '${parts[i]}' clauses`);
        cl[parts[i]] = parts[i + 1].trim();
      }
      const side = (names, list) => {
        if (names.length === 1 && names[0] === '-') return;
        for (const n of names) {
          if (n === '-') err(ln, "'-' stands alone, for no place");
          const p = place(n, ln);
          if (list.includes(p)) err(ln, `place ${n} is named twice on one side of a row`);
          list.push(p);
        }
      };
      side(ins, r.in); side(outs, r.out);
      r.in.sort((a, b) => a - b); r.out.sort((a, b) => a - b);
      for (const w of ['when', 'do']) if (has(cl, w) && !cl[w]) err(ln, `nothing after '${w}'`);
      let long = null;
      if (has(cl, 'after')) {
        const lm = cl.after.match(/^long\s+(.+)$/);
        if (lm) long = expr(lm[1], ln);
        const d = long === null ? expr(cl.after, ln) : long, fits = d < 2 ** cfg.delay_bits;
        if (long !== null && fits) long = null;       // an ordinary wait
        if (d < 0n || (long === null && !fits)) err(ln, `delay ${d} does not fit ${cfg.delay_bits} bits` + (d > 0n ? ' (a longer wait: after long N)' : ''));
        r.delay = long === null ? Number(d) : 1;
      }
      if (!r.in.length) notes.push(`line ${ln}: this row has no IN place, so it never fires`);
      if (!outs.length) notes.push(`line ${ln}: nothing after '->', so the token is removed ('-' says so)`);
      const setchan = (k) => {
        if (r.chan !== null && r.chan !== k) err(ln, 'a row has one channel field; two channels named');
        r.chan = k;
      };
      for (const g of has(cl, 'when') ? items(ln, cl.when, /,|\band\b/) : []) {
        const t = g.split(/\s+/);
        if (t.length === 2 && t[0] === 'not') r.tests.push({ place: place(t[1], ln), inhibit: true });
        else if (t.length === 1) r.tests.push({ place: place(t[0], ln), inhibit: false });
        else if (t.length === 2 && has(PG, t[1]) && pins.has(t[0])) r.pg.push({ pin: pin(t[0], ln), mode: PG[t[1]] });
        else if (t.length === 2 && has(DG, t[1])) {
          if (r.dg) err(ln, 'more than one data guard');
          setchan(chan(t[0], ln)); r.dg = DG[t[1]];
        } else if (t.length === 3 && (t[1] === '==' || t[1] === '!=')) {
          if (r.cg) err(ln, 'more than one counter guard');
          if (expr(t[2], ln) !== 0n) err(ln, 'counter guards compare with 0 only');
          r.cg = { ctr: counter(t[0], ln), mode: t[1] === '==' ? 1 : 2 };
        } else err(ln, `bad guard '${g}'`);
      }
      const steps = (cl.do || '').split(/(?<!\S)then(?!\S)/);
      if (steps.length > 1 && !steps.every((g) => g.replace(/^[ ,]+|[ ,]+$/g, ''))) err(ln, "'then' needs actions on both sides");
      doActions(r, steps[0], ln);
      if (r.tests.length > 2) err(ln, 'more than 2 test arcs');
      if (r.pg.length > 2) err(ln, 'more than 2 pin guards');
      if (r.delay && r.pg.some((g) => g.mode === PG.rise || g.mode === PG.fall)) err(ln, 'edge guards require delay 0');
      r.name = (net ? net + ': ' : '') + ins.join(' ') + ' -> ' + outs.join(' ');
      r.label = ins.join(' ') + ' → ' + outs.join(' ');
      r.local = { ins, outs };
      const chain = [], ins0 = r.in, outs0 = r.out;
      let prev = r;
      steps.slice(1).forEach((g, k) => {      // do A then B: one more row, one clock later
        const bit = helper(baseName(ins0), 'then', ln, false);
        hops.push({ place: bit, in: ins0, out: outs0 });
        const c = newRow(r, `then ${k + 1}`, [bit], outs0, {});
        doActions(c, g, ln);
        prev.out = [bit];
        chain.push(c);
        prev = c;
      });
      if (long !== null) longRows.push([r, long, checkLong(r, ln)]);
      const all = [r].concat(chain);
      for (const x of all) if (x.chan === null) x.chan = 0;
      return all;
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
      // helpers last, so every written row gets the slot it would have without them (asm.py)
      for (const isHelper of [false, true]) {
        for (const timed of [true, false]) {
          let free = [];
          for (let i = 0; i < cfg.timed; i++) if (!slots[i]) free.push(i);
          if (!timed) {
            const imm = [];
            for (let i = cfg.timed; i < cfg.rows; i++) if (!slots[i]) imm.push(i);
            free = imm.concat(free);
          }
          for (const r of rows) {
            if (r.slot === null && !!r.delay === timed && !!r.helper === isHelper) {
              if (!free.length) err(r.ln, `over budget: no ${timed ? 'timed' : 'free'} row left`);
              r.slot = free.shift();
              slots[r.slot] = r;
            }
          }
        }
      }
    }
  }

  /* Human-readable guards and actions of a row, for tooltips. */
  function describeRow(net, r) {
    const P = (i) => net.places[i];
    const pinName = (e, not) => (net.pins.find((p) => p.index === e && p.dir !== not) || net.pins.find((p) => p.index === e) || { name: 'pin' + e }).name;
    const ctrName = (k) => (net.counters.find((c) => c.index === k) || { name: 'c' + k }).name;
    const chName = (k) => (net.chans.find((c) => c.index === k) || { name: 'D' + k }).name;
    const g = [], a = [];
    for (const t of r.tests) g.push((t.inhibit ? 'no token in ' : 'token in ') + P(t.place));
    for (const p of r.pg) g.push(pinName(p.pin, 'out') + ' ' + NAMES.pg[p.mode]);
    if (r.cg) g.push(ctrName(r.cg.ctr) + ' ' + NAMES.cg[r.cg.mode]);
    if (r.dg) g.push(chName(r.chan) + ' ' + NAMES.dg[r.dg]);
    if (r.da === DA.load) g.push(chName(r.chan) + ' TX FIFO not empty');
    for (const p of r.pa) a.push(pinName(p.pin, 'in') + ' ' + NAMES.pa[p.mode] + (p.mode === PA_DATA || p.mode === PA_OD ? ' ' + chName(r.chan) : ''));
    if (r.ca) a.push(NAMES.ca[r.ca.mode] + ' ' + ctrName(r.ca.ctr));
    if (r.da) a.push(NAMES.da[r.da] + ' ' + chName(r.chan) + (r.da === DA.push && (net.chanCfg[r.chan] & 0x20) ? ' into ' + chName(r.chan ^ 1) + ' TX FIFO' : ''));
    return { guards: g, actions: a };
  }

  /* config.py clog2 / row_fields / image_layout, and model.py decode_row */
  const clog2 = (n) => Math.max(1, 32 - Math.clz32(n - 1));
  function rowFields(cfg) {
    const out = {};
    let off = 0;
    const add = (n, w) => { out[n] = [off, w]; off += w; };
    const pb = clog2(cfg.places), cb = clog2(cfg.counters);
    add('IN', cfg.places); add('OUT', cfg.places);
    for (const i of [0, 1]) { add(`T${i}_IDX`, pb); add(`T${i}_VALID`, 1); add(`T${i}_POL`, 1); }
    for (const i of [0, 1]) { add(`PG${i}_PIN`, 4); add(`PG${i}_MODE`, 3); }
    add('CG_CTR', cb); add('CG_MODE', 2); add('DG_MODE', 2);
    for (const i of [0, 1]) { add(`PA${i}_PIN`, 4); add(`PA${i}_MODE`, 3); }
    add('CA_CTR', cb); add('CA_MODE', 2); add('DA_CHAN', clog2(cfg.channels)); add('DA_MODE', 2);
    off = Math.ceil(off / 16) * 16;
    add('DELAY', cfg.delay_bits);
    return { fields: out, words: Math.ceil(off / 16) };
  }
  function fromImage(words, cfgIn) {
    const cfg = Object.assign({}, SPEC, cfgIn || CHIP);
    const { fields, words: W } = rowFields(cfg), mw = Math.ceil(cfg.places / 16);
    const want = cfg.rows * W + mw + cfg.counters + cfg.channels + 2;
    if (words.length !== want) throw new Error(`image is ${words.length} words, want ${want}`);
    const bitsOf = (w, off, n) => { const l = []; for (let i = 0; i < n; i++) if ((w[(off + i) >> 4] >> ((off + i) & 15)) & 1) l.push(i); return l; };
    const rows = [];
    for (let s = 0; s < cfg.rows; s++) {
      const w = words.slice(s * W, (s + 1) * W);
      const g = (n) => bitsOf(w, ...fields[n]).reduce((v, b) => v + 2 ** b, 0);
      const pair = (k) => [0, 1].map((i) => ({ pin: g(`${k}${i}_PIN`), mode: g(`${k}${i}_MODE`) })).filter((x) => x.mode);
      rows.push({ slot: s, name: `row ${s}`, in: bitsOf(w, ...fields.IN), out: bitsOf(w, ...fields.OUT),
        tests: [0, 1].filter((i) => g(`T${i}_VALID`)).map((i) => ({ place: g(`T${i}_IDX`), inhibit: !!g(`T${i}_POL`) })),
        pg: pair('PG'), pa: pair('PA'), cg: g('CG_MODE') ? { ctr: g('CG_CTR'), mode: g('CG_MODE') } : null,
        dg: g('DG_MODE'), ca: g('CA_MODE') ? { ctr: g('CA_CTR'), mode: g('CA_MODE') } : null,
        chan: g('DA_CHAN'), da: g('DA_MODE'), delay: s < cfg.timed ? g('DELAY') : 0 });
    }
    let o = cfg.rows * W;
    const take = (n) => words.slice(o, (o += n));
    const mark = new Set(bitsOf(take(mw), 0, cfg.places));
    const reloads = take(cfg.counters), chanCfg = take(cfg.channels), [pinOut, pinOe] = take(2);
    return { cfg, places: Array.from({ length: cfg.places }, (_, i) => 'p' + i),
      init: Array.from({ length: cfg.places }, (_, i) => (mark.has(i) ? 1 : 0)), rows, reloads, chanCfg, pinOut, pinOe };
  }

  /* The flat config image of a parsed net, word for word what asm.py assembles. */
  function toImage(net) {
    const cfg = net.cfg, { fields, words: W } = rowFields(cfg), out = [];
    const rows = new Array(cfg.rows).fill(null);
    for (const r of net.rows) rows[r.slot] = r;
    const bits = (list) => list.reduce((v, p) => v | 1n << BigInt(p), 0n);
    const put16 = (v, n) => { for (let i = 0; i < n; i++) out.push(Number(v >> BigInt(16 * i) & 0xFFFFn)); };
    for (const r of rows) {
      let v = 0n;
      const put = (n, x) => { v |= BigInt(x) << BigInt(fields[n][0]); };
      if (r) {
        put('IN', bits(r.in)); put('OUT', bits(r.out));
        r.tests.forEach((t, i) => { put(`T${i}_IDX`, t.place); put(`T${i}_VALID`, 1); put(`T${i}_POL`, t.inhibit ? 1 : 0); });
        r.pg.forEach((g, i) => { put(`PG${i}_PIN`, g.pin); put(`PG${i}_MODE`, g.mode); });
        r.pa.forEach((a, i) => { put(`PA${i}_PIN`, a.pin); put(`PA${i}_MODE`, a.mode); });
        if (r.cg) { put('CG_CTR', r.cg.ctr); put('CG_MODE', r.cg.mode); }
        if (r.ca) { put('CA_CTR', r.ca.ctr); put('CA_MODE', r.ca.mode); }
        put('DG_MODE', r.dg); put('DA_CHAN', r.chan); put('DA_MODE', r.da); put('DELAY', r.delay);
      }
      put16(v, W);
    }
    put16(bits(net.init.flatMap((x, i) => (x ? [i] : []))), Math.ceil(cfg.places / 16));
    return out.concat(net.reloads, net.chanCfg, net.pinOut, net.pinOe);
  }

  return { parse, fromImage, toImage, describeRow, evalExpr, AsmError, SPEC, CHIP, PRESETS, NAMES };
});
