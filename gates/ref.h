// Reference model of the whole chip, written from drafts/manual.md (sections 2, 3, 5,
// 6, 7, 9.5, 9.6, 14). One call per rising clock edge; pads in, pads out.
#pragma once
#include <cstdint>
#include <cstring>
#include <deque>
#include <map>
#include <string>
typedef uint32_t u32; typedef uint16_t u16; typedef uint8_t u8; typedef uint64_t u64;
static const int P = 32, R = 40, T = 24, NC = 8, K = 4, D = 4, RW = 9;

struct Row {
  u32 in = 0, out = 0; int ti[2] = {}, tv[2] = {}, tp[2] = {}, gp[2] = {}, gm[2] = {};
  int cgc = 0, cgm = 0, dg = 0, ap[2] = {}, am[2] = {}, cac = 0, cam = 0, ch = 0, da = 0; u32 delay = 0;
};
struct Chan { u8 sr = 0; int pin = 0; bool msb = 0, br = 0, orun = 0; std::deque<u8> tx, rx; };

struct Ref {
  // rows survive reset
  u16 w[R][RW]; Row row[R]; u32 seed_unused = 0;
  std::map<std::string, u64> cov;
  Ref() { memset(w, 0, sizeof w); clear(); }
  u32 mark; u32 age[T]; u8 cnt[NC], rel[NC]; Chan c[K]; u16 po, poe, s1, s2, s3;
  bool ovf, clash, run, hof, step_p, brk; u64 fired, bpr; u32 bpp; u16 finfo;
  u8 rowsel; int rowptr; int up;
  // SPI target
  int sck1, sck2, sck3, cs1, cs2, mo1, mo2, nbits; bool rd, cap_v; u8 addr; u32 sh; u16 cap, tx; bool ldp;
  struct Land { int t; int r, w; u16 v; }; std::deque<Land> lands; size_t nland_reset = 0;  // row words in flight when reset came
  int rsync;     // clocks since rst_n rose, capped
  bool in_reset; u64 last_fire;

