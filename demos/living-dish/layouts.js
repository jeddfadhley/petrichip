/* Where the cells of the two cultures sit in the dish. Hand-placed, by cell id, for the data in data.js.
 * Positions are polar: [degrees clockwise from the right, distance from the centre]. Only looks; no facts.
 * check.js fails if a cell has no place or two cells touch. */
(function (root) {
  'use strict';
  const C = 430, polar = (a, r) => [C + r * Math.cos(a * Math.PI / 180), C + r * Math.sin(a * Math.PI / 180)];
  const xy = (x, y) => [C + x, C + y];
  /* the flower: one petal for each data bit, with the opening and the ending at the bottom */
  function fern() {
    const p = { 0: polar(92, 262), 1: polar(109, 256), 2: polar(120, 200), 4: polar(136, 166), 29: polar(50, 132), 30: polar(94, 98), 31: polar(56, 240) };
    for (let i = 0; i < 8; i++) { p[5 + 3 * i] = polar(151 + 31 * i, 264); p[7 + 3 * i] = polar(167 + 31 * i, 176); }
    return p;
  }
  function moth() {
    const p = { 0: polar(90, 268), 1: polar(107, 238), 2: polar(122, 256), 3: polar(128, 206), 4: polar(136, 158),
      36: polar(28, 206), 37: polar(40, 156), 38: polar(63, 122), 39: polar(86, 90), 40: polar(112, 62), 41: polar(150, 52), 43: polar(50, 262) };
    for (let i = 0; i < 6; i++) {
      const a = 162 + 40 * i, n = 5 * i;
      p[6 + n] = polar(a, 112); p[7 + n] = polar(a - 8, 172); p[8 + n] = polar(a - 7, 232); p[9 + n] = polar(a + 9, 192); p[10 + n] = polar(a + 4, 278);
    }
    return p;
  }
  function parity() {
    const p = { 0: polar(98, 236), 1: polar(126, 212) };
    [2, 4, 6, 8, 10, 12, 14, 16].forEach((c, i) => { p[c] = polar(154 + 31 * i, i % 2 ? 222 : 142); });
    return p;
  }
  const WHOLE = { fern: { R: 20, at: fern() }, moth: { R: 14.5, at: moth() }, parity: { R: 25, at: parity() } };
  /* the finished nets, after folding */
  const DONE = {
    fern: { R: 34, at: { 0: xy(-20, 232), 1: xy(-158, 172), 2: xy(-226, 36), 4: xy(-150, -88), 5: xy(-40, -206), 7: xy(152, -120), 29: xy(82, 36), 30: xy(-60, 52), 31: xy(172, 128) } },
    moth: { R: 28, at: { 0: xy(30, 246), 1: xy(-104, 208), 2: xy(-204, 126), 3: xy(-238, 4), 4: xy(-196, -112), 6: xy(-92, -190), 7: xy(24, -244), 8: xy(142, -204), 9: xy(28, -78), 10: xy(196, -92), 36: xy(112, 22), 37: xy(-14, 88), 43: xy(188, 128) } },
  };
  /* where the few words on the finished net stand; Story.parts says which cells each one means */
  const WORDS = {
    fern: { rest: xy(58, 262), start: xy(-238, 126), 'bit loop': xy(-134, -227), 'next byte': xy(12, 112) },
    moth: { rest: xy(100, 266), start: xy(-140, 60), 'bit loop': xy(-76, -258), 'next byte': xy(84, 104) },
  };
  /* how far a row's thread bows to its left on the way, in units of R. Twins (two rows between the same two cells) bow apart. */
  function bow(rows, n, key, done) {
    const q = rows[n], twins = rows.filter((z) => z.a === q.a && z.b === q.b), back = rows.some((z) => z.a === q.b && z.b === q.a);
    const t = twins.length > 1 ? (twins.indexOf(q) * 2 - 1) * (done ? 1.15 : 0.9) : 0;
    const own = BOWS[(done ? 'done.' : '') + key + '.' + q.a + '>' + q.b];
    if (own !== undefined) return own + t;
    return t + (back ? 1.5 : 0.45);
  }
  const BOWS = { 'done.moth.10>6': 0.3 };
  for (let i = 0; i < 8; i++) { BOWS['fern.' + (5 + 3 * i) + '>' + (7 + 3 * i)] = 0; if (i) BOWS['fern.' + (4 + 3 * i) + '>' + (5 + 3 * i)] = 0; }
  BOWS['fern.4>5'] = 0;
  for (let i = 0; i < 5; i++) BOWS['moth.' + (10 + 5 * i) + '>' + (11 + 5 * i)] = -1.3;
  const api = { C, SIZE: 860, DISH: 402, WHOLE, DONE, WORDS, BOWS, bow };
  if (typeof module === 'object' && module.exports) module.exports = api; else root.LivingLayouts = api;
})(typeof self !== 'undefined' ? self : this);
