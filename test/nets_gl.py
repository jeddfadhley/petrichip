#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run test_nets.py on the RTL and on a layout's gates; compare every clock.

    PDK_ROOT=... python3 test/nets_gl.py      (needs test/gate_level_netlist.v)

The netlist must come from the same src/ (preset PETRI_PRESET, default the
shipped one). The third run is a control: partners and host one clock late must give a
different trace for every net. Exit 0 only if gates == RTL and all controls differ.
"""

import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(name, *make, **env):
    out = os.path.join(HERE, "sim_build", "nets_" + name)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    for old in glob.glob(out + ".*"):
        os.remove(old)
    e = dict(os.environ, TRACE_OUT=out, COMPILE_ARGS="-DNO_DUMP", **env)
    subprocess.run(["make", "COCOTB_TEST_MODULES=test_nets", *make], cwd=HERE, env=e, check=True)
    return {f.rsplit(".", 1)[1]: open(f).read().splitlines() for f in glob.glob(out + ".*")}


rtl, gates, late = run("rtl"), run("gl", "GATES=yes"), run("late", NETS_LATE="1")
bad = len(rtl) == 0 or set(rtl) != set(gates) or set(rtl) != set(late)
for net in sorted(rtl):
    a, b, c = rtl[net], gates.get(net, []), late.get(net, [])
    differ = sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b))
    control = sum(x != y for x, y in zip(a, c))
    bad |= differ > 0 or control == 0
    print(f"{net:14} {a[-1].split(' ', 2)[2]}: gates differ on {differ} lines; control differs on {control}")
print("FAIL" if bad else "PASS: gates and RTL agree on every pin, every clock")
sys.exit(bad)
