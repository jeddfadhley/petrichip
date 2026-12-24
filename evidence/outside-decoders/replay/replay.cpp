// SPDX-License-Identifier: Apache-2.0
// Replays input-pin changes into the shipped Verilog (compiled by Verilator) and
// acts as the host on its SPI pins at clk / 8.
//   replay JOB [noskip] > events
// Waiting is skipped only when it cannot matter: if a whole clock with steady
// inputs leaves every register and wire of the chip as it was, all later clocks
// are the same until an input changes, so the clock count jumps to that change.
// JOB lines:  w ADDR WORD...        load over SPI, before RUN
//             reg NAME ADDR         register addresses: ctrl cfg0 fifo0 mark fired clr
//             mode rx|alarm         what the host does while the signal plays
//             err WORD MASK         sticky error token (word of MARK, mask)
//             fired WORDS           how many FIRED words to read at an alarm
//             idle UI               input levels before the first change
//             end CLOCKS
//             c CLOCK UI            inputs 8-15 become UI (host bits ignored)
// Event lines: b CLOCK BYTE | eof CLOCK LEVEL | err CLOCK | overrun CLOCK |
//              alarm CLOCK | fired WORD...
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <vector>
#include "Vtt_um_petrichip.h"
#include "Vtt_um_petrichip___024root.h"
#include "verilated.h"
#include <cstring>

static Vtt_um_petrichip *d;
static uint8_t rec = 0xFF, host = 0x10;             // host: CS_N high
static const uint8_t HOST = 0x70;
static std::vector<std::pair<uint64_t, uint8_t>> ch;
static size_t at = 0;
static uint64_t now = 0, stop = 0;
static bool playing = false, watch_eof = false, alarm_seen = false;
static int o8 = -1;

static void tick() {
  if (playing) {
    while (at < ch.size() && ch[at].first <= now) rec = ch[at++].second;
    now++;
  }
  d->ui_in = (rec & ~HOST) | host;
  d->clk = 0; d->eval();
  d->clk = 1; d->eval();
  if (playing) {
    int v = d->uo_out & 1;
    if (o8 >= 0 && v != o8) {
      if (watch_eof) printf("eof %llu %d\n", (unsigned long long)now, v);
      else if (v) { printf("alarm %llu\n", (unsigned long long)now); alarm_seen = true; }
    }
    o8 = v;
  }
}
static void wait(int n) { while (n--) tick(); }

static bool skipping = true;
static uint64_t skipped = 0;
static uint64_t next_change() { return at < ch.size() ? ch[at].first : stop; }
// True if the chip is in a fixed point: one clock changed nothing at all.
static bool still() {
  typedef Vtt_um_petrichip___024root Root;
  static std::vector<char> was(sizeof(Root));
  if (next_change() <= now + 2) return false;
  memcpy(was.data(), (const void *)d->rootp, sizeof(Root));
  tick();
  return !memcmp(was.data(), (const void *)d->rootp, sizeof(Root));
}
static void jump() {
  uint64_t n = next_change();
  if (skipping && n > now) { skipped += n - now; now = n; }
  else tick();
}

static std::vector<uint16_t> xfer(uint8_t cmd, const std::vector<uint16_t> &tx) {
  std::vector<uint8_t> b{cmd};
  for (auto w : tx) { b.push_back(w >> 8); b.push_back(w & 255); }
  std::vector<uint8_t> r;
  host &= ~0x10; wait(4);
  for (auto x : b) {
    uint8_t v = 0;
    for (int i = 7; i >= 0; i--) {
      host = (host & ~0x60) | ((x >> i & 1) << 6); wait(4);
      host |= 0x20; wait(1);
      v = v << 1 | (d->uo_out >> 7 & 1);
      wait(3);
    }
    r.push_back(v);
  }
  host &= ~0x20; wait(4);
  host |= 0x10; wait(4);
  std::vector<uint16_t> out;
  for (size_t i = 1; i + 1 < r.size(); i += 2) out.push_back(r[i] << 8 | r[i + 1]);
  return out;
}
static std::vector<uint16_t> rd(int a, int n) { return xfer(0x80 | a, std::vector<uint16_t>(n, 0)); }

int main(int argc, char **argv) {
  std::ifstream f(argv[1]);
  std::vector<std::vector<uint16_t>> writes;
  std::map<std::string, int> reg;
  std::string line, k, mode;
  int errw = 0, errm = 0, nf = 0;
  while (std::getline(f, line)) {
    std::istringstream s(line);
    s >> k;
    if (k == "c") { uint64_t t; unsigned v; s >> t >> v; ch.push_back({t, (uint8_t)v}); }
    else if (k == "w") { std::vector<uint16_t> v; unsigned x; while (s >> x) v.push_back(x); writes.push_back(v); }
    else if (k == "reg") { std::string n; int a; s >> n >> a; reg[n] = a; }
    else if (k == "mode") { s >> mode; if (mode == "modbus") { watch_eof = true; } }
    else if (k == "err") s >> errw >> errm;
    else if (k == "fired") s >> nf;
    else if (k == "idle") { unsigned v; s >> v; rec = v; }
    else if (k == "end") s >> stop;
  }
  d = new Vtt_um_petrichip;
  d->ena = 1; d->uio_in = 0xFF; d->rst_n = 0; wait(10); d->rst_n = 1; wait(2);
  for (auto &w : writes) xfer(w[0], std::vector<uint16_t>(w.begin() + 1, w.end()));
  xfer(reg["ctrl"], {1});
  wait(20);
  playing = true;
  bool rx = mode != "alarm";
  if (argc > 2) skipping = false;
  while (now < stop) {
    if (alarm_seen && !rx) {
      alarm_seen = false;
      printf("fired");
      for (auto v : rd(reg["fired"], nf)) printf(" %d", v);
      printf("\n");
      xfer(reg["clr"] + errw, {(uint16_t)errm});
      wait(10);
      continue;
    }
    if (rx) {
      uint16_t c = rd(reg["cfg0"], 1)[0];
      unsigned long long t = now;
      if (c & 0x1000) { printf("overrun %llu\n", t); xfer(reg["ctrl"], {1 | 8}); }
      if (!(c & 0x400)) {
        for (auto v : rd(reg["fifo0"], c & 0x800 ? 4 : 1)) printf("b %llu %d\n", t, v & 255);
        continue;
      }
      if (errm && rd(reg["mark"] + errw, 1)[0] & errm) {
        printf("err %llu\n", (unsigned long long)now);
        xfer(reg["clr"] + errw, {(uint16_t)errm});
      }
    }
    // leave the host quiet until there may be something to read
    size_t from = at;
    uint64_t since = now;
    while (now < stop && !alarm_seen) {
      if (rx && (at - from >= 8 || now - since >= 600)) break;
      if (now % 16 == 0 && still()) {
        bool news = at != from;
        if (rx && news && next_change() > now + 1000) break;
        jump();
        since = now;
      } else tick();
    }
  }
  playing = false;
  // The chip can go quiet with its last byte still in the FIFO: collect it.
  while (rx && !(rd(reg["cfg0"], 1)[0] & 0x400))
    printf("b %llu %d\n", (unsigned long long)now, rd(reg["fifo0"], 1)[0] & 255);
  int st = rd(reg["status"], 1)[0];
  printf("done %llu status %d skipped %llu\n", (unsigned long long)now, st, (unsigned long long)skipped);
  return 0;
}
