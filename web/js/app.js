/* PetriChip net viewer: draws a net, animates tokens per clock, and keeps a
 * logic-analyser panel of the pins in step. Trace mode plays a loaded JSON
 * trace; live mode runs the JS model (model.js) on the net source. */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const SVGNS = 'http://www.w3.org/2000/svg';
  const R = 16, BW = 10, BH = 40;
  const C = { violet: '#C9A0FF', pink: '#FF7AC8', orange: '#FFAA55', gold: '#FFE45C', guide: '#4A4452',
    rule: '#34303A', dim: '#77707F', muted: '#ABA6B2', text: '#E9E7EC', bg: '#100D12', card: '#1C1920', lane: '#7D6A9E' };

  const S = {
    name: '', text: '', net: null, clocks: [], live: true, source: '',
    autoPos: {}, saved: null, pos: {}, p: 0, playing: false, idleRate: [], evs: [],
    win: 0, drag: null, faultsUpTo: [],
  };
  let els = {}; // svg element handles

  /* ---------- loading ---------- */
  function msg(text, err) { const m = $('msg'); m.textContent = text; m.classList.toggle('err', !!err); }

  function loadNet(text, name, savedPos) {
    const net = PN.parse(text);
    S.text = text; S.name = name || 'net'; S.net = net; S.saved = savedPos || null;
    $('text').value = text;
    S.autoPos = PetriLayout.layout(net);
    S.pos = PetriLayout.merge(S.autoPos, S.saved);
    if (net.run) $('clocks').value = net.run;
    buildSvg();
    buildRows();
    msg(net.warnings.length ? 'Warnings:\n' + net.warnings.join('\n') : `Parsed ${net.places.length} places, ${net.rows.length} rows.`);
  }

  function runLive(keepPos) {
    const n = Math.max(1, Math.min(200000, +$('clocks').value || S.net.run || 200));
    const tr = PetriModel.run(S.net, n);
    setTrace(tr.clocks, true, 'JS model', keepPos);
    S.rxBytes = tr.rxBytes;
  }

  function setTrace(clocks, live, source, keepPos) {
    S.clocks = clocks; S.live = live; S.source = source;
    const n = clocks.length;
    // events: fires or pin changes; idle spans get one glide rate
    S.evs = [];
    for (let k = 0; k < n; k++) {
      const c = clocks[k], prev = clocks[k - 1];
      if (c.fired.length || (prev && c.pins && prev.pins && c.pins.join() !== prev.pins.join())) S.evs.push(k);
    }
    S.idleLen = new Int32Array(n);
    for (let k = n - 1; k >= 0; k--) S.idleLen[k] = clocks[k].fired.length ? 0 : 1 + (k + 1 < n ? S.idleLen[k + 1] : 0);
    // faults so far
    S.faultsUpTo = [];
    let acc = [];
    for (const c of clocks) { if (c.faults && c.faults.length) acc = acc.concat(c.faults); S.faultsUpTo.push(acc); }
    $('scrub').max = Math.max(0, n - 1);
    if (!keepPos) { S.p = 0; S.win = Math.min(n, 160); }
    S.p = Math.min(S.p, n - 1);
    $('mode').textContent = live ? 'live: JS model' : 'trace: ' + source;
    draw();
  }

  function loadTraceJson(raw, source) {
    if (!S.net) throw new Error('load a net first');
    const tr = PetriTrace.normalise(S.net, raw);
    // fill registers the trace lacks, so the view still works
    for (const c of tr.clocks) { c.faults = c.faults || []; }
    setTrace(tr.clocks, false, source);
  }

  function loadSample(name) {
    const s = window.PETRI_SAMPLES[name];
    try {
      loadNet(s.pn, name, s.pos);
      if (s.trace) loadTraceJson(s.trace, name + '.trace.json');
      else runLive();
    } catch (e) { msg(e.message, true); }
  }

  /* ---------- SVG ---------- */
  function el(tag, attrs, parent) {
    const e = document.createElementNS(SVGNS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  const P = (i) => S.pos['p:' + S.net.places[i]];
  const T = (j) => S.pos['t:' + PetriLayout.rowKey(S.net.rows[j])];

  function arcD(a, b, fromPlace) {
    const ra = fromPlace ? R : BW / 2, rb = fromPlace ? BW / 2 : R;
    if (b[0] > a[0] + 24) {
      const sx = a[0] + ra, ex = b[0] - rb - 3, dx = (ex - sx) / 2;
      return `M${sx} ${a[1]} C${sx + dx} ${a[1]} ${ex - dx} ${b[1]} ${ex} ${b[1]}`;
    }
    const ha = fromPlace ? R : BH / 2, hb = fromPlace ? BH / 2 : R + 3;
    const depth = 34 + Math.abs(a[0] - b[0]) * 0.18 + Math.abs(a[1] - b[1]) * 0.1;
    const sy = a[1] + ha, ey = b[1] + hb;
    return `M${a[0]} ${sy} C${a[0] + 26} ${sy + depth} ${b[0] - 26} ${ey + depth} ${b[0]} ${ey}`;
  }

  function buildSvg(keepView) {
    const svg = $('net'), net = S.net;
    svg.innerHTML = '';
    const defs = el('defs', {}, svg);
    for (const [id, col] of [['ah', C.guide], ['ahl', C.pink]]) {
      const m = el('marker', { id, viewBox: '0 0 6 6', refX: 5, refY: 3, markerWidth: 6, markerHeight: 6, orient: 'auto' }, defs);
      el('path', { d: 'M0 0 L6 3 L0 6 z', fill: col }, m);
    }
    const gArc = el('g', {}, svg), gNode = el('g', {}, svg), gTok = el('g', {}, svg);
    els = { gTok, arcIn: [], arcOut: [], arcTest: [], places: [], rows: [], fills: [], tokens: [] };
    net.rows.forEach((r, j) => {
      els.arcIn[j] = r.in.map((p) => el('path', { class: 'arc', d: arcD(P(p), T(j), true), 'marker-end': 'url(#ah)' }, gArc));
      els.arcOut[j] = r.out.map((p) => el('path', { class: 'arc', d: arcD(T(j), P(p), false), 'marker-end': 'url(#ah)' }, gArc));
      els.arcTest[j] = r.tests.map((tst) => {
        const pth = el('path', { class: 'arc test', d: arcD(P(tst.place), T(j), true) }, gArc);
        if (tst.inhibit) {
          const t = T(j);
          el('circle', { cx: t[0] - BW / 2 - 5, cy: t[1], r: 4, fill: C.bg, stroke: C.guide, 'stroke-width': 1.5 }, gArc);
        }
        return pth;
      });
    });
    net.places.forEach((name, i) => {
      const [x, y] = P(i);
      const g = el('g', { class: 'place', transform: `translate(${x} ${y})`, 'data-key': 'p:' + name, 'data-kind': 'p', 'data-i': i }, gNode);
      el('circle', { r: R }, g);
      el('text', { y: R + 14, 'text-anchor': 'middle' }, g).textContent = name;
      const tok = el('rect', { class: 'tok', x: -5, y: -5, width: 10, height: 10 }, g);
      els.places.push(g); els.tokens.push(tok);
    });
    net.rows.forEach((r, j) => {
      const [x, y] = T(j);
      const g = el('g', { class: 'row', transform: `translate(${x} ${y})`, 'data-key': 't:' + PetriLayout.rowKey(r), 'data-kind': 't', 'data-i': j }, gNode);
      el('rect', { class: 'frame', x: -BW / 2, y: -BH / 2, width: BW, height: BH }, g);
      const fill = el('rect', { class: 'fill', x: -BW / 2 + 2, y: BH / 2 - 2, width: BW - 4, height: 0 }, g);
      el('text', { class: 'idx', y: -BH / 2 - 6, 'text-anchor': 'middle' }, g).textContent = (r.name || '') ? r.name : String(j);
      if (r.delay) el('text', { class: 'dl', y: BH / 2 + 13, 'text-anchor': 'middle' }, g).textContent = 'D' + r.delay;
      els.rows.push(g); els.fills.push(fill);
    });
    if (!keepView) fitView();
    hookNodes();
  }

  function fitView() {
    const xs = [], ys = [];
    for (const k in S.pos) { xs.push(S.pos[k][0]); ys.push(S.pos[k][1]); }
    if (!xs.length) return;
    const x0 = Math.min(...xs) - 50, x1 = Math.max(...xs) + 50, y0 = Math.min(...ys) - 50, y1 = Math.max(...ys) + 90;
    $('net').setAttribute('viewBox', `${x0} ${y0} ${Math.max(300, x1 - x0)} ${Math.max(160, y1 - y0)}`);
  }

  function svgPoint(evt) {
    const svg = $('net'), pt = svg.createSVGPoint();
    pt.x = evt.clientX; pt.y = evt.clientY;
    return pt.matrixTransform(svg.getScreenCTM().inverse());
  }

  function hookNodes() {
    for (const g of [...els.places, ...els.rows]) {
      g.addEventListener('pointerdown', (e) => {
        e.preventDefault();
        g.setPointerCapture(e.pointerId);
        const p0 = svgPoint(e);
        S.drag = { g, key: g.dataset.key, start: [p0.x, p0.y], orig: S.pos[g.dataset.key].slice(), moved: false };
      });
      g.addEventListener('pointermove', (e) => {
        if (S.drag && S.drag.g === g) {
          const p = svgPoint(e);
          const dx = p.x - S.drag.start[0], dy = p.y - S.drag.start[1];
          if (Math.abs(dx) + Math.abs(dy) > 3) S.drag.moved = true;
          if (S.drag.moved) {
            S.pos[S.drag.key] = [Math.round(S.drag.orig[0] + dx), Math.round(S.drag.orig[1] + dy)];
            buildSvg(true); draw();
            const ng = els.places.concat(els.rows).find((x) => x.dataset.key === S.drag.key);
            S.drag.g = ng; ng.setPointerCapture(e.pointerId);
          }
          return;
        }
        showTip(g, e);
      });
      g.addEventListener('pointerup', (e) => {
        const d = S.drag; S.drag = null;
        if (d && !d.moved && g.dataset.kind === 'p') toggleToken(+g.dataset.i);
        if (d && d.moved) fitView();
      });
      g.addEventListener('pointerleave', () => { if (!S.drag) $('tip').hidden = true; });
    }
  }

  function showTip(g, e) {
    const tip = $('tip'), net = S.net, i = +g.dataset.i;
    const c = S.clocks[Math.floor(S.p)];
    let h;
    if (g.dataset.kind === 'p') {
      h = `<b>place ${i} · ${esc(net.places[i])}</b><div class="k">${c && c.mark[i] ? 'holds a token' : 'empty'}` +
        (S.live ? ' · click to add or remove a token here' : '') + '</div>';
    } else {
      const r = net.rows[i], d = PN.describeRow(net, r);
      const age = c && c.ages ? c.ages[i] : null;
      h = `<b>row ${i} · ${esc(r.label)}</b><code>${esc(r.text)}</code>` +
        `<div><span class="k">guard</span> ${esc(d.guards.join(', ') || 'none')}</div>` +
        `<div><span class="k">delay</span> ${r.delay} clocks${r.delay ? `, fires on enabled clock ${r.delay + 1}` : ' (immediate)'}</div>` +
        (age !== null && r.delay ? `<div><span class="k">age now</span> ${age} / ${r.delay}</div>` : '') +
        `<div><span class="k">does</span> ${esc(d.actions.join(', ') || 'moves tokens only')}</div>` +
        `<div class="k">lower row index wins a shared input place</div>`;
    }
    tip.innerHTML = h;
    tip.hidden = false;
    const box = tip.parentElement.getBoundingClientRect();
    let x = e.clientX - box.left + 14, y = e.clientY - box.top + 14;
    if (x + 340 > box.width) x = Math.max(4, x - 360);
    tip.style.left = x + 'px'; tip.style.top = y + 'px';
  }
  const esc = (s) => String(s).replace(/[&<>"]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));

  /* ---------- rows list and registers ---------- */
  function buildRows() {
    const ol = $('rows'); ol.innerHTML = '';
    S.net.rows.forEach((r, j) => {
      const li = document.createElement('li');
      li.innerHTML = `<span class="i">${j}</span><span>${esc(r.label)}</span><span class="d">${r.delay ? 'D' + r.delay : 'imm'}</span>`;
      li.title = r.text + '\nclick: jump to its next firing';
      li.addEventListener('click', () => {
        const k0 = Math.floor(S.p);
        for (let d = 1; d <= S.clocks.length; d++) {
          const k = (k0 + d) % S.clocks.length;
          if (S.clocks[k].fired.includes(j)) { S.p = k; S.playing = false; draw(); return; }
        }
      });
      ol.appendChild(li);
    });
  }

  function drawRegs(c, k) {
    const net = S.net, rows = [];
    rows.push(['clock', c.t]);
    net.counters.forEach((ct, i) => rows.push([ct.name, c.ctr ? c.ctr[i] : '?']));
    net.chans.forEach((ch, i) => {
      if (c.tx) rows.push([ch.name + ' tx fifo', c.tx[i] + ' / 8']);
      if (c.rx) rows.push([ch.name + ' rx fifo', c.rx[i] + ' / 8']);
    });
    if (S.live && S.rxBytes && k === S.clocks.length - 1) S.net.chans.forEach((ch, i) => {
      if (S.rxBytes[i].length) rows.push([ch.name + ' received', S.rxBytes[i].map((b) => '0x' + b.toString(16).padStart(2, '0')).join(' ')]);
    });
    const f = S.faultsUpTo[k] || [];
    rows.push(['faults', f.length ? [...new Set(f)].join(' ') : 'none']);
    $('regs').innerHTML = rows.map(([a, b]) => `<span class="k">${esc(a)}</span><span class="v${a === 'faults' && f.length ? ' bad' : ''}">${esc(b)}</span>`).join('');
  }

  /* ---------- frame ---------- */
  function ease(u) { return u < 0.5 ? 2 * u * u : 1 - 2 * (1 - u) * (1 - u); }

  function draw() {
    const n = S.clocks.length;
    if (!n || !S.net) return;
    const k = Math.max(0, Math.min(n - 1, Math.floor(S.p)));
    const f = k === n - 1 ? 0 : S.p - k;
    const c = S.clocks[k], net = S.net;
    const fired = new Set(c.fired);
    const cons = new Set();
    for (const j of c.fired) for (const p of net.rows[j].in) cons.add(p);

    net.places.forEach((_, i) => {
      const on = c.mark[i] && !(f > 0 && cons.has(i));
      els.tokens[i].setAttribute('visibility', on ? 'visible' : 'hidden');
      els.places[i].classList.toggle('marked', !!c.mark[i]);
    });
    const rowsLi = $('rows').children;
    net.rows.forEach((r, j) => {
      const fire = fired.has(j);
      const age = c.ages ? c.ages[j] : 0;
      const waiting = !fire && r.delay > 0 && age > 0;
      els.rows[j].classList.toggle('fire', fire);
      els.rows[j].classList.toggle('waiting', waiting);
      const frac = fire ? 1 : r.delay ? Math.min(1, (age + (waiting ? f : 0)) / (r.delay + 1)) : 0;
      const h = (BH - 4) * frac;
      els.fills[j].setAttribute('height', h.toFixed(1));
      els.fills[j].setAttribute('y', (BH / 2 - 2 - h).toFixed(1));
      els.fills[j].setAttribute('fill', fire ? C.gold : sunset(frac));
      for (const a of [...els.arcIn[j], ...els.arcOut[j], ...els.arcTest[j]]) {
        a.classList.toggle('lit', fire);
        if (a.getAttribute('marker-end')) a.setAttribute('marker-end', fire ? 'url(#ahl)' : 'url(#ah)');
      }
      if (rowsLi[j]) { rowsLi[j].classList.toggle('fire', fire); rowsLi[j].classList.toggle('waiting', waiting); }
    });
    // moving tokens
    els.gTok.innerHTML = '';
    if (f > 0) for (const j of c.fired) {
      const list = f < 0.5 ? els.arcIn[j] : els.arcOut[j];
      const u = ease(f < 0.5 ? f * 2 : (f - 0.5) * 2);
      for (const path of list) {
        const L = path.getTotalLength(), pt = path.getPointAtLength(L * u);
        el('rect', { class: 'tok moving', x: (pt.x - 5).toFixed(1), y: (pt.y - 5).toFixed(1), width: 10, height: 10 }, els.gTok);
      }
      if (f >= 0.5 && !els.arcOut[j].length) { /* sink row: token vanishes */ }
    }
    $('scrub').value = k;
    $('clock').textContent = `T ${c.t}`;
    $('play').textContent = S.playing ? 'Pause' : 'Play';
    drawRegs(c, k);
    drawWave(k, f);
    const firedTxt = c.fired.map((j) => `${j} ${net.rows[j].label}`).join(', ');
    $('netcap').textContent = firedTxt ? `Clock ${c.t}: row ${firedTxt} fires.` :
      `Clock ${c.t}: no row fires.` + (S.p >= n - 1 ? ' End of trace.' : '');
  }

  function sunset(u) {
    // violet -> pink -> orange -> gold
    const stops = [[0xC9, 0xA0, 0xFF], [0xFF, 0x7A, 0xC8], [0xFF, 0xAA, 0x55], [0xFF, 0xE4, 0x5C]];
    const x = Math.max(0, Math.min(1, u)) * (stops.length - 1), i = Math.min(stops.length - 2, Math.floor(x)), t = x - i;
    const c = stops[i].map((v, q) => Math.round(v + (stops[i + 1][q] - v) * t));
    return `rgb(${c[0]},${c[1]},${c[2]})`;
  }

  /* ---------- waveform ---------- */
  const LABW = 78, LANEH = 24, TOPH = 18;
  function waveGeom() {
    const cv = $('wave'), n = S.clocks.length;
    const W = Math.max(8, Math.min(n, S.win || n));
    const k = Math.floor(S.p);
    let start = Math.round(k - W * 0.4);
    start = Math.max(0, Math.min(Math.max(0, n - W), start));
    const w = cv.clientWidth;
    return { cv, n, W, start, w, xOf: (t) => LABW + (t - start) / W * (w - LABW - 8) };
  }

  function drawWave(k, f) {
    const net = S.net, lanes = net.pins.length + 1;
    const cv = $('wave'), dpr = window.devicePixelRatio || 1;
    const hCss = TOPH + lanes * LANEH + 6;
    cv.style.height = hCss + 'px';
    const g0 = waveGeom();
    cv.width = Math.round(g0.w * dpr); cv.height = Math.round(hCss * dpr);
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = C.bg; ctx.fillRect(0, 0, g0.w, hCss);
    const { W, start, xOf } = g0;
    const c = S.clocks[k];
    const litPins = new Set();
    for (const j of c.fired) for (const a of net.rows[j].pa) litPins.add(a.pin);
    const nextC = S.clocks[k + 1];
    if (nextC && nextC.pins && c.pins) net.pins.forEach((_, p) => { if (nextC.pins[p] !== c.pins[p]) litPins.add(p); });

    ctx.font = '11px "Chronium Pixel", ui-monospace, monospace';
    ctx.textBaseline = 'middle';
    // time axis
    const pxPer = (g0.w - LABW - 8) / W;
    const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000].find((s) => s * pxPer >= 48) || 20000;
    ctx.fillStyle = C.dim; ctx.strokeStyle = C.rule; ctx.lineWidth = 1;
    for (let t = Math.ceil(start / step) * step; t <= start + W; t += step) {
      const x = Math.round(xOf(t)) + 0.5;
      ctx.beginPath(); ctx.moveTo(x, TOPH); ctx.lineTo(x, hCss - 4); ctx.stroke();
      const lbl = S.clocks[t] ? String(S.clocks[t].t) : String(t);
      ctx.fillText(lbl, x + 3, 8);
    }
    // pin lanes
    net.pins.forEach((pin, p) => {
      const y0 = TOPH + p * LANEH, hi = y0 + 5, lo = y0 + LANEH - 5;
      const lit = litPins.has(p);
      ctx.fillStyle = lit ? C.orange : C.muted;
      ctx.fillText(pin.name + (S.live ? ' ' + extLevel(p, c.t) : ''), 6, y0 + LANEH / 2);
      if (!c.pins) return;
      ctx.strokeStyle = lit ? C.orange : C.lane; ctx.lineWidth = lit ? 2 : 1.5;
      ctx.beginPath();
      let prevY = null;
      for (let t = start; t < Math.min(S.clocks.length, start + W + 1); t++) {
        const v = S.clocks[t].pins ? S.clocks[t].pins[p] : 0;
        const y = Math.round(v ? hi : lo) + 0.5, x0 = Math.round(xOf(t)), x1 = Math.round(xOf(t + 1));
        if (prevY === null) ctx.moveTo(x0, y); else if (prevY !== y) ctx.lineTo(x0, y);
        ctx.lineTo(x1, y); prevY = y;
      }
      ctx.stroke();
    });
    // fired-row lane
    const yR = TOPH + net.pins.length * LANEH;
    ctx.fillStyle = C.muted; ctx.fillText('ROWS', 6, yR + LANEH / 2);
    for (let t = start; t < Math.min(S.clocks.length, start + W + 1); t++) {
      const fr = S.clocks[t].fired;
      if (!fr.length) continue;
      const x = Math.round(xOf(t)), cur = t === k;
      ctx.fillStyle = cur ? C.pink : C.guide;
      ctx.fillRect(x, yR + 5, Math.max(2, Math.round(pxPer) - 1), LANEH - 10);
      if (pxPer >= 16) { ctx.fillStyle = cur ? C.bg : C.muted; ctx.fillText(String(fr[0]), x + 2, yR + LANEH / 2); }
    }
    // cursor
    const xc = Math.round(xOf(k + f + 0.5));
    ctx.fillStyle = C.gold; ctx.fillRect(xc - 1, TOPH - 2, 2, hCss - TOPH - 2);
  }

  function extLevel(p, t) {
    let v = 1;
    for (const s of S.net.scenario) if (s.kind === 'pin' && s.pin === p && s.t <= t) v = s.v;
    return v;
  }

  function waveClick(e) {
    const g = waveGeom(), r = g.cv.getBoundingClientRect();
    const x = e.clientX - r.left, y = e.clientY - r.top;
    if (x < LABW) {
      const lane = Math.floor((y - TOPH) / LANEH);
      if (S.live && lane >= 0 && lane < S.net.pins.length && e.type === 'pointerdown') togglePin(lane);
      return;
    }
    const t = Math.floor(g.start + (x - LABW) / (g.w - LABW - 8) * g.W);
    S.p = Math.max(0, Math.min(S.clocks.length - 1, t)); S.playing = false; draw();
  }

  /* ---------- live edits (append scenario lines to the source) ---------- */
  function appendLine(line) {
    const t = $('text').value.replace(/\s*$/, '') + '\n' + line + '\n';
    try {
      const keep = S.pos;
      loadNet(t, S.name, null);
      S.pos = keep; buildSvg(true); fitView();
      runLive(true);
      msg('Added: ' + line);
    } catch (e) { msg(e.message, true); }
  }
  function togglePin(p) {
    const c = S.clocks[Math.floor(S.p)];
    appendLine(`@${c.t} ${S.net.pins[p].name} ${1 - extLevel(p, c.t)}`);
  }
  function toggleToken(i) {
    if (!S.live) { msg('Tokens can be added in live mode (Run in browser).'); return; }
    const c = S.clocks[Math.floor(S.p)];
    appendLine(`@${c.t} ${c.mark[i] ? 'clear' : 'token'} ${S.net.places[i]}`);
  }

  /* ---------- playback ---------- */
  let lastTs = 0;
  function tick(ts) {
    const dt = Math.min(0.1, (ts - lastTs) / 1000 || 0);
    lastTs = ts;
    if (S.playing && S.clocks.length) {
      advance(dt);
      draw();
    }
    requestAnimationFrame(tick);
  }
  function advance(dt) {
    const n = S.clocks.length, speed = +$('speed').value, skip = $('skip').checked;
    const hop = Math.max(0.08, 0.55 / Math.sqrt(speed / 2));
    let guard = 100000;
    while (dt > 1e-9 && guard--) {
      const k = Math.floor(S.p);
      if (k >= n - 1) { S.p = n - 1; S.playing = false; return; }
      const isFire = S.clocks[k].fired.length > 0;
      const rate = isFire ? Math.min(speed, 1 / hop) : skip ? Math.max(speed, S.idleLen[k] / 0.35) : speed;
      const need = (k + 1 - S.p) / rate;
      if (need <= dt) { S.p = k + 1; dt -= need; } else { S.p += dt * rate; dt = 0; }
    }
  }
  function jump(dir, ev) {
    S.playing = false;
    const k = Math.floor(S.p);
    if (!ev) S.p = Math.max(0, Math.min(S.clocks.length - 1, k + dir));
    else if (dir > 0) { const e = S.evs.find((x) => x > k); S.p = e !== undefined ? e : S.clocks.length - 1; }
    else { const e = [...S.evs].reverse().find((x) => x < k); S.p = e !== undefined ? e : 0; }
    draw();
  }

  function download(name, text) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
    a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  function readFile(input, cb) {
    const f = input.files[0];
    if (!f) return;
    f.text().then((t) => { try { cb(t, f.name); } catch (e) { msg(e.message, true); } input.value = ''; });
  }

  /* ---------- wiring ---------- */
  function init() {
    const sel = $('sample');
    for (const name of Object.keys(window.PETRI_SAMPLES || {})) {
      const o = document.createElement('option'); o.value = o.textContent = name; sel.appendChild(o);
    }
    sel.addEventListener('change', () => loadSample(sel.value));
    $('play').addEventListener('click', () => {
      if (S.p >= S.clocks.length - 1) S.p = 0;
      S.playing = !S.playing; draw();
    });
    $('prev').addEventListener('click', () => jump(-1));
    $('next').addEventListener('click', () => jump(1));
    $('prevEv').addEventListener('click', () => jump(-1, true));
    $('nextEv').addEventListener('click', () => jump(1, true));
    $('scrub').addEventListener('input', (e) => { S.playing = false; S.p = +e.target.value; draw(); });
    const cv = $('wave');
    cv.addEventListener('pointerdown', (e) => { try { cv.setPointerCapture(e.pointerId); } catch (_) {} cv._down = true; waveClick(e); });
    cv.addEventListener('pointermove', (e) => { if (cv._down) waveClick(e); });
    cv.addEventListener('pointerup', () => { cv._down = false; });
    cv.addEventListener('wheel', (e) => {
      e.preventDefault();
      S.win = Math.max(8, Math.min(S.clocks.length, Math.round((S.win || S.clocks.length) * (e.deltaY > 0 ? 1.25 : 0.8))));
      draw();
    }, { passive: false });
    $('runLive').addEventListener('click', () => {
      try { loadNet($('text').value, S.name, S.saved); runLive(); } catch (e) { msg(e.message, true); }
    });
    $('fNet').addEventListener('change', (e) => readFile(e.target, (t, n) => { loadNet(t, n.replace(/\.pn$|\.txt$/, ''), null); runLive(); }));
    $('fTrace').addEventListener('change', (e) => readFile(e.target, (t, n) => loadTraceJson(JSON.parse(t), n)));
    $('fPos').addEventListener('change', (e) => readFile(e.target, (t) => {
      S.saved = JSON.parse(t); S.pos = PetriLayout.merge(S.autoPos, S.saved); buildSvg(); draw();
    }));
    $('savePos').addEventListener('click', () => {
      const out = { places: {}, rows: {} };
      for (const k in S.pos) (k.startsWith('p:') ? out.places : out.rows)[k.slice(2)] = S.pos[k];
      download(S.name + '.pos.json', JSON.stringify(out, null, 1));
    });
    $('resetPos').addEventListener('click', () => { S.saved = null; S.pos = Object.assign({}, S.autoPos); buildSvg(); draw(); });
    $('saveTrace').addEventListener('click', () => {
      const net = S.net;
      download(S.name + '.trace.json', JSON.stringify({
        format: 'petrichip-trace/1', source: S.live ? 'js-model' : S.source, net: S.name + '.pn',
        places: net.places, rows: net.rows.map((r) => r.label), pins: net.pins.map((p) => p.name),
        clocks: S.clocks.map((c) => ({ t: c.t, mark: c.mark, fired: c.fired, ages: c.ages, pins: c.pins, ctr: c.ctr })),
      }));
    });
    document.addEventListener('keydown', (e) => {
      if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
      if (e.key === ' ') { e.preventDefault(); $('play').click(); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); jump(1, e.shiftKey); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); jump(-1, e.shiftKey); }
    });
    window.addEventListener('resize', draw);

    // URL: ?net=path.pn&trace=path.json&pos=path.pos.json (needs http, not file://)
    const q = new URLSearchParams(location.search);
    if (q.get('net')) {
      const get = (u) => (u ? fetch(u).then((r) => { if (!r.ok) throw new Error(u + ': ' + r.status); return r.text(); }) : Promise.resolve(null));
      Promise.all([get(q.get('net')), get(q.get('trace')), get(q.get('pos'))]).then(([pn, tr, pos]) => {
        loadNet(pn, q.get('net').split('/').pop().replace(/\.pn$/, ''), pos ? JSON.parse(pos) : null);
        if (tr) loadTraceJson(JSON.parse(tr), q.get('trace').split('/').pop()); else runLive();
      }).catch((e) => msg(e.message, true));
    } else {
      const first = q.get('sample') || 'two_senders';
      if (window.PETRI_SAMPLES[first]) { sel.value = first; loadSample(first); }
      else if (sel.options.length) loadSample(sel.options[0].value);
    }
    requestAnimationFrame(tick);
  }
  document.fonts && document.fonts.load('11px "Chronium Pixel"').then(() => draw());
  init();
})();
