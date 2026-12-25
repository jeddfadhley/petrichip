/* PetriChip at its pins, in C: the fast path of petribench.py.
 *
 * The same rules as sw/petri/model.py (Model.step) plus the host SPI slave
 * (hw/src/spi_host.ml), clock by clock. Where model.py and the chip differ
 * on the host side (drafts/DISCREPANCIES.md, B) this follows the chip.
 * core_run() may jump over clocks, only when nothing but ages can change:
 *   - the input pads have been constant for more than SETTLE clocks, so the
 *     synchronisers, the SPI slave and the row-write pipeline are at rest;
 *   - the engine is stopped, or no row was ready on the last clock.
 * Then every enabled timed row counts up by one per clock, and the first
 * clock that can differ is the one where an age reaches its DELAY.
 * blind/judge/prove_fast.py compares this file with model.py pin for pin. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef uint64_t u64; typedef uint32_t u32; typedef uint16_t u16; typedef uint8_t u8;
enum { MAXR = 64, MAXW = 16, MAXC = 8, MAXK = 4, MAXD = 16, SETTLE = 10 };

/* order of the configuration array: petribench.py _core_config() */
enum { P_PLACES, P_ROWS, P_TIMED, P_CTRS, P_CHANS, P_DEPTH, P_LEAN, P_BRIDGE, P_FCAP, P_BP,
       P_INC, P_START, P_WORDS,
       A_CTRL, A_STATUS, A_MARK, A_TSET, A_TCLR, A_POUT, A_POE, A_PIN, A_CTR, A_CHAN, A_RSEL,
       A_RDATA, A_FIRED, A_FINFO, A_BPP, A_BPR,
       F_IN, F_OUT, F_T0I, F_T0V, F_T0P, F_T1I, F_T1V, F_T1P, F_PG0P, F_PG0M, F_PG1P, F_PG1M,
       F_CGC, F_CGM, F_DG, F_PA0P, F_PA0M, F_PA1P, F_PA1M, F_CAC, F_CAM, F_DAC, F_DAM, F_DELAY,
       NPARAM };
/* from here on: the field widths, in the F_ order */

typedef struct {
  u64 in, out, need, inh;
  int never, npg, npa, cgc, cgm, dg, cac, cam, chan, da;
  u8 pgp[2], pgm[2], pap[2], pam[2];
  u32 delay;
} Row;

typedef struct { u8 sr, cfg, tx[MAXD], rx[MAXD]; int ntx, nrx, over; } Chan;

typedef struct {
  int p[NPARAM], w[NPARAM];
  Row row[MAXR];
  u16 words[MAXR][MAXW];
  u64 mark, fired, bp_place, bp_row;
  u32 age[MAXR];
  u8 ctr[MAXC], reload[MAXC];
  Chan ch[MAXK];
  u32 pout, poe, s1, s2, s3, finfo;
  int faults, run, halt, step_pending, bp_flag;
  int rowsel, wsel, arm, trow, tword; u16 wdata;
  /* SPI slave */
  int sck1, sck2, sck3, cs1, cs2, mosi1, mosi2;
  int data_phase, bitcnt, rw, addr, load_pending;
  u16 rx, tx, captured; int captured_valid;
  /* bookkeeping, not chip state */
  u64 enabled, ready, fire;
  int last_pads, settled;
  u64 skipped, stepped;
} Core;

static u64 bits(const u16 *w, int off, int n) {
  u64 v = 0;
  for (int i = 0; i < n; i++) v |= (u64)(w[(off + i) >> 4] >> ((off + i) & 15) & 1) << i;
  return v;
}

