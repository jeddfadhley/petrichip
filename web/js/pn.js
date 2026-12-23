/* PetriChip net text (.pn) parser, for the viewer and web/check.js.
 *
 * Lane F's reading of SPEC.md section 3, kept lenient. When sw/petri's
 * assembler fixes the grammar, this file follows it.
 *
 *   # comment
 *   const B = 8                      numbers, consts, 2Q (= 2*Q), B/2, B-1
 *   place IDLE = 1                   initial token (also: place IDLE*)
 *   place DATA STOP                  several at once
 *   pin TX 8 [pullup]                name, engine pin index 0-15
 *   chan D0 [in RX] [msb|lsb]        data channel; SHIFT fills from pin RX
 *   counter C0 [reload 8]
 *   mutex {A.DATA A.STOP} {B.DATA B.STOP}
 *   [name:] IN + IN -> OUT + OUT [when G, G] [after EXPR] [do A, A]
 *     guards : PIN high|low|rise|fall    C0 ==0 | C0 !=0
 *              D0 bit==1 | D0 bit==0 | D0 empty
 *              has P (read arc) | no P (inhibitor arc)   also ?P and !P
 *     actions: PIN high|low|toggle|data|release|od_data [D0]
 *              reload C0 | dec C0 | load D0 | shift D0 | push D0
 *   Either side of -> may be empty or "_".
 *
 * Scenario lines (viewer and check only; the chip never sees them):
 *   @T PIN 0|1          outside world drives the wire from clock T
 *   @T push D0 0x41 ... host writes the TX FIFO at clock T
 *   @T token P | @T clear P   host TOKEN_SET / TOKEN_CLR
 *   @T reload C0 5      host writes a counter reload register
 *   run N               suggested run length in clocks
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PN = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const PIN_GUARDS = ['high', 'low', 'rise', 'fall'];
  const PIN_ACTS = ['high', 'low', 'toggle', 'data', 'release', 'od_data'];

  function evalExpr(src, consts, line) {
    let s = String(src).trim();
    s = s.replace(/\b0x[0-9a-f]+|\b0b[01]+/gi, (n) => String(Number(n)));
    s = s.replace(/(\d)\s*([A-Za-z_])/g, '$1*$2');
    s = s.replace(/[A-Za-z_]\w*/g, (id) => {
      if (!(id in consts)) throw new Error(`line ${line}: unknown constant ${id}`);
      return '(' + consts[id] + ')';
    });
    if (!/^[\d+\-*/() .]+$/.test(s)) throw new Error(`line ${line}: bad expression ${src}`);
    const v = Function('"use strict";return (' + s + ')')();
    if (!Number.isFinite(v)) throw new Error(`line ${line}: bad expression ${src}`);
    return Math.floor(v);
  }

  function parse(text) {
    const net = {
      consts: {}, places: [], init: [], pins: [], chans: [], counters: [],
      rows: [], mutex: [], scenario: [], run: null, warnings: [],
    };
    const placeIx = new Map(), pinIx = new Map(), chanIx = new Map(), ctrIx = new Map();
    const err = (ln, m) => { throw new Error(`line ${ln}: ${m}`); };
    const addPlace = (name, tok, ln) => {
      if (placeIx.has(name)) err(ln, `place ${name} declared twice`);
      placeIx.set(name, net.places.length);
      net.places.push(name);
      net.init.push(tok ? 1 : 0);
    };
    const place = (name, ln) => {
      if (!placeIx.has(name)) err(ln, `unknown place ${name}`);
      return placeIx.get(name);
    };
    const chan = (name, ln) => {
      if (name === undefined) { if (net.chans.length) return 0; err(ln, 'no channel declared'); }
      if (!chanIx.has(name)) err(ln, `unknown channel ${name}`);
      return chanIx.get(name);
    };
    const ctr = (name, ln) => {
      if (!ctrIx.has(name)) err(ln, `unknown counter ${name}`);
      return ctrIx.get(name);
    };
    const pendingChanIn = [];

    const lines = text.split(/\r?\n/);
    lines.forEach((raw, i) => {
      const ln = i + 1;
      const line = raw.replace(/#.*$/, '').trim();
      if (!line) return;
      let m;
      if ((m = line.match(/^const\s+(\w+)\s*=?\s*(.+)$/))) {
        net.consts[m[1]] = evalExpr(m[2], net.consts, ln);
      } else if ((m = line.match(/^place\s+(.+)$/))) {
        const body = m[1].trim();
        let mm;
        if ((mm = body.match(/^([\w.]+)\s*=\s*(\d+)$/))) addPlace(mm[1], +mm[2] > 0, ln);
        else body.split(/[\s,]+/).forEach((n) => addPlace(n.replace(/\*$/, ''), n.endsWith('*'), ln));
      } else if ((m = line.match(/^pin\s+(\w+)\s+(\d+)(.*)$/))) {
        const idx = +m[2];
        if (idx > 15) err(ln, `pin index ${idx} > 15`);
        pinIx.set(m[1], net.pins.length);
        net.pins.push({ name: m[1], index: idx, pullup: /\bpullup\b/.test(m[3]), out: idx <= 14 });
      } else if ((m = line.match(/^chan\s+(\w+)(.*)$/))) {
        const rest = m[2];
        const inm = rest.match(/\bin\s+(\w+)/);
        chanIx.set(m[1], net.chans.length);
        net.chans.push({ name: m[1], inPin: -1, msb: /\bmsb\b/.test(rest) });
        if (inm) pendingChanIn.push([net.chans.length - 1, inm[1], ln]);
      } else if ((m = line.match(/^counter\s+(\w+)(?:\s+reload\s+(.+))?$/))) {
        ctrIx.set(m[1], net.counters.length);
        net.counters.push({ name: m[1], reload: m[2] ? evalExpr(m[2], net.consts, ln) & 255 : 0 });
      } else if ((m = line.match(/^mutex\s+(.+)$/))) {
        const groups = [...m[1].matchAll(/\{([^}]*)\}/g)].map((g) => g[1].trim().split(/\s+/));
        net.mutex.push(groups);
      } else if ((m = line.match(/^run\s+(.+)$/))) {
        net.run = evalExpr(m[1], net.consts, ln);
      } else if ((m = line.match(/^@\s*(\S+)\s+(.+)$/))) {
        net.scenario.push({ ln, t: m[1], body: m[2].trim() });
      } else if (line.includes('->')) {
        net.rows.push(parseRow(line, ln));
      } else {
        err(ln, `cannot read: ${line}`);
      }
    });

    for (const [c, p, ln] of pendingChanIn) {
      if (!pinIx.has(p)) err(ln, `unknown pin ${p}`);
      net.chans[c].inPin = pinIx.get(p);
    }
    // mutex names check, scenario resolve
    for (const g of net.mutex) for (const grp of g) for (const n of grp) place(n, 0);
    net.scenario = net.scenario.map((s) => parseScenario(s));
    net.rows.forEach((r, i) => { r.index = i; });
    lint(net);
    return net;

    function parseRow(line, ln) {
      let name = null, m;
      if ((m = line.match(/^([\w.]+)\s*:\s*(.*)$/)) && !m[1].includes('->')) { name = m[1]; line = m[2]; }
      const kw = /\s+(when|after|do)\s+/g;
      const parts = { head: '', when: '', after: '', do: '' };
      let last = 'head', pos = 0, k;
      while ((k = kw.exec(' ' + line + ' '))) {
        parts[last] += (' ' + line + ' ').slice(pos, k.index);
        last = k[1]; pos = k.index + k[0].length;
      }
      parts[last] += (' ' + line + ' ').slice(pos);
      const [lhs, rhs] = parts.head.split('->');
      if (rhs === undefined) err(ln, 'row needs ->');
      const side = (s) => s.split(/[+,\s]+/).filter((x) => x && x !== '_').map((n) => place(n, ln));
      const row = {
        ln, name, text: line.trim(), in: side(lhs), out: side(rhs),
        tests: [], pg: [], cg: null, dg: null, pa: [], ca: null, da: null, delay: 0,
      };
      row.label = name || `${lhs.trim() || '_'}→${rhs.trim() || '_'}`;
      if (parts.after.trim()) row.delay = evalExpr(parts.after, net.consts, ln);
      for (const g of splitList(parts.when)) parseGuard(row, g, ln);
      for (const a of splitList(parts.do)) parseAction(row, a, ln);
      return row;
    }

    function splitList(s) {
      return s.split(/,|\s+and\s+/).map((x) => x.trim()).filter(Boolean);
    }

    function parseGuard(row, g, ln) {
      let m;
      if ((m = g.match(/^(?:has\s+|\?)([\w.]+)$/))) return row.tests.push({ place: place(m[1], ln), inhibit: false });
      if ((m = g.match(/^(?:no\s+|not\s+|!)([\w.]+)$/))) return row.tests.push({ place: place(m[1], ln), inhibit: true });
      if ((m = g.match(/^(\w+)\s+(high|low|rise|fall)$/i)) && pinIx.has(m[1]))
        return row.pg.push({ pin: pinIx.get(m[1]), mode: m[2].toLowerCase() });
      if ((m = g.match(/^(\w+)\s*(==|!=|=)\s*0$/)) && ctrIx.has(m[1]))
        return (row.cg = { ctr: ctrIx.get(m[1]), zero: m[2] !== '!=' });
      if ((m = g.match(/^(?:(\w+)\s+)?bit\s*(?:==|=)?\s*([01])$/)))
        return (row.dg = { chan: chan(m[1], ln), mode: m[2] === '1' ? 'bit1' : 'bit0' });
      if ((m = g.match(/^(?:(\w+)\s+)?(?:tx\s+)?empty$/)))
        return (row.dg = { chan: chan(m[1], ln), mode: 'empty' });
      err(ln, `unknown guard "${g}"`);
    }

    function parseAction(row, a, ln) {
      let m;
      if ((m = a.match(/^(\w+)\s+(high|low|toggle|data|release|od_data|od)(?:\s+(\w+))?$/i)) && pinIx.has(m[1])) {
        let mode = m[2].toLowerCase();
        if (mode === 'od') mode = 'od_data';
        const act = { pin: pinIx.get(m[1]), mode };
        if (mode === 'data' || mode === 'od_data') act.chan = chan(m[3], ln);
        return row.pa.push(act);
      }
      if ((m = a.match(/^(reload|dec)\s+(\w+)$/))) return (row.ca = { ctr: ctr(m[2], ln), op: m[1] });
      if ((m = a.match(/^(load|shift|push)(?:\s+(\w+))?$/))) return (row.da = { chan: chan(m[2], ln), op: m[1] });
      err(ln, `unknown action "${a}"`);
    }

    function parseScenario(s) {
      const ln = s.ln;
      const t = evalExpr(s.t, net.consts, ln);
      const w = s.body.split(/\s+/);
      if (pinIx.has(w[0])) return { t, kind: 'pin', pin: pinIx.get(w[0]), v: +w[1] ? 1 : 0 };
      if (w[0] === 'push') return { t, kind: 'push', chan: chan(w[1], ln), bytes: w.slice(2).map((b) => evalExpr(b, net.consts, ln) & 255) };
      if (w[0] === 'token') return { t, kind: 'token', place: place(w[1], ln) };
      if (w[0] === 'clear') return { t, kind: 'clear', place: place(w[1], ln) };
      if (w[0] === 'reload') return { t, kind: 'reload', ctr: ctr(w[1], ln), v: evalExpr(w[2], net.consts, ln) & 255 };
      err(ln, `unknown scenario line "${s.body}"`);
    }
  }

  function lint(net) {
    const w = net.warnings;
    let timed = 0;
    for (const r of net.rows) {
      const at = `row ${r.index} (${r.label}, line ${r.ln})`;
      if (r.delay > 0) timed++;
      if (r.delay > 65535) w.push(`${at}: delay ${r.delay} > 16 bits`);
      if (r.delay > 0 && r.pg.some((g) => g.mode === 'rise' || g.mode === 'fall')) w.push(`${at}: edge guard needs delay 0`);
      if (r.tests.length > 2) w.push(`${at}: more than 2 test arcs`);
      if (r.pg.length > 2) w.push(`${at}: more than 2 pin guards`);
      if (r.pa.length > 2) w.push(`${at}: more than 2 pin actions`);
      if (r.in.length === 0) w.push(`${at}: no input place (fires whenever its guards hold)`);
    }
    if (net.places.length > 32) w.push(`${net.places.length} places > 32`);
    if (net.rows.length > 48) w.push(`${net.rows.length} rows > 48`);
    if (timed > 32) w.push(`${timed} timed rows > 32`);
    if (net.counters.length > 4) w.push(`${net.counters.length} counters > 4`);
    if (net.chans.length > 2) w.push(`${net.chans.length} channels > 2`);
  }

  function describeRow(net, r) {
    const P = (i) => net.places[i];
    const g = [];
    for (const t of r.tests) g.push((t.inhibit ? 'no ' : 'has ') + P(t.place));
    for (const p of r.pg) g.push(net.pins[p.pin].name + ' ' + p.mode);
    if (r.cg) g.push(net.counters[r.cg.ctr].name + (r.cg.zero ? ' ==0' : ' !=0'));
    if (r.dg) g.push(net.chans[r.dg.chan].name + (r.dg.mode === 'empty' ? ' empty' : r.dg.mode === 'bit1' ? ' bit==1' : ' bit==0'));
    if (r.da && r.da.op === 'load') g.push(net.chans[r.da.chan].name + ' has data');
    const a = [];
    for (const p of r.pa) a.push(net.pins[p.pin].name + ' ' + p.mode);
    if (r.ca) a.push(r.ca.op + ' ' + net.counters[r.ca.ctr].name);
    if (r.da) a.push(r.da.op + ' ' + net.chans[r.da.chan].name);
    return { guards: g, actions: a };
  }

  return { parse, describeRow, evalExpr };
});
