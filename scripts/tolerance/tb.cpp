// Plays a recorded input stream into tt_um_petrichip through its pins: loads
// the image over SPI, sets RUN, makes host writes land on given clocks, drains
// RX bytes over SPI, and prints every output change. SPI runs at clk/8, the
// fastest allowed. Script on stdin:
//   I addr word...   write while stopped      H t addr word   write landing on clock t
//   P pins n         inputs for n clocks      D k             drain channel k
#include "Vtt_um_petrichip.h"
#include "verilated.h"
#include <cstdio>
#include <deque>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>
using std::vector;
struct Bit { int cs, sck, mosi, take; };
static Vtt_um_petrichip dut;
static std::deque<Bit> wire_;
static unsigned word_, bits_;
static long now_ = -1000000000;
static long last_ = -1;

static void queue(int cmd, const vector<int>& ws) {
    vector<int> b;
    for (int i = 7; i >= 0; i--) b.push_back(cmd >> i & 1);
    for (int w : ws) for (int i = 15; i >= 0; i--) b.push_back(w >> i & 1);
    for (int i = 0; i < 4; i++) wire_.push_back({0, 0, 0, 0});
    for (int v : b) for (int i = 0; i < 8; i++) wire_.push_back({0, i >= 4, v, i == 4});
    for (int i = 0; i < 4; i++) wire_.push_back({0, 0, 0, 0});
    for (int i = 0; i < 4; i++) wire_.push_back({1, 0, 0, 0});
}
static void clock_(int pins) {
    Bit h{1, 0, 0, 0};
    if (!wire_.empty()) { h = wire_.front(); wire_.pop_front(); }
    if (h.take) { word_ = word_ << 1 | (dut.uo_out >> 7 & 1); bits_++; }
    dut.uio_in = pins & 0xFF;
    dut.ui_in = (pins >> 8 & 0x8F) | h.cs << 4 | h.sck << 5 | h.mosi << 6;
    dut.clk = 0; dut.eval();
    dut.clk = 1; dut.eval();
    now_++;
    long o = (long)(dut.uo_out & 0x7F) << 16 | dut.uio_out << 8 | dut.uio_oe;
    if (now_ >= 0 && o != last_) { printf("O %ld %ld %d\n", now_, o >> 8, dut.uio_oe); last_ = o; }
}
int main() {
    vector<vector<long>> runs, host; vector<vector<int>> init; int chan = -1;
    std::string s;
    while (std::getline(std::cin, s)) {
        std::istringstream is(s); char c; is >> c; vector<long> v; long x;
        while (is >> x) v.push_back(x);
        if (c == 'I') init.emplace_back(v.begin(), v.end());
        if (c == 'P') runs.push_back(v);
        if (c == 'H') host.push_back(v);
        if (c == 'D') chan = v[0];
    }
    dut.ena = 1; dut.rst_n = 0;
    for (int i = 0; i < 10; i++) clock_(0);
    dut.rst_n = 1;
    for (int i = 0; i < 4; i++) clock_(0);
    for (auto& v : init) queue(v[0], vector<int>(v.begin() + 1, v.end()));
    while (!wire_.empty()) clock_(0);
    queue(1, {1});                              // CTRL = RUN, lands 194 clocks later
    for (int i = 0; i < 195; i++) clock_(0);
    now_ = 0; last_ = -1;
    size_t h = 0; int state = 0;                // drain: 0 idle, 1 status, 2 byte
    auto drain = [&] {
        if (!wire_.empty() || chan < 0) return;
        if (state == 1 && bits_ == 24) {
            state = 0;
            if (!(word_ >> 10 & 1)) { word_ = bits_ = 0; queue(0x80 | (0 + CHAN_ADDR + 2 * chan + 1), {0}); state = 2; return; }
        }
        if (state == 2) { printf("R %u\n", word_ & 0xFF); state = 0; }
        if (h < host.size() && host[h][0] - now_ < 900) return;
        word_ = bits_ = 0; queue(0x80 | (CHAN_ADDR + 2 * chan), {0}); state = 1;
    };
    for (auto& r : runs) for (long i = 0; i < r[1]; i++) {
        if (h < host.size() && now_ == host[h][0] - 194) {
            if (!wire_.empty()) { printf("X host busy at %ld\n", now_); return 1; }
            queue(host[h][1], {(int)host[h][2]}); h++;
        }
        drain();
        clock_(r[0]);
    }
    printf("T %ld\n", now_);
    for (int i = 0; i < 4000; i++) { drain(); clock_(runs.back()[0]); }
    if (h != host.size()) printf("X host writes left\n");
}