static void decode(Core *c, int i) {
  Row *r = &c->row[i];
  const u16 *w = c->words[i];
#define G(f) ((int)bits(w, c->p[f], c->w[f]))
  memset(r, 0, sizeof *r);
  r->in = bits(w, c->p[F_IN], c->w[F_IN]);
  r->out = bits(w, c->p[F_OUT], c->w[F_OUT]);
  r->need = r->in;
  for (int t = 0; t < 2; t++) {
    int b = t ? F_T1I : F_T0I;
    if (!G(b + 1)) continue;
    int idx = G(b);
    if (idx >= c->p[P_PLACES]) r->never = 1;
    else if (G(b + 2)) r->inh |= 1ull << idx;
    else r->need |= 1ull << idx;
  }
  for (int t = 0; t < 2; t++) {
    int m = G(t ? F_PG1M : F_PG0M);
    if (m) { r->pgp[r->npg] = G(t ? F_PG1P : F_PG0P); r->pgm[r->npg++] = m; if (m > 4) r->never = 1; }
    m = G(t ? F_PA1M : F_PA0M);
    if (m) { r->pap[r->npa] = G(t ? F_PA1P : F_PA0P); r->pam[r->npa++] = m; }
  }
  r->cgc = G(F_CGC); r->cgm = G(F_CGM); if (r->cgm == 3) r->never = 1;
  r->dg = G(F_DG);
  r->cac = G(F_CAC); r->cam = G(F_CAM);
  r->chan = G(F_DAC); r->da = G(F_DAM);
  if ((r->dg || r->da == 1) && r->chan >= c->p[P_CHANS]) r->never = 1;
  r->delay = i < c->p[P_TIMED] ? (u32)G(F_DELAY) : 0;
  if (!r->in) r->never = 1;
#undef G
}

static int endbit(const Core *c, int k) {
  if (k >= c->p[P_CHANS]) return 0;
  return c->ch[k].cfg & 0x10 ? c->ch[k].sr >> 7 : c->ch[k].sr & 1;
}

static int is_enabled(const Core *c, const Row *r) {
  if (r->never || (c->mark & r->need) != r->need || (c->mark & r->inh)) return 0;
  for (int i = 0; i < r->npg; i++) {
    int l = c->s2 >> r->pgp[i] & 1, q = c->s3 >> r->pgp[i] & 1, m = r->pgm[i];
    if (!(m == 1 ? l : m == 2 ? !l : m == 3 ? l && !q : !l && q)) return 0;
  }
  if (r->cgm) {
    int v = r->cgc < c->p[P_CTRS] ? c->ctr[r->cgc] : 0;
    if (r->cgm == 1 ? v != 0 : v == 0) return 0;
  }
  if (r->dg == 1 && !endbit(c, r->chan)) return 0;
  if (r->dg == 2 && endbit(c, r->chan)) return 0;
  if (r->dg == 3 && c->ch[r->chan].ntx) return 0;
  if (r->da == 1 && !c->ch[r->chan].ntx) return 0;
  return 1;
}

static u16 reg_read(const Core *c, int a) {
  const int *p = c->p;
  int mw = (p[P_PLACES] + 15) / 16, fw = (p[P_ROWS] + 15) / 16;
  if (a == p[A_CTRL]) return c->run | c->halt << 2;
  if (a == p[A_STATUS]) {
    int v = c->faults | c->run << 2 | c->bp_flag << 3;
    for (int k = 0; k < p[P_CHANS]; k++)
      v |= c->ch[k].over << (4 + k) | (c->ch[k].nrx > 0) << (8 + k)
         | (c->ch[k].ntx >= p[P_DEPTH]) << (12 + k);
    return v;
  }
  if (a >= p[A_MARK] && a < p[A_MARK] + mw) return c->mark >> 16 * (a - p[A_MARK]);
  if (a == p[A_POUT]) return c->pout;
  if (a == p[A_POE]) return c->poe;
  if (a == p[A_PIN]) return c->s2;
  if (a >= p[A_CTR] && a < p[A_CTR] + p[P_CTRS]) return c->ctr[a - p[A_CTR]];
  if (a >= p[A_CHAN] && a < p[A_CHAN] + 2 * p[P_CHANS]) {
    const Chan *h = &c->ch[(a - p[A_CHAN]) / 2];
    if ((a - p[A_CHAN]) & 1) return h->nrx ? h->rx[0] : 0;
    return h->cfg | (!h->ntx) << 8 | (h->ntx >= p[P_DEPTH]) << 9 | (!h->nrx) << 10
         | (h->nrx >= p[P_DEPTH]) << 11 | h->over << 12;
  }
  if (a == p[A_RSEL]) return c->rowsel;
  if (a >= p[A_FIRED] && a < p[A_FIRED] + fw) return c->fired >> 16 * (a - p[A_FIRED]);
  if (p[A_FINFO] >= 0 && a == p[A_FINFO]) return c->finfo;
  if (p[A_BPP] >= 0 && a >= p[A_BPP] && a < p[A_BPP] + mw) return c->bp_place >> 16 * (a - p[A_BPP]);
  if (p[A_BPR] >= 0 && a >= p[A_BPR] && a < p[A_BPR] + fw) return c->bp_row >> 16 * (a - p[A_BPR]);
  switch (a) {                       /* sizes and ID (B8); ROW_DATA reads 0 (B1) */
    case 0x79: return p[P_CTRS] * 256 + p[P_CHANS];
    case 0x7A: return p[P_TIMED];
    case 0x7B: return p[P_ROWS];
    case 0x7C: return p[P_PLACES];
    case 0x7D: return p[P_DEPTH];
    case 0x7E: return p[P_WORDS];
    case 0x7F: return 0x5043;
  }
  return 0;
}