  void clear() {
    mark = 0; memset(age, 0, sizeof age); memset(cnt, 0, sizeof cnt); memset(rel, 0, sizeof rel);
    for (auto &x : c) x = Chan();
    po = poe = s1 = s2 = s3 = 0; ovf = clash = run = hof = step_p = brk = 0; fired = bpr = 0; bpp = 0; finfo = 0;
    rowsel = 0; rowptr = 0; up = 0; sck1 = sck2 = sck3 = 0; cs1 = cs2 = 0; mo1 = mo2 = 0; nbits = 0;
    rd = cap_v = 0; addr = 0; sh = 0; cap = tx = 0; ldp = 0; lands.clear(); in_reset = true; last_fire = 0; rsync = 0;
  }
  static u32 bits(const u16 *w, int o, int n) {
    u32 v = 0; for (int i = 0; i < n; i++) v |= (u32)((w[(o + i) >> 4] >> ((o + i) & 15)) & 1) << i; return v; }
  void decode(int r) {
    Row &x = row[r]; const u16 *q = w[r];
    x.in = bits(q, 0, 32); x.out = bits(q, 32, 32);
    x.ti[0] = bits(q, 64, 5); x.tv[0] = bits(q, 69, 1); x.tp[0] = bits(q, 70, 1);
    x.ti[1] = bits(q, 71, 5); x.tv[1] = bits(q, 76, 1); x.tp[1] = bits(q, 77, 1);
    x.gp[0] = bits(q, 78, 4); x.gm[0] = bits(q, 82, 3); x.gp[1] = bits(q, 85, 4); x.gm[1] = bits(q, 89, 3);
    x.cgc = bits(q, 92, 3); x.cgm = bits(q, 95, 2); x.dg = bits(q, 97, 2);
    x.ap[0] = bits(q, 99, 4); x.am[0] = bits(q, 103, 3); x.ap[1] = bits(q, 106, 4); x.am[1] = bits(q, 110, 3);
    x.cac = bits(q, 113, 3); x.cam = bits(q, 116, 2); x.ch = bits(q, 118, 2); x.da = bits(q, 120, 2);
    x.delay = r < T ? q[8] : 0;
  }
  bool endbit(int k) const { return c[k].msb ? c[k].sr >> 7 & 1 : c[k].sr & 1; }
  bool enabled(const Row &r) const {
    if (!r.in || (mark & r.in) != r.in) return false;
    for (int i = 0; i < 2; i++) if (r.tv[i] && (bool)(mark >> r.ti[i] & 1) == (bool)r.tp[i]) return false;
    for (int i = 0; i < 2; i++) { bool l = s2 >> r.gp[i] & 1, p = s3 >> r.gp[i] & 1;
      switch (r.gm[i]) { case 0: break; case 1: if (!l) return false; break; case 2: if (l) return false; break;
        case 3: if (!(l && !p)) return false; break; case 4: if (!(!l && p)) return false; break; default: return false; } }
    if (r.cgm == 1 && cnt[r.cgc]) return false;
    if (r.cgm == 2 && !cnt[r.cgc]) return false;
    if (r.cgm == 3) return false;
    if (r.dg == 1 && !endbit(r.ch)) return false;
    if (r.dg == 2 && endbit(r.ch)) return false;
    if (r.dg == 3 && !c[r.ch].tx.empty()) return false;
    if (r.da == 1 && c[r.ch].tx.empty()) return false;
    return true;
  }
  static bool stream(int a) { return a == 0x21 || (a >= 0x15 && a <= 0x1B && (a & 1)); }
  u16 read(int a) const {
    if (a == 1) return run | hof << 2;
    if (a == 2) { u16 v = ovf | clash << 1 | run << 2 | brk << 3;
      for (int k = 0; k < K; k++) v |= c[k].orun << (4 + k) | !c[k].rx.empty() << (8 + k) | (c[k].tx.size() == D) << (12 + k);
      return v; }
    if (a == 3) return mark; if (a == 4) return mark >> 16;
    if (a == 9) return po; if (a == 10) return poe; if (a == 11) return s2;
    if (a >= 0xC && a <= 0x13) return cnt[a - 0xC];
    if (a >= 0x14 && a <= 0x1B) { const Chan &x = c[(a - 0x14) / 2];
      if (a & 1) return x.rx.empty() ? 0 : x.rx.front();
      return x.pin | x.msb << 4 | x.br << 5 | x.tx.empty() << 8 | (x.tx.size() == D) << 9 | x.rx.empty() << 10
        | (x.rx.size() == D) << 11 | x.orun << 12; }
    if (a == 0x20) return rowsel;
    if (a >= 0x22 && a <= 0x24) return fired >> (16 * (a - 0x22));
    if (a == 0x25) return finfo;
    if (a == 0x26) return bpp; if (a == 0x27) return bpp >> 16;
    if (a >= 0x28 && a <= 0x2A) return bpr >> (16 * (a - 0x28));
    switch (a) { case 0x79: return NC * 256 + K; case 0x7A: return T; case 0x7B: return R; case 0x7C: return P;
      case 0x7D: return D; case 0x7E: return RW; case 0x7F: return 0x5043; }
    return 0;
  }
  void adv_ptr() { if (++rowptr == RW) { rowptr = 0; rowsel++; } }

