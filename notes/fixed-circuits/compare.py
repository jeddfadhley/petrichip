"""The fixed circuits against the library nets, clock for clock.

    python3 compare.py [WORK_DIR]        needs iverilog; exit 0 only if all agree

Each net runs on the Python model with the peers of sw/tests/test_nets.py and a random host.
The same pad levels and host actions then go into fixed.v (Icarus), and every output,
flag and received byte is compared on every clock. Control: the fixed circuit with a bit
time one clock longer must differ.
"""
import os, random, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "../../sw/tests"), os.path.join(HERE, "../../sw")]
from test_nets import Bench, I2cTarget, SpiDevice, UartSender, net_text, rx_script  # noqa: E402

from petri.config import PRESETS  # noqa: E402

CHIP = PRESETS["feat-safe"]          # the shipped sizes
WORK = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()
D = CHIP.fifo_depth


class Host:
    """Random host for channel 0: pushes `data` in bursts, takes received bytes, clears an error flag."""

    def __init__(self, rng, data, err=None, lazy=False):
        self.rng, self.data, self.err, self.lazy = rng, list(data), err, lazy
        self.log, self.wait = [], 0

    def tick(self, b):
        ch, push, pop, clr = b.m.chans[0], None, 0, 0
        if self.data and self.wait == 0 and len(ch.tx) < D:
            push = self.data.pop(0)
            b.m.reg_write(b.rm["CHAN"] + 1, push)
            self.wait = self.rng.choice([0, 0, 0, 5, self.rng.randrange(3000)])
        elif self.wait:
            self.wait -= 1
        head = ch.rx[0] if ch.rx else None
        if ch.rx and self.rng.random() < (0.002 if self.lazy else 0.2):
            b.m.reg_read(b.rm["CHAN"] + 1); pop = 1
        if self.err and b.marked(self.err) and self.rng.random() < 0.002:
            b.token_clr(self.err); clr = 1
        flags = (head is not None) << 9 | ch.overrun << 8 | (head or 0)
        self.log.append((push, pop, clr, flags, int(b.marked(self.err)) if self.err else 0))
        return {}


def run(net, consts, peers, host, clocks, outs, ins):
    b = Bench(net_text(net, **consts), cfg=CHIP, peers=[*peers, host])
    drv = []
    for _ in range(clocks):
        drv.append(outs(b)); b.clock()
    assert b.faults == 0, net
    lines = []
    for t in range(clocks):
        push, pop, clr, flags, err = host.log[t]
        lines.append(f"{int(push is not None)}{push or 0:08b}{pop}{clr}{ins(b.inp[t]):02b} {drv[t]:03b}{err}{flags:010b}")
    return lines


TB = """`timescale 1ns/1ps
module tb;
  reg clk = 0, rst_n = 0; reg [12:0] in = 13'b11; reg [13:0] want; wire [2:0] pins; wire err; wire [9:0] rx;
  wire push = in[12], pop = in[3], clr = in[2]; wire [7:0] d = in[11:4]; wire [1:0] w = in[1:0];
  DUT
  integer f, c, n = 0, bad = 0;
  wire [13:0] got = {pins & MASK, err, rx[9] ? rx : {1'b0, rx[8], 8'b0}};
  initial begin
    f = $fopen("FILE", "r"); #5 clk = 1; #5 clk = 0; rst_n = 1;
    c = $fscanf(f, "%b %b", in, want);
    while (c == 2) begin
      #4 if (got !== want) begin bad = bad + 1; if (bad < 4) $display("  clock %0d got %b want %b", n, got, want); end
      #1 clk = 1; #5 clk = 0; n = n + 1; c = $fscanf(f, "%b %b", in, want);
    end
    $display("%0d clocks, %0d differ", n, bad); $finish;
  end
endmodule
"""
UART = ("fixed_uart #(.B({0})) u (.clk(clk), .rst_n(rst_n), .tx_data(d), .tx_push({1}), .tx_ready(), .rx_data(rx[7:0]), .rx_valid(rx[9]),"
        " .rx_pop(pop), .overrun(rx[8]), .frame_err(err), .clear_err(clr), .tx(pins[0]), .rx({2})); assign pins[2:1] = 0;")
SPI = ("fixed_spi #(.H({0})) u (.clk(clk), .rst_n(rst_n), .tx_data(d), .tx_push(push), .tx_ready(), .rx_data(rx[7:0]), .rx_valid(rx[9]),"
       " .rx_pop(pop), .overrun(rx[8]), .sck(pins[0]), .mosi(pins[1]), .cs_n(pins[2]), .miso(w[0])); assign err = 0;")