static u64 put16(u64 old, int k, u16 v) { return (old & ~(0xFFFFull << 16 * k)) | (u64)v << 16 * k; }
static u64 mask(int n) { return n >= 64 ? ~0ull : (1ull << n) - 1; }

static void step(Core *c, u32 ui, u32 uio) {
  const int *p = c->p;
  const int R = p[P_ROWS], T = p[P_TIMED], K = p[P_CHANS], D = p[P_DEPTH];
  const int mw = (p[P_PLACES] + 15) / 16, fw = (R + 15) / 16;
  /* ---- SPI slave, combinational (spi_host.ml) */
  int active = c->cs2, rise = active && c->sck2 && !c->sck3, fall = active && !c->sck2 && c->sck3;
  u16 rxn = c->rx << 1 | c->mosi2;
  int cmd_done = rise && !c->data_phase && c->bitcnt == 7;
  int word_done = rise && c->data_phase && c->bitcnt == 15;
  int wr = word_done && !c->rw, rd_done = word_done && c->rw, a = c->addr;
  int no_inc = a == p[A_RDATA] || (a >= p[A_CHAN] && a < p[A_CHAN] + 2 * K && ((a - p[A_CHAN]) & 1));
  int rd_load = c->load_pending;
  u16 rd = 0; int rdv = 0;
  if (rd_load) {
    rd = reg_read(c, a);
    if (a >= p[A_CHAN] && a < p[A_CHAN] + 2 * K && ((a - p[A_CHAN]) & 1)) rdv = c->ch[(a - p[A_CHAN]) / 2].nrx > 0;
  }
  /* ---- engine: enabled, ready, conflict */
  int eng = c->run || c->step_pending;
  u64 en = 0, rdy = 0, fire = 0, cons = 0, prod = 0, ovf = 0;
  if (eng) {
    u64 seen = 0;
    for (int i = 0; i < R; i++) {
      const Row *r = &c->row[i];
      int e = is_enabled(c, r);
      if (e) en |= 1ull << i;
      if (i < T) {
        if (e && c->age[i] == r->delay) { rdy |= 1ull << i; c->age[i] = 0; }
        else if (e && c->age[i] < r->delay) c->age[i]++;
        else c->age[i] = 0;
      } else if (e) rdy |= 1ull << i;
      if (rdy >> i & 1) {
        if (!(r->in & seen)) { fire |= 1ull << i; cons |= r->in; }
        seen |= r->in;
      }
    }
  }
  /* ---- step */
  u64 keep = c->mark & ~cons;
  u32 seenpin = 0, clash = 0; u8 code[16] = {0}, how[16][2];
  int faults = 0, ca[MAXC] = {0}, da[MAXK] = {0};
  for (u64 f = fire; f; f &= f - 1) {
    const Row *r = &c->row[__builtin_ctzll(f)];
    if (!p[P_LEAN] && (prod & r->out)) faults |= 1;
    ovf |= r->out & (p[P_LEAN] ? keep : keep | prod);
    prod |= r->out;
    for (int i = 0; i < r->npa; i++) {
      int pin = r->pap[i], m = r->pam[i], b = endbit(c, r->chan);
      if (seenpin >> pin & 1) { faults |= 2; clash |= 1u << pin; }
      else { how[pin][0] = m; how[pin][1] = b; }
      seenpin |= 1u << pin;
      code[pin] |= m == 1 ? 1 : m == 2 ? 2 : m == 3 ? 3 : m == 4 ? (b ? 1 : 2) : m == 5 ? 5
                 : m == 6 ? (b ? 6 : 2) : 0;
    }
    if (r->cam && r->cac < p[P_CTRS] && (r->cam < 3 || p[P_INC]) && !ca[r->cac]) ca[r->cac] = r->cam;
    if (r->da && r->chan < K && !da[r->chan]) da[r->chan] = r->da;
  }
  if (prod & keep) faults |= 1;
  u64 mark = (keep | prod) & mask(p[P_PLACES]);
  /* ---- pins: the host value, then the rows' actions */
  if (wr && a == p[A_POUT]) c->pout = rxn;
  if (wr && a == p[A_POE]) c->poe = rxn;
  for (u32 s = seenpin; s; s &= s - 1) {
    int pin = __builtin_ctz(s); u32 b = 1u << pin;
    int e;
    if (p[P_LEAN]) e = code[pin];
    else {                              /* full rule: the lowest row's action */
      int m = how[pin][0], bit = how[pin][1];
      e = m == 1 ? 1 : m == 2 ? 2 : m == 3 ? 3 : m == 4 ? (bit ? 1 : 2) : m == 5 ? 5
        : m == 6 ? (bit ? 6 : 2) : 0;
    }
    if (e == 1) { c->pout |= b; c->poe |= b; }
    else if (e == 2) { c->pout &= ~b; c->poe |= b; }
    else if (e == 3) { c->pout ^= b; c->poe |= b; }
    else if (e == 5) c->poe &= ~b;
    else if (e >= 6) { c->pout &= ~b; c->poe &= ~b; }
  }
  /* ---- counters */
  for (int k = 0; k < p[P_CTRS]; k++)
    if (ca[k]) c->ctr[k] = ca[k] == 1 ? c->reload[k] : ca[k] == 2 ? c->ctr[k] - 1 : c->ctr[k] + 1;
  /* ---- channels: LOAD and SHIFT, then PUSH (a bridged push sees the pop) */
  int bridged = 0, over = 0;
  for (int k = 0; k < K; k++) {
    Chan *h = &c->ch[k];
    if (da[k] == 1 && h->ntx) {
      h->sr = h->tx[0]; memmove(h->tx, h->tx + 1, --h->ntx);
    } else if (da[k] == 2) {
      int in = c->s2 >> (h->cfg & 15) & 1;
      h->sr = h->cfg & 0x10 ? h->sr << 1 | in : h->sr >> 1 | in << 7;
    }
  }
  for (int k = 0; k < K; k++) if (da[k] == 3) {
    Chan *h = &c->ch[k], *o = NULL;
    if (p[P_BRIDGE] && (h->cfg & 0x20) && (k ^ 1) < K) { o = &c->ch[k ^ 1]; bridged |= 1 << (k ^ 1); }
    if (o ? o->ntx < D : h->nrx < D) { if (o) o->tx[o->ntx++] = h->sr; else h->rx[h->nrx++] = h->sr; }
    else { h->over = 1; over |= 1 << k; }
  }
  c->faults |= faults;
  int hit = p[P_BP] && ((prod & c->bp_place) || (fire & c->bp_row));
  if (p[P_FCAP] && !(c->finfo & 0x8000) && (faults || over)) {
    u64 where = faults & 1 ? ovf : faults & 2 ? clash : (u64)over;
    c->finfo = 0x8000 | (over ? 0x4000 : 0) | (faults & 2 ? 0x2000 : 0) | (faults & 1 ? 0x1000 : 0)
             | (where ? __builtin_ctzll(where) : 0);
  }
  if (c->halt && c->faults) c->run = 0;
  if (hit) { c->bp_flag = 1; c->run = 0; }
  c->step_pending = 0;
  if (rd_done && a >= p[A_FIRED] && a < p[A_FIRED] + fw)      /* B5: only the bits it returned */
    c->fired &= ~((u64)c->captured << 16 * (a - p[A_FIRED]));
  c->fired |= fire;
  c->mark = mark;
  /* ---- the row-write pipeline (latches, B2): armed at one edge, in at the next */
  if (c->arm) {
    if (c->trow < R && c->tword < p[P_WORDS]) { c->words[c->trow][c->tword] = c->wdata; decode(c, c->trow); }
    c->arm = 0;
  }
  /* ---- host */
  if (wr) {
    if (a == p[A_CTRL]) {
      if (rxn & 8) { c->faults = 0; c->finfo = 0; c->bp_flag = 0; for (int k = 0; k < K; k++) c->ch[k].over = 0; }
      c->halt = rxn >> 2 & 1; c->run = rxn & 1;
      c->step_pending = (rxn & 2) && !(rxn & 1);
    } else if (a >= p[A_MARK] && a < p[A_MARK] + mw) { if (!eng) c->mark = put16(c->mark, a - p[A_MARK], rxn); }
    else if (a >= p[A_TSET] && a < p[A_TSET] + mw) c->mark |= (u64)rxn << 16 * (a - p[A_TSET]);
    else if (a >= p[A_TCLR] && a < p[A_TCLR] + mw) c->mark &= ~((u64)rxn << 16 * (a - p[A_TCLR]));
    else if (a >= p[A_CTR] && a < p[A_CTR] + p[P_CTRS]) c->reload[a - p[A_CTR]] = rxn;
    else if (a >= p[A_CHAN] && a < p[A_CHAN] + 2 * K) {
      int k = (a - p[A_CHAN]) / 2; Chan *h = &c->ch[k];
      if (!((a - p[A_CHAN]) & 1)) h->cfg = rxn & (p[P_BRIDGE] ? 0x3F : 0x1F);
      else if (!(bridged >> k & 1) && h->ntx < D) h->tx[h->ntx++] = rxn;
    } else if (a == p[A_RSEL]) { c->rowsel = rxn & 0xFF; c->wsel = 0; }          /* B7 */
    else if (p[A_BPP] >= 0 && a >= p[A_BPP] && a < p[A_BPP] + mw) c->bp_place = put16(c->bp_place, a - p[A_BPP], rxn);
    else if (p[A_BPR] >= 0 && a >= p[A_BPR] && a < p[A_BPR] + fw) c->bp_row = put16(c->bp_row, a - p[A_BPR], rxn);
    c->mark &= mask(p[P_PLACES]); c->bp_place &= mask(p[P_PLACES]); c->bp_row &= mask(R);
  }
  if ((wr || rd_done) && a == p[A_RDATA]) {
    if (wr) { c->wdata = rxn; c->trow = c->rowsel; c->tword = c->wsel; c->arm = 1; }
    if (++c->wsel >= p[P_WORDS]) { c->wsel = 0; c->rowsel = (c->rowsel + 1) & 0xFF; }
  }
  if (rd_done && a >= p[A_CHAN] && a < p[A_CHAN] + 2 * K && ((a - p[A_CHAN]) & 1) && c->captured_valid) {
    Chan *h = &c->ch[(a - p[A_CHAN]) / 2];                     /* B6: pop what was latched */
    if (h->nrx) memmove(h->rx, h->rx + 1, --h->nrx);
  }
  if (rd_load) { c->captured = rd; c->captured_valid = rdv; }
  /* ---- SPI slave registers */
  c->tx = !active ? 0 : rd_load ? rd : fall && c->data_phase && c->bitcnt ? c->tx << 1 : c->tx;
  c->bitcnt = !active ? 0 : !rise ? c->bitcnt : cmd_done ? 0 : (c->bitcnt + 1) & 15;
  c->data_phase = active && (c->data_phase || cmd_done);
  if (rise) c->rx = rxn;
  if (cmd_done) { c->rw = rxn >> 7 & 1; c->addr = rxn & 0x7F; }
  else if (word_done && !no_inc) c->addr = (a + 1) & 0x7F;
  c->load_pending = (cmd_done && (rxn >> 7 & 1)) || rd_done;
  c->sck3 = c->sck2; c->sck2 = c->sck1; c->sck1 = ui >> 5 & 1;
  c->cs2 = c->cs1; c->cs1 = !(ui >> 4 & 1);
  c->mosi2 = c->mosi1; c->mosi1 = ui >> 6 & 1;
  /* ---- pin synchroniser */
  c->s3 = c->s2; c->s2 = c->s1; c->s1 = ui << 8 | uio;
  c->enabled = en; c->ready = rdy; c->fire = fire;
  c->stepped++;
}

