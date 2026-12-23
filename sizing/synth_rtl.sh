#!/bin/bash
# Synthesise a generated core (ci/configs/<name>/petrichip_core.v) with the same
# yosys + IHP cmos5l typ flow as synth.sh, for comparison with the prototype.
set -euo pipefail
cd "$(dirname "$0")"
n=$1; LIB=pdk/sg13cmos5l_stdcell_typ_1p20V_25C.lib
mkdir -p runs
yosys -q -l runs/rtl_$n.log -p "
read_verilog -sv ../ci/configs/$n/petrichip_core.v ../src/tt_um_petrichip.v
synth -top tt_um_petrichip -flatten
dfflibmap -liberty $LIB
abc -liberty $LIB
opt_clean -purge
tee -o runs/rtl_$n.stat stat -liberty $LIB
" >/dev/null
grep -i "Chip area" runs/rtl_$n.stat | sed "s/^/rtl $n /"
