/* node demos/living-dish/check.js [data.js]   exits 1 and says why if the page would show something untrue.
 * It checks the data the page draws from: the net run in lib/model.js against the Python model's wire and the
 * signal's own sender, clock for clock; the growth against the finished net; the story and the layout against the data. */
'use strict';
const fs = require('fs'), path = require('path');
const PN = require(path.join(__dirname, 'lib/pn.js')), PetriModel = require(path.join(__dirname, 'lib/model.js')), Story = require('./story.js'), LL = require('./layouts.js');
const file = process.argv[2] || path.join(__dirname, 'data.js');
const LIVING = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^[^]*?window\.LIVING = /, '').replace(/;\s*$/, ''));
let bad = 0, clocks = 0;
const ok = (c, why) => { if (!c) { bad++; console.log('FAIL ' + why); } return c; };
const flat = (ps) => { const o = []; for (const [lv, n] of ps) for (let i = 0; i < n; i++) o.push(lv); return o; };
const what = (q) => [q.act, q.bit, q.fifo, q.shift].join();
for (const D of LIVING) {
  const k = D.key, recs = D.recordings.map((r) => flat(r.wire));
  /* what the captions claim about the recordings */
  D.starts.forEach(([r, c], i) => {
    const b = D.recordings[r].bytes[D.starts.slice(0, i).filter((s) => s[0] === r).length], first = i === 0 || D.starts[i - 1][0] !== r;
    if (first) ok(flat(D.opening).every((v, t) => recs[r][D.recordings[r].wire[0][1] + t] === v), `${k}: recording ${r + 1} does not open as said`);
    D.splits.forEach((s, n) => {
      const side = flat(b >> s.bit & 1 ? s.one : s.zero), f = D.forks[n][i];
      ok(D.joins[n][i] - f === side.length && side.every((v, t) => recs[r][f + t] === v), `${k}: byte ${i + 1}, data bit ${s.bit} is not in the recording as said`);
      const gap = flat(s.between), at = n ? D.joins[n - 1][i] : f - gap.length;
      ok(f - at === gap.length && gap.every((v, t) => recs[r][at + t] === v), `${k}: byte ${i + 1}, gap before data bit ${s.bit}`);
    });
    if (D.ok) {                                            // from the last bit to the next byte, or to the end
      const last = i === D.starts.length - 1 || D.starts[i + 1][0] !== r, tail = flat(last ? D.closing : D.parting), at = D.joins[D.splits.length - 1][i];
      ok(tail.every((v, t) => recs[r][at + t] === v), `${k}: byte ${i + 1} does not end as said`);
      if (last) ok(recs[r].slice(at + tail.length).every((v) => v === D.rest), `${k}: recording ${r + 1} does not end at rest`);
      else ok(D.forks[0][i + 1] === at + tail.length, `${k}: byte ${i + 2} does not start as said`);
    }
    if (!D.ok) { const x = [...Array(8).keys()].reduce((a, j) => a ^ (b >> j & 1), 0); ok(recs[r][D.stop[i]] === x || recs[r][D.stop[i]] === 1 - x, `${k}: stop mark`); }
  });
  if (!D.ok) { const v = new Set(D.stop.map((c, i) => { const r = D.starts[i][0], b = D.recordings[r].bytes[D.starts.slice(0, i).filter((s) => s[0] === r).length]; return recs[r][c] ^ [...Array(8).keys()].reduce((a, j) => a ^ (b >> j & 1), 0); })); ok(v.size === 1, `${k}: the level after the last bit is not the exclusive-or of all bits`); }
  /* growth only adds, one frame for the opening, one for each split, one for the closed net */
  const want = ['opening', ...D.splits.map((_, i) => 'split ' + (i + 1)), ...(D.ok ? ['whole byte'] : [])];
  ok(D.grow.map((g) => g.title).join() === want.join(), `${k}: growth frames ${D.grow.map((g) => g.title)}`);
  D.grow.forEach((g, i) => { if (i) ok(D.grow[i - 1].cells.every((c) => g.cells.includes(c)) && D.grow[i - 1].rows.every((c) => g.rows.includes(c)), `${k}: ${g.title} loses a part`); ok(g.rows.every((r) => g.cells.includes(D.rows[r].a) && g.cells.includes(D.rows[r].b)), `${k}: ${g.title} has a loose row`); });
  const end = D.grow[D.grow.length - 1]; ok(end.cells.length === D.cells.length && end.rows.length === D.rows.length, `${k}: growth does not end at the grown net`);
  const real = ['guess', 'opening', ...D.splits.flatMap(() => ['fork', 'join']), ...(D.ok ? ['whole', 'build', 'self-check'] : ['refused'])];
  ok(D.order.join() === real.join(), `${k}: the grower's own order is ${D.order}`);
  /* the story shows those steps, in that order, and nothing else */
  const st = Story.steps(D); let g = 0, f = 0;
  for (const s of st) { ok(s.grow - g <= 1 && s.grow >= g && s.fold - f <= 1 && s.fold >= f, `${k}: the story skips or goes back at “${s.say}”`); g = s.grow; f = s.fold; ok(s.say.length <= 120, `${k}: long caption`); }
  ok(g === D.grow.length && f === D.folds.length, `${k}: the story leaves steps out`);
  /* folding: every row goes to a row that does the same */
  let cells = D.cells, rows = D.rows;
  for (const F of D.folds) {
    const mv = (c) => (F.moved[c] === undefined ? c : F.moved[c]);
    ok(new Set(cells.map(mv)).size === F.cells.length && cells.every((c) => F.cells.includes(mv(c))), `${k}: ${F.title} cells`);
    const hit = rows.map((q) => F.rows.findIndex((z) => z.a === mv(q.a) && z.b === mv(q.b) && what(z) === what(q)));
    ok(!hit.includes(-1) && new Set(hit).size === F.rows.length, `${k}: ${F.title} rows`);
    cells = F.cells; rows = F.rows;
  }
  /* the layout */
  const spots = [['the flower', D.cells, LL.WHOLE[k]]].concat(D.ok ? [['the finished net', cells, LL.DONE[k]]] : []);
  for (const [name, cs, L] of spots) {
    ok(cs.every((c) => L.at[c]), `${k}: ${name} has a cell with no place`);
    cs.forEach((c, i) => { ok(Math.hypot(L.at[c][0] - LL.C, L.at[c][1] - LL.C) + L.R < 304, `${k}: cell ${c} of ${name} runs into the recordings`); for (const e of cs.slice(i + 1)) ok(Math.hypot(L.at[c][0] - L.at[e][0], L.at[c][1] - L.at[e][1]) > 2.3 * L.R, `${k}: cells ${c} and ${e} of ${name} touch`); });
  }
  if (D.ok) {                                              // the words on the finished net stand by the cells they name
    ok(D.folds[D.folds.length - 1].title === 'loop', `${k}: the page draws the loop as the last fold`);
    const parts = Story.parts(D), all = Object.values(parts).flat(), last = LL.DONE[k].at;
    ok(all.length === new Set(all).size && Object.values(parts).every((p) => p.length && p.every((c) => cells.includes(c))), `${k}: the named parts are ${JSON.stringify(parts)}`);
    ok(Object.keys(LL.WORDS[k]).join() === Object.keys(parts).join(), `${k}: words without a part`);
    for (const [w, at] of Object.entries(LL.WORDS[k])) { const far = (c) => Math.hypot(last[c][0] - at[0], last[c][1] - at[1]), by = cells.slice().sort((a, b) => far(a) - far(b))[0]; ok(parts[w].includes(by), `${k}: “${w}” stands by cell ${by}`); }
  }
  if (!D.ok) { ok(st[st.length - 1].refused && !D.pn, `${k}: a refusal must end the story`); console.log(`${k}: refused after ${D.splits.length} data bits`); continue; }
  /* the finished net is the net in the text, and it runs as said */
  const net = PN.parse(D.pn, PN.PRESETS['feat-safe']), nm = (c) => net.places.indexOf('grown.' + D.names[c]);
  ok(net.places.length === cells.length && net.rows.length === rows.length && cells.length === D.places && rows.length === D.net_rows, `${k}: the last shape is not the net`);
  Story.netRows(rows, D.names, net).forEach((r, i) => { const q = rows[i], c = q.ctr.length ? q.ctr : [0, null, null];
    ok(r && r.in.join() === String(nm(q.a)) && r.out.join() === String(nm(q.b)) && r.delay === q.d - 1 && (q.act === null) === !r.pa.length && !!c[1] === !!r.cg && !!c[2] === !!r.ca, `${k}: row ${i} is not the same row in the net text`); });
  ok(new Set(Story.netRows(rows, D.names, net).map((r) => r.key)).size === rows.length, `${k}: two rows share a line`);
  ok(D.checks.length >= 5 && D.checks.every((c) => c[1] === 'PASS'), `${k}: a check did not pass`);
  ok(!D.recordings.some((r) => r.bytes.join() === D.run.bytes.join()), `${k}: the message was in a recording`);
  const m = PetriModel.create(net, { run: false }), ran = Story.play(D, m), host = D.run.host, model = flat(D.run.model), sender = flat(D.run.want);
  ok(model.length === D.run.clocks && sender.length === D.run.clocks, `${k}: length of the run`);
  ok(host.every((w, i) => !i || w[0] - host[i - 1][0] >= 200), `${k}: two host writes less than one SPI write, 200 clocks, apart`);
  ok(host.slice(0, -1).every((w) => w[1] === 'byte') && host.slice(0, -1).map((w) => w[2]).join() === D.run.bytes.join() && host[host.length - 1][1] === 'run' && D.run.bytes.length <= net.cfg.fifo_depth, `${k}: the host does not load the message, then start the net`);
  const r = ran[ran.length - 1]; let diff = 0, off = 0;
  for (let t = 0; t < D.run.clocks; t++) {
    const lv = ran[t].pins_out >> 8 & 1; diff += lv !== model[t]; off += lv !== sender[t]; clocks++;
  }
  ok(diff === 0, `${k}: the page's run differs from the Python model on ${diff} clocks`);
  ok(off === 0, `${k}: the run differs from the signal's own sender on ${off} clocks`);
  ok(ran.length === D.run.clocks && r.t === ran.length - 1 && !r.faults && !m.st.chans[0].tx.length && r.marking.length === 1 && net.places[r.marking[0]] === 'grown.REST', `${k}: the run does not end at rest`);
  console.log(`${k}: ${D.cells.length} cells grown, ${cells.length} after folding; ${D.run.clocks} clocks equal`);
}
console.log(bad ? `${bad} problems` : `living dish: all good, ${clocks} clocks`);
process.exit(bad ? 1 : 0);