/* what is on the output pads: bits 0-7 uio_out, 8-14 uo_out[6:0], 16-23 uio_oe, 24 MISO */
static u32 outword(const Core *c) {
  return (c->pout & 0x7FFF) | (c->poe & 0xFF) << 16 | (u32)(c->tx >> 15) << 24;
}

/* start_high: ui_in[7] was high through reset (SPEC.md 1.5, item 6). Only a
 * preset with that option looks at it. */
Core *core_new(const int *param, const int *width, const u16 *rows, int start_high) {
  Core *c = calloc(1, sizeof *c);
  memcpy(c->p, param, sizeof c->p); memcpy(c->w, width, sizeof c->w);
  for (int i = 0; i < c->p[P_ROWS]; i++) {      /* what the row latches power up with (B4) */
    for (int k = 0; k < c->p[P_WORDS]; k++) c->words[i][k] = rows[i * c->p[P_WORDS] + k];
    decode(c, i);
  }
  c->pout = start_high && c->p[P_START] ? 0x7F00 : 0;
  c->last_pads = -1;
  return c;
}
void core_free(Core *c) { free(c); }

/* Up to n clocks with constant input pads; stops after the first clock on
 * which an output pad changed. Returns the clocks run. */
int64_t core_run(Core *c, u32 ui, u32 uio, int64_t n, int skip, u32 *out) {
  u32 was = outword(c);
  int pads = ui << 8 | uio;
  int64_t i = 0;
  if (pads != c->last_pads) { c->settled = 0; c->last_pads = pads; }
  while (i < n) {
    step(c, ui, uio); i++;
    if (c->settled <= SETTLE) c->settled++;
    if (outword(c) != was) break;
    if (!skip || c->settled <= SETTLE || c->ready || c->step_pending || i >= n) continue;
    int64_t k = n - i;
    if (c->run) {
      u64 m = c->enabled & mask(c->p[P_TIMED]);
      for (u64 e = m; e; e &= e - 1) {
        int r = __builtin_ctzll(e); int64_t left = (int64_t)c->row[r].delay - c->age[r];
        if (left < k) k = left;
      }
      if (k <= 0) continue;
      for (u64 e = m; e; e &= e - 1) c->age[__builtin_ctzll(e)] += (u32)k;
    }
    i += k; c->skipped += k;
  }
  *out = outword(c);
  return i;
}

/* state for the comparison with model.py: petribench.py FastCore.state() */
int core_state(const Core *c, u64 *o) {
  int n = 0;
  o[n++] = c->mark; o[n++] = c->fired; o[n++] = c->pout; o[n++] = c->poe; o[n++] = c->faults;
  o[n++] = c->run; o[n++] = c->finfo; o[n++] = c->bp_flag; o[n++] = c->enabled; o[n++] = c->ready;
  for (int i = 0; i < c->p[P_TIMED]; i++) o[n++] = c->age[i];
  for (int i = 0; i < c->p[P_CTRS]; i++) o[n++] = c->ctr[i];
  for (int i = 0; i < c->p[P_CHANS]; i++) {
    const Chan *h = &c->ch[i];
    o[n++] = h->sr; o[n++] = h->over; o[n++] = h->ntx; o[n++] = h->nrx;
    u64 v = 0, w = 0;
    for (int k = 0; k < h->ntx; k++) v = v << 8 | h->tx[k];
    for (int k = 0; k < h->nrx; k++) w = w << 8 | h->rx[k];
    o[n++] = v; o[n++] = w;
  }
  return n;
}
void core_counts(const Core *c, u64 *o) { o[0] = c->stepped; o[1] = c->skipped; }