  // one rising edge with pads ui, uio and reset pin rst_n
  void edge(u8 ui, u8 uio, bool rst_n) {
    if (!rst_n) { clear(); return; }
    if (rsync < 2) { rsync++; if (rsync < 2) return; in_reset = false; return; }
    u16 pins = ui << 8 | uio;
    // ---- decoded host access for this edge (from synchronised wires)
    bool act = cs2, rise = act && sck2 && !sck3, fall = act && !sck2 && sck3;
    bool wr = 0, rdone = 0, load = ldp; int a = addr; u16 v = 0;
    int nb = nbits; bool nldp = false; u8 naddr = addr; bool nrd = rd; u32 nsh = sh;
    if (!act) nb = 0;
    else if (rise) {
      nsh = sh << 1 | mo2; nb = nbits + 1;
      if (nb == 8) { nrd = nsh >> 7 & 1; naddr = nsh & 127; nldp = nrd; }
      else if (nb == 24) { nb = 8; v = nsh; if (rd) { rdone = 1; nldp = 1; } else wr = 1;
        if (!stream(addr)) naddr = (addr + 1) & 127; }
    }
    u16 ntx = tx;
    if (!act) ntx = 0; else if (load) ntx = read(addr); else if (fall && nbits > 8) ntx = tx << 1;
    u16 ncap = cap; bool ncv = cap_v;
    if (load) { ncap = read(addr); ncv = stream(addr) && addr != 0x21 && !c[(addr - 0x14) / 2].rx.empty(); }
    auto W = [&](int ad) { return wr && a == ad; };
    // ---- engine
    bool eng = run || step_p; u64 rdy = 0, fire = 0;
    if (eng) {
      for (int i = 0; i < R; i++) { bool en = enabled(row[i]);
        if (i < T) { if (en && age[i] == row[i].delay) { rdy |= 1ull << i; age[i] = 0; if (row[i].delay == 65535) cov["fire_after_65535"]++; }
          else if (en && age[i] < row[i].delay) age[i]++; else age[i] = 0; }
        else if (en) rdy |= 1ull << i; }
      for (int i = 0; i < R; i++) if (rdy >> i & 1) { bool bl = false;
        for (int j = 0; j < i; j++) if ((rdy >> j & 1) && (row[j].in & row[i].in)) bl = true;
        if (!bl) fire |= 1ull << i; else cov["blocked"]++; }
    }
    last_fire = fire;
    u32 cons = 0, prod = 0; int code[16] = {}, nact[16] = {}; int cact[NC] = {}, kact[K] = {}, nk[K] = {}, nca[NC] = {};
    bool eb[K]; for (int k = 0; k < K; k++) eb[k] = endbit(k);
    for (int i = 0; i < R; i++) if (fire >> i & 1) { const Row &r = row[i]; cons |= r.in; prod |= r.out; cov["fire"]++;
      if (r.delay) cov["fire_delayed"]++;
      for (int s = 0; s < 2; s++) if (r.am[s]) { nact[r.ap[s]]++; bool b = eb[r.ch]; int cd = 0;
        switch (r.am[s]) { case 1: cd = 1; break; case 2: cd = 2; break; case 3: cd = 3; break; case 4: cd = b ? 1 : 2; break;
          case 5: cd = 5; break; case 6: cd = b ? 6 : 2; break; } code[r.ap[s]] |= cd; }
      if (r.cam) { if (!cact[r.cac]) cact[r.cac] = r.cam; nca[r.cac]++; }
      if (r.da) { if (!kact[r.ch]) kact[r.ch] = r.da; nk[r.ch]++; } }
    u32 keep = mark & ~cons, ovp = keep & prod; bool ev_o = ovp != 0, ev_c = false; int cp = -1;
    if (eng) mark = keep | prod;
    // pins: host value first, then rows
    u16 o = up == 0 ? (ui >> 7 & 1 ? 0x7F00 : 0) : W(9) ? v : po, e = W(10) ? v : poe;
    if ((W(9) || W(10)) && fire) cov["host_pin_write_with_fire"]++;
    for (int p = 0; p < 16; p++) { if (nact[p] > 1) { ev_c = true; if (cp < 0) cp = p; }
      u16 b = 1 << p; switch (code[p]) { case 1: o |= b; e |= b; break; case 2: o &= ~b; e |= b; break; case 3: o ^= b; e |= b; break;
        case 5: e &= ~b; break; case 6: case 7: o &= ~b; e &= ~b; break; } }
    po = o; poe = e; if (up < 2) up++;
    // counters
    for (int i = 0; i < NC; i++) { if (cact[i] == 1) { cnt[i] = rel[i]; if (W(0xC + i)) cov["reload_with_host_write"]++; }
      else if (cact[i] == 2) { if (!cnt[i]) cov["dec_wrap"]++; cnt[i]--; } else if (cact[i] == 3) { if (cnt[i] == 255) cov["inc_wrap"]++; cnt[i]++; }
      if (nca[i] > 1) cov["counter_tie"]++; }
    for (int i = 0; i < NC; i++) if (W(0xC + i)) rel[i] = v;
    // channels: loads and shifts, then pushes, then the host
    u8 osr[K]; int nrx0[K]; bool bridged[K] = {}; int drop = -1;
    for (int k = 0; k < K; k++) { osr[k] = c[k].sr; nrx0[k] = c[k].rx.size(); if (nk[k] > 1) cov["channel_tie"]++; }
    bool wasfull[K]; for (int k = 0; k < K; k++) wasfull[k] = c[k].tx.size() == D;
    for (int k = 0; k < K; k++) {
      if (kact[k] == 1 && !c[k].tx.empty()) { c[k].sr = c[k].tx.front(); c[k].tx.pop_front(); cov["load"]++; }
      if (kact[k] == 2) { bool b = s2 >> c[k].pin & 1; c[k].sr = c[k].msb ? (osr[k] << 1 | b) : (osr[k] >> 1 | b << 7); cov["shift"]++; } }
    for (int k = 0; k < K; k++) if (kact[k] == 3) {
      bool pop = rdone && a == 0x15 + 2 * k && cap_v;
      if (c[k].br) { bridged[k ^ 1] = 1; cov["bridge_push"]++; if (kact[k ^ 1] == 1 && wasfull[k ^ 1]) cov["bridge_push_full_with_load"]++;
        if (W(0x15 + 2 * (k ^ 1))) cov["bridge_push_with_host_push"]++;
        if (c[k ^ 1].tx.size() < D) c[k ^ 1].tx.push_back(osr[k]); else { c[k].orun = 1; if (drop < 0) drop = k; cov["bridge_drop"]++; } }
      else { if (pop) cov[c[k].rx.size() == D ? "push_full_with_host_pop" : "push_with_host_pop"]++;
        if (c[k].rx.size() < D) c[k].rx.push_back(osr[k]); else { c[k].orun = 1; if (drop < 0) drop = k; cov["rx_drop"]++; } } }
    for (int k = 0; k < K; k++) {
      if (W(0x14 + 2 * k)) { c[k].pin = v & 15; c[k].msb = v >> 4 & 1; c[k].br = v >> 5 & 1; }
      if (W(0x15 + 2 * k)) { if (wasfull[k] && kact[k] == 1) cov["host_push_full_with_load"]++;
        if (!bridged[k]) { if (c[k].tx.size() < D) c[k].tx.push_back(v); else cov["host_push_full"]++; } }
      if (rdone && a == 0x15 + 2 * k && cap_v && nrx0[k]) { c[k].rx.pop_front(); cov["host_pop"]++; }
      if (rdone && a == 0x15 + 2 * k && !cap_v) cov["host_read_empty"]++; }
    // faults, FAULT_INFO, breakpoint, CTRL
    if (ev_o) { ovf = 1; cov["overflow"]++; } if (ev_c) { clash = 1; cov["pinclash"]++; }
    if ((ev_o || ev_c || drop >= 0) && !(finfo & 0x8000)) { int wh = ev_o ? __builtin_ctz(ovp) : ev_c ? cp : drop;
      finfo = 0x8000 | (drop >= 0) << 14 | ev_c << 13 | ev_o << 12 | wh; }
    if (hof && (ovf || clash)) { if (run) cov["halt"]++; run = 0; }
    if ((prod & bpp) || (fire & bpr)) { brk = 1; run = 0; cov["break"]++; }
    step_p = 0;
    if (W(1)) { if (v & 8) { if (ev_o || ev_c) cov["clr_with_fault"]++; ovf = clash = brk = 0; finfo = 0; for (auto &x : c) x.orun = 0; }
      run = v & 1; hof = v >> 2 & 1; step_p = (v & 2) && !run; if (step_p) cov["step"]++; }
    // marking writes
    if (W(3) && !eng) mark = (mark & 0xFFFF0000u) | v; if (W(4) && !eng) mark = (mark & 0xFFFF) | (u32)v << 16;
    if (W(5)) mark |= v; if (W(6)) mark |= (u32)v << 16; if (W(7)) mark &= ~(u32)v; if (W(8)) mark &= ~((u32)v << 16);
    if (W(0x26)) bpp = (bpp & 0xFFFF0000u) | v; if (W(0x27)) bpp = (bpp & 0xFFFF) | (u32)v << 16;
    for (int i = 0; i < 3; i++) if (W(0x28 + i)) bpr = ((bpr & ~(0xFFFFull << 16 * i)) | (u64)v << 16 * i) & 0xFFFFFFFFFFull;
    // FIRED
    if (rdone && a >= 0x22 && a <= 0x24) { u64 m = (u64)cap << 16 * (a - 0x22); if (fire & m) cov["fired_clear_with_fire"]++; fired &= ~m; }
    fired |= fire;
    // rows: a word is in the row one clock after its write edge (manual 9.7)
    for (auto &l : lands) l.t--;
    while (!lands.empty() && lands.front().t == 0) { Land l = lands.front(); lands.pop_front(); if (l.r < R) { w[l.r][l.w] = l.v; decode(l.r); if (run) cov["live_row_write"]++; } }
    if (W(0x21)) lands.push_back({1, rowsel, rowptr, v});
    if ((wr || rdone) && a == 0x21) adv_ptr();
    if (W(0x20)) { rowsel = v; rowptr = 0; }
    // SPI registers and synchronisers
    nbits = nb; sh = nsh; rd = nrd; addr = naddr; ldp = nldp; tx = ntx; cap = ncap; cap_v = ncv;
    sck3 = sck2; sck2 = sck1; sck1 = ui >> 5 & 1; cs2 = cs1; cs1 = !(ui >> 4 & 1); mo2 = mo1; mo1 = ui >> 6 & 1;
    s3 = s2; s2 = s1; s1 = pins;
  }
  // pads, given the ui level now (start-high option is combinational before `up`)
  u8 uo(u8 ui) const { u8 hold = (up < 2 && (ui & 0x80)) ? 0x7F : 0; return (tx >> 15) << 7 | ((po >> 8) & 0x7F) | hold; }
};
