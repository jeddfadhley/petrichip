// tt_um_petrichip under Verilator as a C library for ctypes (bench.py).
// The host acts only on ui_in[4:6] (CS_N, SCK, MOSI) and uo_out[7] (MISO).
// Peers sit on the protocol pins and see each output one clock after it changes.
// An SPI frame of n words takes h * (19 + 32 n) clocks, h = half period of SCK:
// CS low h, 8 + 16 n bits of 2h, h, CS high h. MISO is taken as SCK rises.
#include "Vtt_um_petrichip.h"
#include "verilated.h"
#include <cstdint>
#include <vector>
typedef std::vector<uint8_t> Bytes;
enum { UTX = 1, URX = 2, SPID = 4, SPIC = 8, I2C = 16, WS = 32, GPIB = 64 };

struct Sim {
    VerilatedContext ctx;
    Vtt_um_petrichip dut{&ctx};
    long t = 0;
    int cs = 1, sck = 0, mosi = 0, h = 4, peers = 0;
    unsigned in = 0xFFFF;                       // engine pins 0-15 as the peers drive them
    unsigned out() { return (dut.uo_out & 0x7F) << 8 | dut.uio_out; }

    // one log per peer: byte and the clock it began on
    struct Log { Bytes b; std::vector<long> at; long gaps = 0, bad = 0; } log[7];

    // UART decoder on pin 8, 8N1
    int B = 0; long u0 = -1; int ub = 0; unsigned uv = 0;
    void uart_dec(unsigned o) {
        int l = o >> 8 & 1;
        if (u0 < 0) { if (!l) { u0 = t; ub = 0; uv = 0; } return; }
        if (t != u0 + B / 2 + (long)ub * B) return;
        if (ub == 0) { if (l) log[0].bad++; }
        else if (ub <= 8) uv |= l << (ub - 1);
        else {
            Log& g = log[0];
            if (!l) g.bad++;
            if (!g.at.empty() && u0 - g.at.back() != 10L * B) g.gaps++;
            g.b.push_back(uv); g.at.push_back(u0); u0 = -1; return;
        }
        ub++;
    }

    // UART sender on pin 9: characters of rP clocks (rBit a bit), frames of rF with rS clocks of silence
    Bytes rd; long r0 = -1, rP = 0, rBit = 1, rF = 0, rS = 0; size_t ri = 0; long eof = 0; int eofl = 0;
    void uart_send(unsigned o) {
        if ((int)(o >> 8 & 1) != eofl) { eofl ^= 1; eof++; }
        int l = 1;
        if (r0 >= 0 && ri < rd.size() && t >= r0) {
            long k = (t - r0) / rBit;
            l = k == 0 ? 0 : k <= 8 ? rd[ri] >> (k - 1) & 1 : 1;
            if (t - r0 == rP - 1) { ri++; r0 += rP + (rF && ri % rF == 0 ? rS : 0); }
        }
        in = (in & ~(1u << 9)) | l << 9;
    }

    // SPI device for spi_ctrl: SCK 10, MOSI 11, CS_N 12 out, MISO 15 in
    Bytes sd; size_t si = 0; int sb = 0, scs = 1, ssck = 0; unsigned sv = 0; long scsfalls = 0, s0 = 0;
    void spi_dev(unsigned o) {
        int c = o >> 12 & 1, k = o >> 10 & 1, m = o >> 11 & 1;
        if (scs && !c) { scsfalls++; sb = 0; }
        if (!scs && c && sb) log[2].bad++;
        if (!c && k && !ssck) {
            if (!sb) s0 = t;
            sv = (sv << 1 | m) & 0xFF;
            if (++sb == 8) { log[2].b.push_back(sv); log[2].at.push_back(s0); }
        }
        if (!c && !k && ssck && sb == 8) { sb = 0; si++; }
        int bit = si < sd.size() ? sd[si] >> (7 - (sb & 7)) & 1 : 0;
        if (!k) in = (in & ~(1u << 15)) | bit << 15;
        scs = c; ssck = k;
    }

    // SPI controller for spi_dev: SCK 10, MOSI 11, CS_N 15 in, DMISO 2 out; cP clocks a byte
    Bytes cd; long c0 = -1; double cP = 0; size_t ci = 0; int ch = 0; unsigned cv = 0;
    void spi_ctl(unsigned o) {
        int c = 1, k = 0, m = 0;
        if (c0 >= 0 && t >= c0 && ci < cd.size()) {
            // half period number ch of this byte: 2j = bit j low, 2j + 1 = bit j high
            long next = c0 + (long)(cP * (ci + (ch + 1) / 16.0) + 0.5);
            c = 0;
            if (t >= next) {
                ch++;
                if (ch & 1) { cv = (cv << 1 | (o >> 2 & 1)) & 0xFF; if (ch == 1) log[3].at.push_back(t); }
                if (ch == 16) { log[3].b.push_back(cv); ch = 0; ci++; }
            }
            k = ch & 1; m = ci < cd.size() ? cd[ci] >> (7 - ch / 2) & 1 : 0;
        }
        in = (in & ~(1u << 10 | 1u << 11 | 1u << 15)) | k << 10 | m << 11 | c << 15;
    }

