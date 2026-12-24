#!/usr/bin/env python3
"""full.py's whole argument once more through yosys-smtbmc, which has its own
unroller, so nothing of full.py's Model is used. From the independent review of 24 Dec 2026.

A copy of petri_props.sv gets both assumes removed, full.py's lemmas and the write
spacing as ordinary assertions, and the base condition (rst_n pin low, f_up not 3)
assumed in the first clock only. Then
  base  two bounded steps from there;
  step  `-i -t 2`: every assertion at once, with every assertion as hypothesis.
About 5 minutes. Exit 0 only if both pass, and the base fails without its reset.
"""
import os, re, subprocess, sys
os.environ.setdefault("OUT", "build/crosscheck")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full as F   # noqa: E402  (for the core, its hash and prepare() only)
B = F.B


def sub1(s, a, b):
    if s.count(a) != 1:
        raise F.Bad(f"{a[:60]!r} occurs {s.count(a)} times, not once")
    return s.replace(a, b)


def model(name, start):
    s = open("petri_props.sv").read()
    s = sub1(s, "spi_no_inc, spi_core, spi_port);", "spi_no_inc, spi_core, spi_port, x_sck_s3, x_rst_pin);")
    s = sub1(s, "  input wire [15:0] cfg_wdata; ", "  input wire x_sck_s3, x_rst_pin;\n  input wire [15:0] cfg_wdata; ")
    s = sub1(s, "    if (!f_past) assume (init_ok);\n", "")
    s = sub1(s, "  always @* assume (!(reg_we && reg_addr == A_ROW_DATA && (cfg_arm || cfg_pulse)));\n",
             f"  always @* if ($initstate) assume ({start});\n"
             "  always @(posedge clk) begin\n"
             "    J_up: assert (f_up != 2'd3);\n"
             "    if (rst_n) J_sync: assert ((f_sync == 0 || pin_m == d1) && (f_sync < 2 || pin_s == d2));\n"
             "    J_wr: assert ((!(cfg_arm || cfg_pulse) || spi_bit == 0) && (!cfg_arm || x_sck_s3));\n"
             "    A_wr_space: assert (!(reg_we && reg_addr == A_ROW_DATA && (cfg_arm || cfg_pulse)));\n"
             "  end\n")
    open(f"{B}/x_props.sv", "w").write(s)
    t = open(f"{B}/{F.TOP}.sv").read()
    t = sub1(t, "  petrichip_core dut (", "  wire x_sck_s3;\n  petrichip_core dut (.\\petrichip_spi.sck_s3 (x_sck_s3),\n      ")
    t = sub1(t, "  petri_props props (", "  petri_props props (.x_sck_s3(x_sck_s3), .x_rst_pin(rst_n),\n      ")
    open(f"{B}/x_top.sv", "w").write(t)
    F.yosys(F.read_core(F.CORE) + f"script {B}/expose.ys; expose petrichip_core/w:petrichip_spi.sck_s3; opt_clean; "
            f"read_verilog -sv -formal -DFORMAL -DPETRI_HOST -DPETRI_LATCH_CFG -I {B} {B}/x_props.sv {B}/x_top.sv; "
            f"hierarchy -top {F.TOP}; proc; flatten; memory -nomap; opt_clean; async2sync; dffunmap; "
            f"setundef -anyseq; write_smt2 -wires {B}/{name}.smt2", f"{B}/{name}.yosys.log")
    names = re.findall(r"^; yosys-smt2-assert \d+ props\.(\S+)", open(f"{B}/{name}.smt2").read(), re.M)
    if sorted(names) != sorted(F.USES):
        raise F.Bad(f"not the same goals: {sorted(set(names) ^ set(F.USES))}")


def bmc(name, *args):
    r = subprocess.run(["yosys-smtbmc", "-s", "bitwuzla", *args, f"{B}/{name}.smt2"], capture_output=True, text=True)
    s = re.findall(r"Status: (\w+)", r.stdout)
    if len(s) != 1 or (s[0] == "PASSED") != (r.returncode == 0):
        raise F.Bad(f"yosys-smtbmc: {(r.stdout + r.stderr)[-300:]!r}")
    return s[0]


try:
    F.prepare()
    model("x", "!x_rst_pin && f_up != 2'd3")
    model("x_noreset", "f_up != 2'd3")
    res = [("base, two steps from reset", bmc("x", "--presat", "-t", "2"), "PASSED"),
           ("step, all goals at once", bmc("x", "-i", "-t", "2"), "PASSED"),
           ("control: a base that does not start in reset", bmc("x_noreset", "-t", "2"), "FAILED")]
except F.Bad as e:
    print(f"FAIL: {e}")
    sys.exit(4)
for what, got, want in res:
    print(f"  {what}: {got} (must be {want})")
ok = all(got == want for _, got, want in res)
print(f"{'PASS' if ok else 'FAIL'}: {len(F.PROPS)} properties and {len(F.LEMMAS)} lemmas, yosys-smtbmc's own unroller")
sys.exit(0 if ok else 1)
