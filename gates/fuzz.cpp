// Differential fuzz: the layout netlist (Verilated tt_um_petrichip, real SPI pads) against ref.h.
// Every pad is compared on every clock, MISO included. usage: fuzz SEED0 NSEEDS [CLOCKS] [mode] [stop after this many bad seeds]
#include "Vtt_um_petrichip.h"
#include "verilated.h"
#include "ref.h"
#include <cstdio>
#include <cstdlib>
#include <random>
#include <vector>
struct Tb {
  Vtt_um_petrichip dut; Ref ref; u64 t = 0, trst = 0; u8 ui = 0x10, uio = 0; bool rst = 0; bool bad = false; std::string why;
  std::deque<u8> trace;
  void edge() {
    dut.ui_in = ui; dut.uio_in = uio; dut.rst_n = rst; dut.ena = 1; dut.clk = 0; dut.eval();
    if (!rst) { if (trst != t) ref.nland_reset = ref.lands.size(); trst = t + 1; ref.clear(); }                 // reset asserts at once, without a clock
    if (!bad && t) cmp("before edge");
    dut.clk = 1; dut.eval(); ref.edge(ui, uio, rst); t++;
    cmp("after edge");
  }
  void cmp(const char *w) {
    u8 uo = ref.uo(ui);
    if (dut.uo_out != uo || dut.uio_out != (ref.po & 255) || dut.uio_oe != (ref.poe & 255)) {
      if (!bad) { char b[300]; snprintf(b, 300, "[lands %zu, last reset %llu] t=%llu %s: uo %02x/%02x uio_out %02x/%02x oe %02x/%02x (rtl/ref)", ref.nland_reset, (unsigned long long)trst, (unsigned long long)t, w,
        dut.uo_out, uo, dut.uio_out, ref.po & 255, dut.uio_oe, ref.poe & 255); why = b; }
      bad = true; }
  }
};
typedef std::mt19937 Rng;
struct Fuzz {
  Tb tb; Rng g; int style; std::vector<int> pl; std::vector<int> pins; bool wild; int live = 50; bool io = false; int nch = 4;
  int rnd(int n) { return g() % n; } bool pr(int pc) { return rnd(100) < pc; }
  int pins_hold = 1;
  void wiggle() { // protocol pins 0-11, 15
    if (rnd(pins_hold) == 0) tb.uio ^= 1 << rnd(8);
    if (rnd(pins_hold) == 0) { int b[5] = {0, 1, 2, 3, 7}; tb.ui ^= 1 << b[rnd(5)]; } }
  void clk(int n) { while (n-- > 0 && !tb.bad) { wiggle(); tb.edge(); } }
  void bit(int p, int v) { tb.ui = (tb.ui & ~(1 << p)) | v << p; }
  int half() { return 4 + (pr(20) ? rnd(4) : 0); }
  // nbits < full aborts the frame
  std::vector<u16> xfer(int cmd, const std::vector<u16> &ws, bool rd, int cut = -1) {
    std::vector<int> b; for (int i = 7; i >= 0; i--) b.push_back(cmd >> i & 1);
    for (u16 w : ws) for (int i = 15; i >= 0; i--) b.push_back(w >> i & 1);
    std::vector<u16> rx; u32 sh = 0; int n = 0;
    bit(4, 0); clk(half());
    for (int x : b) { if (cut == n) break; bit(6, x); bit(5, 0); clk(half());
      sh = sh << 1 | (tb.dut.uo_out >> 7); bit(5, 1); clk(half()); n++; if (n > 8 && (n - 8) % 16 == 0) rx.push_back(sh); }
    if (pr(80)) { bit(5, 0); clk(half()); }
    bit(4, 1); if (pr(70)) clk(half()); bit(5, 0); clk(2 + rnd(6)); return rx;
  }
  void wr(int a, const std::vector<u16> &w) { xfer(a, w, false); }
  int plc() { return pl[rnd(pl.size())]; }
  u32 set(int mx) { u32 m = 0; int n = rnd(mx + 1); while (n--) m |= 1u << plc(); return m; }
  void rowbits(u16 *w, bool timed) {
    memset(w, 0, 18); auto put = [&](int o, int n, u32 v) { for (int i = 0; i < n; i++) if (v >> i & 1) w[(o + i) >> 4] |= 1 << ((o + i) & 15); };
    if (wild && pr(10)) { for (int i = 4; i < 8; i++) w[i] = g(); }
    else {
      for (int s = 0; s < 2; s++) if (pr(25)) { put(64 + 7 * s, 5, plc()); put(69 + 7 * s, 1, 1); put(70 + 7 * s, 1, rnd(2)); }
      for (int s = 0; s < 2; s++) if (pr(20)) { put(78 + 7 * s, 4, rnd(16)); put(82 + 7 * s, 3, wild ? rnd(8) : 1 + rnd(4)); }
      if (pr(25)) { put(92, 3, rnd(3)); put(95, 2, 1 + rnd(wild ? 3 : 2)); }
      if (pr(25)) put(97, 2, 1 + rnd(3));
      for (int s = 0; s < 2; s++) if (pr(45)) { put(99 + 7 * s, 4, pins[rnd(pins.size())]); put(103 + 7 * s, 3, 1 + rnd(wild ? 7 : 6)); }
      if (pr(40)) { put(113, 3, rnd(3)); put(116, 2, 1 + rnd(3)); }
      put(118, 2, rnd(nch)); if (pr(io ? 85 : 50)) put(120, 2, io ? (pr(45) ? 1 : pr(80) ? 3 : 2) : 1 + rnd(3));
    }
    u32 in = 1u << plc() | (pr(25) ? 1u << plc() : 0); put(0, 32, in); put(32, 32, (pr(live) ? in : set(2)) | (pr(40) ? 1u << plc() : 0));
    if (timed) { int d = io && pr(30) ? 60 + rnd(300) : pr(40) ? 0 : pr(80) ? rnd(6) : rnd(300); w[8] = d; } else w[8] = g();
  }
  void loadrow(int r) { u16 w[9]; rowbits(w, r < T); wr(0x20, {(u16)r}); wr(0x21, std::vector<u16>(w, w + 9)); }
  // mode 1: one echo net per channel (load, wait, push), a host that keeps up: pushes meet pops
  std::string echo(u32 seed, int clocks) {
    g.seed(seed); wild = false; pins_hold = 50; tb.rst = 0; for (int i = 0; i < 3; i++) tb.edge(); tb.rst = 1; for (int i = 0; i < 6; i++) tb.edge();
    wr(0x20, {0}); wr(0x21, std::vector<u16>(R * RW, 0));
    for (int k = 0; k < K; k++) { u16 w[9] = {}; auto put = [&](int o, int n, u32 v) { for (int i = 0; i < n; i++) if (v >> i & 1) w[(o + i) >> 4] |= 1 << ((o + i) & 15); };
      put(0, 32, 1u << 2 * k); put(32, 32, 2u << 2 * k); put(118, 2, k); put(120, 2, 1); wr(0x20, {(u16)(24 + k)}); wr(0x21, std::vector<u16>(w, w + 9));
      memset(w, 0, 18); put(0, 32, 2u << 2 * k); put(32, 32, 1u << 2 * k); put(118, 2, k); put(120, 2, 3); w[8] = 100 + rnd(400); wr(0x20, {(u16)k}); wr(0x21, std::vector<u16>(w, w + 9)); }
    if (pr(30)) wr(0x14 + 2 * rnd(4), {0x20});
    wr(3, {0x55}); wr(1, {1}); u64 end = tb.t + clocks;
    while (tb.t < end && !tb.bad) { int k = rnd(4), n = 1 + rnd(4); std::vector<u16> v; for (int i = 0; i < n; i++) v.push_back(g()); wr(0x15 + 2 * k, v); clk(rnd(40)); xfer(0x95 + 2 * k, std::vector<u16>(n, 0), true); }
    return tb.bad ? tb.why : "";
  }
  std::string run(u32 seed, int clocks) {
    g.seed(seed); wild = pr(50); pins_hold = 1 + rnd(3) * rnd(20);
    if (pr(50)) tb.ui |= 0x80;
    tb.rst = 0; for (int i = 0; i < 3; i++) tb.edge(); tb.rst = 1; for (int i = 0; i < 6; i++) tb.edge();
    live = 30 + rnd(60); io = pr(50); nch = 1 + rnd(4); int np = 3 + rnd(pr(50) ? 5 : 14); for (int i = 0; i < np; i++) pl.push_back(rnd(32));
    int nn = 1 + rnd(6); for (int i = 0; i < nn; i++) pins.push_back(rnd(16));
    wr(0x01, {0}); wr(0x20, {0}); wr(0x21, std::vector<u16>(R * RW, 0));
    int nr = 4 + rnd(22); for (int i = 0; i < nr && !tb.bad; i++) loadrow(rnd(R));
    if (pr(10)) for (int r = 0; r < R; r++) loadrow(r);
    for (int k = 0; k < K; k++) wr(0x14 + 2 * k, {(u16)(g() & (pr(50) ? 0x1F : 0x3F))});
    for (int k = 0; k < 3; k++) wr(0x0C + k, {(u16)(pr(50) ? rnd(4) : g())});
    wr(0x03, {(u16)set(6), (u16)(set(6) >> 16)}); u64 end = tb.t + clocks;
    wr(0x01, {(u16)(1 | (pr(20) ? 4 : 0))});
    while (tb.t < end && !tb.bad) {
      int q = rnd(100); if (pr(8)) { wr(1, {9}); continue; }
      if (q < 12) clk(rnd(200));
      else if (q < 32) { std::vector<u16> v; int n = 1 + rnd(6); while (n--) v.push_back(g()); wr(0x15 + 2 * rnd(nch), v); }
      else if (q < 46) xfer(0x80 | (0x15 + 2 * rnd(nch)), std::vector<u16>(1 + rnd(5), 0), true);
      else if (q < 58) { u32 m = set(5); wr(0x05, {(u16)m, (u16)(m >> 16)}); }
      else if (q < 62) { u32 m = set(3); wr(0x07, {(u16)m, (u16)(m >> 16)}); }
      else if (q < 70) xfer(0x80 | rnd(128), std::vector<u16>(1 + rnd(12), 0), true);
      else if (q < 76) xfer(0x80 | 0x22, {0, 0, 0}, true);
      else if (q < 80) wr(0x01, {(u16)(9 | (pr(20) ? 4 : 0))});
      else if (q < 83) { wr(0x01, {0}); for (int i = rnd(6); i > 0; i--) { wr(1, {2}); if (pr(50)) xfer(0x82, std::vector<u16>(8, 0), true); } wr(1, {1}); }
      else if (q < 86) wr(0x09 + rnd(2), {(u16)g()});
      else if (q < 88) wr(0x0C + rnd(4), {(u16)(pr(50) ? rnd(4) : g())});
      else if (q < 90) wr(0x14 + 2 * rnd(4), {(u16)g()});
      else if (q < 92) wr(0x26 + rnd(5), {(u16)(pr(60) ? 0 : 1 << rnd(16))});
      else if (q < 94) loadrow(rnd(R));                        // live row write
      else if (q < 97) { int n = rnd(4), rd = rnd(2); xfer(rd << 7 | rnd(128), std::vector<u16>(n + 1, g()), rd, rnd(8 + 16 * (n + 1))); }
      else if (q < 98 && wild) xfer(rnd(128), {(u16)g(), (u16)g()}, false);
      else if (q == 99 && pr(10)) { tb.rst = 0; clk(1 + rnd(4)); if (pr(50)) tb.ui ^= 0x80; int k = tb.ui & 0x80; tb.rst = 1;
        for (int i = 0; i < 6 && !tb.bad; i++) { tb.uio = g(); tb.ui = (tb.ui & 0x7F) | k; tb.edge(); } wr(1, {1}); }
      else wr(0x01, {1});
    }
    return tb.bad ? tb.why : "";
  }
};
int main(int c, char **v) {
  Verilated::randReset(2); u32 s0 = atoi(v[1]); int n = atoi(v[2]), ck = c > 3 ? atoi(v[3]) : 20000, md = c > 4 ? atoi(v[4]) : 0, stop = c > 5 ? atoi(v[5]) : 10; int bad = 0; u64 tot = 0; std::map<std::string, u64> cov;
  for (int i = 0; i < n; i++) { Verilated::randSeed(s0 + i + 1); auto *f = new Fuzz; std::string w = md ? f->echo(s0 + i, ck) : f->run(s0 + i, ck); tot += f->tb.t;
    for (auto &x : f->tb.ref.cov) cov[x.first] += x.second;
    if (!w.empty()) { bad++; printf("seed %u MISMATCH %s\n", s0 + i, w.c_str()); if (bad >= stop) break; } delete f; }
  printf("%d seeds, %d mismatching, %llu clocks compared\n", n, bad, (unsigned long long)tot);
  for (auto &x : cov) printf("  %-28s %llu\n", x.first.c_str(), (unsigned long long)x.second);
  return bad != 0;
}
