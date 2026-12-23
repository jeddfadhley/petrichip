#!/bin/bash
# Quick local check of src/: iverilog compile and a generic yosys synthesis
# (no PDK cells; a size/lint sanity check, not the hardening flow).
# Uses src/petrichip_core.v if `make verilog` has made it, else the stub.
set -euo pipefail
cd "$(dirname "$0")/.."
core=src/petrichip_core_stub.v
[ -f src/petrichip_core.v ] && core=src/petrichip_core.v
srcs=(src/tt_um_petrichip.v "$core")
mkdir -p build
echo "== core: $core"
echo "== iverilog"
iverilog -g2012 -Wall -s tt_um_petrichip -o build/smoke.vvp "${srcs[@]}"
echo "ok"
echo "== yosys synth"
yosys -q -l build/smoke_yosys.log -p "read_verilog ${srcs[*]}; synth -top tt_um_petrichip -flatten; check -assert; stat" >/dev/null
# the last stat block (after check)
awk '/Printing statistics/{buf=""} {buf=buf $0 "\n"} END{printf "%s", buf}' build/smoke_yosys.log | grep -E "===|cells|wire bits|port bits" | grep -v public
echo "SMOKE OK"
