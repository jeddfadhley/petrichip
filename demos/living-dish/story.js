/* The story of one signal, step by step, from data.js. No drawing here, so check.js can read it too.
 * Story.steps(D) -> [{ act, say, dur, hold, grow, fold, known(byte, p) , ...}]
 *   grow      how many growth frames are complete when the step ends
 *   fold      how many folds are complete when the step ends
 *   known     per byte: the clock up to which the grower has explained it, at progress p of the step */
(function (root) {
  'use strict';
  const ACTS = ['Record', 'Grow', 'Check', 'Send'];
  const sum = (ps) => ps.reduce((a, p) => a + p[1], 0), words = (ps) => ps.map(([lv, n]) => `${lv ? 'high' : 'low'}\u00a0${n}`).join(', ');
  const NUM = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight'];
  const mix = (a, b, p) => a.map((x, i) => x + (b[i] - x) * p), clamp = (v) => Math.max(0, Math.min(1, v));
  const length = (r) => sum(r.wire);

  function steps(D) {
    const out = [], n = D.splits.length;
    const from = D.starts.map(([r, c], i) => (i === 0 || D.starts[i - 1][0] !== r ? D.recordings[r].wire[0][1] : c));   // the first byte's part begins at the first change
    const all = D.starts.map(([r], i) => (i + 1 < D.starts.length && D.starts[i + 1][0] === r ? D.starts[i + 1][1] : length(D.recordings[r])));
    const add = (act, say, dur, hold, more) => { const last = out[out.length - 1] || { grow: 0, fold: 0, end: from }; out.push(Object.assign({ act, say, dur, hold, grow: last.grow, fold: last.fold, end: last.end, known: () => last.end, ticks: out.length > 2 }, more)); };
    add(0, 'The dish is empty: press play.', 0.01, 0.2, { empty: true });
    add(0, 'Eight recordings of one wire go in, each with the bytes it carried.', 5.2, 1.2, { drop: true });
    const m = D.how.match(/^every (\d+) clocks(?: and \+(\d+) for each 1)?$/);
    const every = m && m[2] ? `each byte lasts ${m[1]} clocks, plus ${m[2]} for each 1 it sends` : m ? `a new byte starts every ${m[1]} clocks` : D.how;
    add(1, D.ok ? `Guess ${D.guess.toLocaleString('en')} of ${D.tried.toLocaleString('en')} fits: ${every}.` : `None of ${D.tried} guesses fits. In the best one, ${every}.`, 2.6, 1.8, { lineup: true });
    const each = sum(D.splits[0].between) >= sum(D.opening);              // the opening comes after the byte's cursor, so every byte has it
    const rise = D.opening[0][0] === 1;
    add(1, `Every ${each ? 'byte' : 'message'} begins with a ${rise ? 'rise' : 'fall'}: ${words(D.opening)} clocks.`, 3.8, 1.4,
      { grow: 1, end: D.forks[0], known: (p) => mix(from, D.forks[0], p) });
    D.splits.forEach((s, i) => {
      const b = i && D.splits[i - 1], same = i > 0 && JSON.stringify([s.one, s.zero]) === JSON.stringify([b.one, b.zero]) && (i === 1 || JSON.stringify(s.between) === JSON.stringify(b.between));
      const prev = i ? D.joins[i - 1] : D.forks[0], gap = D.forks[i], to = D.joins[i];
      add(1, same ? `Data bit ${s.bit} is sent the same way.` : `Then data bit ${s.bit} decides: ${words(s.one)} for a\u00a01, ${words(s.zero)} for a\u00a00.`, same ? 2.2 : 4, same ? 0.45 : 2,
        { grow: i + 2, end: to, bit: s.bit, known: (p) => (p < 0.4 ? mix(prev, gap, p / 0.4) : mix(gap, to, (p - 0.4) / 0.6)) });
    });
    if (!D.ok) {
      const xor = /exclusive-or of bits ([\d, ]+),/.exec(D.why), bits = xor ? xor[1].split(',').length : 0;
      add(1, xor ? `The next level is the exclusive-or of ${bits === 8 ? 'all eight' : NUM[bits]} bits, which this grower cannot grow, so it stops.` : D.why, 2.6, 1, { refused: true });
      return out;
    }
    const last = D.joins[n - 1];
    add(1, 'After the last bit all bytes agree again, so the end joins the start.', 5, 1.4, { grow: D.grow.length, end: all, known: (p) => mix(last, all, p) });
    D.folds.forEach((f, i) => {
      const gone = Object.entries(f.moved).filter(([a, b]) => +a !== b).length, N = NUM[gone] || gone;
      add(1, f.title === 'loop' ? `The ${NUM[n]} bits have one shape, so they fold into one loop that counts.` : f.title === 'same' ? `${N[0].toUpperCase() + N.slice(1)} cells do what ${N} others do, so they merge.` : 'The pause after a byte leads back to the start.',
        f.title === 'loop' ? 6.5 : 4, 1.6, { fold: i + 1 });
    });
    add(2, 'The net repeats all eight recordings, clock for clock.', 3.4, 1, { replay: true });
    add(2, `The checker visits all ${D.states} states of the net and finds no fault.`, 3.6, 1.4, { proof: true });
    const what = (n < 8 ? `${NUM[n]} bits of each letter of ` : '') + `“${D.run.text}”`;
    add(3, `Now it sends ${what}, a message no recording held.`, D.run.clocks / 42, 1, { run: true });
    return out;
  }
  /* the row of the parsed net that each row of the last shape is: build.py writes them cell by cell, in the order of the names */
  function netRows(rows, names, net) {
    const lines = net.rows.slice().sort((a, b) => a.ln - b.ln), order = Object.keys(names).map(Number).sort((a, b) => net.places.indexOf('grown.' + names[a]) - net.places.indexOf('grown.' + names[b])), out = [];
    let n = 0;
    for (const c of order) rows.forEach((q, j) => { if (q.a === c) out[j] = lines[n++]; });
    return out;
  }
  /* the parts of the finished net that have a plain name, from what the grower did: cells of the opening, of the folded
   * loop, and of the way from the loop back to the opening when another byte follows */
  function parts(D) {
    const last = D.folds[D.folds.length - 1], home = (c) => D.folds.reduce((x, f) => (f.moved[x] === undefined ? x : f.moved[x]), c), uniq = (a) => [...new Set(a)];
    const bend = D.folds.find((f) => f.title === 'loop'), loop = uniq(Object.values(bend.moved)).map(home).filter((c) => c !== 0), start = uniq(D.grow[0].cells.map(home)).filter((c) => c !== 0 && !loop.includes(c));
    const on = (c) => last.rows.filter((q) => q.a === c).map((q) => q.b), back = (c, seen) => c !== 0 && !loop.includes(c) && !seen.includes(c) && (start.includes(c) || on(c).some((b) => back(b, seen.concat(c))));
    const next = [], walk = (c) => on(c).forEach((b) => { if (!start.includes(b) && !next.includes(b) && back(b, [])) { next.push(b); walk(b); } });
    loop.forEach(walk);
    return { rest: [0], start, 'bit loop': loop, 'next byte': next };
  }
  /* the finished net's run on model m, made with RUN off: the host's writes land on their clocks (the message, then RUN),
   * and the records returned start at clock 0 */
  function play(D, m) {
    const due = new Map(D.run.host.map(([t, what, v]) => [t, { ops: [what === 'run' ? ['CTRL', 0, v] : ['CHAN', 1, v]] }])), recs = [];
    for (let t = m.st.t = D.run.host[0][0]; t < D.run.clocks; t++) { const r = m.step(0, due.get(t)); if (t >= 0) recs.push(r); }
    return recs;
  }
  const api = { play, parts, ACTS, steps, netRows, sum, clamp, mix, length };
  if (typeof module === 'object' && module.exports) module.exports = api; else root.Story = api;
})(typeof self !== 'undefined' ? self : this);
