/* Trace loader: turns model.py's trace JSON (netfmt.md section 6; also what
 * model.js returns) into per-clock frames indexed like the parsed net.
 *
 * A model record is the state after edge t plus the rows that fired at it.
 * The viewer frame for clock t is the state BEFORE edge t (the record of
 * t-1, or the loaded image for t = 0) plus the rows that fire at edge t, so
 * the animation can move tokens from their input places to their outputs.
 *
 * Frame: {t, mark[i] per net place, fired[j] row positions, ages[j] per row,
 *         pins[p] wire level per net pin, drv[p] 1 if the chip drives it,
 *         ctr[i] per net counter, tx[i], rx[i] FIFO lengths per net channel,
 *         rxBytes[i], faults [names that turned on at this edge], rec}
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PetriTrace = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const FAULTS = [[1, 'OVERFLOW'], [2, 'PINCLASH']];

  function frames(net, records) {
    const cfg = net.cfg;
    const init = {
      marking: net.init.flatMap((v, i) => (v ? [i] : [])), ages: {}, pins_out: net.pinOut, oe: net.pinOe,
      counters: new Array(cfg.counters).fill(0), faults: 0,
      chan: net.chanCfg.map(() => ({ sr: 0, tx: [], rx: [] })),
    };
    const out = [];
    let prev = init;
    for (const r of records) {
      const mark = new Array(net.places.length).fill(0);
      for (const p of prev.marking) if (p < mark.length) mark[p] = 1;
      const fired = r.fired.map((s) => net.slotIx.get(s)).filter((j) => j !== undefined);
      const ages = net.rows.map((row) => prev.ages[String(row.slot)] || 0);
      const pins = [], drv = [];
      for (const p of net.pins) {
        const d = (prev.oe >> p.index) & 1;
        drv.push(d);
        pins.push(d ? (prev.pins_out >> p.index) & 1 : (r.pins_in >> p.index) & 1);
      }
      const ctr = net.counters.map((c) => prev.counters[c.index]);
      const tx = net.chans.map((c) => prev.chan[c.index].tx.length);
      const rx = net.chans.map((c) => prev.chan[c.index].rx.length);
      const rxBytes = net.chans.map((c) => prev.chan[c.index].rx.slice());
      const faults = FAULTS.filter(([b]) => r.faults & b && !(prev.faults & b)).map(([, n]) => n);
      out.push({ t: r.t, mark, fired, ages, pins, drv, ctr, tx, rx, rxBytes, faults, rec: r });
      prev = r;
    }
    return out;
  }

  function normalise(net, raw) {
    const records = raw.clocks || (Array.isArray(raw) ? raw : null);
    if (!records) throw new Error('trace: no "clocks" array');
    if (records.length && !('marking' in records[0] && 'pins_in' in records[0]))
      throw new Error('trace: not a sw/petri/model.py trace (netfmt.md section 6)');
    return { clocks: frames(net, records), source: raw.source || 'file' };
  }

  return { normalise, frames };
});
