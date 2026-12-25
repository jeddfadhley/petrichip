// The generated chip (src/tt_um_petrichip.v + ci/configs/<preset>/petrichip_core.v)
// compiled by Verilator, driven at its pads. Same calls as petricore.c's core_run.
#include "Vtt_um_petrichip.h"
#include "verilated.h"
#include <cstdint>

struct Rtl { VerilatedContext ctx; Vtt_um_petrichip *t; };

static inline uint32_t outword(Vtt_um_petrichip *t) {
  return t->uio_out | (uint32_t)(t->uo_out & 0x7F) << 8 | (uint32_t)t->uio_oe << 16
       | (uint32_t)(t->uo_out >> 7) << 24;
}
static inline void tick(Vtt_um_petrichip *t) { t->clk = 1; t->eval(); t->clk = 0; t->eval(); }

extern "C" {
// Reset as on the board: ten clocks with rst_n low, then released. ui is on
// ui_in throughout; the caller keeps ui[7] there for the clocks after release
// that the start-high option needs. Returns the output pads.
uint32_t rtl_reset(Rtl *r, uint32_t ui) {
  Vtt_um_petrichip *t = r->t;
  t->ui_in = ui; t->uio_in = 0xFF;
  t->rst_n = 0; t->eval();
  for (int i = 0; i < 10; i++) tick(t);
  t->rst_n = 1; t->eval();
  return outword(t);
}
// Latches and flops power up random (Verilator --x-initial unique, randReset 2,
// this seed). The caller resets it.
Rtl *rtl_new(int seed) {
  Rtl *r = new Rtl;
  r->ctx.randReset(2); r->ctx.randSeed(seed);
  r->t = new Vtt_um_petrichip(&r->ctx);
  Vtt_um_petrichip *t = r->t;
  t->ena = 1; t->ui_in = 0x10; t->uio_in = 0xFF; t->clk = 0; t->rst_n = 1; t->eval();
  return r;
}
void rtl_free(Rtl *r) { delete r->t; delete r; }
uint32_t rtl_out(Rtl *r) { return outword(r->t); }

// up to n clocks, stopping after the first clock on which an output pad changed
int64_t rtl_run(Rtl *r, uint32_t ui, uint32_t uio, int64_t n, uint32_t *out) {
  Vtt_um_petrichip *t = r->t;
  t->ui_in = ui; t->uio_in = uio;
  uint32_t was = outword(t);
  int64_t i = 0;
  while (i < n) { tick(t); i++; if (outword(t) != was) break; }
  *out = outword(t);
  return i;
}
}