    // I2C target on open-drain pins 0 (SCL) and 1 (SDA), acknowledges everything
    int il = 1, id = 1, iphase = 0, ibits = 0, ilow = 0, iact = 0; unsigned iv = 0; long istart = 0, istop = 0, i0 = 0;
    void i2c(unsigned o) {
        unsigned oe = dut.uio_oe;
        int l = !((oe & 1) && !(o & 1)), d = !((oe & 2) && !(o & 2)) && !ilow;
        if (l && il && id && !d) { istart++; iact = 1; iphase = 0; ibits = 0; }
        else if (l && il && !id && d) { istop++; iact = 0; }
        else if (iact && !il && l && !iphase) { if (!ibits) i0 = t; iv = (iv << 1 | d) & 0xFF; ibits++; }
        else if (iact && il && !l) {
            if (!iphase && ibits == 8) { log[4].b.push_back(iv); log[4].at.push_back(i0); ilow = 1; iphase = 1; }
            else if (iphase) { ilow = 0; iphase = 0; ibits = 0; }
        }
        il = l; id = d;
        in = (in & ~3u) | l | d << 1;
    }

    // WS2812 strip on pin 8: every high and low must have an exact length
    int w0 = 0, w1 = 0, wl0 = 0, wl1 = 0, wl = 0, wn = 0, wbit = 0; long wt = 0, wb0 = 0; unsigned wv = 0;
    void ws(unsigned o) {
        int l = o >> 8 & 1;
        if (l == wl) return;
        long n = t - wt; Log& g = log[5];
        if (l) {                                    // the end of a low
            if (!g.b.empty() || wn) {
                long want = (wbit ? wl1 : wl0) + (wn == 0);      // one more clock after each byte
                if (n > want) g.gaps++; else if (n < want) g.bad++;
            }
            if (!wn) wb0 = t;
        } else {
            wbit = n > (w0 + w1) / 2;
            if (n != (wbit ? w1 : w0)) g.bad++;
            wv = (wv << 1 | wbit) & 0xFF;
            if (++wn == 8) { g.b.push_back(wv); g.at.push_back(wb0); wn = 0; }
        }
        wl = l; wt = t;
    }

    // GPIB listener: DIO 0-7, DAV 8 out, NRFD 9 and NDAC 10 in; answers at once
    int gd = 1;
    void gpib(unsigned o) {
        unsigned bus = ~(dut.uio_oe & ~o) & 0xFF; int dav = o >> 8 & 1;
        if (gd && !dav) { log[6].b.push_back(bus); log[6].at.push_back(t); }
        gd = dav;
        in = (in & ~(3u << 9)) | (dav ? 1u << 9 : 1u << 10);
    }

    void clock_() {
        unsigned o = out();
        if (peers & UTX) uart_dec(o);
        if (peers & URX) uart_send(o);
        if (peers & SPID) spi_dev(o);
        if (peers & SPIC) spi_ctl(o);
        if (peers & I2C) i2c(o);
        if (peers & WS) ws(o);
        if (peers & GPIB) gpib(o);
        dut.uio_in = in & 0xFF;
        dut.ui_in = (in >> 8 & 0x8F) | cs << 4 | sck << 5 | mosi << 6;
        dut.clk = 0; dut.eval();
        dut.clk = 1; dut.eval();
        t++;
    }
    void run(long n) { while (n-- > 0) clock_(); }
};

extern "C" {
Sim* sim_new() { return new Sim; }
void sim_free(Sim* s) { delete s; }
void sim_reset(Sim* s) { s->dut.ena = 1; s->dut.rst_n = 0; s->run(10); s->dut.rst_n = 1; s->run(6); }
void sim_run(Sim* s, long n) { s->run(n); }
long sim_time(Sim* s) { return s->t; }
void sim_half(Sim* s, int h) { s->h = h; }
void sim_begin(Sim* s) { s->cs = 0; s->sck = 0; s->run(s->h); }
int sim_byte(Sim* s, int tx) {
    int r = 0;
    for (int i = 7; i >= 0; i--) {
        s->mosi = tx >> i & 1; s->sck = 0; s->run(s->h);
        r = r << 1 | (s->dut.uo_out >> 7 & 1);
        s->sck = 1; s->run(s->h);
    }
    return r;
}
void sim_end(Sim* s) { s->sck = 0; s->run(s->h); s->cs = 1; s->run(s->h); }
void sim_transfer(Sim* s, const uint8_t* tx, int n, uint8_t* rx) {
    sim_begin(s);
    for (int i = 0; i < n; i++) rx[i] = sim_byte(s, tx[i]);
    sim_end(s);
}
void sim_peers(Sim* s, int mask) { s->peers = mask; }
void sim_uart_dec(Sim* s, int B) { s->B = B; }
void sim_uart_send(Sim* s, const uint8_t* d, int n, long at, long P, long bit, long frame, long silence) {
    s->rd.assign(d, d + n); s->r0 = at; s->rP = P; s->rBit = bit; s->rF = frame; s->rS = silence;
}
void sim_spi_dev(Sim* s, const uint8_t* d, int n) { s->sd.assign(d, d + n); }
void sim_spi_ctl(Sim* s, const uint8_t* d, int n, long at, double P) { s->cd.assign(d, d + n); s->c0 = at; s->cP = P; }
void sim_ws(Sim* s, int h0, int l0, int h1, int l1) { s->w0 = h0; s->wl0 = l0; s->w1 = h1; s->wl1 = l1; }
int sim_count(Sim* s, int p) { return s->log[p].b.size(); }
void sim_log(Sim* s, int p, uint8_t* b, long* at) {
    auto& g = s->log[p];
    for (size_t i = 0; i < g.b.size(); i++) { b[i] = g.b[i]; at[i] = i < g.at.size() ? g.at[i] : 0; }
}
// 0 gaps, 1 bad bits, 2 chip select falls, 3 I2C starts, 4 I2C stops, 5 EOF toggles, 6 chars the UART sender has sent
long sim_stat(Sim* s, int p, int what) {
    switch (what) {
        case 0: return s->log[p].gaps; case 1: return s->log[p].bad; case 2: return s->scsfalls;
        case 3: return s->istart; case 4: return s->istop; case 5: return s->eof; default: return s->ri;
    }
}
}
