// tt_um_petrichip under Verilator as a C library for ctypes (pads.py): one call is one clock.
#include "Vtt_um_petrichip.h"
#include "verilated.h"
#include <cstdint>

struct Sim {
    VerilatedContext ctx;
    Vtt_um_petrichip dut{&ctx};
    uint32_t step(int ui, int uio) {
        dut.ui_in = ui; dut.uio_in = uio;
        dut.clk = 0; dut.eval();
        dut.clk = 1; dut.eval();
        return dut.uo_out | dut.uio_out << 8 | dut.uio_oe << 16;
    }
};

extern "C" {
Sim* an_new() { return new Sim; }
void an_free(Sim* s) { delete s; }
// uo_out | uio_out << 8 | uio_oe << 16, as they stand after the edge
uint32_t an_step(Sim* s, int ui, int uio) { return s->step(ui, uio); }
void an_reset(Sim* s, int ui, int uio) {
    s->dut.ena = 1; s->dut.rst_n = 0;
    for (int i = 0; i < 10; i++) s->step(ui, uio);
    s->dut.rst_n = 1;
    for (int i = 0; i < 6; i++) s->step(ui, uio);
}
// One whole SPI frame, h clocks per half period of SCK. Used only while the net is stopped.
void an_frame(Sim* s, int ui, int uio, int h, const uint8_t* tx, int n, uint8_t* rx) {
    ui &= ~0x70;
    auto run = [&](int pins) { uint32_t o = 0; for (int i = 0; i < h; i++) o = s->step(ui | pins, uio); return o; };
    run(0);
    for (int i = 0; i < n; i++) {
        rx[i] = 0;
        for (int b = 7; b >= 0; b--) {
            int m = (tx[i] >> b & 1) << 6;
            rx[i] = rx[i] << 1 | (run(m) >> 7 & 1);
            run(m | 0x20);
        }
    }
    run(0);
    run(0x10);
}
}