I2C = ("fixed_i2c #(.Q({0})) u (.clk(clk), .rst_n(rst_n), .tx_data(d), .tx_push(push), .tx_ready(), .err(err), .clear_err(clr), .busy(),"
       " .scl_low(pins[0]), .sda_low(pins[1]), .scl_in(w[0]), .sda_in(w[1])); assign pins[2] = 0; assign rx = 0;")


def verilog(lines, dut, mask="3'b111"):
    vec, tb, out = (os.path.join(WORK, x) for x in ("v.txt", "tb.v", "tb.vvp"))
    open(vec, "w").write("\n".join(lines) + "\n")
    open(tb, "w").write(TB.replace("DUT", dut).replace("FILE", vec).replace("MASK", mask))
    subprocess.run(["iverilog", "-g2012", "-o", out, tb, os.path.join(HERE, "fixed.v")], check=True)
    txt = subprocess.run(["vvp", out], capture_output=True, text=True).stdout.splitlines()
    line = [x for x in txt if "clocks," in x][0].split()
    return int(line[0]), int(line[2]), [x for x in txt if x.startswith("  clock")]


def low(b, p):
    return int(b.drive(p) == 0)


def cases():
    for B, seed in [(16, 1), (23, 2), (434, 3)]:
        r = random.Random(seed); data = [r.randrange(256) for _ in range(60 if B < 99 else 14)]
        n = (12 * B + 700) * len(data) + 4000
        yield f"uart send    B={B}", run("uart_tx", {"B": B}, [], Host(r, data), n, lambda b: b.out >> 8 & 1, lambda i: 3), UART, B, "push", "1'b1", "3'b001"
        script, _, _ = rx_script(r, B, 250 if B < 99 else 40)
        h = Host(r, [], err="uart_rx.FRAME_ERR", lazy=seed == 2)
        u = UartSender(9, B, script)
        yield f"uart receive B={B}", run("uart_rx", {"B": B}, [u], h, len(u.levels) + 20 * B, lambda b: 0, lambda i: i >> 9 & 1), UART, B, "1'b0", "w[0]", "3'b000"
    for H, seed in [(4, 4), (8, 5), (11, 6)]:
        r = random.Random(seed); data = [r.randrange(256) for _ in range(150)]
        dev = SpiDevice(10, 11, 15, 12, [r.randrange(256) for _ in data])
        yield f"spi          H={H}", run("spi_ctrl", {"H": H}, [dev], Host(r, data, lazy=seed == 6), 150 * (17 * H + 900), lambda b: b.out >> 10 & 7, lambda i: i >> 15 & 1), SPI, H, "", "", "3'b111"
    for Q, seed in [(4, 7), (8, 8), (13, 9), (125, 10)]:
        r = random.Random(seed); addr = 0x2A
        tgt = I2cTarget(0, 1, addr, r, stretch_max=4 * Q)
        data = []
        for _ in range(40 if Q < 99 else 8):
            data += [addr << 1 if r.random() < .8 else r.randrange(128) << 1] + [r.randrange(256) for _ in range(r.randrange(5))]
        yield f"i2c          Q={Q}", run("i2c_ctrl", {"Q": Q}, [tgt], Host(r, data, err="i2c_ctrl.ERR"), len(data) * (45 * Q + 1200), lambda b: low(b, 0) | low(b, 1) << 1, lambda i: i & 3), I2C, Q, "", "", "3'b011"


ok = True
for name, lines, dut, k, a, b, mask in cases():
    if dut is I2C:
        lines = [x[:18] + "0" * 10 for x in lines]     # nothing is received
    n, bad, first = verilog(lines, dut.format(k, a, b), mask)
    _, control, _ = verilog(lines, dut.format(k + 1, a, b), mask)
    ev = sum(x[14:] != y[14:] for x, y in zip(lines, lines[1:]))
    rise = lambda i: sum(x[i] == '0' and y[i] == '1' for x, y in zip(lines, lines[1:]))
    over, errs = rise(19), rise(17)        # the receive overrun flag (sticky, so 0 or 1), error flag set
    ok &= bad == 0 and control > 0 and ev > 50
    print(f"{name:20} {n:7} clocks, {ev:5} changes of an output, overrun flag set {over}, error flag set {errs}: {bad} differ; control (bit time + 1) {control} differ", *first, sep="\n" if first else "")
print("PASS" if ok else "FAIL")
sys.exit(not ok)
